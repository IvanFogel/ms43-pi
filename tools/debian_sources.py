"""Resolve Debian source packages without installing or executing their contents."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".build/os-sources"
LOCK = ROOT / "image/os-sources.lock"
HEADER = "Origin\tPackage\tArchitecture\tVersion\tSource\tSourceVersion"
PACKAGE = r"[a-z0-9][a-z0-9+.-]+"
VERSION = r"(?:[0-9]+:)?[0-9][a-zA-Z0-9.+~-]*"
POOL = r"https://(?:deb\.debian\.org/debian(?:-security)?|archive\.raspberrypi\.com/debian)/pool/(?:updates/)?main/[a-z0-9]+/"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def field(text, name, default=None):
    """Read one Deb822 field, excluding indented control-like text in descriptions."""
    hits = re.findall(rf"^{name}:[ \t]*([^\n]*(?:\n[ \t][^\n]*)*)", text, re.M | re.I)
    if not hits and default is not None:
        return default
    if len(hits) != 1 or not hits[0].strip():
        raise ValueError(f"Missing or duplicate {name}")
    return hits[0].strip()


def binary(origin, control):
    name, version = field(control, "Package"), field(control, "Version")
    source = re.fullmatch(rf"({PACKAGE})(?: \(({VERSION})\))?", field(control, "Source", name))
    if not source or (origin == "os" and field(control, "Status") != "install ok installed"):
        raise ValueError(f"Unexpected package metadata for {name}")
    return origin, name, field(control, "Architecture"), version, source[1], source[2] or version


def inventory(status, manifest, compat):
    records = [binary("os", block) for block in status.strip().split("\n\n")]
    records.extend(binary("compat", block) for block in compat)
    return parse_inventory(inventory_text(records), manifest)


def inventory_text(records):
    return HEADER + "\n" + "".join("\t".join(row) + "\n" for row in records)


def parse_inventory(text, manifest):
    header, *rows = text.splitlines()
    if header != HEADER or not rows:
        raise ValueError("Missing source inventory")
    records, seen, installed = [], set(), Counter()
    for line in rows:
        row = tuple(line.split("\t"))
        origin, name, arch, version, source, rev = row
        if (origin not in {"os", "compat"} or row[:3] in seen or not re.fullmatch("[a-z0-9-]+", arch)
                or not all(re.fullmatch(PACKAGE, p) for p in (name, source))
                or not all(re.fullmatch(VERSION, v) for v in (version, rev))):
            raise ValueError(f"Bad or duplicate binary record for {name}")
        seen.add(row[:3])
        if origin == "os":
            installed[name, arch, version] += 1
        records.append(row)
    for line in manifest.splitlines():
        ident, version = line.split("\t")
        name, _, arch = ident.partition(":")
        matches = [k for k in installed if k[0] == name and k[2] == version and (not arch or k[1] == arch)]
        if len(matches) != 1:
            raise ValueError(f"OS manifest mismatch for {ident}")
        del installed[matches[0]]
    if installed:
        raise ValueError("Incomplete OS manifest")
    return records


def compat_controls():
    """Only parse the exact .debs used by image/compat.py, never the build tools."""
    for line in (ROOT / "image/compat.lock").read_text().splitlines():
        checksum, url = line.split()
        path = ROOT / ".build/compat" / url.rsplit("/", 1)[1]
        if path.is_symlink() or digest(path) != checksum:
            raise ValueError(f"Wrong compatibility package {path.name}")
        archive = sp.check_output(["bsdtar", "-xOf", path, "control.tar.*"])
        yield sp.check_output(["bsdtar", "-xOf", "-", "./control"], input=archive).decode()


@dataclass(frozen=True)
class File:
    sha256: str
    size: int
    url: str

    @property
    def name(self):
        return self.url.rsplit("/", 1)[1]

    def matches(self, path):
        return (path.is_file() and not path.is_symlink() and path.stat().st_size == self.size
                and digest(path) == self.sha256)

    def fetch(self, pool, offline):
        target = pool / self.name
        if target.is_symlink():
            raise ValueError(f"Unexpected symlink for {self.name}")
        if self.matches(target):
            return
        if offline:
            raise ValueError(f"Missing or corrupt source {self.name}")
        with tempfile.TemporaryDirectory(dir=pool) as temp:
            path = Path(temp) / self.name
            sp.run(["curl", "-q", "--proto", "=https", "-fsSL", "--retry", "4", "--connect-timeout", "20",
                    "--max-time", "1800", "--max-filesize", str(self.size), self.url, "-o", path], check=True)
            if not self.matches(path):
                raise ValueError(f"Source length or SHA-256 mismatch for {self.name}")
            path.replace(target)


def read_lock(text):
    result = {}
    for line in text.splitlines():
        if line.startswith("#"):
            continue
        sha, size, name, version, url = line.split()
        filename = f"{name}_{version.split(':', 1)[-1]}.dsc"
        if (not re.fullmatch(PACKAGE, name) or not re.fullmatch(VERSION, version)
                or not re.fullmatch(POOL + re.escape(name + "/" + filename), url)
                or not re.fullmatch("[0-9a-f]{64}", sha) or not 0 < int(size) < 1 << 20
                or (name, version) in result):
            raise ValueError(f"Bad or duplicate source pin for {name}")
        result[name, version] = File(sha, int(size), url)
    if not result:
        raise ValueError("Missing source pins")
    return result


def parts(key, descriptor, data):
    """Check the pinned .dsc and require every upstream file and Debian patch it names."""
    if len(data) != descriptor.size or hashlib.sha256(data).hexdigest() != descriptor.sha256:
        raise ValueError(f"Descriptor mismatch for {descriptor.name}")
    # Older ASCII-armoured signatures have their own "Version: GnuPG" line.
    text = data.decode().partition("\n-----BEGIN PGP SIGNATURE-----")[0]
    if (field(text, "Source"), field(text, "Version")) != key:
        raise ValueError(f"Unexpected identity for {descriptor.name}")
    files = {}
    for line in field(text, "Checksums-Sha256").splitlines():
        sha, size, name = line.split()
        if (name in files or not re.fullmatch(re.escape(key[0]) + r"_[a-zA-Z0-9_.+~-]+", name)
                or name.endswith(".dsc") or not re.fullmatch("[a-f0-9]{64}", sha) or int(size) <= 0):
            raise ValueError(f"Invalid source filename or digest in {descriptor.name}")
        files[name] = File(sha, int(size), descriptor.url.rsplit("/", 1)[0] + "/" + name)
    expected = []
    for line in field(text, "Files").splitlines():
        _, size, name = line.split()
        expected.append((name, int(size)))
    if not files or sorted(expected) != sorted((f.name, f.size) for f in files.values()):
        raise ValueError(f"Incomplete source list for {descriptor.name}")
    return [descriptor, *files.values()]


def unique(files):
    """Versions from different repositories sometimes share an upstream tarball."""
    result = {}
    for item in files:
        prior = result.setdefault(item.name, item)
        if (prior.size, prior.sha256) != (item.size, item.sha256):
            raise ValueError(f"Conflicting source files named {item.name}")
    return result


def resolve(lock, pool, offline=False):
    pool.mkdir(exist_ok=True, parents=True)
    with ThreadPoolExecutor(max_workers=5) as executor:
        def get(item):
            item.fetch(pool, offline)
        list(executor.map(get, unique(lock.values()).values()))
        packages = {key: parts(key, dsc, (pool / dsc.name).read_bytes()) for key, dsc in lock.items()}
        payloads = unique(f for files in packages.values() for f in files[1:])
        list(executor.map(get, payloads.values()))
    return packages
