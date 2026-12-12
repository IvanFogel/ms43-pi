#!/usr/bin/env python3
"""Exercise the actual Linux installer and Imager in a disposable, offline KVM guest."""
import argparse
import io
import os
from pathlib import Path
import secrets
import shutil
import subprocess as sp
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "installer"))
from install import sha, wifi_profile
from seed import BootVolume, unpack, set_capacity

BASE_SHA = "3db3aaee83a82db1f4988b7f486d3768318dd75af1a20af13a507196364b499e"
IMAGER_SHA = "8a2fa9c0fe6c61f57d5826a7419131b18f33226c681c740ebc30a713928d05e3"
SIZE = 1792 << 20
USER_DATA = """#cloud-config
users: []
ssh_deletekeys: true
ssh_genkeytypes: [ed25519]
disable_root: true
ssh_pwauth: false
runcmd:
  - [ bash, -c, 'mkdir /run/media-kit && mount -o ro,noload /dev/disk/by-label/MS43FIX /run/media-kit && bash /run/media-kit/check.sh >/run/install-result 2>&1 || echo MS43_FAILED >>/run/install-result; cat /run/install-result >/dev/ttyS0' ]
  - [ poweroff ]
"""
NETWORK = """version: 2
ethernets:
  isolated:
    match: {driver: virtio_net}
    optional: true
    dhcp4: false
    dhcp6: false
    addresses: [192.0.2.2/24]
"""


def verify(work, expected_package, wifi=None):
    """Independently reconstruct the write using the random SD-Card identity, then compare every byte."""
    target = work / "removable.raw"
    expected = work / "expected.img"
    sp.run(["cp", "--reflink=auto", ROOT / "out/ms43pi.img", expected], check=True)
    with target.open("rb") as media, expected.open("r+b") as output:
        metadata, package = unpack(io.BytesIO(BootVolume(media).read(b"MS43    DAT")))
        if package != expected_package:
            raise ValueError("Unexpected optional package")
        if metadata.get("wifi") != wifi:
            raise ValueError("Unexpected Wi-Fi profile")
        # Preserve the installer's JSON field order for a byte-for-byte reconstruction.
        pair = {key: value for key, value in metadata.items() if key in {"name", "code", "machine", "wifi"}}
        BootVolume(output).provision(pair, package)
        set_capacity(output, SIZE >> 20)
        output.seek(0)
        media.seek(0)
        while chunk := output.read(4 << 20):
            actual = media.read(len(chunk))
            if actual != chunk:
                delta = next((i for i, (a, b) in enumerate(zip(chunk, actual)) if a != b), len(actual))
                raise ValueError(f"Data mismatch at offset {output.tell() - len(chunk) + delta}")
        if media.tell() != SIZE:
            raise ValueError("Truncated write")
        print(f"Imager verified in Debian 13. All {SIZE:,} written bytes match.")


def exercise(work, base, imager, package):
    def run(*cmd, **kwargs):
        return sp.run(cmd, check=True, cwd=work, **kwargs)
    run("qemu-img", "create", "-f", "qcow2", "-F", "qcow2", "-b", base, "os.qcow2", "8G")
    media = work / "media"
    media.mkdir()
    run("cp", "-ar", "--reflink=auto", ROOT / "dist/MS43-Pi-dev", "media/kit")
    run(imager, "--appimage-extract", stdout=sp.DEVNULL)
    (work / "squashfs-root").rename(media / "imager")
    shutil.copyfile(ROOT / "tests/linux-guest.sh", media / "check.sh")
    wifi = None
    if package:
        (media / "fixture.deb").write_bytes(package)
        name, password = 'Test "Wi-Fi" #42', secrets.token_urlsafe(27)
        (media / "wifi-test").write_text(name + "\n" + password)
        wifi = wifi_profile(name, password, "SE")
    for name in ("media.raw", "removable.raw"):
        with (work / name).open("xb") as file:
            file.truncate(2 << 30)
    run("mkfs.ext4", "-qF", "-m", "0", "-d", "media", "-L", "MS43FIX", "media.raw")
    (work / "meta-data").write_text("instance-id: ms43-offline\nlocal-hostname: imager-check\n")
    (work / "user-data").write_text(USER_DATA)
    (work / "network-config").write_text(NETWORK)
    run("xorriso", "-as", "mkisofs", "-output", "seed.iso", "-volid", "CIDATA", "-joliet",
        "-rock", "user-data", "meta-data", "network-config", stderr=sp.PIPE)
    # No host interface or USB passthrough. All QEMU drives are local temporary files.
    run("qemu-system-x86_64", "-accel", "kvm", "-cpu", "host", "-smp", "3", "-m", "4096",
        "-machine", "q35", "-smbios", "type=1,product=MS43-Installer-Test",
        "-netdev", "hubport,id=isolated,hubid=43", "-device", "virtio-net-pci,netdev=isolated",
        "-display", "none", "-serial", "file:boot.log", "-monitor", "none", "-no-reboot",
        "-drive", "file=os.qcow2,if=virtio,format=qcow2",
        "-drive", "file=seed.iso,format=raw,if=virtio,readonly=on",
        "-drive", "file=media.raw,format=raw,if=virtio,readonly=on",
        "-device", "qemu-xhci,id=ehci", "-drive", "if=none,file=removable.raw,format=raw,id=removable",
        "-device", "usb-storage,bus=ehci.0,drive=removable,removable=on,serial=MS43IMAGERFIXTURE",
        timeout=480)
    log = (work / "boot.log").read_text(errors="replace")
    if "MS43_LINUX_OK" not in log or "MS43_FAILED" in log:
        print("\n".join(line[:160] for line in log.splitlines() if
                        any(tag in line for tag in ("MS43_", "error", "Error", "failure", "failed")))[-1000:])
        raise RuntimeError("The Linux guest did not complete verification")
    if wifi and "MS43_WIFI_PROMPTS_OK" not in log:
        raise ValueError("Missing hidden Wi-Fi password prompt")
    verify(work, package, wifi)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--debian", type=Path, default=ROOT / ".build/clean-linux/debian-13-generic-amd64.qcow2")
    parser.add_argument("--imager", type=Path, default=ROOT / ".build/imager.AppImage")
    parser.add_argument("--flasher-deb", type=Path)
    args = parser.parse_args()
    if sha(args.debian) != BASE_SHA or sha(args.imager) != IMAGER_SHA:
        raise ValueError("Unexpected Debian cloud disk or Imager AppImage")
    package = args.flasher_deb.read_bytes() if args.flasher_deb else b""
    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir=ROOT / ".build") as temp:
        exercise(Path(temp), args.debian.resolve(), args.imager.resolve(), package)


if __name__ == "__main__":
    main()
