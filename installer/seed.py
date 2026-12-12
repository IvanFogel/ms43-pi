"""Private per-card seed stored on read-only boot FAT, consumed by the Pi at boot."""
import hashlib
import json
from pathlib import Path
import re
import secrets
import struct
import uuid

# All three 1.6.1 Linux downloads contain the same x86-64 executable.
# Pin the correctly labelled download and run it unchanged under user-mode QEMU.
FLASHER_URL = "https://github.com/ms4x-net/ms4x_flasher/releases/download/v1.6.1/ms4x-flasher_1.6.1_amd64.deb"
FLASHER_SHA = "aa43f5ad9323783f625794449676e73b5dabd4a43aee8f8bdefd8e175f854e96"
FLASHER_EXE_SHA = "02a3a95897fd16a33158c0725f5dc97bc484f8c2354a1d2e69420d04920d6d32"
CAPACITY = 36 * 1024 * 1024
HEADER = 4096
PLACEHOLDER = b"systemd.machine_id=" + b"0"*32


def generate():
    return {"name": "MS43Pi-" + secrets.token_hex(4).upper(), "code": secrets.token_hex(16),
            "machine": uuid.uuid4().hex}


def encode(pair, package):
    if package and hashlib.sha256(package).hexdigest() != FLASHER_SHA:
        raise ValueError("Official Flasher package integrity check failed")
    header = json.dumps(dict(pair, version=1, length=len(package))).encode("ascii")
    if len(header) > HEADER or HEADER + len(package) > CAPACITY:
        raise ValueError("Seed exceeds reserved space")
    return header.ljust(HEADER, b"\0") + package


def unpack(source):
    metadata = json.loads(source.read(HEADER).rstrip(b"\0"))
    length = metadata["length"]
    if (metadata.get("version") != 1 or type(length) is not int or not 0 <= length <= CAPACITY-HEADER
            or not re.fullmatch("MS43Pi-[A-F0-9]{8}", metadata["name"])
            or not all(re.fullmatch("[0-9a-f]{32}", metadata[key]) for key in ["code", "machine"])):
        raise ValueError("Invalid card identity")
    package = source.read(length)
    if len(package) != length or (length and hashlib.sha256(package).hexdigest() != FLASHER_SHA):
        raise ValueError("Bad Flasher package")
    return metadata, package


class BootVolume:
    """Patch preallocated FAT32 files in a private regular image, never on a physical drive."""
    def __init__(self, stream):
        self.f = stream
        mbr = self.at(0, 512)
        start, sectors = struct.unpack_from("<II", mbr, 454)
        self.start, self.end = start * 512, (start + sectors) * 512
        boot = self.at(self.start, 512)
        sector_size, spc, reserved, fats = struct.unpack_from("<HBHB", boot, 11)
        fat_sectors, = struct.unpack_from("<I", boot, 36)
        root, = struct.unpack_from("<I", boot, 44)
        if (mbr[510:] != b"\x55\xaa" or mbr[450] != 12 or boot[82:90] != b"FAT32   "
                or sector_size != 512 or spc not in (1, 2, 4, 8, 16, 32, 64, 128)
                or sectors > 1048576 or fat_sectors*4 >= sectors):
            raise ValueError("Unexpected boot volume")
        self.block = spc * 512
        self.fat = self.at(self.start + reserved * 512, fat_sectors * 512)
        self.data = self.start + (reserved + fats * fat_sectors) * 512
        self.files = {}
        for address in self.chain(root):
            buf = self.at(address, self.block)
            for i in range(0, len(buf), 32):
                record = buf[i:i+32]
                if record[0] in (0, 229) or record[11] & 0x18:
                    continue
                hi, = struct.unpack_from("<H", record, 20)
                lo, size = struct.unpack_from("<HI", record, 26)
                self.files[record[:11]] = (hi << 16 | lo, size)

    def at(self, address, count):
        self.f.seek(address)
        data = self.f.read(count)
        if len(data) != count:
            raise ValueError("Truncated image")
        return data

    def chain(self, cluster):
        seen = set()
        while cluster < 0x0ffffff8:
            address = self.data + (cluster-2)*self.block
            if (cluster < 2 or cluster in seen or cluster*4 >= len(self.fat)
                    or address + self.block > self.end):
                raise ValueError("Invalid boot file allocation")
            seen.add(cluster)
            yield address
            cluster = struct.unpack_from("<I", self.fat, cluster*4)[0] & 0x0fffffff

    def regions(self, key):
        first, length = self.files[key]
        regions = []
        for pos in self.chain(first):
            if length <= 0:
                raise ValueError("Unexpected file allocation")
            amount = min(self.block, length)
            if regions and sum(regions[-1]) == pos:
                regions[-1][1] += amount
            else:
                regions.append([pos, amount])
            length -= amount
        if length:
            raise ValueError("Truncated FAT file")
        return regions

    def read(self, key):
        return b"".join(self.at(pos, n) for pos, n in self.regions(key))

    def patch(self, key, data):
        if len(data) != self.files[key][1]:
            raise ValueError("Boot file size mismatch")
        index = 0
        for pos, n in self.regions(key):
            self.f.seek(pos)
            self.f.write(data[index:index+n])
            index += n

    def provision(self, pair, package):
        raw = self.read(b"MS43    DAT")
        cmd = self.read(b"CMDLINE TXT")
        if len(raw) != CAPACITY or raw.strip(b"\0") or cmd.count(PLACEHOLDER) != 1:
            raise ValueError("Image is not a blank MS43 Pi build")
        blob = encode(pair, package).ljust(CAPACITY, b"\0")
        cmd = cmd.replace(PLACEHOLDER, b"systemd.machine_id=" + pair["machine"].encode("ascii"))
        self.patch(b"MS43    DAT", blob)
        self.patch(b"CMDLINE TXT", cmd)
        if self.read(b"MS43    DAT") != blob or self.read(b"CMDLINE TXT") != cmd:
            raise ValueError("Card customization failed verification")


def set_capacity(stream, size_mib):
    """Expand only partition 3 in a new image. A custom boundary persists after boot."""
    stream.seek(0, 2)
    original = stream.tell()
    stream.seek(0)
    mbr = bytearray(stream.read(512))
    start, sectors = struct.unpack_from("<II", mbr, 486)
    if (mbr[510:] != b"\x55\xaa" or mbr[482] != 0x83 or (start+sectors)*512 != original
            or any(mbr[494:510])):
        raise ValueError("Unexpected data partition")
    if size_mib is None:
        return
    if type(size_mib) is not int or not original <= size_mib*1048576 <= 0xffffffff*512:
        raise ValueError("Requested image size outside supported range")
    volume = BootVolume(stream)
    cmd = volume.read(b"CMDLINE TXT")
    if cmd.count(b"ms43.grow=1") != 1:
        raise ValueError("No configurable data volume")
    volume.patch(b"CMDLINE TXT", cmd.replace(b"ms43.grow=1", b"ms43.grow=0"))
    struct.pack_into("<I", mbr, 490, size_mib*2048 - start)
    stream.seek(0)
    stream.write(mbr)
    stream.truncate(size_mib*1048576)
