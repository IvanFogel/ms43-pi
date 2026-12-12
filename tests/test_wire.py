import base64
import hashlib
import hmac
import json
import secrets
import socket
import struct
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.exceptions import InvalidTag
from ms43pi.engine import Engine
from ms43pi.server import Server, sync_clock, ssh_status
from ms43pi.storage import Library
from ms43pi.wire import CONTROL, VIDEO, CREDIT, MAGIC, Link, exact, proof


class SSHStatusTest(unittest.TestCase):
    def test_wifi_status_works_without_ethernet_and_does_not_read_wifi_secrets(self):
        blob = b"\0\0\0\x0bssh-ed25519\0\0\0 " + bytes(32)
        key = "ssh-ed25519 " + base64.b64encode(blob).decode()
        values = {"/run/ms43-ssh.pub": key, "/sys/class/net/wlan0/carrier": "1"}

        def read(path):
            if str(path) == "/sys/class/net/eth0/carrier":
                raise FileNotFoundError
            return values[str(path)]

        with patch.object(Path, "read_text", read), patch.object(Path, "is_file", return_value=True), \
                patch("ms43pi.server.sp.check_output") as run:
            run.return_value = b'[{"addr_info":[{"family":"inet","local":"192.0.2.2"}]}]'
            info = ssh_status()
            self.assertEqual(info["wifiAddress"], "192.0.2.2")
            self.assertEqual(info["address"], "")
            self.assertEqual(set(info), {"address", "wifiAddress", "fingerprint"})
            self.assertEqual(run.call_args.args[0][-1], "wlan0")
            values["/sys/class/net/wlan0/carrier"] = "0"
            self.assertEqual(ssh_status()["wifiAddress"], "")
            run.assert_called_once()

    def test_prefers_dhcp_address_and_discloses_only_public_fingerprint(self):
        blob = b"\0\0\0\x0bssh-ed25519\0\0\0 " + bytes(32)
        key = "ssh-ed25519 " + base64.b64encode(blob).decode()
        addresses = [{"addr_info": [{"family": "inet", "local": ip}
                                    for ip in ("169.254.1.12", "192.0.2.3")]}]
        with patch.object(Path, "read_text", side_effect=[key, "1\n"]), \
                patch("ms43pi.server.sp.check_output", return_value=json.dumps(addresses).encode()):
            result = ssh_status()
        digest = base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")
        self.assertEqual(result, {"address": "192.0.2.3", "fingerprint": "SHA256:" + digest})

    def test_missing_ethernet_does_not_interrupt_bluetooth(self):
        with patch.object(Path, "read_text", side_effect=FileNotFoundError):
            self.assertEqual(ssh_status(), {})
        with patch.object(Path, "read_text", return_value="ssh-ed25519 invalid"):
            self.assertEqual(ssh_status(), {})
        blob = b"\0\0\0\x0bssh-ed25519\0\0\0 " + bytes(32)
        key = "ssh-ed25519 " + base64.b64encode(blob).decode()
        with patch.object(Path, "read_text", side_effect=[key, "0"]), \
                patch("ms43pi.server.sp.check_output") as run:
            self.assertEqual(ssh_status()["address"], "")
            run.assert_not_called()


class ConnectionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.engine = Engine(Library(self.root / "data"), self.root / "run", find=lambda: [])
        self.key = secrets.token_bytes(16)
        self.server = Server(self.engine, self.key)

    def start(self):
        self.socket, pi = socket.socketpair()
        self.socket.settimeout(4)
        self.thread = threading.Thread(target=self.server.serve, args=(pi,), daemon=True)
        self.addCleanup(self.thread.join, 5)
        self.addCleanup(self.socket.close)
        self.thread.start()
        self.hello = exact(self.socket, 40)
        self.assertEqual(self.hello[:8], MAGIC)

    def pair(self):
        self.start()
        nonce = secrets.token_bytes(32)
        transcript = self.hello + nonce
        self.socket.sendall(nonce + hmac.digest(self.key, b"phone" + transcript, "sha256"))
        self.assertEqual(exact(self.socket, 32), proof(self.key, b"pi", transcript))
        self.link = Link(self.socket, proof(self.key, b"phone>pi", transcript), proof(self.key, b"pi>phone", transcript))

    def test_bad_pairing_never_reaches_service(self):
        self.start()
        self.socket.sendall(bytes(64))
        self.assertFalse(self.socket.recv(1))

    def test_replay_and_tamper_are_rejected(self):
        for tamper in [True, False]:
            self.pair()
            header = struct.pack(">I", 19)
            ciphertext = self.link.writer.encrypt(bytes(12), b"\0{}", header)
            if tamper:
                ciphertext = ciphertext[:-1] + bytes([ciphertext[-1] ^ 1])
            else:
                self.link.send_json({"id": 13, "op": "status"})
                self.assertEqual(json.loads(self.link.receive()[1])["id"], 13)
            self.socket.sendall(header + ciphertext)
            self.assertFalse(self.socket.recv(1))
            self.thread.join(1)

    def test_file_round_trip_over_authenticated_channel(self):
        import base64
        self.pair()
        def rpc(op, **args):
            self.link.send_json(dict(id=9, op=op, **args))
            kind, data = self.link.receive()
            self.assertEqual(kind, CONTROL)
            result = json.loads(data)
            self.assertNotIn("error", result)
            return result["result"]
        data = b"demo" * 2500
        digest = hashlib.sha256(data).hexdigest()
        rpc("upload", name="example.xdf", size=len(data), sha256=digest)
        rpc("put", offset=0, data=base64.b64encode(data).decode())
        self.assertEqual(rpc("commit")["sha256"], digest)
        rpc("download", name="example.xdf", area="files")
        result = rpc("get", offset=0)
        self.assertEqual(result["sha256"], digest)
        self.assertEqual(base64.b64decode(result["data"]), data)

    def test_incomplete_upload_is_cleaned_on_disconnect(self):
        self.pair()
        self.link.send_json(dict(id=1, op="upload", name="example.xdf", size=5, sha256="0"*64))
        self.assertIn("result", json.loads(self.link.receive()[1]))
        self.socket.close()
        self.thread.join(3)
        self.assertFalse(list(self.engine.lib.spool.iterdir()))

    def test_clock_sync_and_safety_guard(self):
        self.pair()
        with patch("ms43pi.server.sp.run") as run:
            self.link.send_json(dict(id=10, op="clock", epoch=int(time.time())))
            self.assertTrue(json.loads(self.link.receive()[1])["result"]["synced"])
            self.link.send_json(dict(id=11, op="clock", epoch=0))
            self.assertIn("error", json.loads(self.link.receive()[1]))
            self.link.send_json(dict(id=12, op="shutdown"))
            self.assertIn("error", json.loads(self.link.receive()[1]))
            run.assert_not_called()

    def test_slow_initial_clock_sync_uses_relative_time(self):
        epoch = 1800000000
        with patch("ms43pi.server.sp.run") as run, patch("ms43pi.server.time.time", side_effect=[epoch+50, epoch+10]), \
                patch("ms43pi.server.time.monotonic", side_effect=[0, 10]):
            self.assertTrue(sync_clock(epoch, False))
            self.assertEqual(run.call_args.args[0][-4:], ["xbb", "-50000000", "true", "false"])
        with patch("ms43pi.server.sp.run") as run:
            self.assertRaises(ValueError, sync_clock, int(time.time()) + 60, True)
            run.assert_not_called()

    def test_viewer_data_reconnect_does_not_change_owner(self):
        self.engine.owner = "flashing"
        self.engine.ready_file.touch()
        with socket.socket(socket.AF_UNIX) as listener:
            listener.settimeout(3)
            listener.bind(str(self.engine.rfb))
            listener.listen()
            for generation in (1, 2):
                self.pair()
                self.link.send_json(dict(id=1, op="attach", mode="flashing", generation=generation))
                self.assertIn("result", json.loads(self.link.receive()[1]))
                rfb, _ = listener.accept()
                tag = struct.pack(">I", generation)
                with rfb:
                    rfb.settimeout(3)
                    self.link.send_json(dict(id=2, op="detach", generation=generation-1))
                    self.assertIn("result", json.loads(self.link.receive()[1]))
                    self.link.send(VIDEO, struct.pack(">I", generation-1) + b"stale")
                    for i in range(8):
                        rfb.sendall(b"desktop")
                        self.assertEqual(self.link.receive(), (VIDEO, tag + b"desktop"))
                        self.link.send(CREDIT, tag)
                    self.link.send(VIDEO, tag + b"touch")
                    self.assertEqual(exact(rfb, 5), b"touch")
                    self.socket.close()
                    self.thread.join(timeout=3)
                    self.assertFalse(rfb.recv(1))
                self.assertEqual(self.engine.owner, "flashing")
