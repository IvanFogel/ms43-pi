#!/usr/bin/python3 -I
"""Handle two Pi 3B+ kernel faults without granting the logger hardware privileges."""
from collections import deque
import json
from pathlib import Path
import re
import subprocess as sp
import time


VOLTAGE = r"hwmon (hwmon[0-9]+): Undervoltage detected!"
TIMEOUT = "Bluetooth: hci0: Opcode 0x0c03 failed: -110"


def powered():
    result = sp.run(["/usr/bin/busctl", "--system", "--timeout=4", "get-property", "org.bluez",
                     "/org/bluez/hci0", "org.bluez.Adapter1", "Powered"],
                    capture_output=True, timeout=6)
    if result.returncode == 0:
        return {b"b false": False, b"b true": True}.get(result.stdout.strip())
    return None


class Board:
    def __init__(self, sysfs=Path("/sys"), history=None):
        self.sysfs = sysfs
        self.history = history
        self.limited = False
        self.failures = deque(maxlen=3)
        self.retries = 0
        self.next_retry = 0

    def reduce_load(self, sensor, stamp):
        name = self.sysfs / "class/hwmon" / sensor / "name"
        if not name.is_file() or name.read_text().strip() != "rpi_volt":
            return
        if self.history is not None:
            tmp = self.history.with_suffix(".tmp")
            try:
                tmp.write_text(str(int(stamp)))
                tmp.replace(self.history)
            except OSError:
                print("Could not save the last voltage alarm in RAM.", flush=True)
        if self.limited:
            return
        policy = self.sysfs / "devices/system/cpu/cpufreq/policy0"
        ceiling = policy / "scaling_max_freq"
        if (int(ceiling.read_text()) > 900000 >= int((policy / "scaling_min_freq").read_text())
                and "900000" in (policy / "scaling_available_frequencies").read_text().split()):
            ceiling.write_text("900000\n")
            self.limited = True
            print("Pi undervoltage detected. Limited the CPU to 900 MHz for this boot.", flush=True)

    def recover(self):
        # A failed HCI reset left this onboard controller unpowered. Only rebind
        # its UART. Never touch a USB device, clear a bond or restart a desktop.
        hci = self.sysfs / "class/bluetooth/hci0"
        dev = self.sysfs / "bus/serial/devices/serial0-0"
        driver = self.sysfs / "bus/serial/drivers/hci_uart_bcm"
        if (not dev.samefile(hci / "device") or not driver.samefile(dev / "driver")
                or (dev / "modalias").read_text().strip() != "of:NbluetoothT(null)Cbrcm,bcm43438-bt"):
            return
        switches = list(hci.glob("rfkill*"))
        if (len(switches) != 1 or any((switches[0] / key).read_text().strip() != "0"
                                      for key in ("soft", "hard")) or powered() is not False):
            return
        print("Onboard Bluetooth stopped responding. Reinitialising its UART.", flush=True)
        (driver / "unbind").write_text("serial0-0\n")
        try:
            time.sleep(1)
        finally:
            (driver / "bind").write_text("serial0-0\n")

    def event(self, message, stamp, now):
        match = re.fullmatch(VOLTAGE, message)
        if match:
            self.reduce_load(match[1], stamp)
        if (message != TIMEOUT or not 0 <= now - stamp <= 15
                or self.retries >= 3 or now < self.next_retry):
            return
        self.failures.append(stamp)
        if len(self.failures) == 3 and stamp - self.failures[0] <= 20:
            self.failures.clear()
            self.next_retry = now + 120
            self.retries += 1
            self.recover()


def main():
    model = Path("/sys/firmware/devicetree/base/model")
    if not model.is_file() or not model.read_bytes().startswith(b"Raspberry Pi 3 Model B Plus"):
        return
    board = Board(history=Path("/run/ms43-board/last-low"))
    # Kernel messages only. Read early supply alarms from this boot too.
    command = ["/usr/bin/journalctl", "--dmesg", "--boot", "--follow", "--no-tail", "--no-pager",
               "--output=json", "--output-fields=MESSAGE", "--grep=^(" + VOLTAGE + "|" + TIMEOUT + ")$"]
    with sp.Popen(command, stdout=sp.PIPE) as stream:
        for line in stream.stdout:
            try:
                record = json.loads(line)
                board.event(record["MESSAGE"], int(record["__MONOTONIC_TIMESTAMP"]) / 1e6, time.monotonic())
            except (KeyError, TypeError, OSError, ValueError, sp.SubprocessError) as exc:
                print("Pi hardware event skipped:", type(exc).__name__, flush=True)
        raise RuntimeError("Kernel event stream stopped")


if __name__ == "__main__":
    main()
