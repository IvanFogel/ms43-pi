"""One physical adapter, one owner. A viewer is never an owner."""
from dataclasses import asdict, dataclass
import fcntl
import json
import logging
import os
from pathlib import Path
import queue
import secrets
import subprocess as sp
import sys
import threading
import time

from .activation import Activation, launcher
from .storage import Recorder, atomic_json

TUNER = "/opt/ms43-tuner/MS43Logger.AvaloniaApp"
PAGES = ("tune", "compare", "live", "fun", "performance", "sensors")
DESKTOPS = ("tuning", "flashing")
# USB bridge chip IDs identify candidates, not a guarantee of K-line wiring.
BRIDGES = {"0403:6001": "FTDI FT232", "0403:6015": "FTDI X",
           "1a86:7523": "CH340", "10c4:ea60": "CP210x"}


@dataclass(frozen=True)
class Adapter:
    key: str
    label: str
    path: str
    auto: bool = True


def adapters(sysfs=Path("/sys/class/tty"), devices=Path("/dev")):
    found = []
    for tty in sorted(sysfs.glob("ttyUSB[0-9]*")):
        try:
            if not (devices / tty.name).exists():
                continue
            node = (tty / "device").resolve(strict=True)
            for device in [node, *node.parents]:
                if not (device / "idVendor").is_file():
                    continue
                vidpid = ":".join((device / key).read_text().strip().lower() for key in ("idVendor", "idProduct"))
                if vidpid in BRIDGES:
                    found.append(Adapter(f"{vidpid}@{device.name}", f"{BRIDGES[vidpid]} · {tty.name}",
                                         str(devices / tty.name), vidpid.startswith("0403:")))
                break
        except OSError:
            continue
    return found


def select(available, selected):
    if selected:
        return next((a for a in available if a.key == selected), None)
    if len(available) == 1 and available[0].auto:
        return available[0]
    return None


class PowerMonitor:
    """Sample the Pi's kernel voltage alarm even when no viewer is connected."""
    def __init__(self, sysfs=Path("/sys"), history=Path("/run/ms43-board/last-low")):
        self.sysfs = sysfs
        self.history = history
        self.low = self.last_low = self.ceiling = None

    def sample(self):
        self.low = None
        try:
            limit = self.sysfs / "devices/system/cpu/cpufreq/policy0/scaling_max_freq"
            self.ceiling = int(limit.read_text()) // 1000
        except (OSError, ValueError):
            self.ceiling = None
        try:
            # The board service also sees kernel alarms before the logger starts.
            stamp = int(self.history.read_text())
            if 0 <= stamp <= time.monotonic() and (self.last_low is None or stamp > self.last_low):
                self.last_low = stamp
        except (OSError, ValueError):
            pass
        for folder in (self.sysfs / "class/hwmon").glob("hwmon*"):
            try:
                if (folder / "name").read_text().strip() != "rpi_volt":
                    continue
                alarm = (folder / "in0_lcrit_alarm").read_text().strip()
            except (OSError, UnicodeError):
                continue
            if alarm in ("0", "1"):
                self.low = alarm == "1"
                if self.low:
                    self.last_low = time.monotonic()
                break

    def state(self):
        age = None if self.last_low is None else int(time.monotonic() - self.last_low)
        return dict(low=self.low, lastLowSeconds=age, cpuLimitMHz=self.ceiling)


