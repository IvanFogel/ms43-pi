#!/usr/bin/env python3
"""Boot a disposable SD-Card image twice. Never pass a host device to QEMU."""
import argparse
import gzip
from pathlib import Path
import re
import struct
import subprocess as sp
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "installer"))
from install import choose_size
from seed import BootVolume, generate, set_capacity

MIB = 1024 * 1024
CAPACITY = 8192 * MIB


def prepare(work, image, package, mode, link=False, wifi=None, maps=False):
    if not image.is_file() or image.is_symlink():
        raise ValueError("An ordinary, unpersonalized .img file is required")
    size = choose_size(mode, image.stat().st_size, CAPACITY)
    card = work / "card.img"
    sp.run(["cp", "--reflink=auto", image, card], check=True)
    with card.open("r+b") as output:
        first_sector, = struct.unpack_from("<I", output.read(512), 486)
        fat = BootVolume(output)
        pair = generate()
        if wifi:
            pair["wifi"] = wifi
        fat.provision(pair, package)
        set_capacity(output, size)
        cmdline = fat.read(b"CMDLINE TXT").decode("ascii").strip()
        output.truncate(CAPACITY)
        offset = fat.start
    fs = f"{card}@@{offset}"
    test = "link-guest.sh" if link else "boot-guest.sh"
    sp.run(["mcopy", "-o", "-i", fs, ROOT / "tests" / test, "::CHECK.SH"], check=True)
    if link:
        sp.run(["mcopy", "-o", "-i", fs, ROOT / "tests/simulated_adapter.py", "::FIXTURE.PY"], check=True)
        if maps:
            sp.run(["mcopy", "-o", "-i", fs, ROOT / "tests/map_fixture.py", "::MAPS.PY"], check=True)
            cmdline += " ms43.maps=bench"
    if wifi:
        sp.run(["mcopy", "-o", "-i", fs, ROOT / "tests/wifi-guest.sh", "::WIFI.SH"], check=True)

    def contents(filename):
        return sp.check_output(["mtype", "-i", fs, "::"+filename])

    (work / "Image").write_bytes(gzip.decompress(contents("kernel8.img")))
    (work / "initramfs8").write_bytes(contents("initramfs8"))
    dtb = work / "pi.dtb"
    dtb.write_bytes(contents("bcm2710-rpi-3-b-plus.dtb"))
    # This QEMU machine has no Broadcom UART Bluetooth controller or watchdog.
    for node in ("/soc/serial@7e201000/bluetooth", "/soc/watchdog@7e100000"):
        sp.run(["fdtput", "-t", "s", dtb, node, "status", "disabled"], check=True)
    sp.run(["fdtput", "-t", "s", dtb, "/chosen", "stdout-path", "serial1:115200n8"], check=True)
    cmdline = cmdline.replace("quiet", "").replace("console=tty1", "console=ttyAMA1,115200")
    cmdline += (' ms43.test=disposable panic=5 systemd.wants=kernel-command-line.service'
                ' systemd.run="/bin/bash /boot/firmware/CHECK.SH" systemd.run_success_action=none'
                ' systemd.run_failure_action=none systemd.show_status=yes'
                ' systemd.mask=serial-getty@ttyAMA1.service systemd.journald.forward_to_console=1'
                ' systemd.default_standard_output=journal+console')
    if package:
        cmdline += " ms43.fixture=flasher"
    if wifi:
        cmdline += " ms43.fixture=wifi"
    return cmdline, (size * MIB if size else CAPACITY) - first_sector*512


def virtual_board(cmdline):
    return ["qemu-system-aarch64", "-machine", "raspi3b", "-display", "none", "-serial", "stdio",
           "-monitor", "none", "-nic", "none", "-no-reboot", "-kernel", "Image", "-initrd", "initramfs8",
           "-dtb", "pi.dtb", "-drive", "file=card.img,if=sd,format=raw", "-append", cmdline]


def boot(work, cmdline, expected, cycle):
    filename = work / f"console-{cycle}.log"
    # Keep guest CPUs on one TCG thread. Under concurrent test load QEMU
    # 11.1 occasionally stopped advancing the Pi timer before local-fs.target.
    cmd = virtual_board(cmdline) + ["-accel", "tcg,thread=single"]
    with filename.open("xb") as log, sp.Popen(cmd, cwd=work, stdin=sp.DEVNULL, stdout=log,
                                              stderr=sp.STDOUT) as vm:
        try:
            end = time.monotonic() + 480
            while vm.poll() is None and time.monotonic() < end:
                data = filename.read_bytes()
                # The emulated board has no power switch. Stop once systemd has
                # unmounted the filesystems and reached the power-off target.
                if b"Reached target poweroff.target" in data and b"Unmount All Filesystems" in data:
                    break
                time.sleep(.2)
        finally:
            if vm.poll() is None:
                vm.terminate()
                try:
                    vm.wait(timeout=8)
                except sp.TimeoutExpired:
                    vm.kill()
                    vm.wait()
    text = filename.read_text(errors="replace").replace("\r", "")
    text = re.sub(r"\x1b\[[0-9;]*m", "", text)
    required = ["MS43_FIRST_BOOT_OK" if cycle == 1 else "MS43_REBOOT_OK", "MS43_BOOT_RESULT_0",
                "MS43_OFFLINE_OK", "MS43_CLOCK_OK", "Unmounted var-lib-ms43.mount", "Unmount All Filesystems",
                "Reached target poweroff.target"]
    found = re.search(r"MS43_DATA_BYTES_(\d+)", text)
    wifi = "ms43.fixture=wifi" in cmdline
    if wifi:
        required.extend(["MS43_WIFI_SSH_OK", "MS43_DUAL_SOCKETS_OK"])
    # growpart may reserve the final few sectors in an automatic layout.
    size = int(found[1]) if found else 0
    if not all(token in text for token in required) or not 0 <= expected - size < MIB:
        lines = [line[:180] for line in text.splitlines()
                 if any(k in line for k in ("ms43", "failed", "error", "MS43_", "squashfs", "kernel panic"))
                 and "machine_id=" not in line]
        print("\n".join(lines[-30:]), file=sys.stderr)
        raise RuntimeError(f"Boot {cycle} failed. Data bytes {size}, expected {expected}")
    network = "WPA2, DHCP and Wi-Fi SSH" if wifi else "no IP listeners"
    print(f"Boot {cycle} passed · {size/MIB:.1f} MiB data · {network} · unmounted", flush=True)


def virtual_wifi():
    import secrets
    from install import wifi_profile
    return wifi_profile('Pi "test" réseau', secrets.token_urlsafe(24), "SE")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, default=ROOT / "out/ms43pi.img")
    parser.add_argument("--size-mib", default="auto")
    parser.add_argument("--flasher-deb", type=Path)
    parser.add_argument("--wifi", action="store_true", help="Test WPA2 and SSH on two isolated virtual radios")
    args = parser.parse_args()
    package = args.flasher_deb.read_bytes() if args.flasher_deb else b""
    (ROOT / ".build").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / ".build") as directory:
        work = Path(directory)
        wifi = virtual_wifi() if args.wifi else None
        cmdline, expected = prepare(work, args.image, package, args.size_mib, wifi=wifi)
        for cycle in (1, 2):
            boot(work, cmdline, expected, cycle)


if __name__ == "__main__":
    main()
