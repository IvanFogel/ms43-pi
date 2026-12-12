#!/usr/bin/env python3
"""Build or verify optional OS source downloads beside a trusted MS43 Pi kit."""
import argparse
from dataclasses import dataclass
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import stat
import tarfile
import tempfile
import zipfile

if __package__:
    from . import debian_sources as deb
    from .credits import KIT_GUIDES, ALL_NOTICES
else:
    import debian_sources as deb
    from credits import KIT_GUIDES, ALL_NOTICES

KIT = deb.ROOT / "dist/MS43-Pi-dev.zip"
REQUIRED = {"image.json", "notices/os-packages.tsv", "notices/os-sources.tsv", "notices/os-copyright.tar.gz",
            "notices/THIRD_PARTY.md", "notices/firmware/firmware-files.tsv", "notices/firmware/LICENSE.qcom.txt",
            "sources/ms43-pi.tar.gz", "sources/ms43-tuner-pi.tar.gz", "sources/novnc-1.7.0.tgz",
            *KIT_GUIDES, *("notices/" + name for name in ALL_NOTICES)}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def sums(checksums):
    return "".join(f"{h}  {name}\n" for name, h in sorted(checksums.items())).encode()


@dataclass
class Release:
    label: str
    checksum: str
    docs: dict
    records: list
    lock: dict


def read_kit(path):
    """Use the pins inside the released project archive, even on a later checkout."""
    checksum = deb.digest(path)
    if path.with_suffix(".zip.sha256").read_text().strip() != f"{checksum}  {path.name}":
        raise ValueError("Check the original kit ZIP and its trusted SHA-256")
    docs = {}
    prefix = "MS43-Pi-dev/"
    with zipfile.ZipFile(path) as archive:
        if len(archive.namelist()) != len(set(archive.namelist())):
            raise ValueError("Duplicate kit members")
        inventory = archive.read(prefix + "SHA256SUMS").decode()
        seen = set()
        for row in inventory.splitlines():
            h, name = row.split("  ", 1)
            if name in seen:
                raise ValueError("Duplicate kit checksum")
            seen.add(name)
            if name not in REQUIRED and not re.fullmatch(r"notices/firmware/(?:[\w.-]+/)*[\w.-]+\.txt", name):
                continue
            if ".." in name.split("/") or "/./" in name or archive.getinfo(prefix + name).file_size > 64 << 20:
                raise ValueError(f"Unexpected document {name}")
            data = archive.read(prefix + name)
            if sha(data) != h:
                raise ValueError(f"Kit file changed: {name}")
            docs[name] = data
        if not REQUIRED <= docs.keys():
            raise ValueError(f"Missing release documents: {sorted(REQUIRED - docs.keys())}")
        meta = json.loads(docs["image.json"])
        revision = meta["sourceRevision"]
        with archive.open(prefix + "ms43pi.img.xz") as image:
            if (not re.fullmatch("[a-f0-9]{40}", revision) or not re.fullmatch("[a-f0-9]{64}", meta["rawSha256"])
                    or hashlib.file_digest(image, "sha256").hexdigest() != meta["sha256"]):
                raise ValueError("Image and release manifest do not match")
    with tarfile.open(fileobj=io.BytesIO(docs["sources/ms43-pi.tar.gz"]), mode="r:gz") as source:
        pins = source.getmember("ms43-pi/image/os-sources.lock")
        if not pins.isfile() or pins.size > 2 << 20:
            raise ValueError("Invalid source lock in kit")
        lock = deb.read_lock(source.extractfile(pins).read().decode())
    records = deb.parse_inventory(docs["notices/os-sources.tsv"].decode(), docs["notices/os-packages.tsv"].decode())
    if {r[-2:] for r in records} != lock.keys():
        raise ValueError("The source pins must cover exactly the released package versions")
    return Release(f"MS43-Pi-OS-Sources-{revision[:10]}", checksum, docs, records, lock)


def groups(packages, limit=1_800_000_000):
    """Group whole source packages, keeping shared originals and all revisions together."""
    by_name = {}
    for (name, _), files in packages.items():
        by_name.setdefault(name, []).extend(files)
    result, total = [], 0
    for name in sorted(by_name):
        size = sum(f.size for f in deb.unique(by_name[name]).values())
        if size > limit:
            raise ValueError(f"Source package exceeds the release size budget: {name}")
        if not result or total + size > limit:
            result.append([])
            total = 0
        result[-1].append(name)
        total += size
    return result


