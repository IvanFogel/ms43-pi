#!/usr/bin/env python3
"""Pair an isolated Android AVD with a disposable ARM board and synthetic samples."""
import argparse
from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import re
import select
import socket
import subprocess as sp
import tempfile
import time

from boot_test import ROOT, prepare, virtual_board, virtual_wifi
from install import pairing_screen
from seed import BootVolume, unpack


def camera_fixture(work, seed):
    """Render the installer's actual terminal output for a disposable AVD's imagefile camera."""
    data = io.StringIO()
    with redirect_stdout(data):
        pairing_screen(seed, False)
    lines = [line for line in data.getvalue().splitlines() if line.startswith("\x1b[")]
    rows = [bytes(0 if col == "40" else 255 for col in re.findall(r"\x1b\[(40|107)m", row)
                  for _ in range(5)) for row in lines]
    width = 5 * len(rows)
    picture = f"P5\n{width} {width}\n255\n".encode() + b"".join(row * 5 for row in rows)
    frame = work / "pairing.png"
    # The API 35 AVD rotates and crops the left square of its 1280x720 back camera.
    sp.run(["magick", "pgm:-", "-gravity", "center", "-background", "white",
            "-extent", "720x720", "-gravity", "west", "-extent", "1280x720",
            "PNG24:" + str(frame)], input=picture, check=True)
    print("Start the test AVD with -camera-back imagefile:" + str(frame), flush=True)


def connect_radio(sim, avd):
    deadline = time.monotonic() + (300 if avd else 0)
    while True:
        try:
            match = re.search(r"^hci[.]port=(\d+)$", sim.read_text(), re.M)
            if not match:
                raise ValueError("Missing emulator HCI port")
            # First let the AVD attach its own controller. Connecting the
            # simulated Pi before Android can leave BlueZ without an address.
            if avd:
                status = sp.run(["adb", "-s", avd, "shell", "getprop", "sys.boot_completed"],
                                capture_output=True, timeout=10)
                if status.returncode or status.stdout.strip() != b"1":
                    raise ValueError("Waiting for the test AVD to boot")
            return socket.create_connection(("127.0.0.1", int(match[1])), timeout=10)
        except (OSError, ValueError, sp.TimeoutExpired):
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)


def cycle(work, cmdline, radio, number):
    # Keep one simulated USB radio powered through the board power cycle.
    # No host USB/serial device is exposed to QEMU.
    console = work / f"console-{number}.log"
    endpoint, guest = socket.socketpair()
    with endpoint, guest, console.open("xb") as log:
        command = virtual_board(cmdline + " systemd.mask=ms43.service")
        command += ["-chardev", f"socket,id=bt,fd={guest.fileno()}",
                    "-device", "usb-serial,chardev=bt,serial=TestRadio,always-plugged=on"]
        print("Starting virtual Pi", number, flush=True)
        with sp.Popen(command, cwd=work, stdin=sp.DEVNULL, stdout=log, stderr=sp.STDOUT,
                      pass_fds=(guest.fileno(),)) as vm:
            guest.close()
            try:
                offset = 0
                end = time.monotonic() + 1800
                while vm.poll() is None and time.monotonic() < end:
                    data = console.read_bytes()
                    if b"Reached target poweroff.target" in data and b"Unmount All Filesystems" in data:
                        if b"MS43_LINK_STARTED" not in data:
                            raise RuntimeError("Radio startup failed")
                        print("Clean power-off", flush=True)
                        return
                    if b"MS43_UNEXPECTED_LISTENER" in data:
                        raise RuntimeError("Unexpected TCP listener")
                    if b"MS43_WIFI_FAILED_" in data:
                        raise RuntimeError("Virtual Wi-Fi check failed")
                    completed = data.rfind(b"\n") + 1
                    for line in data[offset:completed].splitlines():
                        if line.startswith((b"MS43_LINK_STARTED", b"MS43_SAMPLE", b"MS43_WIFI_SSH_OK")):
                            print(line.decode("ascii", "replace"), flush=True)
                    offset = completed
                    for source in select.select([endpoint, radio], [], [], .15)[0]:
                        packet = source.recv(65536)
                        if not packet:
                            raise RuntimeError("Radio disconnected")
                        (endpoint if source is radio else radio).sendall(packet)
                raise RuntimeError("Test timed out or virtual board exited unexpectedly")
            finally:
                if vm.poll() is None:
                    vm.terminate()
                    try:
                        vm.wait(timeout=8)
                    except sp.TimeoutExpired:
                        vm.kill()
                        vm.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--flasher-deb", type=Path)
    parser.add_argument("--size-mib", default="auto")
    parser.add_argument("--wifi", action="store_true", help="Include an isolated WPA2 network and SSH check")
    parser.add_argument("--cycles", type=int, choices=(1, 2), default=2)
    parser.add_argument("--maps", action="store_true", help="Simulate an isolated three-slot ECU at zero speed and RPM")
    parser.add_argument("--show-code", action="store_true", help="Display the temporary AVD pairing code on a private terminal")
    parser.add_argument("--camera-fixture", metavar="EMULATOR",
                        help="Create a temporary QR camera frame, then wait for e.g. emulator-5580")
    args = parser.parse_args()
    if args.camera_fixture and not re.fullmatch(r"emulator-[0-9]{1,5}", args.camera_fixture):
        parser.error("The QR camera test requires an emulator serial")
    sim = Path(os.environ["XDG_RUNTIME_DIR"]) / "netsim.ini"
    package = args.flasher_deb.read_bytes() if args.flasher_deb else b""
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="link-", dir=ROOT / ".build") as directory:
        work = Path(directory)
        cmdline, _ = prepare(work, ROOT / "out/ms43pi.img", package, args.size_mib, link=True,
                             wifi=virtual_wifi() if args.wifi else None, maps=args.maps)
        with (work / "card.img").open("rb") as f:
            seed, _ = unpack(io.BytesIO(BootVolume(f).read(b"MS43    DAT")))
        print("Disposable SD-Card", directory, flush=True)
        print("Android Bluetooth name", seed["name"], flush=True)
        if args.show_code:
            if not os.isatty(1):
                raise ValueError("Use a private terminal for the pairing code")
            print("Temporary code", seed["code"], flush=True)
        if args.camera_fixture:
            camera_fixture(work, seed)
        with connect_radio(sim, args.camera_fixture) as radio:
            for number in range(1, args.cycles + 1):
                cycle(work, cmdline, radio, number)


if __name__ == "__main__":
    main()
