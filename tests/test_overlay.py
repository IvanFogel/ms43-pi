"""Offline tests for the byte maps shared by firmware 0.5 and its predecessors."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tools import overlay


class OverlayTest(unittest.TestCase):
    def test_exact_byte_maps(self):
        data = overlay.generate()
        self.assertIn(overlay.REV, (overlay.ROOT / overlay.TABLE).read_text())
        self.assertEqual(subprocess.check_output([sys.executable, "tools/overlay.py"]), data)
        # Snapshot of the four fields consumed by Tuner, in firmware order.
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         "5c5565f94db2139797274be7db8378cbc9287cd5f5c4e74e0ed9b6604028d585")
        rows = json.loads(data)
        self.assertEqual([row["id"] for row in rows], list(range(124)))
        self.assertEqual(rows[0], dict(id=0, name="ip_iga_ron98_pl__n__maf", bytes=320, address=0x77315))
        self.assertEqual(rows[-1], dict(id=123, name="ip_tqi_ref_mon", bytes=64, address=0x7EDCA))

    def test_rejects_bad_rows_and_incomplete_tables(self):
        data = (overlay.ROOT / overlay.TABLE).read_text()
        for before, after in (("tables:", "missing:"), ("; 1 ", "; 0 "), ("3315h", "4000h"),
                              ("320, 0", "0, 0"), ("320, 0", "320, 4"), ("001Dh", "oops")):
            with self.subTest(change=after), self.assertRaises(ValueError):
                overlay.parse_table(data.replace(before, after, 1))
        with self.assertRaises(ValueError):
            overlay.parse_table(data.rstrip().rsplit("\n", 1)[0])

    def test_pinned_input_and_embedded_resource(self):
        with tempfile.TemporaryDirectory() as folder:
            changed = Path(folder) / "changed.inc"
            changed.write_bytes((overlay.ROOT / overlay.TABLE).read_bytes().replace(b"3315h", b"3316h"))
            with self.assertRaisesRegex(ValueError, "digest"):
                overlay.generate(changed)
        data = overlay.generate()
        name = f"MS43Logger.Core.Definitions.{overlay.NAME}".encode()
        embedded = name + b"\0" + data
        overlay.check_core(embedded)
        for bad in (name, data, embedded + data, embedded + b"live_overlay_v4_catalog.json",
                    embedded + b"live_overlay_byte_maps.json"):
            with self.assertRaises(ValueError):
                overlay.check_core(bad)