class Engine:
    def __init__(self, library, runtime, find=adapters, executable=TUNER, launch=sp.Popen):
        self.lib, self.run = library, Path(runtime)
        self.run.mkdir(mode=0o700, exist_ok=True)
        self.find, self.exe, self.launch = find, executable, launch
        self.recorder = Recorder(library)
        self.power = PowerMonitor()
        self.mutex = threading.RLock()
        self.process = self.chosen = self.reader = None
        self.owner, self.message = "waiting", "Looking for USB adapter"
        self.next_try = 0
        self.stop_event = threading.Event()
        self.options = library.base / "settings/adapter.json"
        self.options.parent.mkdir(mode=0o700, exist_ok=True)
        try:
            self.selected = json.loads(self.options.read_text())["key"]
        except (OSError, KeyError, ValueError):
            self.selected = ""
        self.env = dict(os.environ, HOME=str(library.base / "home"), DISPLAY=":43",
                        XAUTHORITY=str(self.run / "Xauthority"), MS43_RUNTIME=str(self.run),
                        XDG_SESSION_TYPE="x11", XDG_CURRENT_DESKTOP="Openbox",
                        XDG_RUNTIME_DIR=str(self.run), XDG_CONFIG_HOME=str(library.base / "home/.config"),
                        XDG_CACHE_HOME=str(self.run / "cache"), DOTNET_CLI_TELEMETRY_OPTOUT="1")
        self.activation = Activation(library, self.env)
        self.rfb = self.run / "desktop.sock"
        self.ready_file = self.run / "desktop.ready"
        self.poll_failed = False
        self.auto_probe = None
        self.map_request = None

    def _samples(self, process):
        with process.stdout as out:
            for line in out:
                if line.startswith(b"@sample "):
                    try:
                        self.recorder.accept(json.loads(line[8:]))
                    except (ValueError, TypeError, AttributeError):
                        logging.warning("Invalid sample from logger")
                elif line.startswith(b"@map "):
                    pending = self.map_request
                    if pending is None or process is not self.process:
                        continue
                    try:
                        response = json.loads(line[5:])
                        if response["id"] == pending[0] and isinstance(response["result"], dict):
                            pending[1].put_nowait(response["result"])
                    except (ValueError, KeyError, TypeError, queue.Full):
                        logging.warning("Invalid slot reply from logger")
        self.recorder.close()

    def map_command(self, cmd, link):
        """One short exchange on the existing logger. Never take USB away from a desktop."""
        with self.mutex:
            proc = self.process
            age = self.recorder.state()["age"]
            if self.owner != "logger" or proc is None or proc.poll() is not None or age is None or age > 1500:
                raise ValueError("Map switch needs a connected standalone logger.")
            change = cmd["op"] == "selectMap"
            request = dict(id=secrets.token_hex(8), link=link)
            if change:
                slot, expected, token = cmd.get("slot"), cmd.get("expected"), cmd.get("token")
                if (cmd.get("confirm") is not True or type(slot) is not int or type(expected) is not int
                        or slot not in (1, 2, 3) or expected not in (1, 2, 3) or slot == expected
                        or not isinstance(token, str) or len(token) != 16):
                    raise ValueError("Review and confirm a different slot first.")
                self.power.sample()
                age = self.power.state()["lastLowSeconds"]
                if self.power.low or (age is not None and age < 30):
                    raise ValueError("Wait for the Pi supply voltage to recover before switching.")
                request.update(slot=slot, expected=expected, token=token)
            # Only copy explicitly validated fields. A status request can never carry a target.
            replies = queue.Queue(maxsize=1)
            self.map_request = (request["id"], replies)
            try:
                proc.stdin.write(b"@map " + json.dumps(request).encode() + b"\n")
                proc.stdin.flush()
                reply = replies.get(timeout=3)
            except (queue.Empty, BrokenPipeError):
                raise ValueError("No confirmation from the logger. Check the active slot before retrying.") from None
            finally:
                self.map_request = None
            if change and (reply.get("changed") is not True or reply.get("slot") != slot):
                raise ValueError(reply.get("detail") or "Slot change was not confirmed.")
            return reply

    def _start(self, mode, choice):
        if self.process is not None:
            raise ValueError("Adapter is in use")
        path = choice.path if choice else ""
        if mode in DESKTOPS:
            self.rfb.unlink(missing_ok=True)
            self.ready_file.unlink(missing_ok=True)
            self.poll_failed = False
            program = self.exe if mode == "tuning" else self.activation.executable
            args = [sys.executable, "-m", "ms43pi.desktop", *launcher(program)]
        else:
            args = [self.exe, "--record", path]
        # Hold a kernel lock until the entire child (including its DS2 disconnect) has exited.
        with (self.run / "adapter.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            env = dict(self.env, MS43_PORT=path)
            if mode == "flashing":
                env.update(DOTNET_EnableDiagnostics="0", DOTNET_PROCESSOR_COUNT="2")
            self.process = self.launch(args, env=env,
                                       pass_fds=(lock.fileno(),), cwd=self.lib.dirs["reads"],
                                       stdin=sp.PIPE, stdout=sp.PIPE)
        self.owner = mode
        self.chosen = choice
        self.message = "Waiting for ECU" if mode == "logger" else "Opening " + mode
        self.auto_probe = time.monotonic() + 14 if mode == "flashing" else None
        self.reader = threading.Thread(target=self._samples, args=(self.process,), daemon=True)
        self.reader.start()

    def _reap(self):
        proc = self.process
        if proc is None or proc.poll() is None:
            return
        proc.stdin.close()
        self.reader.join(3)
        if self.reader.is_alive():
            raise ValueError("Waiting for adapter release")
        self.message = "Waiting for ECU" if self.owner == "logger" else "Desktop closed"
        if self.owner == "logger":
            self.poll_failed = proc.returncode == 1
        if self.owner in DESKTOPS and proc.returncode:
            self.message = "Desktop exited with code " + str(proc.returncode)
        self.process = self.reader = self.chosen = self.auto_probe = None
        self.owner = "waiting"
        self.next_try = time.monotonic() + (8 if self.poll_failed else 2)

    def _stop_logger(self):
        self._reap()
        if self.process is None:
            return
        if self.owner != "logger":
            raise ValueError("Close the current application in its desktop first")
        self.process.stdin.close()
        try:
            self.process.wait(timeout=6)
        except sp.TimeoutExpired:
            raise ValueError("Logger is still disconnecting. Try again.")
        self._reap()

    def tick(self):
        with self.mutex:
            self.power.sample()
            self._reap()
            if self.owner in DESKTOPS:
                if self.auto_probe and self.desktop_ready() and time.monotonic() > self.auto_probe:
                    self.auto_probe = None
                    self.activation.check()
                return
            available = self.find()
            choice = select(available, self.selected)
            if self.process is not None and choice != self.chosen:
                self._stop_logger()
            if choice is None:
                self.poll_failed = False
                self.message = "Select a USB adapter" if available else "Looking for USB adapter"
            elif self.process is None and time.monotonic() >= self.next_try:
                self._start("logger", choice)

    def serve(self):
        while not self.stop_event.is_set():
            try:
                self.tick()
            except (OSError, ValueError) as error:
                logging.error("Supervisor: %s", type(error).__name__)
                self.message = "Adapter unavailable. Retrying."
            self.stop_event.wait(1)

    def choose(self, key):
        with self.mutex:
            if key and key not in [item.key for item in self.find()]:
                raise ValueError("Adapter unavailable")
            self._stop_logger()
            atomic_json(self.options, {"key": key})
            self.selected = key
            self.poll_failed = False
            self.next_try = 0
            return {"key": key}

    def _tune_command(self, cmd):
        page = cmd.get("page", "tune")
        if page not in PAGES:
            raise ValueError("Unknown Tuner page")
        result = dict(id=secrets.token_hex(8), page=page)
        for field in ("bin", "xdf", "compare"):
            ref = cmd.get(field)
            if ref:
                if not isinstance(ref, dict) or ref["area"] not in ("files", "reads"):
                    raise ValueError("Select a calibration or definition")
                path = self.lib.path(ref["area"], ref["name"])
                if not path.is_file() or path.suffix.lower() != (".xdf" if field == "xdf" else ".bin"):
                    raise ValueError("Calibration file is unavailable")
                result[field] = str(path)
        if "xdf" in result and "bin" not in result:
            raise ValueError("Choose a BIN for this XDF")
        return result

    def desktop(self, mode, command):
        if mode not in DESKTOPS:
            raise ValueError("Invalid desktop")
        with self.mutex:
            self._reap()
            if self.owner in DESKTOPS and self.owner != mode:
                raise ValueError("Close the current application in its desktop first")
            if mode == "flashing" and not self.activation.state()["available"]:
                raise ValueError("Official Flasher was not installed during preparation")
            if mode == "tuning" and (self.owner != mode or "page" in command):
                nav = self._tune_command(command)
                (self.run / "tune-result.json").unlink(missing_ok=True)
                atomic_json(self.run / "tune.json", nav)
            if self.owner != mode:
                self._stop_logger()
                available = self.find()
                choice = select(available, self.selected)
                if mode == "flashing":
                    # The stock flasher has its own port picker. Never guess which USB device to use.
                    if len(available) > 1:
                        raise ValueError("Leave just one K+DCAN adapter connected for Flasher")
                    self.activation.start_session()
                self._start(mode, choice)
            return {"owner": self.owner}

    def desktop_ready(self):
        return self.owner in DESKTOPS and self.ready_file.is_file() and self.rfb.is_socket()

    def status(self):
        with self.mutex:
            samples = self.recorder.state()
            available = self.find()
            note = self.message
            ready = self.desktop_ready()
            if ready:
                note = "Desktop ready"
                if self.owner == "tuning":
                    try:
                        note = json.loads((self.run / "tune-result.json").read_text())["message"]
                    except (OSError, ValueError, KeyError):
                        pass
            elif self.owner == "logger" and samples["recording"]:
                note = "ECU connected"
            elif self.poll_failed:
                note = "No MS43X001 samples · check ECU power and firmware"
            return dict(owner=self.owner, message=note, desktop=ready, samples=samples, power=self.power.state(),
                        mapSwitch=True,
                        selected=self.selected,
                        adapters=[asdict(a) for a in available], licence=self.activation.state())

    def request_shutdown(self):
        with self.mutex:
            if self.owner in DESKTOPS:
                raise ValueError("Close the desktop application before shutting down")
            self._stop_logger()
            self.stop_event.set()
            try:
                sp.run(["systemctl", "poweroff", "--no-block"], check=True, timeout=5)
            except Exception:
                self.stop_event.clear()
                raise
            return {}
