#!/bin/bash
set -euo pipefail
test -b /dev/vdc && test -b /dev/vda3 && test -f /mnt/system/provision.py && test "$(dpkg --print-architecture)" = arm64
test "$(blkid -s LABEL -o value /dev/vda3)" = MS43DATA
mountpoint -q /var/lib/ms43
mountpoint -q /boot/firmware
cd /mnt
export DEBIAN_FRONTEND=noninteractive
# Keep the compatibility interpreter local to Flasher. No system-wide binfmt handlers.
cp -r /mnt/compat /opt/ms43-compat
chmod -R a+rX /opt/ms43-compat
test -x /opt/ms43-compat/usr/bin/qemu-x86_64
test -f /opt/ms43-compat/amd64/lib64/ld-linux-x86-64.so.2
for lib in libstdc++6 libgcc-s1; do
    install -D -m0644 /usr/share/doc/gcc-14-base/copyright "/opt/ms43-compat/amd64/usr/share/doc/$lib/copyright"
done
# Remove the stock Connect client, factory login and writable network provisioning.
if dpkg-query -W rpi-connect-lite >/dev/null 2>&1; then dpkg --purge rpi-connect-lite; fi
if id pi >/dev/null 2>&1; then userdel -r pi; fi
useradd -r -U -M -d /var/lib/ms43/home -G dialout,bluetooth -s /usr/sbin/nologin ms43
useradd -U -M -d /var/lib/ms43/admin -G sudo,systemd-journal -s /bin/bash ms43pi
chpasswd --encrypted </mnt/ssh-login
passwd -l root
rm -f /etc/sudoers.d/010_pi-nopasswd /etc/ssh/ssh_host_* /var/lib/systemd/random-seed
rm -f /etc/NetworkManager/system-connections/* /etc/netplan/* /etc/wpa_supplicant/*.conf
rm -rf /var/lib/cloud /var/lib/NetworkManager /var/lib/systemd/rfkill
touch /etc/cloud/cloud-init.disabled
printf 'ms43pi\n' >/etc/hostname
printf '127.0.0.1 localhost\n127.0.1.1 ms43pi\n::1 localhost\n' >/etc/hosts
for unit in ssh.service ssh.socket sshswitch.service userconfig.service NetworkManager.service \
    NetworkManager-wait-online.service wpa_supplicant.service regenerate_ssh_host_keys.service \
    systemd-networkd-wait-online.service avahi-daemon.socket avahi-daemon.service systemd-timesyncd.service \
    apt-daily.timer apt-daily-upgrade.timer rpi-eeprom-update.service rpi-resize.service \
    cloud-init.service cloud-init-local.service cloud-config.service cloud-final.service \
    getty@tty1.service serial-getty@ttyAMA0.service; do
    systemctl mask "$unit"
done
printf '[General]\nControllerMode = bredr\nDiscoverableTimeout = 180\nPairableTimeout = 180\n[Policy]\nAutoEnable = true\n' >/etc/bluetooth/main.conf
for d in /var/lib/ms43/{bluetooth,flasher,flasher-log} /var/lib/{bluetooth,ms4x-flasher} /var/log/ms4x-flasher; do
    install -d -m0700 "$d"
done
# Do not remount the overlay with its immutable lowerdir options. Initramfs owns root.
mkdir -p /etc/rpi/swap.conf.d /etc/systemd/system-generators
printf '[Main]\nMechanism=zram\n' >/etc/rpi/swap.conf.d/90-appliance.conf
ln -s /dev/null /etc/systemd/system-generators/systemd-ssh-generator
cat >/etc/fstab <<'FSTAB'
proc /proc proc defaults 0 0
PARTUUID=0b2f08c5-01 /boot/firmware vfat ro,nosuid,nodev,noexec,umask=0077 0 0

PARTUUID=0b2f08c5-03 /var/lib/ms43 ext4 rw,noatime,nosuid,nodev 0 2
/var/lib/ms43/bluetooth /var/lib/bluetooth none bind,x-systemd.requires-mounts-for=/var/lib/ms43 0 0
/var/lib/ms43/flasher /var/lib/ms4x-flasher none bind,x-systemd.requires-mounts-for=/var/lib/ms43 0 0
/var/lib/ms43/flasher-log /var/log/ms4x-flasher none bind,x-systemd.requires-mounts-for=/var/lib/ms43 0 0
FSTAB
install -d /etc/ms43 /usr/local/lib/ms43 /opt/ms43 /opt/ms43-tuner /etc/systemd/system/bluetooth.service.d
cp -r ms43pi /opt/ms43/
cp -r publish/. /opt/ms43-tuner/
chmod -R a+rX /opt/ms43 /opt/ms43-tuner
chmod 755 /opt/ms43-tuner/MS43Logger.AvaloniaApp
ln -s /var/lib/ms43/vendor /opt/ms4x-flasher
install -m 0644 seed.py system/provision.py /usr/local/lib/ms43/
install -m 0755 system/grow-data /usr/local/lib/ms43/
install -m 0644 system/openbox.xml /etc/ms43/
install -d /etc/xdg/xdg-desktop-portal
printf '[preferred]\ndefault=gtk\n' >/etc/xdg/xdg-desktop-portal/portals.conf
install -m 0644 system/policy.rules /etc/polkit-1/rules.d/48-ms43.rules
install -m 0644 system/*.service /etc/systemd/system/
install -m 0644 system/ms43*.socket /etc/systemd/system/
ln -s ms43-ssh@.service /etc/systemd/system/ms43-wifi-ssh@.service
install -m 0644 system/sshd_config /etc/ms43/
install -m 0755 system/login-state /usr/local/lib/ms43/
install -m 0644 system/board.py /usr/local/lib/ms43/
cp system/update.py /boot/firmware/MS43UP.PY
install -D -t /etc/systemd/network -m 0644 system/*.network
install -D -t /etc/udev/rules.d -m 0644 system/82-ms43-*.rules
# Save only a successfully changed password, before passwd returns to the user.
echo 'password required pam_exec.so seteuid /usr/local/lib/ms43/login-state save' >>/etc/pam.d/passwd
install -m 0644 system/bluetooth.conf /etc/systemd/system/bluetooth.service.d/ms43.conf
systemctl unmask systemd-networkd.service systemd-networkd.socket
systemctl enable bluetooth.service ms43-provision.service ms43.service ms43-login.service ms43-board.service
systemctl set-default multi-user.target
rm -f /boot/firmware/{user-data,network-config,meta-data,firstrun.sh,ssh,ssh.txt,userconf,userconf.txt}
printf '\n[all]\n# MS43 Wi-Fi opt-in\ndtoverlay=disable-wifi\n' >>/boot/firmware/config.txt
printf 'console=tty1 root=PARTUUID=0b2f08c5-02 rootfstype=squashfs rootwait ms43.grow=1 overlayroot=tmpfs:recurse=0 systemd.machine_id=00000000000000000000000000000000 net.ifnames=0 ipv6.disable=1 quiet\n' >/boot/firmware/cmdline.txt
dd if=/dev/zero of=/boot/firmware/MS43.DAT bs=1M count=36 status=none
: >/etc/machine-id
rm -f /var/lib/dbus/machine-id
ln -s /etc/machine-id /var/lib/dbus/machine-id
# Smoke-check the installed ARM binaries as the service user, without a controller.
runuser -u ms43 -- env PYTHONPATH=/opt/ms43 python3 -B -c 'from ms43pi.bluetooth import Radio; from ms43pi.server import Server; from ms43pi.storage import IDS; assert len(IDS)==96'
runuser -u ms43 -- /opt/ms43-tuner/MS43Logger.AvaloniaApp --catalogue >/tmp/catalogue
runuser -u ms43 -- /usr/bin/prlimit --sigpending=1: -- /opt/ms43-compat/usr/bin/qemu-x86_64 -version
test -r /usr/share/dbus-1/services/org.freedesktop.portal.Desktop.service
python3 - <<'PY'
import json
c = json.load(open("/tmp/catalogue"))
assert c["variants"] == ["ms43x"] and len(c["channels"]) == 96
assert c["baseMapCount"] == 124 and c["maxWrite"] == 64
for label, count in (("10.4", 143), ("10.5", 143), ("11.0", 151), ("11.1", 183)):
    assert [m["Index"] for m in c["overlays"][label]["maps"]] == list(range(count))
fw04 = c["overlays"]["11.1"]
assert fw04["name"] == "firmware 0.4" and fw04["switchName"] == "firmware 0.5"
assert fw04["magic"] == 0xC0DC and fw04["budget"] == 1264
assert [m["Bytes"] for m in fw04["maps"][151:]] == [80, 144, 208, 272] * 8
PY
systemd-analyze verify ms43.service ms43-provision.service bluetooth.service ms43-login.service ms43-ssh.socket ms43-ssh@.service ms43-board.service ms43-wifi.service ms43-wifi-ssh.socket ms43-wifi-ssh@.service
dpkg-query -W -f='${binary:Package}\t${Version}\n' >/usr/share/ms43-packages.tsv
rm -f /var/log/{wtmp,btmp,lastlog,dpkg.log,alternatives.log} /var/log/apt/*.log /var/log/apt/*.xz
sync
# Export through a private virtual device. The guest has no host disk passthrough.
mkdir -p /tmp/export
mount --bind / /tmp/export
cd /tmp/export
tar --numeric-owner --sort=name --one-file-system --format=pax --xattrs --xattrs-include='*' \
    --pax-option=delete=atime,delete=ctime --exclude='./var/cache/apt/*.bin' \
    -cf /dev/vdc .
cd /
umount /tmp/export
sync
