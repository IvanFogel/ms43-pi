"""Verify the firmware actually distributed and retain the original hardware terms."""
import hashlib
import os
from pathlib import PurePosixPath
import re
import subprocess as sp
import tarfile

if __package__:
    from . import debian_sources as deb
else:
    import debian_sources as deb

FOLDERS = ("usr/lib/firmware", "usr/lib/raspi-firmware")
ALTERNATIVES = {
    "cypress/cyfmac43455-sdio.bin": ("firmware-brcm80211", "/usr/lib/firmware/cypress/cyfmac43455-sdio-standard.bin"),
    "regulatory.db": ("wireless-regdb", "/lib/firmware/regulatory.db-debian"),
    "regulatory.db.p7s": ("wireless-regdb", "/lib/firmware/regulatory.db.p7s-debian"),
}
LOCK = deb.ROOT / "image/firmware.lock"
WIRELESS = {
    "WHENCE", "LICENCE.Marvell", "LICENCE.NXP", "LICENCE.OLPC", "LICENCE.atheros_firmware",
    "LICENCE.broadcom_bcm43xx", "LICENCE.cypress", "LICENCE.mediatek", "LICENCE.ralink-firmware.txt",
    "LICENCE.ralink_a_mediatek_company_firmware", "LICENCE.rtlwifi_firmware.txt",
    "LICENSE.QualcommAtheros_ar3k", "LICENSE.QualcommAtheros_ath10k", "LICENSE.qcom", "LICENSE.qcom-2",
}


def pins(text, records):
    result = {}
    installed = {(n, v): (a, s) for origin, n, a, v, s, _ in records if origin == "os"}
    for line in text.splitlines():
        if line.startswith("#"):
            continue
        name, version, checksum, size, url = line.split("\t")
        arch, src = installed.get((name, version), ("", ""))
        path = f"{src}/{name}_{version.split(':', 1)[-1]}_{arch}.deb"
        if (not arch or name in result or not re.fullmatch(deb.POOL + re.escape(path), url)
                or not re.fullmatch("[0-9a-f]{64}", checksum) or int(size) <= 0):
            raise ValueError(f"Review firmware package {name} and its terms before release")
        result[name] = deb.File(checksum, int(size), url)
    return result


def wireless_notice(path):
    return path in WIRELESS or re.fullmatch(r"(ath1[012]k|qca|qcom)/(.+/)?\.?notice[a-z0-9_.-]*", path, re.I)


def notices(path, include):
    """Read only allowlisted text. No archive member is extracted to disk."""
    result = {}
    with tarfile.open(path, "r|*") as archive:
        for member in archive:
            name = member.name.partition("/")[2]
            if not member.isfile() or not include(name):
                continue
            if (not re.fullmatch(r"[a-zA-Z0-9_.\-/]+", name) or str(PurePosixPath(name)) != name
                    or name.startswith("/") or ".." in PurePosixPath(name).parts or member.size > 2 << 20):
                raise ValueError(f"Invalid notice path or size {name}")
            key = name if name.lower().endswith(".txt") else name.replace("/.notice", "/upstream.notice") + ".txt"
            data = archive.extractfile(member).read()
            if key in result or not data.strip() or b"\0" in data:
                raise ValueError(f"Bad firmware notice {key}")
            result[key] = data
    return result


def source_notices(lock, offline):
    wanted = {k: v for k, v in lock.items() if k[0] in {"firmware-nonfree", "rpi-keyboard-fw-update"}}
    pool = deb.CACHE / "pool"
    packages = deb.resolve(wanted, pool, offline)
    files = [pool / f.name for group in packages.values() for f in group]
    wireless, = (p for p in files if p.name.startswith("firmware-nonfree_") and p.name.endswith(".orig.tar.xz"))
    keyboard, = (p for p in files if p.name.startswith("rpi-keyboard-fw-update_") and p.name.endswith(".tar.xz"))
    docs = notices(wireless, wireless_notice)
    # Refuse new firmware generations until the accompanying notices have been reviewed.
    if len(docs) != len(WIRELESS) + 32 or not {"LICENSE.qcom.txt", "LICENSE.qcom-2.txt", "qca/NOTICE.txt"} <= docs.keys():
        raise ValueError("Check upstream wireless firmware licence files")
    docs["keyboard-LICENSE.txt"] = notices(keyboard, lambda name: name == "LICENSE")["LICENSE.txt"]
    return docs


