"""Reproduce the two faults observed on the Pi 3B+ without accessing host devices."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location("board", Path(__file__).parents[1] / "image/system/board.py")
board = importlib.util.module_from_spec(spec)
spec.loader.exec_module(board)


class BoardTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.board = board.Board(self.root, self.root / "last-low")
        self.policy = self.root / "devices/system/cpu/cpufreq/policy0"
        self.policy.mkdir(parents=True)
        self.limit = self.policy / "scaling_max_freq"
        self.limit.write_text("1400000")
        (self.policy / "scaling_min_freq").write_text("600000")
        (self.policy / "scaling_available_frequencies").write_text("600000 900000 1400000")
        self.volt = self.root / "class/hwmon/hwmon4"
        self.volt.mkdir(parents=True)
        (self.volt / "name").write_text("rpi_volt\n")
        self.low = "hwmon hwmon4: Undervoltage detected!"
        self.failure = "Bluetooth: hci0: Opcode 0x0c03 failed: -110"

    def event(self, when, message, now=None):
        self.board.event(message, when, when if now is None else now)

    def test_voltage_alarm_lowers_ceiling_once_and_ignores_an_unrelated_sensor(self):
        self.event(10, "hwmon hwmon2: Undervoltage detected!")
        self.assertEqual(self.limit.read_text(), "1400000")
        self.event(12, self.low)
        self.assertEqual(int(self.limit.read_text()), 900000)
        self.event(14, "hwmon hwmon4: Voltage normalised")
        self.assertEqual(int(self.limit.read_text()), 900000)
        self.limit.write_text("600000")
        self.event(16, self.low)
        self.assertEqual(int(self.limit.read_text()), 600000)
        self.assertEqual(self.board.history.read_text(), "16")

    def test_never_raises_a_lower_limit_or_sets_an_unsupported_speed(self):
        self.limit.write_text("700000")
        self.event(12, self.low)
        self.assertEqual(int(self.limit.read_text()), 700000)
        self.limit.write_text("1400000")
        (self.policy / "scaling_available_frequencies").write_text("600000 1400000")
        self.event(15, self.low)
        self.assertEqual(int(self.limit.read_text()), 1400000)

    def test_only_recent_repeated_controller_timeouts_retry_and_back_off(self):
        with patch.object(self.board, "recover") as reset:
            for when in (1, 2, 3):
                self.event(when, self.failure, now=93)
            for when in (100, 103, 105):
                self.event(when, self.failure.replace("hci0", "hci1"))
            for when in (110, 150, 152):
                self.event(when, self.failure)
            reset.assert_not_called()
            self.event(154, self.failure)
            reset.assert_called_once()
            for when in (155, 160, 165, 250, 252, 254, 260):
                self.event(when, self.failure)
            reset.assert_called_once()
            for when in (280, 284, 288, 410, 414, 419, 600, 603, 606):
                self.event(when, self.failure)
            self.assertEqual(reset.call_count, 3)

    def test_recovery_checks_exact_onboard_driver_and_power_state(self):
        dev = self.root / "bus/serial/devices/serial0-0"
        driver = self.root / "bus/serial/drivers/hci_uart_bcm"
        hci = self.root / "class/bluetooth/hci0"
        for folder in (dev, driver, hci / "rfkill3"):
            folder.mkdir(parents=True)
        (hci / "device").symlink_to(dev)
        (dev / "driver").symlink_to(driver)
        (dev / "modalias").write_text("of:NbluetoothT(null)Cbrcm,bcm43438-bt\n")
        soft = hci / "rfkill3/soft"
        soft.write_text("0")
        (hci / "rfkill3/hard").write_text("0")
        with patch.object(board, "powered", return_value=True) as power, patch.object(board.time, "sleep"):
            self.board.recover()
            power.return_value = None
            self.board.recover()
            power.return_value = False
            soft.write_text("1")
            self.board.recover()
            soft.write_text("0")
            (hci / "device").unlink()
            (hci / "device").symlink_to(self.policy)
            self.board.recover()
            self.assertFalse((driver / "unbind").exists())
            (hci / "device").unlink()
            (hci / "device").symlink_to(dev)
            self.board.recover()
            self.assertEqual((driver / "unbind").read_text().strip(), "serial0-0")
            self.assertEqual((driver / "bind").read_text().strip(), "serial0-0")
