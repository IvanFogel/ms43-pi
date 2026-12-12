#!/usr/bin/env python3
"""Assemble the development kit from an unpersonalized SD-Card and signed APK."""
import hashlib
import json
import lzma
import os
from pathlib import Path
import shutil
import struct
import subprocess as sp
import sys
import tarfile
import tempfile
import zipfile

from assets import SHA as NOVNC_SHA
from credits import ALL_NOTICES, ANDROID_NOTICES, KIT_GUIDES, PI_NOTICES, copy_notices as copy_project_notices
import debian_sources as deb
import firmware
import overlay
from tuner import DEFINITIONS, REV as TUNER_REV

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "installer"))
sys.path.insert(0, str(ROOT))
from image import compat, update_release
from seed import BootVolume, CAPACITY, PLACEHOLDER, WIFI_OFF

BUILD = ROOT / ".build"
OUT = ROOT / "out"
DIST = ROOT / "dist"
NAME = "MS43-Pi-dev"
MIB = 1 << 20


def output(*args):
    return sp.check_output(args, cwd=ROOT, text=True).strip()


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_blank(raw):
    if not raw.is_file() or raw.is_symlink() or raw.stat().st_size % MIB:
        raise ValueError("Expected an ordinary, MiB-aligned image")
    with raw.open("rb") as image:
        mbr = image.read(512)
        partitions = [struct.unpack_from("<II", mbr, 454 + 16 * n) for n in range(3)]
        if (mbr[510:] != b"\x55\xaa" or mbr[450:494:16] != b"\x0c\x83\x83" or any(mbr[494:510])
                or any(start + length != next_start for (start, length), (next_start, _) in
                       zip(partitions, partitions[1:]))
                or sum(partitions[2]) * 512 != raw.stat().st_size):
            raise ValueError("Wrong partition layout")
        fat = BootVolume(image)
        cmdline = fat.read(b"CMDLINE TXT")
        if (fat.read(b"MS43    DAT") != bytes(CAPACITY) or cmdline.count(PLACEHOLDER) != 1
                or fat.read(b"CONFIG  TXT").count(WIFI_OFF) != 1
                or b"ms43.grow=1" not in cmdline or b"ms43.test" in cmdline
                or b"systemd.set_credential" in cmdline
                or any(key in fat.files for key in (b"CHECK   SH ", b"FIXTURE PY ", b"SSH        ",
                                                    b"ENROLL  PY ", b"LOADER  PY "))):
            raise ValueError("Refusing to ship a provisioned SD-Card or test fixture")
    return partitions


def compare_compat(original, installed):
    def contents(root):
        return {p.relative_to(root): ("link:" + os.readlink(p) if p.is_symlink() else sha(p))
                for p in root.rglob("*") if p.is_symlink() or p.is_file()}

    if contents(original) != contents(installed):
        raise ValueError("Compatibility runtime does not match image/compat.lock")


