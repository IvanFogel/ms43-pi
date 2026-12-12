#!/bin/bash
# Disposable QEMU Ethernet test. The host checks a pinned public host key on both boots.
set -eu
grep -qw 'ms43.test=disposable' /proc/cmdline
exec >/dev/ttyAMA1 2>&1
trap 'rc=$?; echo MS43_WIRED_RESULT_$rc; sync; systemctl --no-block poweroff' EXIT
# The virtual CDC adapter is named usb0. Use the onboard Pi Ethernet name in this guest only.
if test -e /sys/class/net/usb0 && ! test -e /sys/class/net/eth0; then
    ip link set usb0 down
    ip link set usb0 name eth0
    udevadm trigger --action=add --subsystem-match=net --sysname-match=eth0
fi
for try in {1..70}; do
    if systemctl is-active --quiet ms43-ssh.socket && ip -4 address show eth0 | grep -qw 10.0.2.15 && \
        systemctl is-active --quiet ms43.service; then break; fi
    sleep 2
done
ip -4 address
ip -4 route
ss -H -lnt
systemctl --failed --no-pager
systemctl is-active ms43-login.service
systemctl is-active ms43-ssh.socket
systemctl is-active ms43.service
test -z "$(ip -4 route show default)"
test -z "$(systemctl --failed --no-legend --plain)"
test -e /run/ms43-ssh.pub
test "$(stat -c %a /var/lib/ms43/ssh)" = 700
test "$(stat -c %a /var/lib/ms43/ssh/password)" = 600
runuser -u ms43 -- env PYTHONPATH=/opt/ms43 python3 -B - <<'PY'
from ms43pi import server
# The original Ethernet image exposes the same status under its older name.
login = server.ssh_status() if hasattr(server, "ssh_status") else server.wired_login()
assert login["address"] == "10.0.2.15" and login["fingerprint"].startswith("SHA256:")
PY
echo MS43_WIRED_READY "$(cat /run/ms43-ssh.pub)"
for try in {1..95}; do
    if test -f /var/lib/ms43/admin/request-test-stop; then
        rm /var/lib/ms43/admin/request-test-stop
        test "$(getent shadow ms43pi | cut -d: -f2)" = "$(cat /var/lib/ms43/ssh/password)"
        exit 0
    fi
    sleep 2
done
exit 2
