"""Observe only the official flasher. Never derive an ID or issue/validate a licence ourselves."""
from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
import re
import select
import shutil
import subprocess as sp
import threading
import time

from .storage import atomic_json, open_regular, sync_dir

OFFICIAL = "/opt/ms4x-flasher/ms4x-flasher"
EMULATOR = "/opt/ms43-compat/usr/bin/qemu-x86_64"
PREFIX = "/opt/ms43-compat/amd64"


def launcher(executable):
    """Keep the bundled x86 interpreter private to the verified Flasher executable."""
    if str(executable) != OFFICIAL:
        return [executable]
    return [EMULATOR, "-L", PREFIX, "-E", f"LD_LIBRARY_PATH={PREFIX}/usr/lib/x86_64-linux-gnu", OFFICIAL]


def matches_process(proc, executable):
    try:
        if os.path.samefile(proc / "exe", executable):
            return True
        if str(executable) != OFFICIAL or not os.path.samefile(proc / "exe", EMULATOR):
            return False
        # Do not accept another application running in the same interpreter.
        return (proc / "cmdline").read_bytes() == b"".join(os.fsencode(arg) + b"\0" for arg in launcher(executable))
    except OSError:
        return False


# "Successfully loaded the new license" also appears for a bogus file in 1.6.1.
# An absent/inconclusive message must always leave verification pending.
POSITIVE = re.compile(r"(?:licen[cs]e (?:is )?(?:valid|verified|activated)|activation successful)[.!]?", re.I)
NEGATIVE = re.compile(r"(?:invalid licen[cs]e|licen[cs]e (?:is )?(?:invalid|not valid|expired|rejected)|activation failed)\b", re.I)
ID_LINE = re.compile(
    r"(?:^|\benter the following[ \t]+)(?:hardware[ \t]*id|hwid)[ \t]*[:=][ \t]*"
    r"([A-Za-z0-9][A-Za-z0-9._+/=-]{5,199})[ \t]*$", re.I | re.M)


def extract_id(text):
    """Match only a labelled value copied by the official client, including 1.6.1's full prompt."""
    found = set(ID_LINE.findall(text.replace("\r", "")))
    return found.pop() if len(found) == 1 else None


def official(user, window, executable):
    if not window:
        return False
    # The clipboard owner is a hidden Avalonia window without _NET_WM_PID.
    # XRes supplies kernel-derived client PIDs even for that window.
    from Xlib.ext import res
    if not user.has_extension("X-Resource"):
        return False
    ids = user.res_query_client_ids([{"client": window.id, "mask": res.LocalClientPIDMask}]).ids
    return bool(len(ids) == 1 and len(ids[0].value) == 1 and
                matches_process(Path(f"/proc/{int(ids[0].value[0])}"), executable))


def clipboard(user, executable):
    from Xlib import X
    selection = user.intern_atom("CLIPBOARD")
    target = user.intern_atom("UTF8_STRING")
    owner = user.get_selection_owner(selection)
    if not official(user, owner, executable):
        return None
    requestor = user.screen().root.create_window(0, 0, 1, 1, 0, 0, X.InputOnly, X.CopyFromParent)
    try:
        prop = user.intern_atom("MS43PI_RECEIVE")
        requestor.convert_selection(selection, target, prop, X.CurrentTime)
        user.flush()
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if not user.pending_events():
                select.select([user.fileno()], [], [], .05)
                continue
            result = user.next_event()
            if result.type != X.SelectionNotify or result.selection != selection or result.property != prop:
                continue
            data = requestor.get_property(prop, target, 0, 2048, delete=True)
            if (not data or data.bytes_after or data.format != 8 or
                    user.get_selection_owner(selection) != owner):
                return None
            return extract_id(bytes(data.value).decode("utf-8", errors="replace"))
    finally:
        requestor.destroy()
    return None


def activation_prompt(text):
    lower = " ".join(text.lower().split())
    return ("hardware id" in lower and "activation" in lower and "load license" in lower
            and "to be activated" in lower)


def verdict(text, identified=False):
    if activation_prompt(text):
        return "rejected"
    for line in reversed(text.splitlines()):
        line = line.strip()
        if NEGATIVE.match(line):
            return "rejected"
        if POSITIVE.fullmatch(line):
            return "activated"
    # Verified with 1.6.1. Only a licensed, identified unit exposes BOTH read controls.
    if identified and "Full Read" in text and "Partial Read" in text:
        return "activated"
    return None


def copy_prompt(user, window, snapshot):
    """An explicit Check may select immutable help text in the 1.6.1 activation view."""
    from Xlib import X, XK
    from Xlib.ext import xtest
    geom = window.get_geometry()
    def focused():
        return (user.get_input_focus().focus == window and window.get_wm_name() == "MS4x Flasher"
                and window.get_attributes().map_state == X.IsViewable)
    if (geom.width, geom.height) != (560, 560) or not focused():
        return
    # Do nothing if the application has changed views while OCR ran. The verified
    # position is in the activation transcript, away from all command buttons.
    if window.get_image(0, 0, 560, 560, X.ZPixmap, 0xffffffff).data != snapshot:
        return
    window.warp_pointer(154, 161)
    user.sync()
    if not focused():
        return
    for event in (X.ButtonPress, X.ButtonRelease):
        xtest.fake_input(user, event, 1)
    user.sync()
    time.sleep(.12)
    ctrl = user.keysym_to_keycode(XK.XK_Control_L)
    for symbol in (XK.XK_a, XK.XK_c):
        if not focused():
            return
        key = user.keysym_to_keycode(symbol)
        for event, code in ((X.KeyPress, ctrl), (X.KeyPress, key), (X.KeyRelease, key), (X.KeyRelease, ctrl)):
            xtest.fake_input(user, event, code)
        user.sync()
        time.sleep(.15)