def check_os(raw, partitions, notices, *, offline=False):
    base = ["unsquashfs", "-o", str(partitions[1][0] * 512)]
    listing = output(*base, "-ls", raw).splitlines()
    required = ["opt/ms43-compat/usr/bin/qemu-x86_64", "opt/ms43-tuner/MS43Logger.AvaloniaApp",
                "etc/systemd/system/multi-user.target.wants/ms43.service",
                "etc/systemd/system/multi-user.target.wants/ms43-provision.service",
                "etc/systemd/system/multi-user.target.wants/ms43-login.service",
                "etc/systemd/system/multi-user.target.wants/ms43-board.service",
                "usr/sbin/sshd", "etc/systemd/system/ms43-wifi-ssh@.service",
                "usr/sbin/wpa_supplicant", "usr/sbin/rfkill"]
    if any("squashfs-root/" + path not in listing for path in required):
        raise ValueError("Missing system components")
    for path in listing:
        if (path.startswith(("squashfs-root/home/", "squashfs-root/opt/ms4x-flasher/",
                             "squashfs-root/var/lib/ms43/", "squashfs-root/var/lib/bluetooth/",
                             "squashfs-root/etc/NetworkManager/system-connections/",
                             "squashfs-root/etc/ssh/ssh_host_"))
                or path.lower().endswith((".lic", ".xdf", ".p12", ".jks", "/tailscaled", "/ms4x-flasher.deb"))):
            raise ValueError("Unexpected personal or vendor data in the OS")
    manifest = output(*base, "-cat", raw, "usr/share/ms43-packages.tsv")
    (notices / "os-packages.tsv").write_text(manifest + "\n")
    records = deb.inventory(output(*base, "-cat", raw, "var/lib/dpkg/status"), manifest, deb.compat_controls())
    source_lock = deb.read_lock(deb.LOCK.read_text())
    if {r[-2:] for r in records} != source_lock.keys():
        raise ValueError("Review OS changes and refresh the source pins with tools/source_lock.py")
    (notices / "os-sources.tsv").write_text(deb.inventory_text(records))
    # Do not let a stale build pass as the current source revision.
    for folder, files in [("opt/ms43/ms43pi", list((ROOT / "pi/ms43pi").glob("*.py")) +
                           [ROOT / "pi/ms43pi/channels.json"]),
                          ("usr/local/lib/ms43", [ROOT / "installer/seed.py", ROOT / "image/system/provision.py",
                                                  ROOT / "image/system/board.py",
                                                  ROOT / "image/system/grow-data", ROOT / "image/system/login-state"]),
                          ("etc/systemd/system", list((ROOT / "image/system").glob("ms43-*.service")) +
                                                 list((ROOT / "image/system").glob("ms43-*.socket"))),
                          ("etc/ms43", [ROOT / "image/system/sshd_config"]),
                          ("etc/udev/rules.d", list((ROOT / "image/system").glob("82-ms43-*.rules"))),
                          ("etc/systemd/network", list((ROOT / "image/system").glob("*.network"))),
                          ("opt/ms43-tuner", [BUILD / "publish/MS43Logger.AvaloniaApp.dll",
                                              BUILD / "publish/MS43Logger.Core.dll",
                                              BUILD / "tuner-source/LICENSE", BUILD / "tuner-source/NOTICE.md"]),
                          ("opt/ms43-tuner/notices", [ROOT / "notices" / name for name in PI_NOTICES])]:
        for path in files:
            data = sp.check_output([*base, "-cat", raw, f"{folder}/{path.name}"])
            if hashlib.sha256(data).hexdigest() != sha(path):
                raise ValueError(f"Image is out of date. Rebuild {path.name}.")
    # Keep upstream file paths, without extracting arbitrary files to the kit.
    with tempfile.TemporaryDirectory(dir=BUILD) as folder:
        tree = Path(folder) / "os"
        sp.run([*base, "-d", tree, "-no-progress", raw, "usr/share/doc/*/copyright",
                "opt/ms43-compat", "usr/share/common-licenses/*", *firmware.FOLDERS,
                "etc/alternatives/regulatory*", "etc/alternatives/cyfmac*"],
               check=True, stdout=sp.DEVNULL)
        expected = Path(folder) / "compat"
        compat.export(expected)
        # image/guest/install.sh supplies these two missing GCC notices.
        for lib in ("libstdc++6", "libgcc-s1"):
            path = expected / "amd64/usr/share/doc" / lib / "copyright"
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(tree / "usr/share/doc/gcc-14-base/copyright", path)
        compare_compat(expected, tree / "opt/ms43-compat")
        with raw.open("rb") as source:
            firmware.export(tree, BootVolume(source), notices / "firmware", records, source_lock, offline)
        with tarfile.open(notices / "os-copyright.tar.gz", "w:gz") as archive:
            for path in sorted(tree.rglob("*")):
                if (path.is_file() and not path.is_symlink()
                        and (path.name == "copyright" or path.parent == tree / "usr/share/common-licenses")):
                    archive.add(path, path.relative_to(tree), recursive=False)


