#!/usr/bin/env python3
"""Build a Pi 3B+ SD-Card in ordinary files, without root, loop devices or a mounted host filesystem."""
import argparse
import getpass
import gzip
import lzma
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess as sp
import tempfile

import fetch
import compat
import update_release
from fetch import CACHE, ROOT, KERNEL

HERE = ROOT / "image"
MIB = 1024 * 1024
ROOT_MB = 4096
DATA_MB = 256
START_MB = 520
OUTPUT = ROOT / "out" / "ms43pi.img"


def run(*args, **kwargs):
    return sp.run([str(x) for x in args], check=True, **kwargs)


def deb_extract(src, dest):
    with sp.Popen(["bsdtar", "-xOf", str(src), "data.tar.*"], stdout=sp.PIPE) as archive:
        run("bsdtar", "-xf", "-", "-C", dest, stdin=archive.stdout)
        if archive.wait():
            raise RuntimeError(f"Bad deb archive {src}")


def initramfs(work):
    guest = work / "guest"
    guest.mkdir()
    for name in ("kernel.deb", "busybox-static.deb"):
        deb_extract(CACHE / name, guest)
    if not (guest / "lib").exists():
        (guest / "lib").symlink_to("usr/lib")
    run("depmod", "-b", guest, KERNEL)
    init = work / "initramfs"
    for folder in ("bin", "dev", "proc", "sys", "modules"):
        (init / folder).mkdir(parents=True, exist_ok=True)
    shutil.copyfile(HERE / "guest/init", init / "init")
    (init / "init").chmod(0o755)
    shutil.copy(guest / "usr/bin/busybox", init / "bin")
    seen = set()
    for mod in ("virtio_blk", "ext4", "vfat", "nls_cp437", "nls_iso8859-1", "overlay"):
        lines = run("modprobe", "-d", guest, "-S", KERNEL, "--show-depends", mod,
                    capture_output=True, text=True).stdout.splitlines()
        for line in lines:
            if not line.startswith("insmod "):
                continue
            path = Path(line.split()[1])
            if path in seen:
                continue
            seen.add(path)
            (init / "modules" / f"{len(seen):03}-{path.stem}").write_bytes(lzma.decompress(path.read_bytes()))
    names = "\n".join(sorted(str(x.relative_to(init)) for x in init.rglob("*"))) + "\n"
    buf = run("cpio", "--owner=0:0", "-o", "-H", "newc", cwd=init,
              input=names.encode(), stdout=sp.PIPE).stdout
    (work / "mini.gz").write_bytes(gzip.compress(buf, compresslevel=1, mtime=0))
    return guest / "boot" / ("vmlinuz-" + KERNEL)


def check_image(path):
    if path.is_symlink() or (path.exists() and not stat.S_ISREG(path.stat().st_mode)):
        raise ValueError(f"Only regular build files are allowed: {path}")


def expand(work, image):
    check_image(image)
    raw = CACHE / "base.img"
    check_image(raw)
    if not raw.exists() or fetch.digest(raw) != fetch.RAW_SHA:
        with raw.open("wb") as target:
            run("xz", "-dc", CACHE / "base.img.xz", stdout=target)
        if fetch.digest(raw) != fetch.RAW_SHA:
            raise ValueError("Unexpected extracted Pi OS hash")
    with raw.open("rb") as src:
        head = bytearray(src.read(512))
        if (head[510:] != b"\x55\xaa" or struct.unpack_from("<II", head, 470) != (START_MB * 2048, 5029888)
                or any(head[478:510])):
            raise ValueError("Unsupported base partition layout")
        struct.pack_into("<I", head, 474, ROOT_MB * 2048)
        head[478:494] = struct.pack("<B3sB3sII", 0, b"\xfe\xff\xff", 0x83, b"\xfe\xff\xff",
                                    (START_MB + ROOT_MB) * 2048, DATA_MB * 2048)
        system = work / "system.ext4"
        src.seek(START_MB * MIB)
        with system.open("wb") as out:
            shutil.copyfileobj(src, out, length=4 * MIB)
            out.truncate(ROOT_MB * MIB)
        run("e2fsck", "-pf", system)
        run("resize2fs", system)
        src.seek(0)
        with image.open("wb") as disk:
            disk.write(head)
            disk.write(src.read(MIB)[512:])
            for _ in range(START_MB - 1):
                disk.write(src.read(MIB))
            with system.open("rb") as root:
                shutil.copyfileobj(root, disk, length=4 * MIB)
            disk.truncate((START_MB + ROOT_MB + DATA_MB) * MIB)
    run("mkfs.ext4", "-qF", "-b", "4096", "-L", "MS43DATA", "-m", "1",
        "-E", f"offset={(START_MB+ROOT_MB)*MIB},nodiscard,lazy_itable_init=0,lazy_journal_init=0",
        image, DATA_MB * 256)


