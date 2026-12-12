#!/usr/bin/env python3
"""Exercise the actual Ethernet updater with a disposable virtual SD-Card and pinned SSH server."""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import pty
import re
import select
import signal
import socket
import subprocess as sp
import sys
import tempfile
import time

from boot_test import ROOT, prepare, virtual_board, BootVolume
from ssh_test import wait_for
from bootstrap_updates import HOOK
sys.path.insert(0, str(ROOT))
from image import update_release as build


def interactive(command, password):
    """Use a private terminal. Only send the password to expected, pinned SSH and sudo prompts."""
    pid, fd = pty.fork()
    if not pid:
        os.environ["LC_ALL"] = "C"
        os.execvp(command[0], command)
    buf, prompts = b"", 0
    try:
        until = time.monotonic() + 150
        while select.select([fd], [], [], max(0, until - time.monotonic()))[0]:
            try:
                chunk = os.read(fd, 8192)
            except OSError:
                chunk = b""
            if not chunk:
                break
            buf += chunk
            if re.search(rb"(?i)(?:ms43pi@[0-9.]+'s password:|\[sudo\] password for ms43pi:) *$", buf):
                prompts += 1
                if prompts > 3:
                    raise RuntimeError("Too many password prompts")
                os.write(fd, password.encode() + b"\n")
                buf += b"\n"
        else:
            raise TimeoutError("Update client timed out")
    except Exception:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        raise
    finally:
        os.close(fd)
        _, code = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(code), buf.replace(password.encode(), b"[private]").decode(
        errors="replace").replace("\r", "")


def check_script(work, legacy, digest):
    original = (ROOT / "tests/ssh-guest.sh").read_text()
    extra = '''
set -o pipefail
trap 'echo MS43_UPDATE_CHECK_FAILED_LINE_"${LINENO}"' ERR
if test -f /boot/firmware/ENROLL.PY && ! test -f /boot/firmware/MS43UP.PY; then
    python3 -I -B /boot/firmware/ENROLL.PY /boot/firmware/LOADER.PY DIGEST --apply
    python3 -I -B /boot/firmware/ENROLL.PY /boot/firmware/LOADER.PY DIGEST --apply
    test -e /var/lib/ms43/updates/previous-cmdline.txt
else
    test -s /run/ms43-release.json
    cat /run/ms43-release.json
    echo
    if ! grep -q factory /run/ms43-release.json; then
        test -f /usr/local/lib/ms43/board.py
        # A stopped unit may have been collected by the time we check it.
        journalctl -b -u ms43-board.service --no-pager -o cat | grep '^Started ms43-board.service'
        if grep -aq 'Raspberry Pi 3 Model B Plus' /sys/firmware/devicetree/base/model; then
            systemctl is-active ms43-board.service
        fi
    fi
fi
test -e /boot/firmware/MS43UP.PY
findmnt -rn -o OPTIONS /boot/firmware | grep -qw ro
if test -e /var/lib/ms43/updates/test-persist; then
    sha256sum --check --quiet /var/lib/ms43/updates/test-persist
else
    sha256sum /run/ms43-card/pairing.json /var/lib/ms43/ssh/password /etc/machine-id \\
        /boot/firmware/MS43UP.PY /boot/firmware/cmdline.txt >/var/lib/ms43/updates/test-persist
fi
'''.replace("DIGEST", digest)
    (work / "CHECK.SH").write_text(original.replace("echo MS43_WIRED_READY ", extra + "echo MS43_WIRED_READY ")
                                   .replace("{1..95}", "{1..420}")
                                   .replace("sync; systemctl --no-block poweroff", "sync"))
    files = [work / "CHECK.SH"]
    if legacy:
        (work / "ENROLL.PY").write_bytes((ROOT / "tools/bootstrap_updates.py").read_bytes())
        files.extend([work / "ENROLL.PY", work / "LOADER.PY"])
    sp.run(["mcopy", "-o", "-i", f"{work}/card.img@@{8 << 20}", *files, "::"], check=True)


