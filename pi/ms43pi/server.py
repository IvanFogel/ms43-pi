"""Authenticated commands. No arbitrary commands, paths, USB or network forwarding."""
import base64
import hashlib
import ipaddress
import json
import logging
from pathlib import Path
import re
import secrets
import socket
import subprocess as sp
import threading
import time

from cryptography.exceptions import InvalidTag
from .storage import Transfer, storage
from .wire import Link, Viewer, CONTROL


def sync_clock(epoch, flashing):
    """Use a relative adjustment so cold-starting polkit cannot leave the clock behind."""
    if type(epoch) is not int or not 1704067200 <= epoch < 4102444800:
        raise ValueError("Invalid phone time")
    start = time.monotonic()
    delta = epoch - time.time()
    if abs(delta) > 2:
        if flashing:
            raise ValueError("Clock update deferred during flashing")
        sp.run(["busctl", "--system", "--timeout=15s", "--", "call", "org.freedesktop.timedate1",
                "/org/freedesktop/timedate1", "org.freedesktop.timedate1", "SetTime", "xbb",
                str(round(delta * 1_000_000)), "true", "false"], check=True, capture_output=True, timeout=17)
    return abs(time.time() - epoch - (time.monotonic() - start)) <= 3


def interface_address(interface):
    try:
        if Path(f"/sys/class/net/{interface}/carrier").read_text().strip() != "1":
            return ""
        data = sp.check_output(["ip", "-j", "-4", "addr", "show", "dev", interface],
                               stderr=sp.DEVNULL, timeout=1)
        ips = [ipaddress.IPv4Address(entry["local"]) for dev in json.loads(data)
               for entry in dev["addr_info"] if entry["family"] == "inet"]
        if ips:
            return str(min(ips, key=lambda a: a.is_link_local))
    except (OSError, sp.SubprocessError, KeyError, TypeError, ValueError):
        pass
    return ""


def ssh_status():
    """Report a public key via authenticated Bluetooth. No network connection is made."""
    try:
        key = Path("/run/ms43-ssh.pub").read_text().split()
        if key[0] != "ssh-ed25519":
            return {}
        raw = base64.b64decode(key[1], validate=True)
        if len(raw) != 51 or not raw.startswith(b"\0\0\0\x0bssh-ed25519\0\0\0 "):
            return {}
    except (OSError, ValueError, IndexError):
        return {}
    fingerprint = base64.b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
    result = {"fingerprint": "SHA256:" + fingerprint, "address": interface_address("eth0")}
    # Older SD-Cards and SD-Cards without a Wi-Fi profile keep the original response.
    # The logger can stat the root-only configuration but cannot open it.
    if Path("/run/ms43-card/wifi.conf").is_file():
        result["wifiAddress"] = interface_address("wlan0")
    return result


def running_release(marker=Path("/run/ms43-release.json")):
    """A missing marker is normal on images predating signed updates."""
    try:
        info = json.loads(marker.read_text())
        if (isinstance(info, dict) and isinstance(info.get("version"), str)
                and re.fullmatch(r"factory|[a-f0-9]{40}", info["version"])
                and type(info.get("trial")) is bool):
            return dict(version=info["version"], trial=info["trial"])
    except (OSError, ValueError):
        pass
    return {}


class Session:
    def __init__(self, engine, link):
        self.engine = engine
        self.link = link
        self.transfer = Transfer(engine.lib)
        self.viewer = None
        self.login = {}
        self.next_login_check = 0
        self.map_link = secrets.token_hex(8)

    def detach(self):
        if self.viewer:
            self.viewer.close()
            self.viewer = None
        return {}

    def command(self, cmd):
        op = cmd["op"]
        e, t = self.engine, self.transfer
        if op == "status":
            if time.monotonic() >= self.next_login_check:
                self.login = ssh_status()
                self.next_login_check = time.monotonic() + 10
            return dict(**e.status(), storage=storage(e.lib.base), uptime=int(time.monotonic()),
                        ssh=self.login, release=running_release())
        if op == "clock":
            e.recorder.synced = sync_clock(cmd["epoch"], e.owner == "flashing")
            return dict(synced=e.recorder.synced)
        if op == "list":
            return e.lib.items(cmd["area"], cmd.get("offset", 0))
        if op == "upload":
            return t.begin_upload(cmd["name"], cmd["size"], cmd["sha256"])
        if op == "put":
            return t.append(cmd["offset"], cmd["data"])
        if op == "commit":
            return t.commit()
        if op == "download":
            return t.begin_download(cmd["area"], cmd["name"])
        if op == "get":
            return t.read(cmd["offset"])
        if op == "cancel":
            return t.cancel()
        if op == "adapter":
            return e.choose(cmd["key"])
        if op in ("mapStatus", "selectMap"):
            return e.map_command(cmd, self.map_link)
        if op == "desktop":
            return e.desktop(cmd["mode"], cmd)
        if op == "attach":
            self.detach()
            if e.owner != cmd["mode"] or not e.desktop_ready():
                raise ValueError("Desktop is not ready")
            generation = cmd["generation"]
            if type(generation) is not int or not 1 <= generation < 2**31:
                raise ValueError("Invalid viewer ID")
            self.viewer = Viewer(self.link, e.rfb, generation)
            self.viewer.start()
            return {}
        if op == "detach":
            # A late onDispose from a previous view cannot tear down its successor.
            if self.viewer and cmd.get("generation") == self.viewer.generation:
                return self.detach()
            return {}
        if op in ("checkLicence", "fillPicker"):
            if e.owner != "flashing" or not e.desktop_ready():
                raise ValueError("Open the official Flasher first")
            if op == "fillPicker":
                e.activation.choose()
            else:
                e.activation.check(assist=True)
            return e.activation.state()
        if op == "shutdown" and cmd.get("confirm") is True:
            return e.request_shutdown()
        raise ValueError("Unsupported command")

    def serve(self):
        try:
            while True:
                kind, data = self.link.receive()
                if kind != CONTROL:
                    if self.viewer:
                        self.viewer.incoming(kind, data)
                    continue
                cmd = json.loads(data)
                if not isinstance(cmd, dict) or type(cmd.get("id")) is not int:
                    raise ValueError("Invalid request")
                try:
                    result = {"result": self.command(cmd)}
                except ValueError as exc:
                    result = {"error": str(exc)[:160]}
                except (KeyError, TypeError, AttributeError, OverflowError):
                    result = {"error": "Invalid request"}
                except FileExistsError:
                    result = {"error": "File already exists"}
                except (OSError, sp.SubprocessError) as exc:
                    logging.warning("Operation failed: %s", type(exc).__name__)
                    result = {"error": "Operation failed. Check USB, desktop and storage."}
                self.link.send_json({"id": cmd["id"], **result})
        finally:
            self.detach()
            self.transfer.cancel()


class Server:
    def __init__(self, engine, key):
        self.engine, self.key = engine, key
        self.slot = threading.Lock()
        self.pending = threading.BoundedSemaphore(3)

    def serve(self, stream, authenticated=lambda: None):
        with stream:
            if not self.pending.acquire(False):
                return
            try:
                stream.settimeout(8)
                link = Link.accept(stream, self.key)
                if not self.slot.acquire(False):
                    return
                try:
                    authenticated()
                    stream.settimeout(45)
                    Session(self.engine, link).serve()
                finally:
                    self.slot.release()
            except (OSError, ValueError, EOFError, InvalidTag, RecursionError):
                # Includes malformed frames and disconnects. Do not log sensitive data
                # or signal the desktop process when an individual viewer leaves.
                pass
            finally:
                self.pending.release()
