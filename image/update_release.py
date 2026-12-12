"""Build the Pi loader and application package with a private per-builder signing key."""
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess as sp
import sys
import tempfile
import zipfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
if __package__:
    from .system import update
else:
    from system import update
    sys.path.insert(0, str(ROOT))

from tools.overlay import check_core

NAME = "MS43-Pi.ms43"


def signer(path=None, *, create=True):
    if path is None:
        state = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
        path = state / "ms43-pi/signing/update-ed25519.key"
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    if (path.parent.is_symlink() or path.parent.stat().st_uid != os.getuid()
            or path.parent.stat().st_mode & 0o077):
        raise ValueError("Update signing directory must be private")
    if not path.exists() and not create:
        raise ValueError("Restore the private signing key used to build this Pi image")
    if not path.exists():
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(Ed25519PrivateKey.generate().private_bytes_raw())
            stream.flush()
            os.fsync(stream.fileno())
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_size != 32):
            raise ValueError("Invalid update signing key or permissions")
        return Ed25519PrivateKey.from_private_bytes(stream.read(33))


def loader(key):
    source = (ROOT / "image/system/update.py").read_bytes()
    token = b"@ED25519_PUBLIC_KEY@"
    if source.count(token) != 1:
        raise ValueError("Unknown update loader")
    return source.replace(token, key.public_key().public_bytes_raw().hex().encode())


def pack(key, version, runtime, files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        info = json.dumps(dict(version=version, runtime=runtime), sort_keys=True).encode()
        for path, data in sorted({**files, "release.json": info}.items()):
            entry = zipfile.ZipInfo(path)
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    payload = output.getvalue()
    signature = key.sign(update.MAGIC + payload)
    return update.MAGIC + signature + payload


def release(key, revision):
    folder = ROOT / ".build/publish"
    deps = folder / Path(update.DEPS).name
    abi = hashlib.sha256(deps.read_bytes()).hexdigest()
    files = {f"opt/ms43/ms43pi/{p.name}": p.read_bytes() for p in (ROOT / "pi/ms43pi").iterdir()
             if p.suffix == ".py" or p.name == "channels.json"}
    for path in update.REQUIRED - files.keys():
        base = folder if path.startswith("opt/ms43-tuner/") else ROOT / "image/system"
        files[path] = (base / Path(path).name).read_bytes()
    check_core(files["opt/ms43-tuner/MS43Logger.Core.dll"])
    blob = pack(key, revision, abi, files)
    if update.unpack(blob, key.public_key().public_bytes_raw(), abi) != (revision, files):
        raise ValueError("Signed package did not round-trip")
    return blob


def main():
    """Make an app-only update from the checked-out revision and the published ARM64 Tuner."""
    if sp.check_output(["git", "status", "--porcelain"], cwd=ROOT):
        raise ValueError("Commit or set aside source changes before signing an update")
    revision = sp.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    data = release(signer(create=False), revision)
    target = ROOT / "out" / NAME
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        file = Path(tmp) / NAME
        file.write_bytes(data)
        file.replace(target)
    print(f"{target}  {len(data):,} bytes  {revision}")
    print(f"SHA256 {hashlib.sha256(data).hexdigest()}")


if __name__ == "__main__":
    main()
