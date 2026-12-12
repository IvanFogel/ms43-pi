#!/usr/bin/env python3
"""Extract a small Ethernet update bundle from a verified local development kit."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile
import zipfile

if __package__:
    from .credits import ALL_NOTICES, KIT_GUIDES
else:
    from credits import ALL_NOTICES, KIT_GUIDES

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = {"MS43-Pi.ms43", "MS43-Pi.apk", "installer/update.py", "update-ms43pi.sh",
            "Update-MS43Pi.ps1", "image.json", *KIT_GUIDES, *("notices/" + name for name in ALL_NOTICES),
            "sources/ms43-pi.tar.gz", "sources/ms43-tuner-pi.tar.gz", "sources/novnc-1.7.0.tgz"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def components(kit):
    """Use only hash-checked files in the release inventory. Exclude local additions."""
    files = {}
    seen = set()
    for entry in (kit / "SHA256SUMS").read_text().splitlines():
        checksum, name = entry.split("  ", 1)
        path = PurePosixPath(name)
        if (path.is_absolute() or str(path) != name or ".." in path.parts or "\\" in name
                or name in seen or not re.fullmatch("[0-9a-f]{64}", checksum)):
            raise ValueError("Invalid kit inventory")
        seen.add(name)
        if name.startswith("notices/firmware/") or name == "notices/os-sources.tsv":
            continue
        if name not in REQUIRED and not name.startswith(("notices/", "sources/")):
            continue
        source = kit / path
        if not source.is_file() or source.resolve() != source:
            raise ValueError("Expected ordinary kit files")
        data = source.read_bytes()
        if digest(data) != checksum:
            raise ValueError(f"Kit file changed: {name}")
        files[name] = data
    if not REQUIRED.issubset(files):
        raise ValueError("Missing update components")
    meta = json.loads(files["image.json"])
    revision = meta["sourceRevision"]
    if (not re.fullmatch("[a-f0-9]{40}", revision)
            or not re.fullmatch("[a-f0-9]{40}", meta.get("overlayRevision", ""))
            or not re.fullmatch("[a-f0-9]{64}", meta.get("overlayCatalogueSha256", ""))
            or digest(files["MS43-Pi.ms43"]) != meta["updateSha256"]
            or digest(files["MS43-Pi.apk"]) != meta["apkSha256"]):
        raise ValueError("The package, APK and manifest must belong to the same build")
    files["image.json"] = (json.dumps({k: meta[k] for k in (
        "sourceRevision", "tunerRevision", "overlayRevision", "overlayCatalogueSha256",
        "apkSha256", "updateSha256")}, indent=2) + "\n").encode()
    original = files["README.md"].decode()
    if "## Update the Pi over Ethernet or Wi-Fi" not in original or "### Default SSH login" not in original:
        raise ValueError("Missing Ethernet update instructions")
    guide = f"""# MS43 Pi Ethernet update · {revision[:10]}

**[Update instructions](#update-the-pi-over-ethernet-or-wi-fi)** · [Default SSH login](#default-ssh-login) · [Credits and licence](#credits-and-licence)

This bundle is for a Pi with a compatible loader and the same update signing key. It contains the signed Pi software, Linux and Windows update scripts, Android APK, sources and notices. No SD-Card reader is needed. Use the full kit to prepare a blank SD-Card.

Extract the whole ZIP. Run the updater from this folder. If `--status` already displays {revision[:10]} as active with no pending update or trial, the Pi is up to date. You can install the accompanying APK over an earlier development APK signed by the same builder. Camera access is optional and used only to scan the pairing QR.

Finish recordings, desktop sessions and file transfers before restarting. Keep the supply connected. If the voltage alarm is active, wait for the supply to recover before updating. This package never programs the ECU.

"""
    # Keep the whole guide so all relative links from the bundled documentation resolve.
    files["README.md"] = (guide + original.removeprefix("# MS43 Pi\n\n")).encode()
    files["SHA256SUMS"] = "".join(f"{digest(blob)}  {name}\n" for name, blob in sorted(files.items())).encode()
    return revision, files


def assemble(kit):
    kit = kit.resolve()
    revision, files = components(kit)
    label = "MS43-Pi-Ethernet-" + revision[:7]
    dest = kit.parent / (label + ".zip")
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        archive = Path(tmp) / dest.name
        with zipfile.ZipFile(archive, "x") as output:
            for name, blob in sorted(files.items()):
                entry = zipfile.ZipInfo(label + "/" + name)
                entry.create_system = 3
                entry.external_attr = (stat.S_IFREG | (0o755 if name.endswith(".sh") else 0o644)) << 16
                output.writestr(entry, blob, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
        with zipfile.ZipFile(archive) as check:
            if check.testzip() or any(check.read(label + "/" + name) != blob for name, blob in files.items()):
                raise ValueError("Update archive verification failed")
        checksum = Path(tmp) / (dest.name + ".sha256")
        checksum.write_text(f"{digest(archive.read_bytes())}  {dest.name}\n")
        archive.replace(dest)
        checksum.replace(dest.parent / checksum.name)
    return dest


if __name__ == "__main__":
    print(assemble(ROOT / "dist/MS43-Pi-dev"))