def from_package(path, name):
    """Compare the image against the original binary package without running its scripts."""
    result = {}
    with sp.Popen(["bsdtar", "-xOf", path, "data.tar.*"], stdout=sp.PIPE) as archive:
        with archive.stdout, tarfile.open(fileobj=archive.stdout, mode="r|*") as data:
            for member in data:
                key = member.name.removeprefix("./")
                if not (key.startswith(tuple(folder + "/" for folder in FOLDERS))
                        or key == f"usr/share/doc/{name}/copyright"):
                    continue
                if member.issym():
                    result[key] = "link:" + member.linkname
                elif member.isfile():
                    result[key] = hashlib.sha256(data.extractfile(member).read()).hexdigest()
                elif not member.isdir():
                    raise ValueError(f"Unsupported firmware member {key}")
        if archive.wait():
            raise ValueError(f"Cannot read firmware package {name}")
    return result


def check_tree(tree, expected):
    actual = {}
    for folder in FOLDERS:
        for path in (tree / folder).rglob("*"):
            key = path.relative_to(tree).as_posix()
            if path.is_symlink():
                actual[key] = "link:" + os.readlink(path)
            elif path.is_file():
                actual[key] = deb.digest(path)
    for key in expected:
        if key.startswith("usr/share/doc/"):
            actual[key] = deb.digest(tree / key)
        if key.startswith("etc/alternatives/") and (tree / key).is_symlink():
            actual[key] = "link:" + os.readlink(tree / key)
    if actual != expected:
        changed = sorted(k for k in actual.keys() | expected.keys() if actual.get(k) != expected.get(k))
        raise ValueError(f"Firmware content differs from original packages: {changed[:5]}")


def export(tree, boot, destination, records, lock, offline=False):
    docs = source_notices(lock, offline)
    packages = pins(LOCK.read_text(), records)
    pool = deb.CACHE / "debs"
    pool.mkdir(exist_ok=True, parents=True)
    expected, owners = {}, {}
    for name, item in packages.items():
        item.fetch(pool, offline)
        files = from_package(pool / item.name, name)
        expected.update(files)
        owners.update(dict.fromkeys(files, name))
        docs[name + ".txt"] = (tree / f"usr/share/doc/{name}/copyright").read_bytes()
    # update-alternatives installs both halves of these links after unpacking.
    for name, (package, target) in ALTERNATIVES.items():
        key = "usr/lib/firmware/" + name
        link = "etc/alternatives/" + PurePosixPath(name).name
        expected[key] = "link:/" + link
        expected[link] = "link:" + target
        owners[key] = owners[link] = package
    check_tree(tree, expected)
    for path in (tree / FOLDERS[1]).iterdir():
        if path.name == "LICENCE.broadcom":
            key = b"LICENC~1BRO"
        else:
            key = (path.stem.ljust(8) + path.suffix[1:]).upper().encode()
        if key not in boot.files or boot.read(key) != path.read_bytes():
            raise ValueError(f"Boot firmware mismatch for {path.name}")
    docs["LICENCE.broadcom.txt"] = (tree / FOLDERS[1] / "LICENCE.broadcom").read_bytes()
    docs["firmware-files.tsv"] = ("Path\tPackage\tSHA256-or-link\n" + "".join(
        f"{k}\t{owners[k]}\t{v}\n" for k, v in sorted(expected.items()))).encode()
    for name, data in docs.items():
        path = destination / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