def qemu(kernel, ramdisk, image, seed, export=None):
    cmd = ["qemu-system-aarch64", "-nodefaults", "-machine", "virt", "-cpu", "max", "-smp", "4",
           "-m", "2048", "-display", "none", "-serial", "stdio", "-no-reboot", "-nic", "none",
           "-kernel", kernel, "-initrd", ramdisk, "-append", "console=ttyAMA0 quiet panic=1"]
    for name, file, ro in (("disk", image, "off"), ("seed", seed, "on")):
        check_image(file)
        cmd.extend(["-drive", f"if=none,file={str(file).replace(',', ',,')},format=raw,id={name},readonly={ro}",
                    "-device", f"virtio-blk-pci,drive={name}"])
    if export:
        check_image(export)
        with export.open("xb") as f:
            f.truncate(ROOT_MB * MIB)
        cmd.extend(["-drive", f"if=none,file={str(export).replace(',', ',,')},format=raw,id=export",
                    "-device", "virtio-blk-pci,drive=export"])
    good = False
    with sp.Popen(cmd, stdout=sp.PIPE, text=True, errors="replace") as vm:
        for line in vm.stdout:
            print(line.rstrip(), flush=True)
            if line.strip() == "MS43_GUEST_OK":
                good = True
        if vm.wait() or not good:
            raise RuntimeError("ARM guest did not finish")


def payload(work, stage):
    root = work / "payload"
    root.mkdir()
    if stage == "packages":
        (root / "packages.sh").touch()
        (root / "debs").mkdir()
        for sha, _, path in fetch.packages():
            deb = CACHE / path
            if fetch.digest(deb) != sha:
                raise ValueError(f"Unexpected digest for {deb.name}")
            shutil.copyfile(deb, root / "debs" / deb.name)
    else:
        # Supply the initial credential to chpasswd only in the isolated build.
        # A builder-supplied password hash stays out of the source archive.
        hash_path = os.environ.get("MS43_SSH_HASH_FILE")
        if hash_path:
            encoded = Path(hash_path).read_text().strip()
        else:
            if not os.isatty(0):
                raise ValueError("Provide MS43_SSH_HASH_FILE or build from an interactive terminal")
            password = getpass.getpass("Initial ms43pi SSH password for this build: ")
            if not password or password != getpass.getpass("Repeat password: "):
                raise ValueError("Missing or mismatched SSH password")
            encoded = run("openssl", "passwd", "-6", "-stdin", input=(password + "\n").encode(),
                          stdout=sp.PIPE).stdout.decode().strip()
        if not re.fullmatch(r"\$6\$[./a-zA-Z0-9]{1,16}\$[./a-zA-Z0-9]{86}", encoded):
            raise ValueError("Expected a single SHA-512 crypt password hash")
        (root / "ssh-login").write_text("ms43pi:" + encoded + "\n")
        (root / "ssh-login").chmod(0o600)
        shutil.copytree(HERE / "system", root / "system", ignore=shutil.ignore_patterns("__pycache__"))
        (root / "system/update.py").write_bytes(update_release.loader(update_release.signer()))
        shutil.copytree(ROOT / "pi/ms43pi", root / "ms43pi", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(CACHE / "publish", root / "publish")
        compat.export(root / "compat")
        shutil.copyfile(ROOT / "installer/seed.py", root / "seed.py")
    shutil.copyfile(HERE / f"guest/{stage}.sh", root / "setup.sh")
    size = int(sum(p.stat().st_size for p in root.rglob("*") if p.is_file()) * 1.3 / MIB) + 32
    seed = work / "payload.ext4"
    with seed.open("wb") as f:
        f.truncate(size * MIB)
    run("mkfs.ext4", "-qF", "-d", root, seed)
    return seed


def compact(work, source, export):
    """Keep immutable OS pages compressed. Only the data partition must grow."""
    squash = work / "system.squashfs"
    with export.open("rb") as stream:
        run("mksquashfs", "-", squash, "-tar", "-noappend", "-no-progress", "-processors", "4",
            "-comp", "zstd", "-Xcompression-level", "13", "-b", "256K", "-all-time", "1796947200",
            "-mkfs-time", "1796947200", "-root-uid", "0", "-root-gid", "0", "-root-mode", "0755",
            stdin=stream)
    system_mb = ((squash.stat().st_size + 4*MIB - 1) // (4*MIB)) * 4
    image = work / "compact.img"
    with source.open("rb") as src, image.open("xb") as target:
        head = bytearray(src.read(512))
        struct.pack_into("<I", head, 474, system_mb * 2048)
        struct.pack_into("<II", head, 486, (START_MB + system_mb)*2048, DATA_MB*2048)
        target.write(head)
        target.write(src.read(MIB - 512))
        for _ in range(START_MB - 1):
            target.write(src.read(MIB))
        with squash.open("rb") as system:
            shutil.copyfileobj(system, target, 4*MIB)
        target.seek((START_MB + system_mb)*MIB)
        src.seek((START_MB + ROOT_MB)*MIB)
        shutil.copyfileobj(src, target, 4*MIB)
    print(f"Smallest layout is {image.stat().st_size//MIB} MiB including {DATA_MB} MiB of data")
    return image


def main():
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("stage", choices=("packages", "install", "all"), default="all", nargs="?")
    args = arg.parse_args()
    fetch.main()
    OUTPUT.parent.mkdir(exist_ok=True)
    layer = CACHE / "packages.img"
    for stage in (["packages", "install"] if args.stage == "all" else [args.stage]):
        with tempfile.TemporaryDirectory(dir=CACHE) as temp:
            work = Path(temp)
            image = work / "target.img"
            if stage == "packages":
                expand(work, image)
            else:
                check_image(layer)
                run("cp", "--reflink=auto", layer, image)
            kernel = initramfs(work)
            export = work / "system.tar" if stage == "install" else None
            qemu(kernel, work / "mini.gz", image, payload(work, stage), export)
            if export:
                image = compact(work, image, export)
            dest = layer if stage == "packages" else OUTPUT
            check_image(dest)
            image.replace(dest)
            print(f"Built {dest}")


if __name__ == "__main__":
    main()
