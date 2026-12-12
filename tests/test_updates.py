"""Use disposable signing keys and directories. No real boot files or SSH endpoints."""
import json
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from image.system import update as u
from image import update_release as build


class UpdateTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "updates"
        self.folder.mkdir()
        self.key = Ed25519PrivateKey.generate()
        self.pub = self.key.public_key().public_bytes_raw()
        self.abi = "f" * 64
        self.parts = {n: b"# mock payload" for n in u.REQUIRED}
        self.parts["opt/ms43/ms43pi/channels.json"] = json.dumps(list(range(96))).encode()
        self.slots = u.Releases(self.folder, self.pub, self.abi)

    def signed(self, version="1", files=None):
        return build.pack(self.key, version*40, self.abi, self.parts if files is None else files)

    def test_signed_scope_and_target(self):
        value = self.signed()
        self.assertEqual(value, self.signed())
        version, files = u.unpack(value, self.pub, self.abi)
        self.assertEqual(version, "1" * 40)
        self.assertEqual(files, self.parts)
        for bad in (value[:-1], value[:36] + bytes(10) + value[46:]):
            self.assertRaises(InvalidSignature, u.unpack, bad, self.pub, self.abi)
        self.assertRaises(InvalidSignature, u.unpack, value, Ed25519PrivateKey.generate().public_key().public_bytes_raw(), self.abi)
        self.assertRaises(ValueError, u.unpack, value, self.pub, "a" * 64)
        for path in ("../escape", "/etc/shadow", "boot/firmware/cmdline.txt", "etc/ms43/sshd_config",
                     "opt/ms43/ms43pi/../../run.py", "opt/ms43/ms43pi/abc.py/invalid"):
            self.assertRaises(ValueError, u.unpack, self.signed(files={**self.parts, path: b"bad"}), self.pub, self.abi)
        self.assertRaises(ValueError, u.unpack, self.signed(files={}), self.pub, self.abi)

    def test_trial_requires_confirmation_and_falls_back_once(self):
        state = self.slots
        self.assertEqual(state.boot("a", lambda m: self.fail())["version"], "factory")
        key = state.stage(self.signed())
        self.assertEqual(state.read()["active"], "factory")
        self.assertRaises(ValueError, state.confirm, "a")
        installed = []
        trial = state.boot("b", installed.append)
        self.assertTrue(trial["trial"])
        self.assertEqual(installed, [self.parts])
        self.assertEqual(state.boot("b", installed.append), trial)
        self.assertRaises(ValueError, state.confirm, "c")
        self.assertEqual(state.boot("c", installed.append)["version"], "factory")
        self.assertEqual(state.stage(self.signed()), key)
        state.boot("d", installed.append)
        state.confirm("d")
        self.assertEqual(state.read()["active"], key)
        self.assertFalse(state.boot("e", installed.append)["trial"])
        self.assertEqual(state.boot("f", installed.append)["version"], "1"*40)

    def test_confirm_then_rollback_and_cancel(self):
        state = self.slots
        for name in ("1", "2"):
            state.stage(self.signed(name))
            state.boot(name, lambda files: None)
            state.confirm(name)
        state.rollback()
        state.cancel()
        self.assertEqual(state.boot("3", lambda files: None)["version"], "2"*40)
        state.rollback()
        self.assertEqual(state.boot("4", lambda files: None)["version"], "1"*40)
        state.confirm("4")
        self.assertEqual(state.boot("5", lambda files: None)["version"], "1"*40)

    def test_corruption_and_failed_application_keep_last_good_release(self):
        state = self.slots
        key = state.stage(self.signed())
        state.boot("1", lambda files: None)
        state.confirm("1")
        nxt = state.stage(self.signed("2"))
        state.path(nxt).write_bytes(b"corrupt")
        self.assertEqual(state.boot("2", lambda files: None)["version"], "1"*40)
        new = self.signed("3", {**self.parts, "opt/ms43/ms43pi/extra.py": b"pass"})
        state.stage(new)
        def strictly_old(files):
            if files != self.parts:
                raise OSError("No space left")
        self.assertEqual(state.boot("3", strictly_old)["version"], "1"*40)
        state.path(key).write_bytes(b"broken")
        self.assertEqual(state.boot("4", strictly_old)["version"], "factory")

    def test_out_of_space_never_replaces_pending(self):
        pending = self.slots.stage(self.signed())
        with patch.object(u.shutil, "disk_usage") as usage:
            usage.return_value.free = 1024
            self.assertRaises(ValueError, self.slots.stage, self.signed("2"))
        self.assertEqual(self.slots.read()["pending"], pending)
        self.assertEqual(self.slots.boot("a", lambda files: None)["version"], "1"*40)

    def test_incoming_file_must_belong_to_login_and_match_transfer(self):
        admin = self.root / "admin"
        admin.mkdir()
        token = "b" * 32
        path = admin / (".ms43-upload-" + token)
        payload = self.signed()
        digest = hashlib.sha256(payload).hexdigest()
        with patch.object(u, "BASE", self.root), patch.object(u.pwd, "getpwnam") as account:
            account.return_value.pw_uid = os.getuid()
            self.assertRaises(ValueError, u.incoming, "../file", digest)
            path.write_bytes(payload)
            self.assertRaises(ValueError, u.incoming, token, "0" * 64)
            self.assertFalse(path.exists())
            path.write_bytes(payload)
            account.return_value.pw_uid = os.getuid() + 1
            self.assertRaises(ValueError, u.incoming, token, digest)
            account.return_value.pw_uid = os.getuid()
            alias = admin / "alias"
            alias.hardlink_to(path)
            self.assertRaises(ValueError, u.incoming, token, digest)
            path.unlink()
            path.symlink_to(alias)
            self.assertRaises(OSError, u.incoming, token, digest)
            path.unlink()
            alias.rename(path)
            self.assertEqual(u.incoming(token, digest), payload)
            self.assertFalse(path.exists())

    def test_staged_version_does_not_replace_an_in_progress_trial(self):
        self.slots.stage(self.signed())
        self.assertTrue(self.slots.boot("boot1", lambda data: None)["trial"])
        self.assertRaises(ValueError, self.slots.stage, self.signed("2"))
        self.assertRaises(ValueError, self.slots.cancel)
        self.assertRaises(ValueError, self.slots.rollback)
        self.slots.confirm("boot1")
        self.slots.stage(self.signed())
        self.assertIsNone(self.slots.read()["pending"])
        self.assertFalse(self.slots.boot("boot2", lambda data: None)["trial"])

    def test_root_targets_rollback_and_reject_links(self):
        target = self.root / "target"
        target.mkdir()
        first = target / "a"
        first.write_bytes(b"before")
        (target / "nested").mkdir()
        (target / "nested/b").symlink_to(first)
        self.assertRaises(ValueError, u.replace_files, target, {"a": b"after", "nested/b": b"bad"})
        self.assertEqual(first.read_bytes(), b"before")
        self.assertTrue((target / "nested/b").is_symlink())
        with self.assertRaises(OSError):
            u.replace_files(target, {"a": b"after", "nested/new": b"new"},
                            lambda: (_ for _ in ()).throw(OSError("reload")))
        self.assertEqual(first.read_bytes(), b"before")
        self.assertFalse((target / "nested/new").exists())

    def test_only_local_build_signing_key_and_private_permissions(self):
        path = self.root / "signing" / "update.key"
        self.assertRaises(ValueError, build.signer, path, create=False)
        self.assertFalse(path.exists())
        key = build.signer(path)
        self.assertEqual(key.private_bytes_raw(), build.signer(path).private_bytes_raw())
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(key.private_bytes_raw(), build.loader(key))
        path.chmod(0o644)
        self.assertRaises(ValueError, build.signer, path)
