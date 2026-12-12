#!/usr/bin/python3 -I
"""Verify and load a signed MS43 application release into this boot's RAM overlay."""
import argparse
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import stat
import subprocess as sp
import sys
import tempfile
import time
import zipfile

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PUBLIC = "@ED25519_PUBLIC_KEY@"
MAGIC = b"MS43PI-APP\x01"
MAX_SIZE = 8 << 20
RESERVE = 64 << 20
BASE = Path("/var/lib/ms43")
MARKER = Path("/run/ms43-release.json")
DEPS = "opt/ms43-tuner/MS43Logger.AvaloniaApp.deps.json"
REQUIRED = {
    "opt/ms43/ms43pi/" + name for name in (
        "__init__.py", "__main__.py", "activation.py", "bluetooth.py", "channels.json",
        "desktop.py", "engine.py", "server.py", "storage.py", "wire.py")
} | {
    "opt/ms43-tuner/MS43Logger.AvaloniaApp.dll", "opt/ms43-tuner/MS43Logger.Core.dll",
    "usr/local/lib/ms43/board.py", "etc/systemd/system/ms43-board.service",
}


def unpack(blob, public, abi):
    """Authenticate before parsing ZIP metadata. Only regular, bounded app data is accepted."""
    if not blob.startswith(MAGIC) or not len(MAGIC) + 64 < len(blob) <= MAX_SIZE:
        raise ValueError("Invalid update format or size")
    signature, archive = blob[len(MAGIC):len(MAGIC)+64], blob[len(MAGIC)+64:]
    Ed25519PublicKey.from_public_bytes(public).verify(signature, MAGIC + archive)
    with zipfile.ZipFile(io.BytesIO(archive)) as package:
        items = package.infolist()
        names = {i.filename for i in items}
        if (len(items) != len(names) or len(names) > 80 or not names >= REQUIRED | {"release.json"}
                or sum(i.file_size for i in items) > 16 << 20):
            raise ValueError("Unexpected update contents")
        for item in items:
            if (item.orig_filename != item.filename or item.flag_bits & 1
                    or stat.S_IFMT(item.external_attr >> 16) not in (0, stat.S_IFREG)
                    or item.filename not in REQUIRED | {"release.json"} and not re.fullmatch(
                        r"opt/ms43/ms43pi/[a-z_][a-z_0-9]*\.py", item.filename)):
                raise ValueError("Disallowed update file")
        meta = json.loads(package.read("release.json"))
        if (not isinstance(meta, dict) or meta.get("runtime") != abi
                or not re.fullmatch("[0-9a-f]{40}", str(meta.get("version", "")))):
            raise ValueError("Update needs a different runtime or SD-Card image")
        files = {path: package.read(path) for path in sorted(names - {"release.json"})}
        if len(json.loads(files["opt/ms43/ms43pi/channels.json"])) != 96:
            raise ValueError("Wrong channel catalogue")
        for name, data in files.items():
            if name.endswith(".py"):
                compile(data, name, "exec")
        return meta["version"], files


def durable_file(path, data, mode=0o600):
    fd, pending = tempfile.mkstemp(prefix=".ms43-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            os.fchmod(fd, mode)
            stream.flush()
            os.fsync(fd)
        os.replace(pending, path)
        parent = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(parent)
        finally:
            os.close(parent)
    finally:
        Path(pending).unlink(missing_ok=True)


def replace_files(root, files, reload_units=lambda: None):
    """Only invoked at boot. Restore earlier files on any partial installation error."""
    changes = {}
    for relative, content in files.items():
        target = root / relative
        if (not target.is_relative_to(root) or target.resolve() != target or target.is_symlink()
                or not target.parent.is_dir() or target.exists() and not target.is_file()):
            raise ValueError("Invalid overlay destination")
        original = target.read_bytes() if target.exists() else None
        if original != content:
            changes[target] = (content, original)
    completed = []
    try:
        for path, (content, _) in changes.items():
            completed.append(path)
            durable_file(path, content, 0o644)
        reload_units()
    except Exception:
        for path in reversed(completed):
            original = changes[path][1]
            if original is None:
                path.unlink(missing_ok=True)
            else:
                durable_file(path, original, 0o644)
        raise


def is_ref(value):
    return value == "factory" or isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value)


