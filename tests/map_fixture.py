"""Synthetic H4SW responses for the host tests and disposable ARM guest."""
import json
import struct
import subprocess


class Fixture:
    def __init__(self, executable):
        layout = json.loads(subprocess.check_output([executable, "--catalogue"]))["overlays"]["11.1"]
        self.table = b"".join(struct.pack("<4H", *divmod(m["Address"], 0x4000), m["Bytes"], m["Flags"])
                              for m in layout["maps"])
        self.slot, self.rpm = 1, 0
        self.speed = 0
        self.mode = self.calibration = 0x82
        self.busy = self.reject = self.bad_ack = self.running = False
        self.commands = []
        self.magic = 0xC0DC
        self.code_start = 0xB55C
        self.session = None

    def respond(self, payload):
        if payload[:2] == b"\x06\x00":
            address, length = int.from_bytes(payload[2:5], "big"), payload[5]
            if address == 0xCB544:
                data = struct.pack("<4s6H", b"LTOV", 0x010B, self.code_start, 0xE35C, 0xF904, 183, self.magic)
            elif address in (0xCB554, 0x71470):
                mode = self.mode if address == 0xCB554 else self.calibration
                data = b"H4SW" + bytes([1, mode, 0xB8, 0x9A])
            elif address == 0x41AB8:
                data = struct.pack("<H", 0xA500 + self.slot - 1)
            elif 0xCE35C <= address < 0xCE35C + len(self.table):
                offset = address - 0xCE35C
                data = self.table[offset:offset+length]
            elif 0x70000 <= address and address + length <= 0x80000:
                # Synthetic baselines for the desktop's three-slot detection.
                data = bytes(length)
            else:
                return b"\xb0"
            return b"\xa0" + data[:length]
        self.commands.append(payload)
        if payload == b"\x6d\x00":
            data = bytearray(64)
            data[:6] = b"LTOV" + bytes([11, self.running])
            data[41] = 255
            data[46:48] = (1264).to_bytes(2, "big")
            if self.busy:
                data[6] = 1
                data[46:48] = (1264 - 320).to_bytes(2, "big")
            return b"\xa0" + data
        if payload[:2] == b"\x6d\x0a" and len(payload) == 7 and payload[-1] == self.slot:
            self.session = payload[2:6]
            return b"\xa0" + bytes(4)
        if (payload[:2] == b"\x6d\x0d" and self.mode == 0x82 and len(payload) == 11
                and payload[2:6] == self.session and payload[6:10] == bytes(4) and not self.reject):
            if not self.bad_ack:
                self.slot = payload[-1]
            self.session = None
            return bytes([0xA0, payload[-1]])
        return b"\xb0"