def recognize(image, environment, psm):
    output = io.BytesIO()
    image.convert("L").resize((image.width * 3, image.height * 3)).save(output, "PNG")
    return sp.run(["tesseract", "stdin", "stdout", "-l", "eng", "--psm", str(psm)],
                  input=output.getvalue(), capture_output=True, timeout=30, check=True,
                  env={**environment, "OMP_THREAD_LIMIT": "1"}).stdout.decode(errors="replace")


def inspect_official(environment, executable, assist=False):
    """Use X11 process identity plus application class. OCR is never used for hardware IDs."""
    from Xlib import display, X
    from PIL import Image
    with closing(display.Display(environment["DISPLAY"])) as user:
        root = user.screen().root
        windows = root.get_full_property(user.intern_atom("_NET_CLIENT_LIST"), X.AnyPropertyType)
        ids = windows.value if windows else [w.id for w in root.query_tree().children]
        for wid in ids:
            w = user.create_resource_object("window", int(wid))
            if (w.get_wm_class() != ("ms4x-flasher", "MS4xFlasher") or not official(user, w, executable)
                    or w.get_attributes().map_state != X.IsViewable):
                continue
            geom = w.get_geometry()
            pixels = w.get_image(0, 0, geom.width, geom.height, X.ZPixmap, 0xffffffff)
            image = Image.frombytes("RGB", (geom.width, geom.height), pixels.data, "raw", "BGRX")
            text = recognize(image, environment, 11)
            hardware = clipboard(user, executable)
            if assist and hardware is None and activation_prompt(text):
                copy_prompt(user, w, pixels.data)
                # The compatibility runtime can take time to publish ownership.
                # Wait for the official selection without repeating any input.
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    hardware = clipboard(user, executable)
                    if hardware:
                        break
                    time.sleep(.2)
            identified = False
            if (geom.width, geom.height) == (560, 560) and "Partial Read" in text:
                header = recognize(image.crop((59, 13, 402, 41)), environment, 7)
                identified = header.strip() == "MS43"
            return text, hardware, identified
    return "", None, False


class Activation:
    def __init__(self, library, env, executable=OFFICIAL):
        self.env, self.executable = env, executable
        self.candidate = library.dirs["licence"] / "candidate.lic"
        self.path = library.base / "flasher/license.lic"
        self.marker = library.base / "settings/licence.json"
        self.busy = threading.Lock()
        self.session_digest = None
        self.hardware = None
        self.hint = ""

    def digest(self):
        try:
            with open_regular(self.path) as file:
                return hashlib.file_digest(file, "sha256").hexdigest()
        except (OSError, ValueError):
            return None

    def state(self):
        digest = self.digest()
        state = "awaiting"
        if digest:
            state = "unverified"
            try:
                result = json.loads(self.marker.read_text())
                if (result.get("sha256") == digest and result.get("verdict") in ("activated", "rejected")
                        and result.get("machine") == Path("/etc/machine-id").read_text().strip()):
                    state = result["verdict"]
            except (OSError, ValueError):
                pass
        return dict(state=state, hardware=self.hardware, checking=self.busy.locked(), hint=self.hint,
                    available=os.access(self.executable, os.X_OK), staged=self.candidate.is_file())

    def start_session(self):
        self.preserve()
        self.session_digest = self.digest()
        self.hint = ""

    def preserve(self):
        """Keep a previous official file before the user invokes Load License."""
        digest = self.digest()
        if digest:
            backup = self.path.with_name("previous-" + digest + ".lic")
            if not backup.exists():
                with open_regular(self.path) as src, backup.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                    dst.flush()
                    os.fsync(dst.fileno())
                sync_dir(backup.parent)

    def choose(self):
        """Fill only an already-open official licence picker. Never click the ECU controls."""
        if not self.candidate.is_file() or self.candidate.is_symlink():
            raise ValueError("Import a licence first")
        self.preserve()
        def x(*args):
            return sp.run(["xdotool", *args], env=self.env, check=True, timeout=4,
                          capture_output=True, text=True).stdout.strip()
        # The private X server runs one application. Refuse all other dialog titles.
        title = x("getactivewindow", "getwindowname")
        if title not in ("Select License", "Select Licence"):
            self.hint = "In Settings choose Load License, then tap Fill picker."
            return
        x("key", "--clearmodifiers", "ctrl+l")
        time.sleep(.25)
        if x("getactivewindow", "getwindowname") != title:
            raise ValueError("Picker changed")
        x("type", "--clearmodifiers", "--delay", "8", str(self.candidate))
        self.hint = "Check the selected path and press Open in the official picker."

    def check(self, assist=False):
        if not self.busy.acquire(False):
            return
        def observe():
            try:
                before = self.digest()
                text, hardware, identified = inspect_official(self.env, self.executable, assist)
                if hardware:
                    self.hardware = hardware
                result = verdict(text, identified)
                if before and before != self.session_digest:
                    self.hint = "Close Flasher, reopen it and tap Identify to verify the new licence."
                elif before and before == self.digest() and result:
                    atomic_json(self.marker, dict(sha256=before, verdict=result,
                                                machine=Path("/etc/machine-id").read_text().strip()))
                    self.hint = "Flasher accepted the licence." if result == "activated" else "Flasher still requires activation."
                elif hardware:
                    self.hint = "Hardware ID ready. Return to Flashing to copy it."
                else:
                    self.hint = ("Tap Identify, then Check when the activation prompt appears. "
                                 "If needed, select its text with Ctrl+A and Ctrl+C before checking again.")
            except Exception:
                self.hint = "Use the official Flasher view to check activation."
            finally:
                self.busy.release()
        threading.Thread(target=observe, daemon=True).start()
