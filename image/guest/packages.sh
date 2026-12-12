#!/bin/bash
# Runs only in the isolated ARM builder, without a network adapter.
set -euo pipefail
test -b /dev/vda2 && test -f /mnt/packages.sh && test "$(dpkg --print-architecture)" = arm64
export DEBIAN_FRONTEND=noninteractive
printf '#!/bin/sh\nexit 101\n' >/usr/sbin/policy-rc.d
chmod 755 /usr/sbin/policy-rc.d
# Avoid capturing the virtual machine's storage bus in the Pi's early boot image.
sed -i 's/^MODULES=.*/MODULES=most/' /etc/initramfs-tools/initramfs.conf
printf 'overlay\n' >> /etc/initramfs-tools/modules
echo 'RESUME=none' >/etc/initramfs-tools/conf.d/resume
echo 'update_initramfs=no' >/etc/initramfs-tools/update-initramfs.conf
apt-get -y -o Acquire::Retries=0 --no-install-recommends install /mnt/debs/*.deb
dpkg --audit
rm /usr/sbin/policy-rc.d
echo 'update_initramfs=yes' >/etc/initramfs-tools/update-initramfs.conf
kernel=$(basename /lib/modules/*-rpi-v8)
update-initramfs -u -k "$kernel"
cmp "/boot/initrd.img-$kernel" /boot/firmware/initramfs8
lsinitramfs /boot/firmware/initramfs8 >/tmp/init-files
grep -F 'scripts/init-bottom/overlayroot' /tmp/init-files
grep -F '/overlay.ko' /tmp/init-files
test -s /boot/firmware/kernel8.img
test -s /boot/firmware/bcm2710-rpi-3-b-plus.dtb
# Keep the signed package inventory and all copyright files.
dpkg-query -W -f='${binary:Package}\t${Version}\n' >/usr/share/ms43-packages.tsv
apt-get clean
