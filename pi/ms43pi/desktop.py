"""Private desktop. Its lifetime follows the application, never the phone."""
from contextlib import closing
import os
from pathlib import Path
import secrets
import subprocess as sp
import sys
import time

from .activation import OFFICIAL, launcher


def application_command(argv):
    """Keep the Flasher's emulated .NET runtime from flooding its signal queue."""
    if argv == launcher(OFFICIAL):
        # NativeAOT repeatedly requests thread suspension during collection. On
        # the 3B+ the interpreter can spend minutes draining queued requests.
        # prlimit execs the same verified command. Only its soft limit changes.
        return ["/usr/bin/prlimit", "--sigpending=1:", "--", *argv]
    return argv


def wait_for_window(app):
    """Keep the phone's progress indicator until the first application window is mapped."""
    if "MS43_XSERVER" in os.environ:  # no window manager for the isolated transport test
        return
    try:
        from Xlib import display, X
        with closing(display.Display()) as user:
            root = user.screen().root
            atom = user.intern_atom("_NET_CLIENT_LIST")
            for _ in range(480):
                if app.poll() is not None:
                    return
                clients = root.get_full_property(atom, X.AnyPropertyType)
                if clients and len(clients.value):
                    return
                time.sleep(.25)
    except Exception:
        # A window-manager failure must never terminate a running application.
        print("Window detection unavailable, connecting directly", file=sys.stderr)


def run(argv):
    runtime = Path(os.environ["MS43_RUNTIME"])
    rfb = runtime / "desktop.sock"
    ready = runtime / "desktop.ready"
    ready.unlink(missing_ok=True)
    if "MS43_XSERVER" not in os.environ:
        # PrivateTmp=true isolates this directory from all other services.
        Path("/tmp/.X11-unix").mkdir(exist_ok=True, mode=0o700)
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
        for _ in range(600):
            if x.poll() is not None:
                raise RuntimeError("Display failed")
            if rfb.is_socket():
                break
            time.sleep(.1)
        else:
            raise RuntimeError("Display timed out")
        if os.environ.get("MS43_XSERVER") is None:
            wm = sp.Popen(["openbox", "--sm-disable", "--config-file", "/etc/ms43/openbox.xml"], stdout=sp.DEVNULL)
        with sp.Popen(["dbus-run-session", "--", *application_command(argv)]) as app:
            wait_for_window(app)
            if app.poll() is None:
                ready.touch(mode=0o600)
            return app.wait()
    finally:
        ready.unlink(missing_ok=True)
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
