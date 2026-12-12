"""Client, migration, and update-display tests use local files and mock all remote calls."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from installer import update as client
from tools import bootstrap_updates as migrate
from ms43pi.server import running_release


class ClientTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.hosts = self.root / "known hosts"
        self.hosts.write_text("")
        self.package = self.root / client.NAME
        self.payload = b"MS43PI-APP\x01" + bytes(100)
        self.digest = hashlib.sha256(self.payload).hexdigest()
        self.package.write_bytes(self.payload)
        (self.root / "image.json").write_text(json.dumps({"updateSha256": self.digest}))

    def test_hash_and_type_before_transfer(self):
        self.assertEqual(client.package(kit=self.root), (self.package, self.digest))
        self.package.write_bytes(self.payload + b"bad")
        self.assertRaises(ValueError, client.package, None, self.root)
        for data in (b"", b"strange zip" * 10, self.payload + bytes(8 << 20)):
            self.package.write_bytes(data)
            self.assertRaises(ValueError, client.package, self.package)

    @patch.object(client.sp, "run")
    def test_pinned_scp_and_verified_stage_remain_separate_from_restart(self, run):
        client.run("192.0.2.1", 2222, self.hosts, "stage", self.package)
        self.assertEqual(run.call_count, 2)
        upload, remote = [call.args[0] for call in run.call_args_list]
        self.assertEqual(upload[0], "scp")
        self.assertEqual(remote[0], "ssh")
        for cmd in (upload, remote):
            self.assertIn("StrictHostKeyChecking=yes", cmd)
            self.assertIn("2222", cmd)
        self.assertRegex(upload[-1], r"^ms43pi@192\.0\.2\.1:\.ms43-upload-[a-f0-9]{32}$")
        self.assertEqual(remote[-2], "ms43pi@192.0.2.1")
        self.assertTrue(remote[-1].endswith("stage " + upload[-1][-32:] + " " + self.digest))
        self.assertNotIn("reboot", remote[-1])

    @patch.object(client.sp, "run")
    def test_controls_cannot_be_substituted(self, run):
        for addr in ("-oProxyCommand=bad", "0.0.0.0", "224.0.0.1", "192.0.2.1;exit", "host"):
            self.assertRaises(ValueError, client.run, addr, 22, None, "reboot", None)
        self.assertRaises(ValueError, client.run, "192.0.2.1", 22, self.hosts, "boot", None)
        self.assertRaises(ValueError, client.run, "192.0.2.1", 22, self.hosts, "confirm", self.package)
        run.assert_not_called()
        for name in ("rollback", "cancel", "reboot", "status", "confirm"):
            client.run("192.0.2.1", 22, self.hosts, name, None)
            self.assertTrue(run.call_args.args[0][-1].endswith("MS43UP.PY " + name))

    def test_legacy_and_active_status_marker(self):
        marker = self.root / "release"
        self.assertEqual(running_release(marker), {})
        for wrong in ("truncated", "[]", '{"version":"factory","trial":"false"}', '{"version":"wrong","trial":true}'):
            marker.write_text(wrong)
            self.assertEqual(running_release(marker), {})
        for version in ("factory", "f"*40):
            marker.write_text(json.dumps({"version": version, "trial": True, "extra": "private"}))
            self.assertEqual(running_release(marker), dict(version=version, trial=True))


class MigrationTest(unittest.TestCase):
    machine = b"1" * 32
    original = (b"console=tty1 root=PARTUUID=0b2f08c5-02 rootfstype=squashfs rootwait ms43.grow=1 "
                b"overlayroot=tmpfs:recurse=0 systemd.machine_id=" + machine + b" net.ifnames=0 ipv6.disable=1 quiet\n")

    def test_only_exact_card_and_existing_cmdline(self):
        for raw in (self.original, self.original.replace(b"grow=1", b"grow=0")):
            before, after = migrate.plan(raw, self.machine)
            self.assertEqual(before, raw)
            self.assertEqual(after, raw[:-1] + b" " + migrate.HOOK + b"\n")
            self.assertLessEqual(len(after), 512)
            self.assertEqual(migrate.plan(after, self.machine), (before, after))
        for bad in (self.original + b"\n", self.original.replace(self.machine, b"0"*32),
                    self.original.replace(b"quiet", b"quiet custom=1"), self.original[:-1]):
            self.assertRaises(ValueError, migrate.plan, bad, self.machine)

    def test_original_line_preserved_after_failed_readback(self):
        before, after = migrate.plan(self.original, self.machine)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cmdline.txt"
            path.write_bytes(before)
            with patch.object(migrate, "verify", side_effect=[OSError("readback"), None]):
                self.assertRaises(OSError, migrate.append_hook, path, before, after)
            self.assertEqual(path.read_bytes(), before)
            migrate.append_hook(path, before, after)
            self.assertEqual(path.read_bytes(), after)
            self.assertRaises(ValueError, migrate.append_hook, path, before, after)
            self.assertEqual(path.read_bytes(), after)
