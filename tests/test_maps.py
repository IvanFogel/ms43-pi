"""Exercise the authenticated command handler, Pi supervisor and actual .NET serial path."""
import os
from pathlib import Path
import pty
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from ms43pi.engine import Adapter, Engine, PowerMonitor
from ms43pi.server import Session
from ms43pi.storage import Library
from map_fixture import Fixture
from simulated_adapter import reply, reset_pty_speed
from test_engine import wait_for
from test_logger import EXE, ds2_responder


@unittest.skipUnless(EXE.exists(), "Build native Tuner with tools/tuner.py --host")
class DesktopFixtureTest(unittest.TestCase):
    def test_tuner_and_logger_receive_the_same_synthetic_channels(self):
        ecu = Fixture(EXE)
        stock = reply(bytes.fromhex("12050bb0ac"), ecu)
        watched = reply(bytes.fromhex("12056d0b71"), ecu)
        self.assertEqual(len(stock), 77)
        self.assertEqual(len(watched), 88)
        self.assertEqual(watched[:3], bytes.fromhex("1258a0"))
        self.assertEqual(watched[3:76], stock[3:-1])
        self.assertEqual(watched[76:-1], bytes(11))
        for frame in (stock, watched):
            checksum = 0
            for byte in frame:
                checksum ^= byte
            self.assertEqual(checksum, 0)
        self.assertEqual(reply(bytes.fromhex("12086d0c0773151a"), ecu)[2:-1], bytes.fromhex("a0077315"))
        self.assertEqual(reply(bytes.fromhex("12090600077315106c"), ecu)[2:-1], b"\xa0" + bytes(16))
        self.assertIsNone(reply(bytes.fromhex("12056d0b71")))
        self.assertEqual(ecu.commands, [])


