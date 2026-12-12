"""Contract checks with no physical Bluetooth, serial ports or ECU access."""
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from ms43pi import activation, desktop
from ms43pi.storage import Library


class ActivationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.activation = activation.Activation(Library(self.root), {})
        self.activation.path.parent.mkdir()
        self.activation.marker.parent.mkdir()

    def test_only_unique_labelled_ids(self):
        value = "example-test-id-A6"
        prompt = "To be activated, enter the following Hardware ID: " + value + "\r\n"
        self.assertEqual(activation.extract_id(prompt), value)
        for text in (value, "HWID: ?", "Version: 1.6.1", prompt + "HWID: different-id", "Hardware ID: text example"):
            self.assertIsNone(activation.extract_id(text))
        self.assertEqual(activation.verdict("To be activated. Activation page. Hardware ID: x\nLoad License\n"
                                           "Full Read\nPartial Read", True), "rejected")

    def test_unmodified_flasher_in_private_interpreter(self):
        fake = self.root / "qemu"
        fake.touch()
        binary = self.root / "flasher"
        binary.touch()
        proc = self.root / "proc"
        proc.mkdir()
        (proc / "exe").symlink_to(fake)
        with patch.object(activation, "OFFICIAL", str(binary)), patch.object(activation, "EMULATOR", str(fake)):
            expected = activation.launcher(str(binary))
            (proc / "cmdline").write_bytes(b"\0".join(v.encode() for v in expected)+b"\0")
            self.assertTrue(activation.matches_process(proc, str(binary)))
            (proc / "cmdline").write_bytes(b"\0".join(v.encode() for v in [*expected[:-1], "/tmp/other"])+b"\0")
            self.assertFalse(activation.matches_process(proc, str(binary)))

    def test_only_the_official_flasher_gets_a_bounded_signal_queue(self):
        argv = activation.launcher(activation.OFFICIAL)
        launch = desktop.application_command(argv)
        self.assertEqual(launch[-len(argv):], argv)
        self.assertEqual(desktop.application_command(["/opt/ms43-tuner/MS43Logger.AvaloniaApp"]),
                         ["/opt/ms43-tuner/MS43Logger.AvaloniaApp"])
        other = [*argv[:-1], "/tmp/other"]
        self.assertEqual(desktop.application_command(other), other)
        before = resource.getrlimit(resource.RLIMIT_SIGPENDING)
        code = "import resource; print(*resource.getrlimit(resource.RLIMIT_SIGPENDING))"
        result = subprocess.check_output([*launch[:-len(argv)], sys.executable, "-c", code], text=True)
        self.assertEqual(tuple(map(int, result.split())), (1, before[1]))
        self.assertEqual(resource.getrlimit(resource.RLIMIT_SIGPENDING), before)

    def observe(self, text, identified=False):
        a = self.activation
        with patch.object(activation, "inspect_official", return_value=(text, None, identified)):
            a.check()
            deadline = time.monotonic() + 2
            while a.busy.locked() and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertFalse(a.busy.locked())
        return a.state()["state"]

    def test_import_needs_fresh_official_session_and_positive_evidence(self):
        a = self.activation
        a.start_session()
        a.path.write_bytes(b"test-fixture-1")
        self.assertEqual(self.observe("Full Read\nPartial Read", True), "unverified")
        a.start_session()
        self.assertEqual(self.observe("Successfully loaded the new license"), "unverified")
        self.assertEqual(self.observe("Full Read\nPartial Read"), "unverified")
        self.assertEqual(self.observe("Partial Read", True), "unverified")
        self.assertEqual(self.observe("Full Read\nPartial Read", True), "activated")
        fresh = activation.Activation(Library(self.root), {})
        self.assertEqual(fresh.state()["state"], "activated")
        a.path.write_bytes(b"test-fixture-2")
        self.assertEqual(fresh.state()["state"], "unverified")
        a.start_session()
        self.assertEqual(self.observe("Invalid license."), "rejected")
        self.assertEqual(len(list(a.path.parent.glob("previous-*.lic"))), 2)
        a.path.unlink()
        self.assertEqual(fresh.state()["state"], "awaiting")

    def test_assisted_picker_does_not_type_into_the_main_window(self):
        a = self.activation
        a.candidate.write_bytes(b"test-fixture")
        with patch.object(activation.sp, "run") as run:
            run.return_value.stdout = "MS4x Flasher"
            a.choose()
            self.assertEqual(run.call_count, 1)
            self.assertIn("Load License", a.hint)


class BluetoothTest(unittest.TestCase):
    def test_bluez_variant_setter_and_pairing_window(self):
        from ms43pi.bluetooth import ADAPTER, PROPS, Radio
        radio = Radio.__new__(Radio)
        radio.bus = Mock()
        radio.registered = True
        radio.window = None
        radio.name = "MS43Pi-TEST"
        props, manager = Mock(), Mock()
        live = {"Powered": False}
        manager.GetManagedObjects.return_value = {"/test": {ADAPTER: live}}

        def set_value(interface, key, value, *, signature):
            self.assertEqual(signature, "ssv")
            self.assertEqual(interface, ADAPTER)
            live[key] = value

        props.Set.side_effect = set_value
        radio.interface = lambda path, name: props if name == PROPS else manager
        with patch("ms43pi.bluetooth.time.monotonic", return_value=200):
            self.assertTrue(radio.refresh())
            self.assertEqual(live["Alias"], radio.name)
            self.assertTrue(live["Discoverable"] and live["Powered"] and live["Pairable"])
            radio.paired()
            self.assertFalse(live["Discoverable"] or live["Pairable"])
            radio.window = 199
            self.assertFalse(radio.can_pair())
