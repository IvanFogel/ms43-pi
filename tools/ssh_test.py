#!/usr/bin/env python3
"""Verify the image's wired SSH login in an isolated virtual Pi, including a password change."""
import getpass
import os
from pathlib import Path
import pty
import re
import secrets
import select
import signal
import socket
import subprocess as sp
import tempfile
import time

from boot_test import ROOT, prepare, virtual_board


def wait_for(vm, log, pattern, seconds):
    deadline = time.monotonic() + seconds
    while vm.poll() is None and time.monotonic() < deadline:
        buf = log.read_bytes()
        found = re.search(pattern, buf)
        if found:
            return found
        if b"MS43_WIRED_RESULT_" in buf and b"MS43_WIRED_RESULT_0" not in buf:
            break
        time.sleep(0.25)
    raise RuntimeError("The virtual Pi did not reach the expected SSH test stage")


def login(work, port, cycle, initial, changed):
    """Run the real passwd program on the test guest. Keep both inputs out of argv and logs."""
    action = ('set -eu; test "$(id -un)" = ms43pi; test ! -r /var/lib/ms43/ssh/password; '
              'test ! -r /var/lib/ms43/ssh/ssh_host_ed25519_key; ')
    if cycle == 1:
        action += 'LC_ALL=C passwd; echo persisted > "$HOME/ssh-check"; '
    else:
        action += 'grep -qx persisted "$HOME/ssh-check"; '
    action += 'touch "$HOME/request-test-stop"; echo WIRED_SESSION_OK'
    pid, fd = pty.fork()
    if not pid:
        os.chdir(work)
        os.environ["LC_ALL"] = "C"
        os.execvp("ssh", ["ssh", "-F", "/dev/null", "-o", "StrictHostKeyChecking=yes",
                          "-o", "UserKnownHostsFile=known_hosts", "-o", "GlobalKnownHostsFile=/dev/null",
                          "-o", "PreferredAuthentications=password", "-o", "NumberOfPasswordPrompts=1",
                          "-o", "ConnectTimeout=35", "-tt", "-p", str(port), "ms43pi@127.0.0.1", action])
    prompts = [(b"password:", initial if cycle == 1 else changed)]
    if cycle == 1:
        prompts.extend([(b"current password:", initial), (b"new password:", changed),
                        (b"retype new password:", changed)])
    prompts.append((b"wired_session_ok", None))
    buf = b""
    try:
        for stage, (prompt, response) in enumerate(prompts):
            deadline = time.monotonic() + 70
            while prompt not in buf:
                timeout = max(0, deadline - time.monotonic())
                if not select.select([fd], [], [], timeout)[0]:
                    raise TimeoutError(f"SSH test timed out at stage {stage}")
                try:
                    chunk = os.read(fd, 8192)
                except OSError:
                    chunk = b""
                if not chunk:
                    raise RuntimeError(f"SSH session closed at stage {stage}")
                buf = (buf + chunk.lower())[-16384:]
            buf = buf.split(prompt, 1)[1]
            if response is not None:
                os.write(fd, response.encode() + b"\n")
        # A successful command is followed immediately by the guest's shutdown.
    finally:
        os.close(fd)
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        os.waitpid(pid, 0)


def exercise(password):
    with tempfile.TemporaryDirectory(dir=ROOT / ".build") as directory:
        work = Path(directory)
        command, _ = prepare(work, ROOT / "out/ms43pi.img", b"", "auto")
        sp.run(["mcopy", "-o", "-i", f"{work}/card.img@@{8 << 20}", ROOT / "tests/ssh-guest.sh",
                "::CHECK.SH"], check=True)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        changed = secrets.token_urlsafe(24) + "0a!"
        cmd = virtual_board(command) + [
            "-accel", "tcg,thread=multi", "-netdev",
            f"user,id=lan,restrict=on,ipv6=off,hostfwd=tcp:127.0.0.1:{port}-10.0.2.15:22",
            "-device", "usb-net,netdev=lan,bus=usb-bus.0,mac=00:16:3e:43:01:02"]
        for cycle in (1, 2):
            log = work / f"wired-{cycle}.log"
            print(f"Booting virtual Ethernet fixture {cycle}", flush=True)
            with log.open("xb") as f, sp.Popen(cmd, cwd=work, stdin=sp.DEVNULL,
                                               stdout=f, stderr=sp.STDOUT) as vm:
                try:
                    found = wait_for(vm, log, rb"MS43_WIRED_READY (ssh-ed25519 [A-Za-z0-9+/=]+)[\r\n ]", 500)
                    trusted = f"[127.0.0.1]:{port} ".encode() + found[1] + b"\n"
                    hosts = work / "known_hosts"
                    if cycle == 1:
                        hosts.write_bytes(trusted)
                    elif hosts.read_bytes() != trusted:
                        raise RuntimeError("SSH host key changed")
                    login(work, port, cycle, password, changed)
                    print(f"Authenticated SSH session {cycle} passed", flush=True)
                    wait_for(vm, log, rb"Reached target poweroff.target", 90)
                    if b"MS43_WIRED_RESULT_0" not in log.read_bytes():
                        raise RuntimeError("SSH guest checks failed")
                except Exception:
                    lines = [line[:180] for line in log.read_text(errors="replace").splitlines()
                             if re.search(r"eth0|sshd|ms43-login|ms43-ssh|FAILED|error|MS43_WIRED_RESULT", line)
                             and "machine_id=" not in line]
                    print("\n".join(lines[-25:]))
                    raise
                finally:
                    vm.terminate()
                    try:
                        vm.wait(timeout=10)
                    except sp.TimeoutExpired:
                        vm.kill()
                        vm.wait()
        print("Password change, home and server identity survived reboot.")


if __name__ == "__main__":
    exercise(getpass.getpass("Initial ms43pi password for this build: "))
