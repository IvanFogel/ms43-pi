#!/bin/bash
# Injected solely into the disposable machine made by tools/linux_test.py.
set -euo pipefail
umask 077
cd /run/media-kit/kit
test "$(systemd-detect-virt)" = kvm
test "$(cat /sys/class/dmi/id/product_name)" = MS43-Installer-Test
test "$(findmnt -no LABEL --target /run/media-kit)" = MS43FIX
test "$(lsblk -dno SERIAL | grep -c MS43IMAGERFIXTURE)" = 1
sha256sum --quiet -c SHA256SUMS
./install-ms43pi.sh --list
../imager/AppRun --version
python3 -u - <<'PY'
import errno
import os
from pathlib import Path
import pty
import select
import subprocess as sp
import sys
import termios
import time
sys.path.insert(0, "installer")
import install

disk, = install.drives(1792 << 20)
if sp.check_output(["lsblk", "-dno", "SERIAL", disk.path]).strip() != b"MS43IMAGERFIXTURE":
    raise ValueError("Unexpected target")
if disk.size != 2 << 30 or not Path("/run/media-kit/imager/AppRun").is_file():
    raise ValueError("Fixture missing")
package = "/run/media-kit/fixture.deb"
mode = ["--flasher-deb", package] if os.path.isfile(package) else ["--no-flasher"]
args = ["./install-ms43pi.sh", "--size-mib", "1792", *mode, "--imager", "/run/media-kit/imager/AppRun"]
fixture = Path("/run/media-kit/wifi-test")
if fixture.exists():
    ssid, password = fixture.read_bytes().splitlines()
    pid, fd = pty.fork()
    if not pid:
        os.environ["TZ"] = "Europe/Stockholm"
        os.execv(args[0], args)
    prompts = [(b"Drive number", b"1"), (b"Wi-Fi SSID", ssid),
               (b"Wi-Fi password (hidden): ", password),
               (b"to proceed: ", ("ERASE " + disk.path).encode())]
    transcript = bytearray()
    last = 0
    deadline = time.monotonic() + 360
    while time.monotonic() < deadline:
        if not select.select([fd], [], [], 1)[0]:
            continue
        try:
            data = os.read(fd, 65536)
        except OSError as exc:
            if exc.errno == errno.EIO:
                break
            raise
        if not data:
            break
        transcript.extend(data)
        if prompts and prompts[0][0] in transcript[last:]:
            _, answer = prompts.pop(0)
            if answer == password and termios.tcgetattr(fd)[3] & termios.ECHO:
                raise ValueError("Installer attempted to echo a Wi-Fi password")
            os.write(fd, answer + b"\n")
            last = len(transcript)
    else:
        raise TimeoutError("Interactive installer timed out")
    os.close(fd)
    if (os.waitpid(pid, 0)[1] or prompts or password in transcript or b"Wi-Fi enabled" not in transcript
            or b"Wi-Fi country: SE" not in transcript or transcript.count(b"Wi-Fi password (hidden): ") != 1):
        raise ValueError("Interactive Wi-Fi installation failed")
    print("MS43_WIFI_PROMPTS_OK")
else:
    result = sp.run(args, input=("1\nERASE " + disk.path + "\n").encode(), capture_output=True, timeout=360)
    if result.returncode:
        raise ValueError("Non-interactive installation failed")
    transcript = result.stdout
# Neither credentials nor pairing material should reach the console log.
for marker in [b"Image written and verified", b"Bluetooth device", b"Manual code", b"\x1b[40m"]:
    if marker not in transcript:
        raise ValueError("Installation output incomplete")
print("MS43_LINUX_OK")
PY