def check_empty_data(raw, partition):
    start, sectors = partition
    if sectors * 512 != 256 * MIB:
        raise ValueError("Unexpected base data size")
    with tempfile.TemporaryDirectory(dir=BUILD) as folder:
        data = Path(folder) / "data.img"
        with raw.open("rb") as source, data.open("xb") as target:
            source.seek(start * 512)
            shutil.copyfileobj(source, target, 4 * MIB)
        sp.run(["e2fsck", "-fn", data], stdout=sp.PIPE, stderr=sp.PIPE, check=True)
        expected = {"lost+found", "bluetooth", "flasher", "flasher-log"}
        for name in ["", *sorted(expected)]:
            check = sp.run(["debugfs", "-R", f"ls -p /{name}", data],
                           capture_output=True, text=True, check=True)
            entries = {line.split("/")[5] for line in check.stdout.splitlines()
                       if line.startswith("/") and not line.startswith("/0/")}
            if entries != ({".", ".."} if name else {".", "..", *expected}):
                raise ValueError("Unexpected data on the base SD-Card")


def image_manifest(raw, xz):
    raw_hash = sha(raw)
    if not xz.exists() or xz.stat().st_mtime_ns < raw.stat().st_mtime_ns:
        with tempfile.TemporaryDirectory(dir=OUT) as tmp:
            target = Path(tmp) / xz.name
            with target.open("xb") as stream:
                sp.run(["xz", "-T4", "-4", "-c", raw], stdout=stream, check=True)
            target.replace(xz)
    if not xz.is_file() or xz.is_symlink():
        raise ValueError("Expected an ordinary XZ archive")
    with lzma.open(xz, "rb") as stream:
        digest = hashlib.sha256()
        while chunk := stream.read(4 * MIB):
            digest.update(chunk)
        if digest.hexdigest() != raw_hash or stream.tell() != raw.stat().st_size:
            raise ValueError("Compressed image mismatch. Rebuild the .xz file.")
    return {"size": raw.stat().st_size, "rawSha256": raw_hash, "sha256": sha(xz)}


def check_tuner_export(tree):
    definitions = tree / "definitions"
    if {p.name for p in definitions.iterdir()} != {*DEFINITIONS, overlay.NAME}:
        raise ValueError("Unexpected Tuner definitions. Rebuild with tools/tuner.py.")
    for source in overlay.SOURCES:
        if (tree / source).read_bytes() != (ROOT / source).read_bytes():
            raise ValueError(f"Stale overlay source: {source}")
    if (definitions / overlay.NAME).read_bytes() != overlay.generate():
        raise ValueError("Stale generated overlay catalogue")


