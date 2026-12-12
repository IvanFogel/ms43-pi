#!/bin/bash
# Injected only into a disposable emulated SD card.
set -eu
grep -qw 'ms43.test=disposable' /proc/cmdline
exec >/dev/ttyAMA1 2>&1
echo MS43_BOOT_CHECK
trap 'rc=$?; echo MS43_BOOT_RESULT_$rc; sync; systemctl --no-block poweroff' EXIT
for try in {1..100}; do
    systemctl is-active --quiet ms43.service && break
    sleep 2
done
sleep 5
systemctl --failed --no-pager
test -z "$(systemctl --failed --no-legend --plain)"
systemctl status --no-pager -n 8 ms43-provision.service ms43.service || :
cat /etc/fstab
for m in / /boot/firmware /var/lib/ms43 /var/lib/bluetooth /var/lib/ms4x-flasher; do
    findmnt -no TARGET,SOURCE,FSTYPE,OPTIONS "$m"
done
test "$(findmnt -no FSTYPE /)" = overlay
findmnt -nt squashfs >/dev/null
findmnt -no OPTIONS /boot/firmware | grep -qw ro
findmnt -no OPTIONS /var/lib/ms43 | grep -qw rw
systemctl is-active ms43-provision.service
systemctl is-active ms43.service
systemctl is-active ms43-login.service
test -r /boot/firmware/MS43UP.PY
test -f /run/ms43-release.json
grep -q 'factory' /run/ms43-release.json
if grep -aq 'Raspberry Pi 3 Model B Plus' /sys/firmware/devicetree/base/model; then
    systemctl is-active ms43-board.service
fi
test -s /run/ms43-ssh.pub
test "$(stat -c %a /var/lib/ms43/ssh)" = 700
test "$(stat -c %a /var/lib/ms43/ssh/password)" = 600
test "$(stat -c %U /var/lib/ms43/admin)" = ms43pi
test ! -e /sys/class/net/eth0
! systemctl is-active --quiet ms43-ssh.socket
test -s /run/ms43-card/pairing.json
test -e /var/lib/ms43/.expanded
if grep -qw 'ms43.fixture=flasher' /proc/cmdline; then
    test -x /opt/ms4x-flasher/ms4x-flasher
    test -x /opt/ms43-compat/usr/bin/qemu-x86_64
    runuser -u ms43 -- /opt/ms43-compat/usr/bin/qemu-x86_64 -version
else
    test ! -e /opt/ms4x-flasher/ms4x-flasher
fi
test ! -f /var/lib/ms4x-flasher/license.lic
runuser -u ms43 -- env PYTHONPATH=/opt/ms43 python3 -B - <<'PY'
import time
from ms43pi.server import sync_clock
assert sync_clock(int(time.time()) + 73, False)
assert sync_clock(int(time.time()) - 73, False)
print("MS43_CLOCK_OK")
PY
lsblk -o NAME,SIZE,FSTYPE,LABEL
echo MS43_DATA_BYTES_$(blockdev --getsize64 /dev/mmcblk0p3)
test -z "$(ss -H -lnt)"
test -z "$(ss -H -lnu)"
if grep -qw 'ms43.fixture=wifi' /proc/cmdline; then
    bash /boot/firmware/WIFI.SH
else
    test ! -e /run/ms43-card/wifi.conf
    ! systemctl is-active --quiet ms43-wifi.service ms43-wifi-ssh.socket
fi
test -z "$(find /etc/NetworkManager/system-connections -type f -print -quit)"
test ! -d /home/pi
test ! -e /usr/bin/tailscale
for unit in ssh.service NetworkManager.service avahi-daemon.service; do
    test "$(systemctl is-enabled "$unit" || :)" = masked
done
test ! -e /etc/disposable-flag
touch /etc/disposable-flag
if test -f /var/lib/ms43/first-pass; then
    cmp /etc/machine-id /var/lib/ms43/first-pass
    cmp /run/ms43-ssh.pub /var/lib/ms43/first-ssh.pub
    test -f /var/lib/bluetooth/test-pairing
    echo MS43_REBOOT_OK
else
    cp /etc/machine-id /var/lib/ms43/first-pass
    cp /run/ms43-ssh.pub /var/lib/ms43/first-ssh.pub
    touch /var/lib/bluetooth/test-pairing
    echo MS43_FIRST_BOOT_OK
fi
echo MS43_OFFLINE_OK
