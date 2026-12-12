"""Private desktop. Its lifetime follows the application, never the phone."""
import os
from pathlib import Path
import secrets
import subprocess as sp
import sys
import time


def run(argv):
    runtime = Path(os.environ["MS43_RUNTIME"])
    rfb = runtime / "desktop.sock"
    auth = Path(os.environ["XAUTHORITY"])
    auth.touch(mode=0o600, exist_ok=True)
    sp.run(["xauth", "-q", "-f", auth], input=f"add :43 . {secrets.token_hex(16)}\n",
           text=True, check=True, stdout=sp.DEVNULL)
    rfb.unlink(missing_ok=True)
    x = sp.Popen([os.environ.get("MS43_XSERVER", "/usr/bin/Xtigervnc"), ":43",
                  "-auth", auth, "-geometry", "1152x720", "-depth", "24", "-nolisten", "tcp",
                  "-localhost", "yes", "-rfbport", "-1", "-rfbunixpath", rfb, "-rfbunixmode", "0600",
                  "-SecurityTypes", "None", "-FrameRate", "12", "-AcceptCutText=0", "-SendCutText=0"],
                 stdout=sp.DEVNULL)
    wm = None
    try:
        for _ in range(120):
            if x.poll() is not None:
                raise RuntimeError("Display failed")
            if rfb.is_socket():
                break
            time.sleep(.1)
        else:
            raise RuntimeError("Display timed out")
        if os.environ.get("MS43_XSERVER") is None:
            wm = sp.Popen(["openbox", "--sm-disable", "--config-file", "/etc/ms43/openbox.xml"], stdout=sp.DEVNULL)
        return sp.run(["dbus-run-session", "--", *argv]).returncode
    finally:
        for child in (wm, x):
            if child and child.poll() is None:
                child.terminate()
                try:
                    child.wait(3)
                except sp.TimeoutExpired:
                    child.kill()
                    child.wait()
        rfb.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
