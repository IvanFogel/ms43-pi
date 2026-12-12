import base64
import csv
import hashlib
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ms43pi.storage import CHUNK, IDS, Library, Recorder, Transfer, duration


class StorageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = Library(tmp.name)
        self.transfer = Transfer(self.lib)
        self.addCleanup(self.transfer.cancel)

    def test_channels_and_elapsed_when_phone_sets_clock(self):
        self.assertEqual(len(set(IDS)), 96)
        now = [40_000_000_000]
        r = Recorder(self.lib, clock=lambda: now[0])
        r.accept(dict.fromkeys(IDS, 1.25))
        self.assertTrue(r.state()["recording"])
        now[0] += 1_234_000_000
        r.synced = True
        r.accept({"N": 900, "VB": math.inf, "unknown": 2})
        self.assertEqual(r.state()["values"], {"N": 900})
        now[0] += 4_000_000_000
        self.assertFalse(r.state()["recording"])
        r.close()
        drive = self.lib.items("logs")["items"][0]
        self.assertEqual(drive["duration"], 1234)
        path = self.lib.path("logs", drive["name"])
        with path.open() as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual((rows[0]["clock_synced"], rows[1]["clock_synced"]), ("0", "1"))
        self.assertEqual(len(rows[0]), 100)
        self.assertEqual(rows[1]["VB"], "")
        with path.open("ab") as stream:
            stream.write(b"54321,incomplete")
        self.assertEqual(duration(path), 1234)

    def test_reserve_does_not_remove_existing_logs(self):
        drive = self.lib.path("logs", "old.csv")
        drive.write_bytes(b"intact")
        r = Recorder(self.lib)
        with patch("ms43pi.storage.storage", return_value={"full": True, "free": 1}):
            r.accept({"N": 2500})
            self.assertTrue(r.state()["logError"])
            self.assertEqual(r.state()["values"], {"N": 2500})
            self.assertRaises(ValueError, self.upload, "a.xdf", b"x")
        self.assertEqual(drive.read_bytes(), b"intact")
        self.assertEqual(len(self.lib.items("logs")["items"]), 1)

    def upload(self, name, data, digest=None):
        t = self.transfer
        t.begin_upload(name, len(data), digest or hashlib.sha256(data).hexdigest())
        for i in range(0, len(data), CHUNK):
            t.append(i, base64.b64encode(data[i:i+CHUNK]).decode())
        return t.commit()

    def download(self, area, name, size):
        t = self.transfer
        self.assertEqual(t.begin_download(area, name)["size"], size)
        out = bytearray()
        while True:
            result = t.read(len(out))
            out.extend(base64.b64decode(result["data"]))
            if result["sha256"]:
                self.assertEqual(hashlib.sha256(out).hexdigest(), result["sha256"])
                return out

    def test_roundtrip_supported_files_and_saved_reads(self):
        for name, data in [("A.BIN", bytes(range(256))*256), ("B.bin", b"B"*524288),
                           ("Map file.xdf", b"x"*70293)]:
            self.upload(name, data)
            self.assertEqual(data, self.download("files", name, len(data)))
            self.assertRaises(ValueError, self.upload, name, data)
        for area, name in [("logs", "run.csv"), ("reads", "read.bin")]:
            self.lib.path(area, name).write_bytes(b"data" * 17000)
            self.assertEqual(b"data" * 17000, self.download(area, name, 68000))

    def test_partial_and_invalid_upload(self):
        t = self.transfer
        t.begin_upload("map.xdf", 4, "0"*64)
        self.assertRaises(ValueError, t.append, 1, "eA==")
        t.append(0, "eA==")
        t.cancel()
        self.assertFalse(list(self.lib.spool.iterdir()))
        self.assertRaises(ValueError, self.upload, "map.xdf", b"test", "f"*64)
        self.assertRaises(ValueError, self.upload, "short.bin", b"bad")
        self.assertFalse(self.lib.items("files")["items"])

    def test_licence_is_staged_and_never_downloadable(self):
        self.upload("licence.lic", b"deliberately invalid")
        self.assertTrue((self.lib.dirs["licence"] / "candidate.lic").exists())
        self.assertRaises(ValueError, self.transfer.begin_download, "licence", "candidate.lic")
        self.assertFalse(self.lib.items("files")["items"])

    def test_reject_paths_links_and_unsafe_names(self):
        for name in ("../escape.xdf", "a/b.bin", "/tmp/b.xdf", "a\\b.xdf", ".hidden.bin", "bad\n.xdf", "test.sh"):
            self.assertRaises(ValueError, self.upload, name, b"x")
        self.lib.path("files", "file.xdf").symlink_to("/etc/hosts")
        self.assertRaises(ValueError, self.transfer.begin_download, "files", "file.xdf")
        self.assertFalse(self.lib.items("files")["items"])

    def test_active_drive_snapshot_is_fixed(self):
        path = self.lib.path("logs", "active.csv")
        path.write_bytes(b"one\n")
        self.transfer.begin_download("logs", path.name)
        with path.open("ab") as f:
            f.write(b"two\n")
        self.assertEqual(base64.b64decode(self.transfer.read(0)["data"]), b"one\n")
