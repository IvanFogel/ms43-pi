"""Integration with the real compiled Tuner using a pseudo-terminal, never an ECU."""
import hashlib
import json
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import threading
import time
import unittest
from functools import reduce
from operator import xor

from ms43pi.storage import IDS

EXE = Path(".build/host/MS43Logger.AvaloniaApp")


def ds2_responder(master, stop, requests, offline=None, overlay=None):
    buf = bytearray()
    while not stop.is_set():
        if not select.select([master], [], [], 0.1)[0]:
            continue
        try:
            buf.extend(os.read(master, 500))
        except OSError:
            return
        while len(buf) >= 2 and len(buf) >= buf[1] > 0:
            req = bytes(buf[:buf[1]])
            del buf[:len(req)]
            requests.append(req.hex())
            if offline is not None and offline.is_set():
                # The USB bridge can stay enumerated when the ECU and cable lose bench power.
                continue
            if req.hex() in ("12089101e848002a", "120891002580002e"):
                response = bytes.fromhex("1204a0b6")
            elif req.hex() == "12050bb0ac":
                data = bytearray(73)
                data[4:6] = (overlay.rpm if overlay else 2750).to_bytes(2, "little")
                data[6] = overlay.speed if overlay else 0
                data[0x42] = 147
                response = bytes.fromhex("124da0") + data
                response += bytes([reduce(xor, response)])
            elif overlay is not None:
                body = overlay.respond(req[2:-1])
                if body is None:
                    continue
                response = bytes([0x12, len(body) + 3]) + body
                response += bytes([reduce(xor, response)])
            else:
                continue
            os.write(master, req + response)


@unittest.skipUnless(EXE.exists(), "Build native Tuner with tools/tuner.py --host")
class TunerTest(unittest.TestCase):
    def test_exact_definition(self):
        info = json.loads(subprocess.check_output([EXE, "--catalogue"], timeout=12))
        self.assertEqual(info["variants"], ["ms43x"])
        self.assertCountEqual(info["channels"], IDS)
        self.assertEqual(info["sha256"], "c48198e5146ca101fd66d07051337f2feac63177ce1ff6ea12ecc2b6be9cd0f4")

    def test_supported_firmware_catalogues(self):
        # SHA-256 of the eight-byte records in each assembled firmware, in ECU order.
        versions = {
            "10.4": (143, 896, 0xC0DA, "201a75b5599fe532f182dc597c3e9f01102fd65bf2cc10c1d89c4561f49ff4c4"),
            "10.5": (143, 896, 0xC0DA, "36d153c36d7569f5c5e79deb14191b2bce9f8ea405a6ebf8c789326c69ea4bca"),
            "11.0": (151, 896, 0xC0DB, "9dd744a0d2fadc1d5eef96dc764289eddc068afb5ab4a065c0aac3fcf6c53bc3"),
            "11.1": (183, 1264, 0xC0DC, "59c158cb4fa7bdf7ab23fb4b25d626085fbf0c1d2c6a29e34b45f7a1c32a26de"),
        }
        info = json.loads(subprocess.check_output([EXE, "--catalogue"], timeout=12))
        self.assertEqual(info["baseMapCount"], 124)
        self.assertEqual(info["maxWrite"], 64)
        self.assertEqual(set(info["overlays"]), set(versions))
        for label, (count, budget, magic, digest) in versions.items():
            with self.subTest(label=label):
                layout = info["overlays"][label]
                maps = layout["maps"]
                self.assertEqual((layout["budget"], layout["magic"]), (budget, magic))
                self.assertEqual([m["Index"] for m in maps], list(range(count)))
                data = b"".join(struct.pack("<4H", *divmod(m["Address"], 0x4000), m["Bytes"], m["Flags"])
                                for m in maps)
                self.assertEqual(hashlib.sha256(data).hexdigest(), digest)
                self.assertEqual([m["Index"] for m in maps if m["Reserved"]], [139, *range(151, count)])
        fw04 = info["overlays"]["11.1"]
        self.assertEqual(fw04["name"], "firmware 0.4")
        self.assertEqual(fw04["switchName"], "firmware 0.5")
        for key in ["10.4", "10.5", "11.0"]:
            self.assertIsNone(info["overlays"][key]["switchName"])
        for i in range(8):
            full = fw04["maps"][143 + i]
            self.assertEqual((full["ShortName"], full["Bytes"]), (f"VE{i+1}", 512))
            zones = fw04["maps"][151 + i*4:155 + i*4]
            self.assertEqual([m["Bytes"] for m in zones], [80, 144, 208, 272])
            self.assertTrue(all(m["Address"] == full["Address"] for m in zones))

    def test_overlay_matches_previous_tuner_runtime(self):
        info = json.loads(subprocess.check_output([EXE, "--catalogue"], timeout=12))
        maps = info["overlays"]["10.4"]["maps"]
        self.assertEqual(info["baseMapCount"], 124)
        self.assertEqual([row["Index"] for row in maps], list(range(143)))
        self.assertTrue(maps[139]["Reserved"])
        for row in maps:
            self.assertIsNone(row.pop("ShortName"))  # Added for VE maps in newer Tuner versions.
        # All public map fields from the unmodified v0.2.0 loader, including the first five aliases.
        data = json.dumps(maps, sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         "7e9b4e175a55d39e41afcc87c18f61e09adbe713b564caf008484e268ae68475")

    def test_actual_serial_decoder_and_handover(self):
        master, slave = pty.openpty()
        stop = threading.Event()
        seen = []
        responder = threading.Thread(target=ds2_responder, args=(master, stop, seen), daemon=True)
        responder.start()
        p = subprocess.Popen([EXE, "--record", os.ttyname(slave)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True)
        try:
            self.assertTrue(select.select([p.stdout], [], [], 12)[0], seen[:5])
            line = p.stdout.readline()
            if not line:
                self.fail(f"Logger exited {p.poll()} after {seen[:5]}: {p.stderr.read()[:400]}")
            self.assertTrue(line.startswith("@sample "))
            sample = json.loads(line[8:])
            self.assertEqual(len(sample), 96)
            self.assertEqual(sample["N"], 2750)
            self.assertAlmostEqual(sample["AFTARGET"], 14.7)
            p.communicate(input="stop\n", timeout=8)
            self.assertEqual(p.returncode, 0)
            self.assertEqual(seen[-1], "120891002580002e")
        finally:
            if p.poll() is None:
                p.kill()
            p.communicate()
            stop.set()
            responder.join(timeout=1)
            os.close(slave)
            os.close(master)