@unittest.skipUnless(EXE.exists(), "Build native Tuner with tools/tuner.py --host")
class MapSwitchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        master, slave = pty.openpty()
        self.slave = slave
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        self.device = Fixture(EXE)
        adapter = Adapter("fixture", "Simulated", os.ttyname(slave))
        stop = threading.Event()
        thread = threading.Thread(target=ds2_responder, args=(master, stop, [], None, self.device), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(stop.set)
        base = Path(tmp.name)
        self.engine = Engine(Library(base / "data"), base / "run", lambda: [adapter], str(EXE.absolute()))
        self.engine.power = PowerMonitor(base / "sys", base / "last-low")
        self.session = Session(self.engine, None)
        self.engine.tick()
        self.addCleanup(self.engine._stop_logger)
        self.assertTrue(wait_for(lambda: self.engine.status()["samples"]["recording"]))

    def read(self):
        return self.session.command(dict(op="mapStatus"))

    def select(self, state, target=2, confirm=True):
        return self.session.command(dict(op="selectMap", confirm=confirm, slot=target,
                                         expected=state["slot"], token=state.get("token")))

    def test_select_and_readback_keep_the_same_recording(self):
        before = self.engine.recorder.state()
        state = self.read()
        self.assertEqual((state["mode"], state["slot"]), ("bench", 1))
        self.assertEqual(self.device.commands, [])
        self.assertEqual(self.select(state)["slot"], 2)
        self.assertEqual(self.read()["slot"], 2)
        self.assertEqual([cmd[1] for cmd in self.device.commands], [0, 10, 13])
        self.assertEqual(self.device.commands[1][-1], 1)
        self.assertEqual(self.device.commands[2][-1], 2)
        self.assertRaises(ValueError, self.select, state, 3)
        self.assertEqual(self.engine.recorder.state()["active"], before["active"])
        self.assertGreater(self.engine.recorder.state()["sequence"], before["sequence"])

    def test_non_bench_and_mismatched_firmware_are_read_only(self):
        self.device.code_start = 0xB554
        single = self.read()
        self.assertEqual(single["mode"], "unsupported")
        self.assertIsNone(single["slot"])
        self.assertIn("0.5", single["detail"])
        self.device.code_start = 0xB55C
        for mode, name in [(1, "pedal"), (2, "wheel")]:
            self.device.mode = self.device.calibration = mode
            self.device.slot = 3
            state = self.read()
            self.assertEqual((state["mode"], state["slot"]), (name, 3))
            self.assertFalse(state.get("token"))
            self.assertRaises(ValueError, self.select, state)
        self.device.calibration = 0x82
        self.assertIsNone(self.read().get("slot"))
        self.device.mode = 0x82
        self.device.slot = 5
        self.assertIsNone(self.read().get("slot"))
        self.device.slot = 1
        self.device.magic = 0xC0DB
        self.assertIsNone(self.read().get("slot"))
        self.assertEqual(self.device.commands, [])

    def test_recheck_slot_speed_layout_and_edits_before_selection(self):
        state = self.read()
        self.assertRaises(ValueError, self.select, state, confirm=False)
        for bad in (True, "2", 0, 1, 4):
            self.assertRaises(ValueError, self.select, state, bad)
        self.device.slot = 3
        self.assertRaises(ValueError, self.select, state)
        self.device.rpm = 1100
        self.assertTrue(wait_for(lambda: self.engine.recorder.state()["values"]["N"] == 1100))
        self.assertFalse(self.read().get("token"))
        self.device.rpm = 0
        self.assertTrue(wait_for(lambda: self.engine.recorder.state()["values"]["N"] == 0))
        for key in ("running", "busy"):
            setattr(self.device, key, True)
            self.assertRaises(ValueError, self.select, self.read())
            setattr(self.device, key, False)
        self.device.table = bytes(len(self.device.table))
        self.assertRaises(ValueError, self.select, self.read())
        self.assertFalse(any(c[1] != 0 for c in self.device.commands))

    def test_failed_or_unconfirmed_switch_is_not_repeated(self):
        for key in ("reject", "bad_ack"):
            setattr(self.device, key, True)
            self.assertRaises(ValueError, self.select, self.read())
            self.assertEqual(self.read()["slot"], 1)
            setattr(self.device, key, False)
        self.assertEqual(sum(cmd[1] == 13 for cmd in self.device.commands), 2)

    def test_controller_cannot_be_reused_after_disconnect(self):
        previous = self.read()
        self.engine._stop_logger()
        reset_pty_speed(self.slave)
        self.assertRaises(ValueError, self.select, previous)
        self.engine.next_try = 0
        self.engine.tick()
        self.assertTrue(wait_for(lambda: self.engine.status()["samples"]["recording"]))
        self.read()
        self.assertRaises(ValueError, self.select, previous)
        self.assertEqual(self.device.commands, [])

    def test_only_the_phone_that_checked_can_confirm_even_after_reconnecting(self):
        state = self.read()
        self.session = Session(self.engine, None)
        current = self.read()
        self.assertNotEqual(state["token"], current["token"])
        self.assertRaises(ValueError, self.select, state)
        self.assertEqual(self.device.commands, [])

    def test_stale_moving_low_power_or_desktop_cannot_select(self):
        state = self.read()
        self.device.speed = 24
        self.assertTrue(wait_for(lambda: self.engine.recorder.state()["values"]["VS"] == 24))
        self.assertRaises(ValueError, self.select, state)
        self.assertFalse(self.read().get("token"))
        self.device.speed = 0
        self.assertTrue(wait_for(lambda: self.engine.recorder.state()["values"]["VS"] == 0))
        state = self.read()
        with patch.object(self.engine.power, "sample"):
            self.engine.power.low = True
            self.assertRaises(ValueError, self.select, state)
            self.engine.power.low = False
            self.engine.power.last_low = time.monotonic()
            self.assertRaises(ValueError, self.select, state)
            self.engine.power.last_low = None
        for owner in ("flashing", "tuning"):
            with patch.object(self.engine, "owner", owner):
                self.assertRaises(ValueError, self.read)
                self.assertRaises(ValueError, self.select, state)
        time.sleep(3.1)
        self.assertRaises(ValueError, self.select, state)
        self.assertEqual(self.device.commands, [])
