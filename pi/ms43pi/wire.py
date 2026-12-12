"""MS43 Pi v1. One encrypted, authenticated RFCOMM byte stream per viewer."""
import hashlib
import hmac
import json
import secrets
import socket
import struct
import threading

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

UUID = "048ba55c-43f0-4461-a8bd-43e0a9c5e1b4"
MAGIC = b"MS43PI\x01\x00"
LIMIT = 65536
CONTROL, VIDEO, CREDIT = 0, 1, 2


def exact(stream, count):
    buf = bytearray()
    while len(buf) < count:
        data = stream.recv(count - len(buf))
        if not data:
            raise EOFError
        buf.extend(data)
    return bytes(buf)


def proof(key, role, transcript):
    return hmac.digest(key, role + transcript, hashlib.sha256)


class Link:
    def __init__(self, stream, send_key, recv_key):
        self.socket = stream
        self.writer, self.reader = AESGCM(send_key), AESGCM(recv_key)
        self.tx = self.rx = 0
        self.lock = threading.Lock()

    @classmethod
    def accept(cls, stream, key):
        hello = MAGIC + secrets.token_bytes(32)
        stream.sendall(hello)
        peer = exact(stream, 64)
        transcript = hello + peer[:32]
        if not hmac.compare_digest(peer[32:], proof(key, b"phone", transcript)):
            raise PermissionError("Pairing failed")
        stream.sendall(proof(key, b"pi", transcript))
        return cls(stream, proof(key, b"pi>phone", transcript), proof(key, b"phone>pi", transcript))

    def send(self, kind, payload):
        if len(payload) + 17 > LIMIT:
            raise ValueError("Frame too large")
        with self.lock:
            header = struct.pack(">I", len(payload) + 17)
            data = self.writer.encrypt(self.tx.to_bytes(12, "big"), bytes([kind]) + payload, header)
            self.tx += 1
            self.socket.sendall(header + data)

    def send_json(self, value):
        self.send(CONTROL, json.dumps(value, separators=(",", ":"), allow_nan=False).encode())

    def receive(self):
        header = exact(self.socket, 4)
        length, = struct.unpack(">I", header)
        if not 17 <= length <= LIMIT:
            raise ValueError("Invalid frame")
        data = self.reader.decrypt(self.rx.to_bytes(12, "big"), exact(self.socket, length), header)
        self.rx += 1
        return data[0], data[1:]


class Viewer:
    """Bound RFB traffic to four chunks pending consumption by the offline WebView."""
    def __init__(self, link, path, generation):
        self.link = link
        self.generation = generation
        self.tag = struct.pack(">I", generation)
        self.closed = threading.Event()
        self.slots = threading.BoundedSemaphore(4)
        self.rfb = socket.socket(socket.AF_UNIX)
        try:
            self.rfb.settimeout(4)
            self.rfb.connect(str(path))
            self.rfb.settimeout(None)
        except Exception:
            self.rfb.close()
            raise

    def start(self):
        threading.Thread(target=self.pump, daemon=True).start()

    def incoming(self, kind, data):
        if data[:4] != self.tag or self.closed.is_set():
            return
        if kind == CREDIT and len(data) == 4:
            self.slots.release()
        elif kind == VIDEO:
            self.rfb.sendall(data[4:])
        else:
            raise ValueError("Invalid desktop message")

    def pump(self):
        try:
            while not self.closed.is_set():
                if not self.slots.acquire(timeout=1):
                    continue
                buf = self.rfb.recv(12288)
                if not buf:
                    break
                self.link.send(VIDEO, self.tag + buf)
        except OSError:
            pass
        finally:
            if not self.closed.is_set():
                self.close()
                try:
                    self.link.send(VIDEO, self.tag)
                except OSError:
                    pass

    def close(self):
        self.closed.set()
        try:
            self.rfb.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.rfb.close()
