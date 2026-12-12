#!/usr/bin/python3
"""Read the verified seed and populate the persistent application volume, never the system image."""
import hashlib
import json
import os
from pathlib import Path
import pwd
import shutil
import subprocess as sp
import tempfile

from seed import unpack, FLASHER_SHA, FLASHER_EXE_SHA

BASE = Path("/var/lib/ms43")


def main():
    os.umask(0o077)
    if not os.path.ismount(BASE) or not os.path.ismount("/boot/firmware"):
        raise RuntimeError("Missing card volumes")
    with open("/boot/firmware/MS43.DAT", "rb") as source:
        metadata, package = unpack(source)
    if Path("/etc/machine-id").read_text().strip() != metadata["machine"]:
        raise RuntimeError("Card identity mismatch")
    user = pwd.getpwnam("ms43")
    BASE.chmod(0o755)
    for folder in ("settings", "logs", "incoming", "home", "home/Files", "home/Reads", "home/Activation",
                   "home/.config", "flasher", "flasher-log", "bluetooth"):
        path = BASE / folder
        path.mkdir(mode=0o700, exist_ok=True)
        if path.is_symlink() or path.resolve() != path:
            raise ValueError("Unexpected path")
        if folder != "bluetooth":
            os.chown(path, user.pw_uid, user.pw_gid)
    identity = Path("/run/ms43-card/pairing.json")
    identity.write_text(json.dumps({key: metadata[key] for key in ("code", "name")}))
    os.chown(identity, 0, user.pw_gid)
    identity.chmod(0o640)
    if package:
        target = BASE / "vendor"
        if not (target / FLASHER_SHA).is_file():
            with tempfile.TemporaryDirectory(dir=BASE) as folder:
                staging = Path(folder)
                deb = staging / "flasher.deb"
                deb.write_bytes(package)
                sp.run(["dpkg-deb", "-x", deb, staging / "root"], check=True)
                payload = staging / "root/opt/ms4x-flasher"
                exe = payload / "ms4x-flasher"
                if not exe.is_file() or exe.is_symlink() or target.exists():
                    raise RuntimeError("Unexpected Flasher installation")
                with exe.open("rb") as program:
                    if hashlib.file_digest(program, "sha256").hexdigest() != FLASHER_EXE_SHA:
                        raise RuntimeError("Unexpected Flasher executable")
                (payload / FLASHER_SHA).touch()
                payload.chmod(0o755)
                os.sync()
                payload.replace(target)
                os.sync()
    sp.run(["rfkill", "unblock", "bluetooth"], check=False)


if __name__ == "__main__":
    main()