def pack_sources(root, commit):
    sources = root / "sources"
    sources.mkdir()
    target = sources / "ms43-pi.tar.gz"
    sp.run(["git", "archive", "--format=tar.gz", "--prefix=ms43-pi/", "-o", target, commit],
           cwd=ROOT, check=True)
    tree = BUILD / "tuner-source"
    if output("git", "-C", BUILD / "tuner", "rev-parse", "HEAD") != TUNER_REV:
        raise ValueError("Unexpected upstream Tuner version")
    check_tuner_export(tree)
    allowed = set(output("git", "-C", BUILD / "tuner", "ls-tree", "-r", "--name-only",
                         TUNER_REV, "src", "LICENSE", "NOTICE.md").splitlines())
    allowed.update("definitions/" + name for name in (*DEFINITIONS, overlay.NAME))
    allowed.update(overlay.SOURCES)
    allowed.update({"TUNER_CHANGES.md", "src/Directory.Build.props", "src/MS43Logger.AvaloniaApp/PiBridge.cs",
                    "src/MS43Logger.AvaloniaApp/packages.lock.json", "src/MS43Logger.Core/packages.lock.json"})
    with tarfile.open(sources / "ms43-tuner-pi.tar.gz", "w:gz") as archive:
        for path in sorted(tree.rglob("*")):
            key = path.relative_to(tree)
            if set(key.parts) & {"obj", "bin"} or path.is_dir():
                continue
            if (path.is_symlink() or key.as_posix() not in allowed or path.suffix.lower() in
                    (".lic", ".bin", ".xdf", ".deb", ".dll", ".exe", ".csv")):
                raise ValueError(f"Unexpected Tuner source file {key}")
            archive.add(path, Path("ms43-tuner-pi") / key, recursive=False)
    if sha(tree / "src/MS43Logger.AvaloniaApp/PiBridge.cs") != sha(ROOT / "logger/PiBridge.cs"):
        raise ValueError("Rebuild Tuner to include the current bridge")
    if sha(tree / "TUNER_CHANGES.md") != sha(ROOT / "notices/TUNER_CHANGES.md"):
        raise ValueError("Rebuild Tuner to include the current modification notice")
    if sha(BUILD / "novnc.tgz") != NOVNC_SHA:
        raise ValueError("Unexpected noVNC archive")
    shutil.copyfile(BUILD / "novnc.tgz", sources / "novnc-1.7.0.tgz")


def copy_notices(root):
    notices = root / "notices"
    copy_project_notices(notices, ALL_NOTICES)
    component = notices / "ms43-tuner"
    component.mkdir()
    for name in ("NOTICE.md", "LICENSE"):
        shutil.copyfile(BUILD / "tuner-source" / name, component / name)
    modules = ROOT / "android/app/build/offlineAssets/novnc"
    for path in [modules / "AUTHORS", modules / "LICENSE.txt", modules / "vendor/pako/LICENSE",
                 *modules.glob("docs/LICENSE*")]:
        dest = notices / "novnc" / path.relative_to(modules)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
    nuget = Path(os.environ.get("NUGET_PACKAGES", Path.home() / ".nuget/packages"))
    deps = json.loads((ROOT / "logger/MS43Logger.AvaloniaApp.lock.json").read_text())["dependencies"]
    projects = {(name.lower(), dep["resolved"]) for block in deps.values() for name, dep in block.items()
                if "resolved" in dep}
    runtime = BUILD / "publish/MS43Logger.AvaloniaApp.runtimeconfig.json"
    version = next(item["version"] for item in json.loads(runtime.read_text())["runtimeOptions"]["includedFrameworks"]
                   if item["name"] == "Microsoft.NETCore.App")
    projects.add(("microsoft.netcore.app.runtime.linux-arm64", version))
    for name, version in sorted(projects):
        if any(arch in name for arch in ("win32", "macos", "webassembly", "linux-x64")):
            continue
        folder = nuget / name / version
        for path in folder.glob("*"):
            if path.name.lower() in {"license", "license.txt", "license.md", "third-party-notices.txt",
                                     "third-party-notices.md", "notice", "notice.txt", "notice.md"}:
                dest = notices / "nuget" / name / version / path.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest)
    if not list((notices / "nuget/microsoft.netcore.app.runtime.linux-arm64").glob("*/LICENSE.TXT")):
        raise ValueError("Missing .NET notices. Set NUGET_PACKAGES to the build's NuGet cache.")
    return notices


