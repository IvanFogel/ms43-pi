"""Integration with the real compiled Tuner using a pseudo-terminal, never an ECU."""
import hashlib
import json
import os
from pathlib import Path
import pty
import select
import subprocess
import threading
import time
import unittest
from functools import reduce
from operator import xor

from ms43pi.storage import IDS

EXE = Path(".build/host/MS43Logger.AvaloniaApp")


def ds2_responder(master, stop, requests, offline=None):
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
                data[4:6] = (2750).to_bytes(2, "little")
                data[0x42] = 147
                response = bytes.fromhex("124da0") + data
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

    def test_overlay_matches_previous_tuner_runtime(self):
        info = json.loads(subprocess.check_output([EXE, "--catalogue"], timeout=12))
        maps = info["overlayMaps"]
        self.assertEqual(info["baseMapCount"], 124)
        self.assertEqual([row["Index"] for row in maps], list(range(143)))
        self.assertTrue(maps[139]["Reserved"])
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
