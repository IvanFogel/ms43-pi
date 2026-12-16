"""Fake MS43X001 samples on a new PTY in the disposable ARM guest only."""
import fcntl
import functools
import grp
import math
import operator
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import termios
import time

# Linux asm-generic _IOR('T', 0x40, int). Used only on our own pseudo-terminal.
TIOCGEXCL = 0x80045440


def reset_pty_speed(slave):
    """Restore a released test PTY before another client sets 9600 with even parity.

    Linux PTYs discard PARENB. Some kernels reject tcsetattr if that bit
    would be the only change. A different speed makes the next change real.
    """
    attrs = termios.tcgetattr(slave)
    attrs[4:6] = [termios.B38400, termios.B38400]
    termios.tcsetattr(slave, termios.TCSANOW, attrs)


def channels(maps):
    data = bytearray(73)
    if maps is None:
        data[4:6] = int(2350+850*math.sin(time.monotonic()*.8)).to_bytes(2, "little")
        data[6] = 45
    data[11:13] = bytes([175, 181])
    data[63] = 136
    data[66] = 147
    return data


def reply(request, maps=None):
    payload = bytes(request[2:-1])
    if request.hex() in ("12089101e848002a", "120891002580002e"):
        return bytes.fromhex("1204a0b6")
    if request == bytes.fromhex("12050bb0ac"):
        body = b"\xa0" + channels(maps)
    elif maps is None:
        return None
    elif payload == b"\x6d\x0b":
        # Tuner polls the stock channels and an idle watch record in one frame.
        body = b"\xa0" + channels(maps) + bytes(11)
    elif payload.startswith(b"\x6d\x0c") and len(payload) == 5:
        body = b"\xa0" + payload[2:]
    else:
        body = maps.respond(payload)
        if body is None:
            return None
    response = bytes([0x12, len(body) + 3]) + body
    return response + bytes([functools.reduce(operator.xor, response)])


def main():
    if ("ms43.test=disposable" not in Path("/proc/cmdline").read_text()
            or not Path("/dev/testhci").is_char_device()
            or not any(p.read_text().strip() == "QEMU USB SERIAL" for p in Path("/sys/bus/usb/devices").glob("*/product"))):
        raise SystemExit("Use only inside tools/link_test.py")
    master, slave = pty.openpty()
    os.fchown(slave, 0, grp.getgrnam("dialout").gr_gid)
    os.fchmod(slave, 0o660)
    os.symlink(os.ttyname(slave), "/dev/ttyUSB42")
    base = Path("/run/tty-fixture")
    base.mkdir()
    for path in Path("/sys/class/tty").iterdir():
        if path.is_symlink() and path.name != "ttyUSB0":
            (base / path.name).symlink_to(path.resolve())
    port = base / "ttyUSB42/device"
    port.mkdir(parents=True)
    (port / "idVendor").write_text("0403")
    (port / "idProduct").write_text("6001")
    subprocess.run(["mount", "--bind", base, "/sys/class/tty"], check=True)
    maps = None
    if "ms43.maps=bench" in Path("/proc/cmdline").read_text().split():
        import runpy
        fixture = runpy.run_path("/boot/firmware/MAPS.PY")["Fixture"]
        maps = fixture("/opt/ms43-tuner/MS43Logger.AvaloniaApp")
    Path("/run/fixture-ready").touch()
    buffer = bytearray()
    exclusive = False
    while True:
        ready, _, _ = select.select([master], [], [], .08)
        locked, = struct.unpack("i", fcntl.ioctl(slave, TIOCGEXCL, bytes(4)))
        if exclusive and not locked:
            reset_pty_speed(slave)
            buffer.clear()
        exclusive = bool(locked)
        if ready:
            buffer.extend(os.read(master, 2048))
        while len(buffer) >= 2:
            if buffer[0] != 0x12 or not 4 <= buffer[1] <= 20:
                del buffer[0]
                continue
            if len(buffer) < buffer[1]:
                break
            packet = buffer[:buffer[1]]
            del buffer[:len(packet)]
            response = reply(packet, maps)
            if response:
                os.write(master, packet + response)


if __name__ == "__main__":
    main()