def plan(release, packages):
    parts = groups(packages)
    locations, blobs = {}, {}
    for number, names in enumerate(parts, 1):
        filename = f"{release.label}-{number:02d}-of-{len(parts):02d}.zip"
        locations.update(dict.fromkeys(names, filename))
        blobs[filename] = {}
    downloads = ["Archive\tPath\tSHA256\tBytes\tUpstream"]
    for (source, _), files in sorted(packages.items()):
        archive = locations[source]
        for item in files:
            path = f"pool/{source}/{item.name}"
            if path not in blobs[archive]:
                blobs[archive][path] = item
                downloads.append(f"{archive}\t{path}\t{item.sha256}\t{item.size}\t{item.url}")
    index = [deb.HEADER + "\tArchive\tDescriptor"]
    for record in release.records:
        name, version = record[-2:]
        path = f"pool/{name}/{release.lock[name, version].name}"
        index.append("\t".join((*record, locations[name], path)))
    meta = json.loads(release.docs["image.json"])
    guide = f"""# MS43 Pi operating system sources

These files accompany `MS43-Pi-dev.zip` from revision `{meta['sourceRevision']}`.
You can install the kit without downloading these archives.

| File | SHA-256 |
| --- | --- |
| MS43-Pi-dev.zip | `{release.checksum}` |
| ms43pi.img.xz | `{meta['sha256']}` |
| ms43pi.img | `{meta['rawSha256']}` |

## Find a package

Open `{release.label}.tsv` beside the downloads or `packages.tsv` inside any source ZIP.
Each row maps a binary package and architecture to its exact source version,
ZIP and descriptor. The {len(release.records)} rows cover the OS and the private
Flasher compatibility runtime. They share {len(packages)} source package versions.

Each ZIP extracts independently. Get the ZIP named on the row, or download
all {len(blobs)} ZIPs for the complete collection. Verify the SHA-256 of each download
against `{release.label}.sha256`. Inside each extracted folder, run
`sha256sum -c SHA256SUMS`. The URLs and SHA-256 hashes in `files.tsv` identify
the original downloads. Everything needed to extract the package is in that ZIP.

On Debian with dpkg-dev installed, change to the directory containing the selected
`.dsc` and run `dpkg-source -x filename.dsc`, using that descriptor's filename.
Keep all neighbouring files in place. Verify the publisher keys independently
if you need to authenticate a maintainer signature. Read `debian/rules`
and `debian/control` in the extracted source tree for build steps and dependencies.

## Licences and build instructions

The project licence applies to original MS43 Pi work. Each source package retains
its own terms. Some distribution source packages contain unchanged binary-only
firmware. Use it only with the designated hardware and retain its notices.
Read [the component credits and terms](project/notices/THIRD_PARTY.md),
`project/notices/firmware/` and `project/notices/os-copyright.tar.gz`.
Some manufacturers supply only compiled firmware.

Extract `project/sources/ms43-pi.tar.gz` for the project and installation scripts.
Follow the [build guide](project/docs/BUILD.md). The modified Tuner and noVNC
sources are also in `project/sources/`.
The official Flasher is obtained separately. This project has only been tested
on a bench MS43. Any function may behave unexpectedly. Use at your own risk.
"""
    docs = {"project/" + name: data for name, data in release.docs.items()}
    docs.update({"README.md": guide.encode(), "packages.tsv": ("\n".join(index) + "\n").encode(),
                 "files.tsv": ("\n".join(downloads) + "\n").encode()})
    return blobs, docs


def entry(name):
    item = zipfile.ZipInfo(name)
    item.create_system = 3
    item.external_attr = (stat.S_IFREG | 0o644) << 16
    return item


def documents(docs, files):
    hashes = {k: sha(v) for k, v in docs.items()}
    hashes.update({k: v.sha256 for k, v in files.items()})
    return {**docs, "SHA256SUMS": sums(hashes)}


