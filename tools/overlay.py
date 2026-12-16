#!/usr/bin/env python3
"""Generate the Tuner byte maps from raph559's MS43X001_CUSTOM firmware 0.4 table."""
# SPDX-License-Identifier: GPL-3.0-only
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
REV = "be10ec0755182f1d81e9765910aff7bb0c165f19"
TABLE = "logger/overlay_byte_maps.inc"
TABLE_SHA256 = "b5a0d5f03fbe55309385370fe8c988b24a38000325fbc11530c54ca8c1e0a262"
SOURCES = ("tools/overlay.py", TABLE)
NAME = "ms43pi_overlay.json"
ROW = re.compile(r"\s*DW\s+([0-9A-F]+)h,\s*([0-9A-F]+)h,\s*(\d+),\s*0\s*;\s*(\d+) (\w+)")


def parse_table(text):
    """Only the 124 unflagged byte maps belong here. Tuner defines the other IDs in C#."""
    _, marker, body = text.partition("\ntables:\n")
    rows = body.splitlines()
    if not marker or len(rows) != 124:
        raise ValueError("Expected the firmware 0.4 table of 124 byte maps")
    maps = []
    for index, line in enumerate(rows):
        match = ROW.fullmatch(line)
        if not match or int(match[4]) != index:
            raise ValueError(f"Invalid firmware 0.4 byte map at index {index}")
        page, offset, size = int(match[1], 16), int(match[2], 16), int(match[3])
        # The C167 table stores a 16 KiB page number and a byte offset within it.
        address = (page << 14) + offset
        if offset >= 0x4000 or not 0x70000 <= address < address + size <= 0x80000:
            raise ValueError(f"Byte map {index} outside the calibration area")
        maps.append(dict(id=index, name=match[5], bytes=size, address=address))
    return maps


def generate(path=ROOT / TABLE):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != TABLE_SHA256:
        raise ValueError("Unexpected firmware 0.4 table digest")
    return (json.dumps(parse_table(data.decode("ascii")), indent=2) + "\n").encode("ascii")


def check_core(data):
    """The .NET build embeds these resources verbatim, with UTF-8 manifest names."""
    resource = f"MS43Logger.Core.Definitions.{NAME}".encode()
    if (data.count(resource) != 1 or data.count(generate()) != 1
            or b"live_overlay_v4_catalog.json" in data or b"live_overlay_byte_maps.json" in data):
        raise ValueError("Unexpected embedded overlay catalogue. Rebuild with tools/tuner.py.")


if __name__ == "__main__":
    sys.stdout.buffer.write(generate())
