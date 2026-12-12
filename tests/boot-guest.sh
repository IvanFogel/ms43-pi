#!/bin/bash
# Injected only into a disposable emulated SD card.
set -eu
exec >/dev/ttyAMA1 2>&1
echo MS43_BOOT_CHECK
trap 'rc=$?; echo MS43_BOOT_RESULT_$rc; sync; systemctl --no-block halt' EXIT
for try in {1..100}; do
    systemctl is-active --quiet ms43.service && break
    sleep 2
done
sleep 5
systemctl --failed --no-pager
systemctl status --no-pager -n 8 ms43-provision.service ms43.service || :
cat /etc/fstab
for m in / /boot/firmware /var/lib/ms43 /var/lib/bluetooth /var/lib/ms4x-flasher; do
    findmnt -no TARGET,SOURCE,FSTYPE,OPTIONS "$m"
done
test "$(findmnt -no FSTYPE /)" = overlay
findmnt -no OPTIONS /boot/firmware | grep -qw ro
findmnt -no OPTIONS /var/lib/ms43 | grep -qw rw
systemctl is-active ms43-provision.service
systemctl is-active ms43.service
test -s /run/ms43-card/pairing.json
test -e /var/lib/ms43/.expanded
test -x /opt/ms4x-flasher/ms4x-flasher
test ! -f /var/lib/ms4x-flasher/license.lic
lsblk -o NAME,SIZE,FSTYPE,LABEL
test ! -e /etc/disposable-flag
touch /etc/disposable-flag
if test -f /var/lib/ms43/first-pass; then
    cmp /etc/machine-id /var/lib/ms43/first-pass
    test -f /var/lib/bluetooth/test-pairing
    echo MS43_REBOOT_OK
else
    cp /etc/machine-id /var/lib/ms43/first-pass
    touch /var/lib/bluetooth/test-pairing
    echo MS43_FIRST_BOOT_OK
fi
ss -lnt