def write_archive(path, pool, docs, files):
    prefix = path.stem + "/"
    with zipfile.ZipFile(path, "x", allowZip64=False) as archive:
        for name, data in sorted(documents(docs, files).items()):
            archive.writestr(entry(prefix + name), data, compress_type=zipfile.ZIP_DEFLATED)
        for name, item in sorted(files.items()):
            info = entry(prefix + name)
            info.file_size = item.size
            with (pool / item.name).open("rb") as src, archive.open(info, "w") as dest:
                shutil.copyfileobj(src, dest, length=4 << 20)
    if path.stat().st_size >= 2 << 30:
        raise ValueError(f"Release asset must be under 2 GiB: {path.name}")


def verify_folder(release, folder):
    """Reconstruct the expected part list directly from the shipped, pinned descriptors."""
    packages = {}
    zips = sorted(folder.glob("*.zip"))
    for path in zips:
        if path.stat().st_size >= 2 << 30:
            raise ValueError(f"Oversize release asset {path.name}")
        with zipfile.ZipFile(path) as archive:
            members = set(archive.namelist())
            for key, dsc in release.lock.items():
                member = f"{path.stem}/pool/{key[0]}/{dsc.name}"
                if member in members:
                    if key in packages or archive.getinfo(member).file_size != dsc.size:
                        raise ValueError(f"Wrong or duplicate descriptor {dsc.name}")
                    packages[key] = deb.parts(key, dsc, archive.read(member))
    if packages.keys() != release.lock.keys():
        raise ValueError(f"Missing source packages: {sorted(release.lock.keys() - packages.keys())}")
    blobs, docs = plan(release, packages)
    index = release.label + ".tsv"
    checksum = release.label + ".sha256"
    if {p.name for p in folder.iterdir()} != {*blobs, index, checksum} or any(p.is_symlink() for p in folder.iterdir()):
        raise ValueError("Unexpected or missing release files")
    external = {name: deb.digest(folder / name) for name in [*blobs, index]}
    if (folder / checksum).read_bytes() != sums(external) or (folder / index).read_bytes() != docs["packages.tsv"]:
        raise ValueError("Release checksums or external index differ")
    for filename, files in blobs.items():
        path = folder / filename
        prefix = path.stem + "/"
        with zipfile.ZipFile(path) as archive:
            extra = documents(docs, files)
            if sorted(archive.namelist()) != sorted(prefix + n for n in [*files, *extra]):
                raise ValueError(f"Missing, duplicate or unlisted files in {filename}")
            for name, data in extra.items():
                if archive.getinfo(prefix + name).file_size != len(data) or archive.read(prefix + name) != data:
                    raise ValueError(f"Wrong document {name}")
            for name, item in files.items():
                info = archive.getinfo(prefix + name)
                with archive.open(info) as stream:
                    if info.file_size != item.size or hashlib.file_digest(stream, "sha256").hexdigest() != item.sha256:
                        raise ValueError(f"Bad source file {name}")
    return folder


def verify(kit):
    release = read_kit(kit)
    return verify_folder(release, kit.parent / release.label)


def assemble(kit, pool, offline=False):
    release = read_kit(kit)
    output = kit.parent / release.label
    if output.exists():
        return verify_folder(release, output)
    packages = deb.resolve(release.lock, pool, offline)
    blobs, docs = plan(release, packages)
    with tempfile.TemporaryDirectory(dir=kit.parent) as temp:
        stage = Path(temp) / release.label
        stage.mkdir()
        for name, files in blobs.items():
            write_archive(stage / name, pool, docs, files)
        (stage / (release.label + ".tsv")).write_bytes(docs["packages.tsv"])
        external = {p.name: deb.digest(p) for p in stage.iterdir()}
        (stage / (release.label + ".sha256")).write_bytes(sums(external))
        verify_folder(release, stage)
        stage.rename(output)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path, default=KIT, help="Full MS43-Pi-dev.zip with adjacent .sha256 file")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--offline", action="store_true", help="Build only from verified cached inputs")
    actions.add_argument("--verify", action="store_true", help="Verify existing output without a cache or network")
    options = parser.parse_args()
    directory = verify(options.kit) if options.verify else assemble(options.kit, deb.CACHE / "pool", options.offline)
    print(f"Verified {directory}")
    print((directory / (directory.name + ".sha256")).read_text(), end="")
