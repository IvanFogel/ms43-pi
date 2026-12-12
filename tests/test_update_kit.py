"""The portable ZIP inherits the tested release identity without re-signing it."""
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from tools import update_kit as bundle


class PortableKitTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.kit = self.root / "kit"
        self.files = {name: b"mock" for name in bundle.REQUIRED}
        self.files["README.md"] = (b"# MS43 Pi\n\n### Default SSH login\n## Credits and licence\n"
                                   b"## Wired SSH\n## Update the Pi over Ethernet or Wi-Fi\n"
                                   b"Run the updater.\n## Pi supply and radio\n")
        self.files["image.json"] = json.dumps({
            "sourceRevision": "a" * 40, "tunerRevision": "b" * 40, "size": 1,
            "overlayRevision": "c" * 40, "overlayCatalogueSha256": "d" * 64,
            "apkSha256": bundle.digest(b"mock"), "updateSha256": bundle.digest(b"mock")}).encode()
        self.files["ms43pi.img.xz"] = b"excluded"
        self.files["installer/install.py"] = b"excluded"
        for path, data in self.files.items():
            dest = self.kit / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        self.inventory = self.kit / "SHA256SUMS"
        self.inventory.write_text("".join(f"{bundle.digest(v)}  {k}\n" for k, v in self.files.items()))

    def test_release_identity_and_exclusions(self):
        (self.kit / "sources/local.key").write_bytes(b"private")
        for name in ("notices/firmware/LICENSE.qcom.txt", "notices/os-sources.tsv"):
            target = self.kit / name
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(b"only the full kit contains the OS")
            with self.inventory.open("a") as out:
                out.write(f"{bundle.digest(target.read_bytes())}  {name}\n")
        archive = bundle.assemble(self.kit)
        original = archive.read_bytes()
        self.assertEqual(original, bundle.assemble(self.kit).read_bytes())
        self.assertEqual(archive.name, "MS43-Pi-Ethernet-aaaaaaa.zip")
        self.assertEqual(Path(str(archive) + ".sha256").read_text().split()[0], bundle.digest(original))
        with zipfile.ZipFile(archive) as kit:
            prefix = archive.stem + "/"
            self.assertEqual(set(kit.namelist()), {prefix + k for k in bundle.REQUIRED | {"SHA256SUMS"}})
            self.assertTrue(kit.getinfo(prefix + "update-ms43pi.sh").external_attr >> 16 & 0o111)
            self.assertEqual(kit.read(prefix + "MS43-Pi.ms43"), b"mock")
            guide = kit.read(prefix + "README.md")
            self.assertIn(b"### Default SSH login", guide)
            self.assertIn(b"## Credits and licence", guide)
            self.assertEqual(guide.count(b"Run the updater.\n"), 1)
            self.assertIn(prefix + "LICENSE", kit.namelist())
            self.assertIn(prefix + "notices/TUNER_CHANGES.md", kit.namelist())
            meta = json.loads(kit.read(prefix + "image.json"))
            self.assertNotIn("size", meta)
            self.assertEqual(meta["overlayRevision"], "c" * 40)
            self.assertEqual(meta["overlayCatalogueSha256"], "d" * 64)
            for line in kit.read(prefix + "SHA256SUMS").decode().splitlines():
                checksum, name = line.split("  ", 1)
                self.assertEqual(checksum, bundle.digest(kit.read(prefix + name)))

    def test_changed_files_links_and_unsafe_inventory(self):
        target = self.kit / "MS43-Pi.ms43"
        target.write_bytes(b"wrong")
        self.assertRaises(ValueError, bundle.assemble, self.kit)
        target.unlink()
        target.symlink_to(self.kit / "MS43-Pi.apk")
        self.assertRaises(ValueError, bundle.assemble, self.kit)
        target.unlink()
        target.write_bytes(b"mock")
        baseline = self.inventory.read_text()
        for name in ("sources/../local", "sources/../../outside", "/absolute", "MS43-Pi.apk"):
            self.inventory.write_text(baseline + f"{bundle.digest(b'mock')}  {name}\n")
            self.assertRaises(ValueError, bundle.assemble, self.kit)
