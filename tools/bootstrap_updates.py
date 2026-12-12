#!/usr/bin/python3 -I
"""One-time, local migration of the first Ethernet-capable development SD-Card (77369a2)."""
import argparse
import base64
import fcntl
import hashlib
import os
from pathlib import Path
import re
import runpy
import subprocess as sp
import sys
import tempfile
import time

BOOT = Path("/boot/firmware")
DATA = Path("/var/lib/ms43")
UNIT = Path("/media/root-ro/etc/systemd/system/ms43-provision.service")
OLD_HASH = "f061f7f66d1ad7cb7d14bd6c197ea85456e1973c03ee1a4ef4d608ab2762d7f9"
DROPIN = b"[Service]\nExecStartPost=-/usr/bin/python3 -I -B /boot/firmware/MS43UP.PY boot\n"
HOOK = b"systemd.set_credential_binary=systemd.unit-dropin.ms43-provision.service:" + base64.b64encode(DROPIN)


def plan(line, machine):
    if not re.fullmatch(b"[a-f0-9]{32}", machine) or machine == b"0"*32:
        raise ValueError("Invalid SD-Card identity")
    for growth in (b"0", b"1"):
        original = (b"console=tty1 root=PARTUUID=0b2f08c5-02 rootfstype=squashfs rootwait ms43.grow="
                    + growth + b" overlayroot=tmpfs:recurse=0 systemd.machine_id=" + machine
                    + b" net.ifnames=0 ipv6.disable=1 quiet\n")
        updated = original[:-1] + b" " + HOOK + b"\n"
        if line in (original, updated) and len(updated) <= 512:
            return original, updated
    raise ValueError("Unrecognised boot configuration. Left unchanged.")


def verify(path, expected):
    with path.open("rb") as f:
        os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        if f.read(len(expected) + 1) != expected:
            raise OSError("Boot file readback failed for " + path.name)


def write_new(path, data):
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        verify(Path(name), data)
        if path.exists():
            raise ValueError("Destination already exists")
        os.rename(name, path)
        sp.run(["sync", "-f", path], check=True)
        verify(path, data)
    finally:
        Path(name).unlink(missing_ok=True)


def append_hook(path, original, changed):
    # Keep the original root filesystem selection in place. Append within
    # the existing first sector and never open the boot line with O_TRUNC.
    with path.open("r+b", buffering=0) as f:
        if f.read() != original:
            raise ValueError("Boot configuration changed")
        try:
            f.seek(len(original) - 1)
            tail = changed[len(original)-1:]
            if f.write(tail) != len(tail):
                raise OSError("Short boot configuration write")
            os.fsync(f.fileno())
            verify(path, changed)
        except Exception:
            f.seek(len(original) - 1)
            f.write(b"\n")
            f.truncate(len(original))
            os.fsync(f.fileno())
            verify(path, original)
            raise


def stable_power():
    sensors = [p.parent for p in Path("/sys/class/hwmon").glob("*/name")
               if p.read_text().strip() == "rpi_volt"]
    if not sensors and b"ms43.test=disposable" in Path("/proc/cmdline").read_bytes().split():
        return
    if len(sensors) != 1 or (sensors[0] / "in0_lcrit_alarm").read_text().strip() != "0":
        raise RuntimeError("Wait for a stable supply before updating boot files")
    history = Path("/run/ms43-board/last-low")
    if history.exists() and time.monotonic() - int(history.read_text()) < 60:
        raise RuntimeError("Recent voltage alarm. Leave the boot partition read-only.")


def remount(mode):
    sp.run(["mount", "-o", "remount," + mode + ",nosuid,nodev,noexec", BOOT], check=True)


def check_mounts():
    for path, target in ((BOOT, b"/dev/mmcblk0p1 vfat"), (DATA, b"/dev/mmcblk0p3 ext4")):
        if sp.check_output(["findmnt", "-rn", "-o", "SOURCE,FSTYPE", path]).strip() != target:
            raise ValueError("Unexpected SD-Card layout")
    flags = sp.check_output(["findmnt", "-rn", "-o", "OPTIONS", BOOT]).strip().split(b",")
    if not {b"ro", b"nosuid", b"nodev", b"noexec"}.issubset(flags):
        raise ValueError("Expected protected read-only boot partition")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("loader", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    if os.geteuid() or hashlib.sha256(UNIT.read_bytes()).hexdigest() != OLD_HASH:
        raise ValueError("Only supported on the original Ethernet development image")
    check_mounts()
    loader = args.loader.read_bytes()
    if (hashlib.sha256(loader).hexdigest() != args.sha256 or args.loader.stat().st_uid
            or args.loader.stat().st_mode & 0o022 or not re.search(rb'^PUBLIC = "[a-f0-9]{64}"$', loader, re.M)):
        raise ValueError("Check the trusted loader and digest")
    module = runpy.run_path(str(args.loader))
    config, destination = BOOT / "cmdline.txt", BOOT / "MS43UP.PY"
    line = config.read_bytes()
    original, changed = plan(line, Path("/etc/machine-id").read_bytes().strip())
    if destination.exists():
        verify(destination, loader)
    if line == changed:
        verify(destination, loader)
        print("This loader is already installed. No boot changes.")
        return
    stable_power()
    module["ensure_idle"]()
    print("Preflight passed. Boot line fits the original sector.", flush=True)
    if not args.apply:
        return
    folder = DATA / "updates"
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.resolve() != folder or folder.stat().st_uid or folder.stat().st_mode & 0o077:
        raise ValueError("Unsafe update directory")
    lock = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    backup = folder / "previous-cmdline.txt"
    if not backup.exists():
        write_new(backup, original)
    verify(backup, original)
    stable_power()
    remount("rw")
    try:
        if not destination.exists():
            write_new(destination, loader)
        verify(destination, loader)
        stable_power()
        append_hook(config, original, changed)
    finally:
        try:
            sp.run(["sync", "-f", BOOT], check=True)
        finally:
            remount("ro")
    check_mounts()
    verify(config, changed)
    verify(destination, loader)
    print("Verified the boot hook and loader. Boot is read-only again.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, sp.SubprocessError) as exc:
        sys.exit("Boot hook installation failed: " + str(exc))