class Releases:
    def __init__(self, folder, public, abi):
        self.folder, self.public, self.abi = folder, public, abi
        self.index = folder / "state.json"

    def path(self, key):
        if not is_ref(key) or key == "factory":
            raise ValueError("Invalid update reference")
        return self.folder / (key + ".ms43")

    def read(self):
        if not self.index.exists():
            return dict(active="factory", previous="factory", pending=None, trial=None, boot=None)
        state = json.loads(self.index.read_text())
        if (not is_ref(state["active"]) or not is_ref(state["previous"])
                or any(state[k] is not None and not is_ref(state[k]) for k in ("trial", "pending"))):
            raise ValueError("Invalid update state")
        return state

    def save(self, state):
        durable_file(self.index, json.dumps(state).encode())
        for path in self.folder.glob("*.ms43"):
            if is_ref(path.stem) and path.stem not in state.values():
                path.unlink(missing_ok=True)

    def load(self, key):
        if key == "factory":
            return "factory", {}
        path = self.path(key)
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_SIZE:
            raise ValueError("Missing or incorrect release file")
        blob = path.read_bytes()
        if hashlib.sha256(blob).hexdigest() != key:
            raise ValueError("Stored update hash mismatch")
        return unpack(blob, self.public, self.abi)

    def stage(self, blob):
        state = self.read()
        if state["trial"]:
            raise ValueError("Confirm the trial or reboot to discard it before staging another release")
        unpack(blob, self.public, self.abi)
        key = hashlib.sha256(blob).hexdigest()
        if shutil.disk_usage(self.folder).free < RESERVE + len(blob) + (1 << 20):
            raise ValueError("Insufficient space to preserve recording reserve")
        durable_file(self.path(key), blob)
        self.load(key)
        state["pending"] = key if key != state["active"] else None
        self.save(state)
        return key

    def cancel(self):
        state = self.read()
        if state["trial"]:
            raise ValueError("Reboot the Pi to discard the current trial")
        state["pending"] = None
        self.save(state)

    def rollback(self):
        state = self.read()
        if state["trial"]:
            raise ValueError("An unconfirmed trial already reverts at the next boot")
        self.load(state["previous"])
        state["pending"] = state["previous"] if state["active"] != state["previous"] else None
        self.save(state)

    def confirm(self, boot_id):
        state = self.read()
        if not state["trial"] or state["boot"] != boot_id:
            raise ValueError("No current trial to confirm")
        self.load(state["trial"])
        state.update(previous=state["active"], active=state["trial"], trial=None, boot=None)
        self.save(state)

    def boot(self, boot_id, apply):
        state = self.read()
        if state["trial"] and state["boot"] != boot_id:
            print("Discarding an unconfirmed trial", flush=True)
            state.update(trial=None, boot=None)
            self.save(state)
        if state["pending"]:
            # Record the attempt before executing any new code. Power loss or a
            # boot failure leaves the last confirmed release selected next time.
            state.update(trial=state["pending"], pending=None, boot=boot_id)
            self.save(state)
        while True:
            ref = state["trial"] or state["active"]
            try:
                version, files = self.load(ref)
                if files:
                    apply(files)
                return {"version": version, "trial": bool(state["trial"])}
            except Exception as exc:
                print("Update unavailable, reverting:", type(exc).__name__, flush=True)
                if state["trial"]:
                    state.update(trial=None, boot=None)
                elif ref != "factory":
                    state.update(active=state["previous"] if ref != state["previous"] else "factory",
                                 previous="factory")
                else:
                    raise
                self.save(state)


def apply_boot(files):
    if sp.check_output(["findmnt", "-rn", "-o", "FSTYPE", "/"]).strip() != b"overlay":
        raise ValueError("The RAM overlay is required")
    def reload_units():
        sp.run(["systemctl", "daemon-reload"], check=True, timeout=40)
        sp.run(["systemctl", "--no-block", "start", "ms43-board.service"], check=True, timeout=10)

    # Older images started an SSH instance per connection and retained failed
    # instances after a disconnect. Keep SSH access independent of the bundle.
    if not Path("/media/root-ro/etc/systemd/system/ms43-board.service").exists():
        drop = Path("/run/systemd/system/ms43-ssh@.service.d")
        drop.mkdir(parents=True, exist_ok=True)
        durable_file(drop / "collect.conf", b"[Unit]\nCollectMode=inactive-or-failed\n", 0o644)
    replace_files(Path("/"), files, reload_units)


