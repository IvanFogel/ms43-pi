#!/bin/bash
# Only in a private emulated Pi. No host interfaces or radios are passed to QEMU.
set -eu
grep -qw 'ms43.test=disposable' /proc/cmdline
grep -qw 'ms43.fixture=wifi' /proc/cmdline
test ! -e /sys/class/net/wlan0
test ! -e /sys/class/net/eth0
test "$(stat -c %u:%a /run/ms43-card/wifi.conf)" = 0:600
! runuser -u ms43 -- test -r /run/ms43-card/wifi.conf
! runuser -u ms43pi -- test -r /run/ms43-card/wifi.conf
! grep -Eq 'ssid|wifi|psk' /run/ms43-card/pairing.json
trap 'echo MS43_WIFI_FAILED_LINE_$LINENO; systemctl --failed --no-pager; ip -br address; exit 1' ERR
modprobe mac80211_hwsim radios=2
udevadm settle
test -e /sys/class/net/wlan1
ip netns add ap
phy=$(basename "$(readlink -f /sys/class/net/wlan1/phy80211)")
iw phy "$phy" set netns name ap
ap() { ip netns exec ap "$@"; }
ap ip link set lo up
ap ip link set wlan1 up
ap ip addr add 192.0.2.1/24 dev wlan1
umask 077
sed '/^network={/a\    mode=2\n    frequency=2412' /run/ms43-card/wifi.conf >/run/ap.conf
ap wpa_supplicant -B -q -Dnl80211 -iwlan1 -c/run/ap.conf
ap dnsmasq -C /dev/null --port=0 --interface=wlan1 --bind-interfaces --no-resolv \
    --dhcp-range=192.0.2.20,192.0.2.20,255.255.255.0,1h --dhcp-leasefile=/run/ap.leases
for attempt in {1..75}; do
    ip -4 address show wlan0 | grep -qw 192.0.2.20 && break
    sleep 1
done
systemctl is-active --quiet ms43-wifi.service
systemctl is-active --quiet ms43-wifi-ssh.socket
test -z "$(ip -4 route show default)"
ip -4 address show wlan0 | grep -qw 192.0.2.20
iw dev wlan0 link | grep -q 'Connected'
runuser -u ms43 -- env PYTHONPATH=/opt/ms43 python3 -B - <<'PY'
from ms43pi.server import ssh_status
status = ssh_status()
assert status["wifiAddress"] == "192.0.2.20" and status["address"] == ""
assert set(status) == {"wifiAddress", "address", "fingerprint"}
PY
ssh-keygen -q -t ed25519 -N '' -f /run/test-client
install -d -o ms43pi -g ms43pi -m 700 /var/lib/ms43/admin/.ssh
install -o ms43pi -g ms43pi -m 600 /run/test-client.pub /var/lib/ms43/admin/.ssh/authorized_keys
echo "192.0.2.20 $(cat /run/ms43-ssh.pub)" >/run/known_hosts
check_wifi_login() {
    ap ssh -F /dev/null -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/run/known_hosts \
        -o BatchMode=yes -o ConnectTimeout=30 -i /run/test-client ms43pi@192.0.2.20 \
        'test "$(id -un)" = ms43pi && test ! -r /run/ms43-card/wifi.conf'
}
check_wifi_login
if ! grep -qw 'systemd.mask=ms43.service' /proc/cmdline; then
    # A physical board also has a wired port even with the cable unplugged.
    ip link add eth0 type veth peer name fixture
    udevadm settle
    for attempt in {1..20}; do
        systemctl is-active --quiet ms43-ssh.socket && break
        sleep 1
    done
    systemctl is-active --quiet ms43-ssh.socket
    systemctl is-active --quiet ms43-wifi-ssh.socket
    test "$(ss -H -lnt | wc -l)" = 2
    check_wifi_login
    echo MS43_DUAL_SOCKETS_OK
fi
echo MS43_WIFI_SSH_OK
