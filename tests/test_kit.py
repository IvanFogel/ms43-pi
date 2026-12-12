"""Regression cases for reusable images and the host-side fixture verifier."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import kit
import linux_test
from seed import BootVolume, generate, set_capacity

IMAGE = ROOT / "out/ms43pi.img"


class TunerExportTest(unittest.TestCase):
    def test_only_credited_definitions_and_reproducible_overlay(self):
        with tempfile.TemporaryDirectory() as folder:
            tree = Path(folder)
            definitions = tree / "definitions"
            definitions.mkdir()
            for name in kit.DEFINITIONS:
                (definitions / name).touch()
            for name in kit.overlay.SOURCES:
                (tree / name).parent.mkdir(exist_ok=True)
                shutil.copyfile(ROOT / name, tree / name)
            target = definitions / kit.overlay.NAME
            target.write_bytes(kit.overlay.generate())
            kit.check_tuner_export(tree)
            self.assertEqual(sp.check_output([sys.executable, "-I", "tools/overlay.py"], cwd=tree),
                             target.read_bytes())
            for name in ("live_overlay_v4_catalog.json", "live_overlay_byte_maps.json", "extra.adx"):
                with self.subTest(extra=name):
                    (definitions / name).touch()
                    with self.assertRaisesRegex(ValueError, "definitions"):
                        kit.check_tuner_export(tree)
                    (definitions / name).unlink()
            target.write_bytes(b"[]")
            with self.assertRaisesRegex(ValueError, "Stale generated"):
                kit.check_tuner_export(tree)
            target.write_bytes(kit.overlay.generate())
            (tree / kit.overlay.TABLE).write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "Stale overlay source"):
                kit.check_tuner_export(tree)


@unittest.skipUnless(IMAGE.is_file(), "Build the blank image for kit tests")
class KitTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=ROOT / ".build")
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def test_blank_build_and_personalized_media_are_distinct(self):
        partitions = kit.check_blank(IMAGE)
        kit.check_empty_data(IMAGE, partitions[2])
        disk = self.work / "removable.raw"
        sp.run(["cp", "--reflink=auto", IMAGE, disk], check=True)
        with disk.open("r+b") as output:
            BootVolume(output).provision(generate(), b"")
            set_capacity(output, 1792)
        with self.assertRaisesRegex(ValueError, "provisioned"):
            kit.check_blank(disk)

    def test_vm_comparison_preserves_field_order_and_checks_last_byte(self):
        disk = self.work / "removable.raw"
        sp.run(["cp", "--reflink=auto", IMAGE, disk], check=True)
        with disk.open("r+b") as output:
            BootVolume(output).provision(generate(), b"")
            set_capacity(output, 1792)
            output.truncate(2048 << 20)
        with redirect_stdout(io.StringIO()):
            linux_test.verify(self.work, b"")
        with disk.open("r+b") as output:
            output.seek(linux_test.SIZE - 1)
            output.write(b"\xff")
        with self.assertRaisesRegex(ValueError, str(linux_test.SIZE - 1)):
            linux_test.verify(self.work, b"")

    @unittest.skipUnless(shutil.which("magick") and shutil.which("zbarimg"), "Camera fixture tools required")
    def test_virtual_camera_reproduces_terminal_qr(self):
        from link_test import camera_fixture
        pair = generate()
        with redirect_stdout(io.StringIO()):
            camera_fixture(self.work, pair)
        code = sp.check_output(["zbarimg", "--nodbus", "-q", "--raw", self.work / "pairing.png"],
                               stderr=sp.PIPE).decode().strip()
        self.assertTrue(code == "MS43PI1|" + pair["name"] + "|" + pair["code"].upper())