def incoming(token, digest):
    if not re.fullmatch("[a-f0-9]{32}", token) or not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("Invalid upload reference")
    path = BASE / "admin" / (".ms43-upload-" + token)
    if path.parent.resolve() != path.parent:
        raise ValueError("Invalid upload directory")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        st = os.fstat(stream.fileno())
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != pwd.getpwnam("ms43pi").pw_uid
                or st.st_nlink != 1 or st.st_size > MAX_SIZE):
            raise ValueError("Invalid upload file")
        blob = stream.read(MAX_SIZE + 1)
    path.unlink()
    if hashlib.sha256(blob).hexdigest() != digest:
        raise ValueError("Transfer hash mismatch")
    return blob


def ensure_idle():
    if any((Path("/run/ms43") / name).exists() for name in ("desktop.sock", "desktop.ready")):
        raise ValueError("Close the desktop application on the Pi first")
    user = pwd.getpwnam("ms43").pw_uid
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid != user:
                continue
            if proc.joinpath("comm").read_text().strip() in ("qemu-x86_64", "Xtigervnc"):
                raise ValueError("Desktop is still starting or closing")
            for entry in (proc / "fd").iterdir():
                path = os.readlink(entry)
                if path.startswith(("/var/lib/ms43/logs/", "/var/lib/ms43/incoming/")):
                    raise ValueError("Finish the recording or file transfer before rebooting")
        except (FileNotFoundError, ProcessLookupError):
            continue


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("boot", "stage", "confirm", "rollback", "cancel", "status",
                                           "reboot", "restart-if-idle"))
    parser.add_argument("transfer", nargs="*")
    args = parser.parse_args()
    os.umask(0o077)
    if os.geteuid() or not BASE.is_mount() or not Path("/boot/firmware").is_mount():
        raise ValueError("Run as administrator on an installed MS43 Pi")
    if args.action == "restart-if-idle":
        # Give the SSH client time to receive its exit status. Recheck all
        # activity below after the delay and while holding the update lock.
        time.sleep(4)
    directory = BASE / "updates"
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.resolve() != directory or directory.stat().st_uid or directory.stat().st_mode & 0o077:
        raise ValueError("Unsafe update directory")
    lock = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    abi = hashlib.sha256((Path("/") / DEPS).read_bytes()).hexdigest()
    slots = Releases(directory, bytes.fromhex(PUBLIC), abi)
    boot_id = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    if args.action == "boot":
        if MARKER.exists():
            raise ValueError("Updates are loaded only once per boot")
        marker = slots.boot(boot_id, apply_boot)
        durable_file(MARKER, json.dumps(marker).encode(), 0o644)
        print("MS43 software", marker["version"], "trial" if marker["trial"] else "active")
        return
    if args.action == "stage":
        if len(args.transfer) != 2:
            raise ValueError("Missing upload reference")
        slots.stage(incoming(*args.transfer))
    elif args.action == "cancel":
        slots.cancel()
    elif args.action == "rollback":
        slots.rollback()
    elif args.action == "confirm":
        marker = json.loads(MARKER.read_text())
        trial = slots.read()["trial"]
        if not trial or not marker["trial"] or marker["version"] != slots.load(trial)[0]:
            raise ValueError("The trial is not running")
        # is-active succeeds if at least one of the specified interfaces is up.
        for units in (["ms43"], ["ms43-login"], ["ms43-ssh.socket", "ms43-wifi-ssh.socket"]):
            sp.run(["systemctl", "is-active", "--quiet", *units], check=True, timeout=5)
        slots.confirm(boot_id)
        durable_file(MARKER, json.dumps(dict(marker, trial=False)).encode(), 0o644)
    elif args.action == "reboot":
        ensure_idle()
        sp.run(["systemd-run", "--quiet", "--collect", "--service-type=exec", "--unit=ms43-update-restart",
                "/usr/bin/python3", "-I", "-B", "/boot/firmware/MS43UP.PY", "restart-if-idle"], check=True)
        print("Restart requested. The Pi will check again that it is idle before restarting.")
        return
    elif args.action == "restart-if-idle":
        ensure_idle()
        sp.run(["systemctl", "--no-block", "reboot"], check=True)
        return
    state = slots.read()
    def version(ref):
        return slots.load(ref)[0] if ref else "-"
    for key in ("active", "previous", "pending", "trial"):
        print(key.capitalize(), version(state[key]))
    if state["pending"]:
        print("Restart when idle, verify the trial and confirm it before the following restart.")
    if state["trial"]:
        print("This trial will revert on restart unless confirmed.")


if __name__ == "__main__":
    try:
        main()
    except InvalidSignature:
        sys.exit("Rejected update. The signature does not match this image.")
    except (OSError, ValueError, KeyError, sp.SubprocessError, zipfile.BadZipFile) as exc:
        sys.exit("MS43 update failed: " + str(exc))