def exercise(password, image, legacy=True, kit=None):
    if legacy:
        with image.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != "2c77db1c58af43591d2524e797a1bfb840016c77098133cad7378241e5b7079c":
                raise ValueError("Use the original, blank 77369a2 development image")
    with tempfile.TemporaryDirectory(dir=ROOT / ".build") as directory:
        work = Path(directory)
        command, _ = prepare(work, image, b"", "auto")
        key = build.signer(create=False)
        loader = build.loader(key)
        (work / "LOADER.PY").write_bytes(loader)
        check_script(work, legacy, hashlib.sha256(loader).hexdigest())
        if kit:
            package = kit / build.NAME
            version = json.loads((kit / "image.json").read_text())["sourceRevision"]
        else:
            package = work / build.NAME
            version = sp.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
            package.write_bytes(build.release(key, version))
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        hosts = work / "known hosts"
        client = [str((kit or ROOT) / "update-ms43pi.sh"), "127.0.0.1", "--port", str(port),
                  "--known-hosts", str(hosts)]
        def remote(action, expected, *args):
            if action == "stage" and not args and not kit:
                args = ("--package", str(package))
            code, out = interactive([*client, "--" + action, *args], password)
            if code or (expected and expected not in out):
                raise RuntimeError(f"Update command {action} failed ({code}): {out[-500:]}")
            print(f"  {action} passed", flush=True)

        for cycle in range(1, 6):
            cmdline = command
            if cycle > 1 and legacy:
                with (work / "card.img").open("rb") as f:
                    line = BootVolume(f).read(b"CMDLINE TXT")
                if not line.endswith(b" " + HOOK + b"\n"):
                    raise ValueError("Boot hook did not survive")
                cmdline += " " + HOOK.decode()
            cmd = virtual_board(cmdline) + [
                "-accel", "tcg,thread=multi", "-netdev",
                f"user,id=lan,restrict=on,ipv6=off,hostfwd=tcp:127.0.0.1:{port}-10.0.2.15:22",
                "-device", "usb-net,netdev=lan,bus=usb-bus.0,mac=00:16:3e:43:01:02"]
            log = work / f"update-{cycle}.log"
            print(f"Booting virtual Ethernet fixture {cycle}", flush=True)
            with log.open("xb") as f, sp.Popen(cmd, cwd=work, stdin=sp.DEVNULL,
                                               stdout=f, stderr=sp.STDOUT) as vm:
                try:
                    found = wait_for(vm, log, rb"MS43_WIRED_READY (ssh-ed25519 [A-Za-z0-9+/=]+)[\r\n ]", 500)
                    trusted = f"[127.0.0.1]:{port} ".encode() + found[1] + b"\n"
                    if cycle == 1:
                        hosts.write_bytes(trusted)
                    elif hosts.read_bytes() != trusted:
                        raise RuntimeError("SSH host key changed")
                    if cycle == 1:
                        remote("stage", "Pending " + version)
                    elif cycle == 2:
                        remote("status", "Trial " + version)
                    elif cycle == 3:
                        remote("status", "Active factory")
                        remote("stage", "Pending " + version)
                    elif cycle == 4:
                        remote("status", "Trial " + version)
                        remote("confirm", "Active " + version)
                    else:
                        remote("status", "Active " + version)
                        remote("rollback", "Pending factory")
                        remote("cancel", "Pending -")
                    remote("reboot", "Restart requested")
                    deadline = time.monotonic() + 120
                    while vm.poll() is None and time.monotonic() < deadline:
                        if b"Reached target reboot.target" in log.read_bytes():
                            break
                        time.sleep(.2)
                    if b"Unmounted var-lib-ms43.mount" not in log.read_bytes():
                        raise RuntimeError("Guest did not unmount data cleanly")
                except Exception:
                    lines = [line[:180] for line in log.read_text(errors="replace").splitlines()
                             if re.search(r"MS43|ms43-|credential|Traceback|failed|Error|error|FAILED|CHECK.SH|sha256sum", line)
                             and "machine_id=" not in line and "MS43_WIRED_READY" not in line]
                    print("\n".join(lines[-32:]))
                    raise
                finally:
                    if vm.poll() is None:
                        vm.terminate()
                        try:
                            vm.wait(timeout=10)
                        except sp.TimeoutExpired:
                            vm.kill()
                            vm.wait()
        print("Virtual Ethernet update, rollback and confirmation passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--legacy", type=Path, help="Original blank 77369a2 image")
    parser.add_argument("--kit", type=Path)
    args = parser.parse_args()
    exercise(getpass.getpass("Initial ms43pi password for this build: "), args.legacy or ROOT / "out/ms43pi.img",
             bool(args.legacy), args.kit)
