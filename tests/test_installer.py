"""Always use fixture inventories and a fake process for destructive operations."""
from contextlib import redirect_stdout
import hashlib
import io
import json
import lzma
import re
from pathlib import Path
import shutil
import struct
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "installer"))
import install
import seed

MIB = 1024 * 1024


class InstallerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux shell launcher")
    def test_launcher_preserves_relative_paths_and_leaves_kit_clean(self):
        root = self.work / "extracted kit"
        script = root / "install-ms43pi.sh"
        installer = root / "installer"
        installer.mkdir(parents=True)
        shutil.copyfile(Path(install.ROOT) / script.name, script)
        (installer / "dependency.py").write_text("value = 7\n")
        (installer / "install.py").write_text(
            "import sys, pathlib\n"
            "sys.path.insert(0, str(pathlib.Path(__file__).parent))\n"
            "import dependency\n"
            "assert sys.flags.isolated and dependency.value == 7\n"
            "assert sys.argv[1:] == ['--flasher-deb', 'my package.deb']\n"
            "assert pathlib.Path(sys.argv[2]).read_bytes() == b'fixture'\n")
        (self.work / "my package.deb").write_bytes(b"fixture")
        sp.run(["sh", script, "--flasher-deb", "my package.deb"], cwd=self.work, check=True)
        self.assertFalse((installer / "__pycache__").exists())

    def test_linux_excludes_internal_busy_readonly_unidentified_and_virtual(self):
        safe = dict(path="/dev/sdz", model="SD-Card", type="disk", ro=False, rm=True, size=2000000000,
                    tran="usb", mountpoints=[None], **{"maj:min": "8:48", "disk-seq": 17})
        no = [dict(safe, **edit) for edit in [
            {"path": "/dev/nvme0n1"}, {"path": "/dev/mapper/test"}, {"tran": "sata"}, {"ro": True},
            {"rm": False}, {"rm": None}, {"type": "part"}, {"disk-seq": None}, {"mountpoints": ["/"]},
            {"children": [dict(type="part", ro=False, mountpoints=["/mnt/card"])]},
            {"children": [dict(type="crypt", ro=False, mountpoints=[])]}]]
        cards = list(install.linux_candidates(dict(blockdevices=no + [safe])))
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0].path, "/dev/sdz")
        self.assertNotEqual(cards, list(install.linux_candidates(dict(blockdevices=[dict(safe, **{"disk-seq": 18})]))))
        with patch.object(install.sys, "platform", "linux"), patch.object(install.sp, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = json.dumps({"blockdevices": [safe, dict(safe, size=0)]}).encode()
            self.assertEqual(install.drives(2_000_000_000), cards)
            self.assertEqual(install.drives(2_000_000_001), [])

    def test_windows_excludes_os_and_fixed_media(self):
        safe = dict(number=7, name="SD-Card", size=2_000_000_000, removable=True, bus="USB", fingerprint="slot42",
                    system=False, boot=False, readonly=False, offline=False)
        no = [dict(safe, **{k: True}) for k in ("system", "boot", "readonly", "offline")]
        no += [dict(safe, **edits) for edits in [dict(bus="NVMe"), dict(number=-1), dict(number=True),
                                                 dict(removable=False), dict(fingerprint="| |")]]
        card, = install.windows_candidates([*no, safe])
        self.assertEqual(card.path, r"\\.\PhysicalDrive7")
        self.assertEqual(card.size, 2_000_000_000)

    def test_linux_reports_why_a_removable_card_is_missing(self):
        card = dict(path="/dev/sdz", model="Reader", type="disk", ro=False, rm=True, size=7_948_206_080,
                    tran="usb", mountpoints=[None], **{"disk-seq": 17})
        with patch.object(install.sys, "platform", "linux"), patch.object(install.sp, "run") as run:
            run.return_value.returncode = 0
            for change, expected in [
                (dict(ro=True, size=125_829_120_000), "write-protected"),
                (dict(size=0, ro=True), "zero bytes"),
                (dict(size=1604*MIB-1), "too small"),
                (dict(children=[dict(type="part", ro=False, mountpoints=["/media/card"])]), "mounted"),
                (dict(children=[dict(type="crypt", ro=False, mountpoints=[])]), "in use"),
            ]:
                with self.subTest(change=change):
                    run.return_value.stdout = json.dumps({"blockdevices": [
                        dict(card, rm=False, path="/dev/sda", ro=True), dict(card, **change)
                    ]}).encode()
                    notes = set()
                    self.assertEqual(install.drives(1604*MIB, notes), [])
                    self.assertEqual(len(notes), 1)
                    self.assertIn(expected, notes.pop().lower())
                    self.assertIn("--all", run.call_args.args[0])

    def test_windows_reports_only_removable_media_and_preserves_choice(self):
        card = dict(number=7, name="SD-Card", size=2_000_000_000, removable=True, bus="USB", fingerprint="slot42",
                    system=False, boot=False, readonly=False, offline=False)
        disks = [dict(card, number=0, system=True, readonly=True), dict(card, number=1, removable=False, size=0),
                 dict(card, number=2, size=1_000_000_000), card]
        with patch.object(install.sys, "platform", "win32"), patch.object(install.sp, "check_output") as run:
            run.return_value = json.dumps(disks).encode()
            notes = set()
            self.assertEqual(install.drives(1604*MIB, notes), list(install.windows_candidates([card])))
            self.assertEqual(len(notes), 1)
            self.assertIn("too small", notes.pop().lower())
            run.return_value = json.dumps([dict(card, readonly=True), dict(card, size=0)]).encode()
            self.assertEqual(install.drives(1604*MIB, notes), [])
            self.assertEqual(len(notes), 2)
            self.assertIn("write-protected", " ".join(notes).lower())
            self.assertIn("zero bytes", " ".join(notes).lower())

    def test_list_explains_write_lock_without_selecting_media(self):
        card = dict(path="/dev/sdz", model="Reader", type="disk", ro=True, rm=True, size=125_829_120_000,
                    tran="usb", mountpoints=[None], **{"disk-seq": 19})
        (self.work / "image.json").write_text(json.dumps({"size": 1604*MIB}))
        output = io.StringIO()
        with patch.object(install.sys, "platform", "linux"), patch.object(install.sys, "argv", ["install", "--list"]), \
                patch.object(install, "ROOT", self.work), patch.object(install.sp, "run") as run, \
                patch.object(install, "write") as write, patch.object(install, "package_for") as package, \
                redirect_stdout(output):
            run.return_value.returncode = 0
            run.return_value.stdout = json.dumps({"blockdevices": [card]}).encode()
            install.main()
            write.assert_not_called()
            package.assert_not_called()
        message = output.getvalue().lower()
        self.assertIn("write-protected", message)
        self.assertIn("smallest sd-card image: 1,682 mb (1,604 mib)", message)
        self.assertNotIn("unmount", message)
        self.assertNotIn("/dev/sdz", message)

    def test_capacity_limits_and_interactive_selection(self):
        def choose(value, answer=""):
            return install.choose_size(value, 1556*MIB, 1968*MIB+99, lambda _: answer)
        with redirect_stdout(io.StringIO()):
            self.assertIsNone(choose(None))
            self.assertEqual(choose(None, " 1792 "), 1792)
        self.assertEqual(choose("min"), 1556)
        self.assertIsNone(choose("auto"))
        self.assertEqual(choose("1968"), 1968)
        for value in ("1555", "1969", "2G", "-1", "0", "nan", "0.5"):
            self.assertRaises(ValueError, choose, value)
        self.assertRaises(ValueError, install.choose_size, "auto", 42, 0)

    def test_find_windows_imager_outside_path(self):
        folders = {"ProgramFiles": str(self.work / "Program Files"),
                   "ProgramFiles(x86)": str(self.work / "Program Files (x86)"),
                   "ProgramW6432": str(self.work / "Native apps")}
        with patch.object(install.sys, "platform", "win32"), patch.dict(install.os.environ, folders), \
                patch.object(install.shutil, "which", return_value=None):
            with self.assertRaisesRegex(ValueError, "--imager"):
                install.imager(None)
            for root in folders.values():
                for folder in ("Raspberry Pi Ltd/Imager", "Raspberry Pi Imager"):
                    with self.subTest(root=root, folder=folder):
                        exe = Path(root) / folder / "rpi-imager.exe"
                        exe.parent.mkdir(parents=True)
                        exe.touch()
                        self.assertEqual(install.imager(None), [str(exe.resolve()), "--cli"])
                        exe.unlink()

    @patch.object(install.sys, "platform", "linux")
    @patch.object(install.os, "geteuid", return_value=1000)
    def test_confirmation_revalidation_and_imager_verify(self, uid):
        path = self.work / "fixture.img"
        path.write_bytes(b"fixture")
        sha = install.sha(path)
        disk = install.Drive("/dev/sdz", "TEST ONLY", 2*MIB, "original")
        swap = install.Drive(disk.path, disk.model, disk.size, "changed")
        execute = Mock()

        def run(answer, inventory):
            execute.reset_mock()
            with redirect_stdout(io.StringIO()):
                install.write(["test-imager", "--cli"], disk, path, sha, lambda _: answer,
                              lambda size: inventory, execute)

        for reply in ("", "yes", "ERASE", "ERASE /dev/sdz "):
            self.assertRaises(ValueError, run, reply, [disk])
            execute.assert_not_called()
        for inventory in ([], [swap]):
            self.assertRaisesRegex(ValueError, "changed", run, "ERASE /dev/sdz", inventory)
            execute.assert_called_once_with(["sudo", "-v"], check=True)
        run("ERASE /dev/sdz", [disk])
        self.assertEqual(execute.call_count, 2)
        execute.assert_called_with(["sudo", "--", "test-imager", "--cli", "--sha256", sha, str(path), disk.path],
                                   check=True)
        path.write_bytes(b"different")
        self.assertRaisesRegex(ValueError, "changed", run, "ERASE /dev/sdz", [disk])
        execute.assert_called_once_with(["sudo", "-v"], check=True)
        path.unlink()
        path.symlink_to(__file__)
        self.assertRaises(ValueError, run, "ERASE /dev/sdz", [disk])
        execute.assert_not_called()

    def test_refuse_corrupt_archive_length_or_uncompressed_hash(self):
        data = b"fixture"
        archive = self.work / "card.img.xz"
        archive.write_bytes(lzma.compress(data))
        manifest = dict(size=len(data), sha256=install.sha(archive), rawSha256=hashlib.sha256(data).hexdigest())
        for i, changes in enumerate([dict(size=3), dict(size=10), dict(sha256="0"*64), dict(rawSha256="0"*64)]):
            with self.assertRaisesRegex(ValueError, "integrity|length"):
                install.prepare(archive, {**manifest, **changes}, self.work / str(i), seed.generate(), b"")

    def test_unique_seeds_and_pinned_flasher(self):
        first, second = seed.generate(), seed.generate()
        for k in ("machine", "code", "name"):
            self.assertNotEqual(first[k], second[k])
        result, package = seed.unpack(io.BytesIO(seed.encode(first, b"")))
        self.assertEqual(package, b"")
        self.assertEqual(result["code"], first["code"])
        self.assertRaises(ValueError, seed.encode, first, b"untrusted")
        self.assertRaises(ValueError, seed.unpack, io.BytesIO(seed.encode({**second, "machine": "bad"}, b"")))

    @unittest.skipUnless(shutil.which("zbarimg"), "zbarimg required to decode QR")
    def test_scan_actual_terminal_qr(self):
        pair = seed.generate()
        out = io.StringIO()
        with redirect_stdout(out):
            install.pairing_screen(pair, False)
        lines = [line for line in out.getvalue().splitlines() if line.startswith("\x1b[")]
        rows = [bytes(0 if col == "40" else 255 for col in re.findall(r"\x1b\[(40|107)m", row)
                     for _ in range(6)) for row in lines]
        n = len(rows)*6
        pixels = b"".join(row*6 for row in rows)
        self.assertEqual(len(pixels), n*n)
        qr = self.work / "qr.pgm"
        qr.write_bytes(f"P5\n{n} {n}\n255\n".encode() + pixels)
        decoded = sp.check_output(["zbarimg", "-q", "--raw", "--nodbus", qr], stderr=sp.PIPE).decode().strip()
        self.assertTrue(decoded == "MS43PI1|" + pair["name"] + "|" + pair["code"].upper())

    @unittest.skipUnless(Path("out/ms43pi.img").is_file(), "Build the blank Pi image for layout tests")
    def test_actual_fat_identity_and_partition_boundaries(self):
        source = Path("out/ms43pi.img")
        minimum = source.stat().st_size // MIB
        for size in (None, minimum, minimum + 211):
            target = self.work / "test.img"
            sp.run(["cp", "--reflink=auto", source, target], check=True)
            with target.open("r+b") as disk:
                origin = disk.read(512)
                pair = seed.generate()
                boot = seed.BootVolume(disk)
                boot.provision(pair, b"")
                self.assertRaises(ValueError, boot.provision, seed.generate(), b"")
                self.assertRaises(ValueError, seed.set_capacity, disk, minimum-1)
                seed.set_capacity(disk, size)
                disk.seek(0)
                final = disk.read(512)
                self.assertEqual(origin[:490], final[:490])
                self.assertEqual(origin[494:], final[494:])
                first, count = struct.unpack_from("<II", final, 486)
                self.assertEqual((first + count)*512, (size or minimum)*MIB)
                self.assertEqual(target.stat().st_size, (size or minimum)*MIB)
                cmd = boot.read(b"CMDLINE TXT")
                self.assertIn(b"ms43.grow=1" if size is None else b"ms43.grow=0", cmd)
                self.assertTrue(pair["machine"].encode() in cmd)
                data, _ = seed.unpack(io.BytesIO(boot.read(b"MS43    DAT")))
                self.assertTrue(data["code"] == pair["code"])
            target.unlink()
