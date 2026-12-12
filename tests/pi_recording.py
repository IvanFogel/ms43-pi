#!/usr/bin/env python3
"""Exercise the installed ARM logger on an isolated PTY. Never open a USB port."""
import csv
import hashlib
import os
from pathlib import Path
import pty
import select
import threading
import time

from ms43pi.engine import Adapter, Engine
from ms43pi.storage import IDS, Library
from simulated_adapter import reply


def respond(master, stop, ended):
    buffer = bytearray()
    while not stop.is_set():
        if not select.select([master], [], [], .2)[0]:
            continue
        buffer.extend(os.read(master, 2048))
        while len(buffer) >= 2 and len(buffer) >= buffer[1]:
            if not 4 <= buffer[1] <= 20:
                raise ValueError("Invalid fixture request")
            packet = bytes(buffer[:buffer[1]])
            del buffer[:len(packet)]
            response = reply(packet)
            if not response:
                raise ValueError("Unexpected fixture request")
            if len(response) > 4:
                time.sleep(.095)
            os.write(master, packet + response)
            if packet.hex() == "120891002580002e":
                ended.set()


def main():
    if os.geteuid() == 0 or any(Path("/dev").glob("ttyUSB*")) or any(Path("/dev").glob("ttyACM*")):
        raise SystemExit("Run as a non-root user with PrivateDevices=yes")
    destination = Path.cwd()
    if any(destination.iterdir()):
        raise SystemExit("Use an empty, dedicated test folder")
    master, slave = pty.openpty()
    port = os.ttyname(slave)
    if not port.startswith("/dev/pts/"):
        raise ValueError("Expected a private pseudo-terminal")
    stop, ended = threading.Event(), threading.Event()
    responder = threading.Thread(target=respond, args=(master, stop, ended), daemon=True)
    responder.start()
    fixture = Adapter("fixture", "Simulated MS43X001", port)
    engine = Engine(Library(destination / "fixture"), destination / "run", find=lambda: [fixture])
    try:
        engine.tick()
        deadline = time.monotonic() + 40
        while not engine.status()["samples"]["recording"]:
            if engine.process.poll() is not None or time.monotonic() >= deadline:
                raise RuntimeError("The fixture failed to start")
            time.sleep(.2)
        first = engine.status()["samples"]
        start = time.monotonic()
        while time.monotonic() - start < 100:
            time.sleep(1)
            engine.tick()
            state = engine.status()["samples"]
            if not state["recording"] or state["active"] != first["active"] or len(state["values"]) != 96:
                raise RuntimeError("The recording was interrupted")
        print("Simulated samples over 100 seconds:", state["sequence"] - first["sequence"], flush=True)
    finally:
        engine._stop_logger()
        stop.set()
        responder.join(1)
        os.close(slave)
        os.close(master)
    if not ended.is_set():
        raise RuntimeError("Logger did not release its simulated session")
    path, = (destination / "fixture/logs").glob("*.csv")
    with path.open(newline="") as stream:
        rows = csv.reader(stream)
        if tuple(next(rows)[4:]) != IDS:
            raise RuntimeError("Wrong columns")
        previous = -1
        for index, row in enumerate(rows):
            if len(row) != 100 or int(row[0]) < previous or int(row[3]) != index or not all(row[4:]):
                raise RuntimeError("Incomplete or out-of-order sample")
            previous = int(row[0])
    if previous < 99000:
        raise RuntimeError("Recording too short")
    path = path.rename(destination / "SIMULATED-MS43X001.csv")
    with path.open("rb") as stream:
        print("Verified", index + 1, "rows,", previous, "ms,", hashlib.file_digest(stream, "sha256").hexdigest())


if __name__ == "__main__":
    main()
