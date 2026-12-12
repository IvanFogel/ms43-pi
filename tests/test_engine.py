import os
from pathlib import Path
import pty
import shutil
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from ms43pi.activation import verdict
from ms43pi.engine import Adapter, Engine, adapters, select
from ms43pi.storage import Library
from ms43pi.wire import exact
from test_logger import EXE, ds2_responder


def wait_for(predicate, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(.1)
    return False


class EngineTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lib = Library(self.root / "data")
        self.run = self.root / "run"
        self.engine = Engine(self.lib, self.run, find=lambda: [])
        self.engine.env.update(PYTHONPATH=str(Path("pi").absolute()), MS43_XSERVER="/usr/bin/Xvnc",
                               __EGL_VENDOR_LIBRARY_FILENAMES="/usr/share/glvnd/egl_vendor.d/50_mesa.json")
        for key in ("WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "SESSION_MANAGER", "XDG_CURRENT_DESKTOP"):
            self.engine.env.pop(key, None)

    def test_low_voltage_tracks_real_pi_sensor_without_phone(self):
        sysfs = self.root / "class/hwmon"
        self.engine.power.sysfs = self.root
        self.engine.power.history = self.root / "last-low"
        self.engine.tick()
        self.assertEqual(self.engine.status()["power"], {"low": None, "lastLowSeconds": None, "cpuLimitMHz": None})
        limit = self.root / "devices/system/cpu/cpufreq/policy0/scaling_max_freq"
        limit.parent.mkdir(parents=True)
        limit.write_text("900000")
        other = sysfs / "hwmon0"
        other.mkdir(parents=True)
        (other / "name").write_text("cpu_thermal\n")
        (other / "in0_lcrit_alarm").write_text("1")
        sensor = sysfs / "hwmon7"
        sensor.mkdir()
        (sensor / "name").write_text("rpi_volt\n")
        alarm = sensor / "in0_lcrit_alarm"
        alarm.write_text("0\n")
        self.engine.tick()
        self.assertEqual(self.engine.status()["power"], {"low": False, "lastLowSeconds": None, "cpuLimitMHz": 900})
        self.engine.power.history.write_text("4")
        with patch("ms43pi.engine.time.monotonic", return_value=11.2):
            self.engine.tick()
            self.assertEqual(self.engine.status()["power"]["lastLowSeconds"], 7)
        self.engine.power.history.write_text("800")
        with patch("ms43pi.engine.time.monotonic", return_value=13.0):
            alarm.write_text("1\n")
            self.engine.tick()
            self.assertEqual(self.engine.status()["power"], {"low": True, "lastLowSeconds": 0, "cpuLimitMHz": 900})
        with patch("ms43pi.engine.time.monotonic", return_value=37.6):
            alarm.write_text("0")
            self.engine.tick()
            self.assertEqual(self.engine.status()["power"], {"low": False, "lastLowSeconds": 24, "cpuLimitMHz": 900})
            alarm.write_text("bad")
            self.engine.tick()
            self.assertIsNone(self.engine.status()["power"]["low"])
            alarm.unlink()
            self.engine.tick()
            self.assertEqual(self.engine.status()["power"], {"low": None, "lastLowSeconds": 24, "cpuLimitMHz": 900})

    def test_select_unambiguous_adapters_with_no_serial(self):
        tty = self.root / "tty"
        device = self.root / "devices/usb1/1-2"
        device.mkdir(parents=True)
        for k, v in [("idVendor", "0403"), ("idProduct", "6001")]:
            (device / k).write_text(v)
        dev = self.root / "dev"
        dev.mkdir()
        (tty / "ttyUSB7").mkdir(parents=True)
        (tty / "ttyUSB7/device").symlink_to(device)
        (dev / "ttyUSB7").touch()
        one, = adapters(tty, dev)
        self.assertEqual(one.key, "0403:6001@1-2")
        self.assertEqual(select([one], ""), one)
        self.assertIsNone(select([one, one], ""))
        self.assertIsNone(select([one], "missing"))
        (device / "idProduct").write_text("ffff")
        self.assertEqual(adapters(tty, dev), [])

    def test_verification_does_not_trust_a_successful_load(self):
        self.assertIsNone(verdict("Successfully loaded the new license"))
        self.assertIsNone(verdict("License valid?"))
        self.assertIsNone(verdict("License.lic"))
        self.assertEqual(verdict("Licence is valid."), "activated")
        self.assertEqual(verdict("License verified\nLicense is invalid!"), "rejected")

    def test_direct_tuner_navigation_and_files(self):
        for name in ("source.bin", "test.xdf", "new.bin"):
            self.lib.path("files", name).touch()
        refs = {k: {"area": "files", "name": n} for k, n in
                zip(("bin", "xdf", "compare"), ("source.bin", "test.xdf", "new.bin"))}
        command = self.engine._tune_command(dict(page="compare", **refs))
        self.assertEqual(command["compare"], str(self.lib.path("files", "new.bin")))
        self.assertRaises(ValueError, self.engine._tune_command, {"page": "arbitrary"})
        self.assertRaises(ValueError, self.engine._tune_command, {"bin": refs["xdf"]})
        self.assertRaises(ValueError, self.engine._tune_command, {"xdf": refs["xdf"]})

    @unittest.skipUnless(EXE.exists(), "Build native Tuner first")
    def test_shared_power_cycle_with_usb_still_present(self):
        master, slave = pty.openpty()
        stop, offline = threading.Event(), threading.Event()
        seen = []
        responder = threading.Thread(target=ds2_responder, args=(master, stop, seen, offline), daemon=True)
        responder.start()
        e = self.engine
        adapter = Adapter("test", "PTY", os.ttyname(slave))
        e.exe, e.find = str(EXE.absolute()), lambda: [adapter]
        supervisor = threading.Thread(target=e.serve, daemon=True)
        supervisor.start()
        try:
            self.assertTrue(wait_for(lambda: e.status()["samples"]["recording"]))
            first = e.status()["samples"]["active"]
            offline.set()
            self.assertTrue(wait_for(lambda: e.status()["samples"]["active"] is None, 25))
            lost = e.status()["samples"]
            self.assertFalse(lost["recording"])
            offline.clear()
            self.assertTrue(wait_for(lambda: e.status()["samples"]["recording"], 20))
            resumed = e.status()["samples"]
            self.assertNotEqual(first, resumed["active"])
            self.assertGreater(resumed["sequence"], lost["sequence"])
            self.assertEqual(len(resumed["values"]), 96)
            self.assertGreaterEqual(seen.count("12089101e848002a"), 2)
        finally:
            e.stop_event.set()
            supervisor.join(timeout=3)
            offline.clear()
            e._stop_logger()
            stop.set()
            responder.join(timeout=1)
            os.close(slave)
            os.close(master)

    @unittest.skipUnless(EXE.exists(), "Build native Tuner first")
    def test_logger_without_viewer_and_usb_replug(self):
        master, slave = pty.openpty()
        second_master, second_slave = pty.openpty()
        stop = threading.Event()
        seen, second_seen = [], []
        responder = threading.Thread(target=ds2_responder, args=(master, stop, seen), daemon=True)
        replacement = threading.Thread(target=ds2_responder, args=(second_master, stop, second_seen), daemon=True)
        responder.start()
        replacement.start()
        e = self.engine
        a = Adapter("test", "PTY", os.ttyname(slave))
        replugged = Adapter(a.key, a.label, os.ttyname(second_slave))
        e.exe, e.find = str(EXE.absolute()), lambda: [a]
        try:
            e.choose(a.key)
            e.tick()
            self.assertTrue(wait_for(lambda: e.status()["samples"]["recording"]))
            e.find = lambda: []
            e.tick()
            self.assertEqual(e.owner, "waiting")
            self.assertIsNone(e.process)
            self.assertEqual(seen[-1], "120891002580002e")
            e.find = lambda: [replugged]
            e.next_try = 0
            e.tick()
            self.assertTrue(wait_for(lambda: e.status()["samples"]["recording"]))
            self.assertEqual(e.chosen, replugged)
            self.assertIn("12050bb0ac", second_seen)
            self.assertEqual(len(self.lib.items("logs")["items"]), 2)
        finally:
            e._stop_logger()
            stop.set()
            responder.join(timeout=1)
            replacement.join(timeout=1)
            os.close(slave)
            os.close(master)
            os.close(second_slave)
            os.close(second_master)

    @unittest.skipUnless(Path("/usr/bin/Xvnc").exists() and not Path("/tmp/.X11-unix/X43").exists(),
                         "Requires an unused test X server")
    def test_desktop_viewer_reconnect_and_exclusive_handover(self):
        e = self.engine
        fixture = self.root / "flasher-fixture"
        fixture.write_text('#!/bin/sh\nwhile ! test -e "$MS43_RUNTIME/close"; do sleep .1; done\n')
        fixture.chmod(0o700)
        e.activation.executable = str(fixture)
        try:
            e.desktop("flashing", {})
            proc = e.process
            self.assertTrue(wait_for(e.desktop_ready))
            for _ in range(2):
                with socket.socket(socket.AF_UNIX) as viewer:
                    viewer.settimeout(4)
                    viewer.connect(str(e.rfb))
                    self.assertTrue(exact(viewer, 12).startswith(b"RFB "))
                self.assertIsNone(proc.poll())
                e.tick()
                self.assertIs(e.process, proc)
            self.assertRaises(ValueError, e.desktop, "tuning", {})
            self.assertRaises(ValueError, e.choose, "")
            self.assertRaises(ValueError, e.request_shutdown)
            self.assertEqual(e.owner, "flashing")
        finally:
            (e.run / "close").touch()
            if e.process:
                e.process.wait(timeout=10)
                e.tick()
        self.assertIsNone(e.process)
        self.assertFalse(e.ready_file.exists())