def assemble(root, commit):
    root.mkdir()
    for name in [*KIT_GUIDES, "Install-MS43Pi.ps1", "install-ms43pi.sh", "installer/install.py",
                 "Update-MS43Pi.ps1", "update-ms43pi.sh", "installer/update.py",
                 "installer/drives.ps1", "installer/qrcodegen.py", "installer/seed.py"]:
        path = root / name
        path.parent.mkdir(exist_ok=True)
        data = (ROOT / name).read_bytes()
        if path.suffix == ".ps1":
            data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        path.write_bytes(data)
        if path.suffix == ".sh":
            path.chmod(0o755)
    apk = OUT / "MS43-Pi.apk"
    sp.run(["apksigner", "verify", apk], check=True)
    sp.run(["zipalign", "-c", "-P", "16", "4", apk], check=True)
    if "android.permission.INTERNET" in output("aapt", "dump", "permissions", apk):
        raise ValueError("Unexpected internet permission")
    with zipfile.ZipFile(apk) as app:
        if app.read("assets/channels.json") != (ROOT / "pi/ms43pi/channels.json").read_bytes():
            raise ValueError("Mismatched channel catalogue in APK")
        if app.read("assets/notices/GPL-3.0-only.txt") != (ROOT / "LICENSE").read_bytes():
            raise ValueError("Mismatched licence in APK")
        for name in ANDROID_NOTICES:
            if app.read("assets/notices/" + name) != (ROOT / "notices" / name).read_bytes():
                raise ValueError(f"Mismatched APK notice: {name}")
    shutil.copyfile(apk, root / apk.name)
    pack_sources(root, commit)
    notices = copy_notices(root)
    raw, xz = OUT / "ms43pi.img", OUT / "ms43pi.img.xz"
    partitions = check_blank(raw)
    key = update_release.signer(create=False)
    with raw.open("rb") as image:
        if BootVolume(image).read(b"MS43UP  PY ") != update_release.loader(key):
            raise ValueError("Loader or update signing key differs from the built SD-Card")
    package = root / update_release.NAME
    package.write_bytes(update_release.release(key, commit))
    check_empty_data(raw, partitions[2])
    check_os(raw, partitions, notices)
    manifest = image_manifest(raw, xz)
    manifest.update({"sourceRevision": commit, "tunerRevision": TUNER_REV, "overlayRevision": overlay.REV,
                     "overlayCatalogueSha256": hashlib.sha256(overlay.generate()).hexdigest(),
                     "apkSha256": sha(apk), "updateSha256": sha(package)})
    (root / "image.json").write_text(json.dumps(manifest, indent=2) + "\n")
    shutil.copyfile(xz, root / xz.name)
    if sha(root / xz.name) != manifest["sha256"]:
        raise ValueError("Archive copy failed")
    entries = [f"{sha(path)}  {path.relative_to(root).as_posix()}\n"
               for path in sorted(root.rglob("*")) if path.is_file()]
    (root / "SHA256SUMS").write_text("".join(entries), encoding="utf-8")


def main():
    if output("git", "status", "--porcelain"):
        raise ValueError("Commit or set aside source changes before creating a kit")
    commit = output("git", "rev-parse", "HEAD")
    DIST.mkdir(exist_ok=True)
    # Keep prior builds until all checks on this one pass.
    with tempfile.TemporaryDirectory(dir=DIST) as folder:
        root = Path(folder) / NAME
        assemble(root, commit)
        archive = root.with_suffix(".zip")
        with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as target:
            for path in sorted(root.rglob("*")):
                if path.is_file():
                    method = zipfile.ZIP_STORED if path.suffix in {".xz", ".apk", ".gz", ".tgz"} else None
                    target.write(path, path.relative_to(folder), compress_type=method)
        with zipfile.ZipFile(archive) as check:
            if check.testzip():
                raise ValueError("Damaged ZIP")
        dest = DIST / NAME
        if dest.exists():
            if dest.is_symlink() or not (dest / "image.json").is_file() or not (dest / "SHA256SUMS").is_file():
                raise ValueError("Unexpected output directory")
            dest.rename(Path(folder) / "previous")
        root.rename(dest)
        archive = archive.replace(DIST / archive.name)
        digest = sha(archive)
        Path(str(archive) + ".sha256").write_text(f"{digest}  {archive.name}\n")
        print(commit, archive, digest)


if __name__ == "__main__":
    main()
