"""Append-only drives and bounded, hash-checked Bluetooth transfers."""
import base64
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import tempfile
import threading
import time

CHANNELS = json.loads(Path(__file__).with_name("channels.json").read_text())
IDS = tuple(row["id"] for row in CHANNELS)
RESERVE = 64 << 20
CHUNK = 24576
LIMITS = {".bin": 512 << 10, ".xdf": 32 << 20, ".lic": 512 << 10}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_. ()-]{0,179}\Z")
AREAS = {"logs": {".csv"}, "files": {".bin", ".xdf"}, "reads": {".bin", ".xdf"}}


def sync_dir(folder):
    fd = os.open(folder, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_json(path, value):
    fd, pending = tempfile.mkstemp(dir=path.parent, prefix=".json-")
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(value, stream, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(pending, path)
        sync_dir(path.parent)
    finally:
        Path(pending).unlink(missing_ok=True)


def storage(folder):
    usage = shutil.disk_usage(folder)
    return dict(free=usage.free, total=usage.total,
                warning=usage.free < max(96 << 20, usage.total // 10),
                full=usage.free < RESERVE)


def duration(path):
    """Use only the last complete monotonic row, including after a power cut."""
    with open_regular(path) as source:
        size = os.fstat(source.fileno()).st_size
        source.seek(max(0, size - 65536))
        for line in reversed(source.read(65536).split(b"\n")[:-1]):
            fields = line.split(b",", 2)
            if len(fields) == 3 and fields[0].isdigit():
                return int(fields[0])
    return 0


def open_regular(path):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise ValueError("Not a regular file")
    return os.fdopen(fd, "rb")


class Library:
    def __init__(self, base):
        self.base = Path(base)
        self.dirs = {"logs": self.base / "logs", "files": self.base / "home/Files",
                     "reads": self.base / "home/Reads", "licence": self.base / "home/Activation"}
        self.spool = self.base / "incoming"
        for folder in (*self.dirs.values(), self.spool):
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.check_folder(folder)

    def check_folder(self, folder):
        if folder.resolve() != folder.absolute():
            raise ValueError("A storage directory is a symbolic link")

    def path(self, area, name):
        if (area not in AREAS or not NAME.fullmatch(name) or ".." in name
                or Path(name).suffix.lower() not in AREAS[area]):
            raise ValueError("Unsupported file or folder")
        self.check_folder(self.dirs[area])
        path = self.dirs[area] / name
        if path.is_symlink():
            raise ValueError("Symbolic links are not allowed")
        return path

    def items(self, area, offset=0):
        if area not in AREAS or type(offset) is not int or offset < 0:
            raise ValueError("Invalid listing")
        folder = self.dirs[area]
        self.check_folder(folder)
        files = []
        for entry in folder.iterdir():
            try:
                path = self.path(area, entry.name)
                st = path.lstat()
                if stat.S_ISREG(st.st_mode):
                    files.append((st.st_mtime_ns, path, st.st_size))
            except (OSError, ValueError):
                continue
        files.sort(reverse=True)
        page = []
        for modified, path, size in files[offset:offset+50]:
            try:
                page.append(dict(name=path.name, area=area, size=size, modified=modified // 1000000,
                                 duration=duration(path) if area == "logs" else None))
            except OSError:
                continue
        return dict(items=page, next=offset+50 if offset+50 < len(files) else None)


class Transfer:
    """One bounded transfer per authenticated connection. No partials become visible."""
    def __init__(self, library):
        self.library = library
        self.stream = self.pending = self.destination = None
        self.length = 0

    def cancel(self):
        try:
            if self.stream:
                self.stream.close()
        finally:
            self.stream = None
            if self.pending:
                self.pending.unlink(missing_ok=True)
                self.pending = None
        return {}

    def begin_upload(self, name, size, sha256):
        self.cancel()
        ext = Path(name).suffix.lower()
        if (ext not in LIMITS or type(size) is not int or size < 1 or size > LIMITS[ext]
                or not re.fullmatch("[0-9a-f]{64}", sha256) or not NAME.fullmatch(name) or ".." in name):
            raise ValueError("Unsupported upload or digest")
        if ext == ".bin" and size not in (65536, 524288):
            raise ValueError("Choose a 64 KiB or 512 KiB MS43 BIN")
        if size + RESERVE > storage(self.library.base)["free"]:
            raise ValueError("Insufficient storage")
        if ext == ".lic":
            self.destination = self.library.dirs["licence"] / "candidate.lic"
            self.library.check_folder(self.destination.parent)
        else:
            self.destination = self.library.path("files", name)
            if self.destination.exists():
                raise ValueError("File already exists. Choose a new name.")
        self.library.check_folder(self.library.spool)
        fd, tmp = tempfile.mkstemp(dir=self.library.spool, prefix=".upload-")
        self.pending = Path(tmp)
        self.stream = os.fdopen(fd, "wb")
        self.length, self.expected, self.hash = size, sha256, hashlib.sha256()
        return dict(chunk=CHUNK)

    def append(self, offset, data):
        if not self.stream or not self.pending or self.stream.tell() != offset:
            raise ValueError("Unexpected upload offset")
        buf = base64.b64decode(data, validate=True)
        if not 0 < len(buf) <= CHUNK or offset + len(buf) > self.length:
            raise ValueError("Invalid upload chunk")
        self.stream.write(buf)
        self.hash.update(buf)
        return dict(offset=self.stream.tell())

    def commit(self):
        if not self.stream or not self.pending:
            raise ValueError("Start an upload first")
        try:
            if self.stream.tell() != self.length or self.hash.hexdigest() != self.expected:
                raise ValueError("Length or SHA-256 mismatch")
            self.stream.flush()
            os.fsync(self.stream.fileno())
            self.stream.close()
            self.library.check_folder(self.destination.parent)
            if self.destination.suffix == ".lic":
                # Staging only. The official application owns the accepted licence.
                os.replace(self.pending, self.destination)
            else:
                os.link(self.pending, self.destination)
            sync_dir(self.destination.parent)
            return dict(name=self.destination.name, sha256=self.expected)
        finally:
            self.cancel()

    def begin_download(self, area, name):
        self.cancel()
        self.stream = open_regular(self.library.path(area, name))
        self.length = os.fstat(self.stream.fileno()).st_size
        self.hash = hashlib.sha256()
        return dict(size=self.length)

    def read(self, offset):
        if self.pending or not self.stream or self.stream.tell() != offset:
            raise ValueError("Unexpected download offset")
        data = self.stream.read(min(CHUNK, self.length - offset))
        if not data and offset != self.length:
            raise ValueError("Source file changed")
        self.hash.update(data)
        done = self.stream.tell() == self.length
        result = dict(data=base64.b64encode(data).decode("ascii"), offset=self.stream.tell(),
                      sha256=self.hash.hexdigest() if done else None)
        if done:
            self.cancel()
        return result


class Recorder:
    """Samples are timestamped before Bluetooth handling. Wall-clock jumps cannot change elapsed_ms."""
    def __init__(self, library, clock=time.monotonic_ns):
        self.library, self.clock = library, clock
        self.lock = threading.RLock()
        self.file = self.last = self.error = None
        self.values = {}
        self.synced = False
        self.sequence = 0
        self.retry = 0

    def accept(self, values):
        with self.lock:
            now = self.clock()
            self.values = {k: v for k, v in values.items()
                           if k in IDS and type(v) in (float, int) and math.isfinite(v)}
            if not self.values:
                return
            if self.file and self.last is not None and now - self.last > 10_000_000_000:
                self.close()
            self.last = now
            self.sequence += 1
            if now < self.retry:
                return
            try:
                utc = datetime.now(timezone.utc)
                if self.file is None:
                    if storage(self.library.base)["full"]:
                        raise OSError("Reserved storage reached")
                    path = self.library.path("logs", "ms43-" + utc.strftime("%Y%m%d-%H%M%S-")
                                             + secrets.token_hex(5) + ".csv")
                    self.file = path.open("x", encoding="ascii", newline="")
                    self.writer = csv.writer(self.file, lineterminator="\n")
                    self.writer.writerow(("elapsed_ms", "timestamp_utc", "clock_synced", "sample_index", *IDS))
                    self.start = self.flush = now
                    self.index = 0
                    self.file.flush()
                    sync_dir(path.parent)
                self.writer.writerow(((now - self.start) // 1_000_000, utc.isoformat(timespec="milliseconds"),
                                      int(self.synced), self.index, *(self.values.get(k, "") for k in IDS)))
                self.index += 1
                self.file.flush()
                if now - self.flush >= 1_000_000_000:
                    os.fsync(self.file.fileno())
                    self.flush = now
                    if storage(self.library.base)["full"]:
                        raise OSError("Reserved storage reached")
                self.error = None
            except (OSError, ValueError):
                self.error = "Recording stopped. Check storage."
                self.close()
                self.retry = now + 5_000_000_000

    def state(self):
        with self.lock:
            age = None if self.last is None else (self.clock() - self.last) // 1_000_000
            return dict(age=age, values=self.values, sequence=self.sequence, synced=self.synced,
                        recording=self.file is not None and age is not None and age <= 3000,
                        active=Path(self.file.name).name if self.file else None, logError=self.error)

    def close(self):
        with self.lock:
            stream, self.file = self.file, None
            if stream:
                try:
                    with stream:
                        stream.flush()
                        os.fsync(stream.fileno())
                except OSError:
                    self.error = "Could not sync recorded drive"
