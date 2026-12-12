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
import os
from pathlib import Path
import subprocess as sp
import sys
sys.path.insert(0, "installer")
import install

disk, = install.drives(1792 << 20)
if sp.check_output(["lsblk", "-dno", "SERIAL", disk.path]).strip() != b"MS43IMAGERFIXTURE":
    raise ValueError("Unexpected target")
if disk.size != 2 << 30 or not Path("/run/media-kit/imager/AppRun").is_file():
    raise ValueError("Fixture missing")
package = "/run/media-kit/fixture.deb"
mode = ["--flasher-deb", package] if os.path.isfile(package) else ["--no-flasher"]
result = sp.run(["./install-ms43pi.sh", "--size-mib", "1792", *mode,
                 "--imager", "/run/media-kit/imager/AppRun"],
                input=("1\nERASE " + disk.path + "\n").encode(), capture_output=True, timeout=360)
# Do not send the pairing material to the console log.
if result.returncode:
    print("Imager failure", result.returncode, result.stderr.decode(errors="replace")[-512:])
    sys.exit(1)
for marker in [b"Image written and verified", b"Bluetooth device", b"Manual code", b"\x1b[40m"]:
    if marker not in result.stdout:
        raise ValueError("Installation output incomplete")
print("MS43_LINUX_OK")
PY
