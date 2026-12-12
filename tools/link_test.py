#!/usr/bin/env python3
"""Pair an isolated Android AVD with a disposable ARM board and synthetic samples."""
import argparse
import io
import os
from pathlib import Path
import re
import select
import socket
import subprocess as sp
import tempfile
import time

from boot_test import ROOT, prepare, virtual_board
from seed import BootVolume, unpack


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
                    completed = data.rfind(b"\n") + 1
                    for line in data[offset:completed].splitlines():
                        if line.startswith((b"MS43_LINK_STARTED", b"MS43_SAMPLE")):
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
    parser.add_argument("--cycles", type=int, choices=(1, 2), default=2)
    parser.add_argument("--show-code", action="store_true", help="Display the temporary AVD pairing code on a private terminal")
    args = parser.parse_args()
    sim = Path(os.environ["XDG_RUNTIME_DIR"]) / "netsim.ini"
    port = int(re.search(r"^hci[.]port=(\d+)$", sim.read_text(), re.M)[1])
    package = args.flasher_deb.read_bytes() if args.flasher_deb else b""
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="link-", dir=ROOT / ".build") as directory:
        work = Path(directory)
        cmdline, _ = prepare(work, ROOT / "out/ms43pi.img", package, args.size_mib, link=True)
        with (work / "card.img").open("rb") as f:
            seed, _ = unpack(io.BytesIO(BootVolume(f).read(b"MS43    DAT")))
        print("Disposable card", directory, flush=True)
        print("Android Bluetooth name", seed["name"], flush=True)
        if args.show_code:
            if not os.isatty(1):
                raise ValueError("Use a private terminal for the pairing code")
            print("Temporary code", seed["code"], flush=True)
        with socket.create_connection(("127.0.0.1", port), timeout=10) as radio:
            for number in range(1, args.cycles + 1):
                cycle(work, cmdline, radio, number)


if __name__ == "__main__":
    main()
