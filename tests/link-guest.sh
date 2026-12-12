#!/bin/bash
# Injected only into a disposable emulation image. No interactive shell.
set -euo pipefail
grep -qw 'ms43.test=disposable' /proc/cmdline
grep -qw 'systemd.mask=ms43.service' /proc/cmdline
grep -qx 'QEMU USB SERIAL' /sys/bus/usb/devices/*/product
exec >/dev/ttyAMA1 2>&1
for try in {1..100}; do
    systemctl is-active --quiet ms43-provision.service && break
    sleep 2
done
systemctl is-active ms43-provision.service
test -c /dev/ttyUSB0
test ! -e /dev/testhci
mv /dev/ttyUSB0 /dev/testhci
btattach -B /dev/testhci -P h4 -S 921600 -N </dev/null >/run/test-radio.log 2>&1 &
python3 /boot/firmware/FIXTURE.PY </dev/null &
for try in {1..30}; do
    test -e /sys/class/bluetooth/hci0 && test -f /run/fixture-ready && break
    sleep 1
done
test -e /sys/class/bluetooth/hci0 && test -f /run/fixture-ready
systemctl start bluetooth
cp /etc/systemd/system/ms43.service /run/systemd/system/ms43test.service
systemctl daemon-reload
systemctl start ms43test.service
echo MS43_LINK_STARTED
if grep -qw 'ms43.fixture=wifi' /proc/cmdline; then
    bash /boot/firmware/WIFI.SH || { echo MS43_WIFI_FAILED_FIXTURE; exit 1; }
fi
while sleep 8; do
    if grep -qw 'ms43.fixture=wifi' /proc/cmdline; then
        test "$(ss -H -lnt | awk '{print $4}')" = '0.0.0.0%wlan0:22' || echo MS43_UNEXPECTED_LISTENER
    else
        test -z "$(ss -H -lnt)" || echo MS43_UNEXPECTED_LISTENER
    fi
    active=$(pgrep -xc MS43Logger.Aval || :)
    desktop=closed
    if test -S /run/ms43/desktop.sock; then
        desktop=starting
        if test -f /run/ms43/desktop.ready; then desktop=ready; fi
    fi
    count=$(find /var/lib/ms43/logs -name '*.csv' -type f | wc -l)
    lines=$(cat /var/lib/ms43/logs/*.csv 2>/dev/null | wc -l || :)
    bonds=$(find /var/lib/bluetooth -name info -type f | wc -l)
    echo "MS43_SAMPLE files=$count lines=$lines bonds=$bonds app=$active desktop=$desktop"
done
