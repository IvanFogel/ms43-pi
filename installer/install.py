"""One implementation for Windows and Linux. No raw writes, mounting or partitioning on the host."""
import argparse
import ctypes
from dataclasses import dataclass
import getpass
import hashlib
import json
import lzma
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess as sp
import sys
import tempfile
import urllib.request
import warnings

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
from seed import BootVolume, COUNTRIES, FLASHER_SHA, FLASHER_URL, generate, set_capacity
from qrcodegen import QrCode


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def clean(text):
    return "".join(i for i in str(text) if i.isprintable())[:90]


@dataclass(frozen=True)
class Drive:
    path: str
    model: str
    size: int
    identity: str

    def __str__(self):
        return f"{self.path}   {clean(self.model)}   {self.size / 1e9:.1f} GB"


def writable_media(size, readonly, notes):
    if not size:
        notes.add("A reader reports zero bytes. Check the card or try a compatible reader.")
    elif readonly is True:
        notes.add("A card is write-protected. Keep it locked during backup. For installation, unlock and reinsert it.")
    elif readonly is False:
        return True
    return False


def linux_candidates(data, notes=None):
    notes = set() if notes is None else notes

    def idle(disk):
        return (disk.get("type") in ("disk", "part") and disk.get("ro") is False
                and "mountpoints" in disk and not any(disk.get("mountpoints") or [])
                and all(idle(child) for child in disk.get("children", [])))

    for disk in data["blockdevices"]:
        path = disk["path"]
        if (disk["type"] == "disk" and disk.get("rm") is True
                and re.fullmatch(r"/dev/(?:sd[a-z]+|mmcblk[0-9]+)", path)
                and (disk.get("tran") in ("usb", "mmc") or path.startswith("/dev/mmcblk"))):
            if not writable_media(disk.get("size"), disk.get("ro"), notes):
                continue
            if not idle(disk):
                notes.add("A card is mounted or in use. Close any open files and unmount its partitions.")
                continue
            if not (disk.get("disk-seq") or disk.get("serial") or disk.get("wwn")):
                notes.add("A reader provides no stable device identity. Try another reader.")
                continue
            ident = [disk.get(field) for field in ("maj:min", "disk-seq", "serial", "wwn", "ptuuid")]
            yield Drive(path, disk.get("model") or "Removable SD", int(disk["size"]), json.dumps(ident))


def windows_candidates(data, notes=None):
    notes = set() if notes is None else notes
    for disk in data:
        if (disk["bus"] in ("SD", "USB") and disk["removable"] is True
                and all(disk[field] is False for field in ("system", "boot", "offline"))
                and type(disk["number"]) is int and disk["number"] >= 0
                and writable_media(disk.get("size"), disk.get("readonly"), notes)
                and disk["fingerprint"].strip("| ")):
            path = "\\\\.\\PhysicalDrive" + str(disk["number"])
            yield Drive(path, disk["name"] or "Removable SD", int(disk["size"]), disk["fingerprint"])


def drives(size, notes=None):
    notes = set() if notes is None else notes
    if sys.platform == "win32":
        command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(HERE / "drives.ps1")]
        raw = sp.check_output(command)
        parse = windows_candidates
    elif sys.platform.startswith("linux"):
        columns = "NAME,PATH,TYPE,RM,RO,SIZE,TRAN,SERIAL,MODEL,WWN,MAJ:MIN,MOUNTPOINTS,PTUUID"
        # Empty card slots are hidden unless lsblk receives --all.
        command = ["lsblk", "--all", "--json", "--bytes", "--output", columns + ",DISK-SEQ"]
        result = sp.run(command, capture_output=True)
        if result.returncode:
            command[-1] = columns
            raw = sp.check_output(command)
        else:
            raw = result.stdout
        parse = linux_candidates
    else:
        raise ValueError("This installer supports Windows and Linux")
    data = json.loads(raw.decode("utf-8-sig"))
    options = []
    for drive in parse(data, notes):
        if drive.size >= size:
            options.append(drive)
        else:
            notes.add("A card is too small for this image. Use a larger card.")
    return options


def package_for(args):
    if args.no_flasher:
        return b""
    if args.flasher_deb:
        data = args.flasher_deb.read_bytes()
    else:
        print("Obtaining the official MS4X Flasher AMD64 package for the Pi’s compatibility runtime.")
        with urllib.request.urlopen(FLASHER_URL, timeout=90) as response:
            data = response.read(36 << 20)
    if hashlib.sha256(data).hexdigest() != FLASHER_SHA:
        raise ValueError("Incorrect Flasher archive. No media were written.")
    return data


def prepare(archive, manifest, dest, pair, package, size_mib=None):
    if not archive.is_file() or archive.is_symlink() or sha(archive) != manifest["sha256"]:
        raise ValueError("Image archive integrity check failed")
    if dest.exists() or dest.is_symlink():
        raise ValueError("Preparation requires a fresh file")
    digest = hashlib.sha256()
    size = 0
    with lzma.open(archive, "rb") as compressed, dest.open("x+b") as output:
        while chunk := compressed.read(4 << 20):
            size += len(chunk)
            if size > manifest["size"]:
                raise ValueError("Image exceeds expected length")
            output.write(chunk)
            digest.update(chunk)
        if size != manifest["size"] or digest.hexdigest() != manifest["rawSha256"]:
            raise ValueError("Expanded image integrity check failed")
        BootVolume(output).provision(pair, package)
        set_capacity(output, size_mib)
        output.flush()
        os.fsync(output.fileno())
    return sha(dest)


def imager(path):
    if not path:
        path = shutil.which("rpi-imager-cli") or shutil.which("rpi-imager")
        if not path and sys.platform == "win32":
            for folder in ("ProgramFiles", "ProgramFiles(x86)"):
                candidate = Path(os.environ.get(folder, "C:/Program Files")) / "Raspberry Pi Imager/rpi-imager.exe"
                if candidate.is_file():
                    path = str(candidate)
                    break
    if not path or not Path(path).is_file():
        raise ValueError("Install Raspberry Pi Imager, or use --imager with its full path")
    path = Path(path).resolve()
    cli = "-cli" in path.name.lower() or path.name == "AppRun"
    return [str(path)] + ([] if cli else ["--cli"])


def write(imager_cmd, target, image, digest, prompt=input, inventory=drives, execute=sp.run):
    if image.is_symlink() or not stat.S_ISREG(image.stat().st_mode):
        raise ValueError("Invalid source image")
    expected = "ERASE " + target.path
    print(f"\nAll data on {target} will be erased. Check the drive carefully.")
    if prompt(f"Type {expected} to proceed: ") != expected:
        raise ValueError("Cancelled. No media were written.")
    if sys.platform == "win32" and not ctypes.windll.shell32.IsUserAnAdmin():
        raise ValueError("An elevated PowerShell session is required")
    if sys.platform.startswith("linux") and os.geteuid() != 0:
        execute(["sudo", "-v"], check=True)
        imager_cmd = ["sudo", "--", *imager_cmd]
    if sha(image) != digest:
        raise ValueError("Prepared image changed")
    if target not in inventory(image.stat().st_size):
        raise ValueError("Selected media changed, became busy or was removed")
    # Default verification is mandatory. The CLI alone never asks before erasing.
    execute([*imager_cmd, "--sha256", digest, str(image), target.path], check=True)


def pairing_screen(pair, flasher):
    if sys.platform == "win32":
        # Enable VT colour in Windows Terminal/conhost when available.
        kernel = ctypes.windll.kernel32
        handle = kernel.GetStdHandle(-11)
        mode = ctypes.c_uint()
        if kernel.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel.SetConsoleMode(handle, mode.value | 4)
    code = pair["code"].upper()
    name = pair["name"]
    print("\nImage written and verified. Keep this pairing information private.")
    print("Bluetooth device", name)
    print("Manual code", "-".join(code[i:i+4] for i in range(0, 32, 4)))
    qr = QrCode.encode_text(f"MS43PI1|{name}|{code}", QrCode.Ecc.MEDIUM)
    for y in range(-4, qr.get_size()+4):
        print("".join(("\x1b[40m" if qr.get_module(x, y) else "\x1b[107m") + "  "
                      for x in range(-4, qr.get_size()+4)) + "\x1b[0m")
    print("1. Copy MS43-Pi.apk from this kit to Android 8 or later. Open it and allow installation.")
    print("2. Boot the Pi. Pair the device above in Android Bluetooth settings within three minutes.")
    print("3. In MS43 Pi, open Settings and select the paired device. Scan this QR or enter the code.")
    if flasher:
        print("Open Flashing when ready to activate. Other features work offline.")
    else:
        print("Flasher was omitted for this installation.")


def choose_size(value, minimum, maximum, ask=input):
    low = (minimum + (1 << 20) - 1) >> 20
    high = min(maximum >> 20, 0xffffffff >> 11)
    if low > high:
        raise ValueError("Card is too small")
    if value is None:
        print(f"Smallest image: {low} MiB. This drive holds {high} MiB.")
        value = ask("Size in MiB, min for the smallest layout, or Enter to expand at first boot: ").strip()
    if value in ("auto", ""):
        return None
    if value == "min":
        return low
    if not value.isdecimal() or not low <= int(value) <= high:
        raise ValueError(f"Choose auto, min or {low} through {high} MiB")
    return int(value)


def wifi_profile(ssid, password, country):
    """Derive a WPA2 key locally. Never put the original passphrase on the card."""
    try:
        name, secret = ssid.encode("utf-8"), password.encode("utf-8")
    except UnicodeError:
        raise ValueError("Wi-Fi settings need valid UTF-8 text") from None
    if not 1 <= len(name) <= 32 or any(byte < 32 or byte == 127 for byte in name):
        raise ValueError("Wi-Fi SSID must contain 1 to 32 UTF-8 bytes without control characters")
    country = country.strip().upper()
    if country not in COUNTRIES:
        raise ValueError("Enter the two-letter country code where the Pi will be used")
    if re.fullmatch(r"[a-fA-F0-9]{64}", password):
        psk = password.lower()
    elif 8 <= len(secret) <= 63 and not any(byte < 32 or byte == 127 for byte in secret):
        psk = hashlib.pbkdf2_hmac("sha1", secret, name, 4096, dklen=32).hex()
    else:
        raise ValueError("Use a Wi-Fi password of 8 to 63 UTF-8 bytes or a 64-digit hexadecimal key")
    return {"ssid": name.hex(), "psk": psk, "country": country}


def choose_wifi(ask=input, ask_secret=getpass.getpass):
    print("\nOptional Wi-Fi for SSH uses WPA2-Personal. Ethernet remains available.")
    ssid = ask("Wi-Fi SSID, or Enter to skip: ")
    if not ssid:
        return None
    country = ask("Two-letter country code for the Pi’s location (for example SE): ")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            password = ask_secret("Wi-Fi password (hidden): ")
            if password != ask_secret("Repeat Wi-Fi password (hidden): "):
                raise ValueError("Wi-Fi passwords did not match. No media were written.")
        except getpass.GetPassWarning:
            raise ValueError("A terminal that can hide your Wi-Fi password is required") from None
    return wifi_profile(ssid, password, country)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--imager", type=Path, help="Imager CLI or desktop executable")
    parser.add_argument("--size-mib", metavar="auto|min|MiB",
                        help="Set the total card image size, including data. Auto grows to the card at boot.")
    parser.add_argument("--dry-run", action="store_true", help="Verify and personalize a disposable copy only")
    parser.add_argument("--list", action="store_true", help="List eligible removable drives only")
    network = parser.add_mutually_exclusive_group()
    network.add_argument("--wifi", action="store_true", help="Prompt for optional Wi-Fi, including on a dry run")
    network.add_argument("--no-wifi", action="store_true", help="Skip Wi-Fi setup and leave the radio disabled")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--flasher-deb", type=Path, help="Publisher's 1.6.1 AMD64 deb, for offline preparation")
    group.add_argument("--no-flasher", action="store_true", help="Prepare without the optional official package")
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        raise ValueError("Python 3.11 or later is required")
    manifest = json.loads((ROOT / "image.json").read_text(encoding="utf-8"))
    notes = set()
    options = drives(manifest["size"], notes)
    minimum_mib = (manifest["size"] + (1 << 20) - 1) >> 20
    print(f"This build requires at least {minimum_mib:,} MiB.")
    print("Eligible removable drives")
    for number, item in enumerate(options, 1):
        print(f"  {number}. {item}")
    if not options:
        print("  None." if notes else "  None. Check the reader and insert a removable card.")
    if notes:
        print("Skipped removable media")
        for note in sorted(notes):
            print(" ", note)
    if args.list:
        return
    if not args.dry_run:
        if not options:
            raise ValueError("No suitable card was found")
        cli = imager(args.imager)
        choice = input("Drive number, or Enter to cancel: ")
        if not choice.isdigit() or not 1 <= int(choice) <= len(options):
            raise ValueError("Cancelled")
        target = options[int(choice)-1]
    size_mib = choose_size((args.size_mib or "auto") if args.dry_run else args.size_mib, manifest["size"],
                           (0xffffffff * 512) if args.dry_run else target.size)
    required = size_mib * 1048576 if size_mib is not None else manifest["size"]
    print(f"Writing layout of {required // 1048576} MiB. " +
          ("Expands at first boot." if size_mib is None else "Remaining space stays unallocated."))
    pair = generate()
    if args.wifi or (not args.no_wifi and not args.dry_run and sys.stdin.isatty()):
        wifi = choose_wifi()
        if wifi:
            pair["wifi"] = wifi
            print("Wi-Fi enabled. Keep the card private. It contains a network key.")
    with tempfile.TemporaryDirectory(prefix="ms43-") as tmp:
        if shutil.disk_usage(tmp).free < required + (64 << 20):
            raise ValueError(f"Free at least {required//1048576 + 64} MiB in the temporary directory first")
        output = Path(tmp) / "ms43pi.img"
        print("Verifying the archive, expanded image and card identity…")
        digest = prepare(ROOT / "ms43pi.img.xz", manifest, output, pair, package_for(args), size_mib)
        if args.dry_run:
            print("Dry run passed. No media were written. Test credentials discarded.")
            return
        write(cli, target, output, digest)
    pairing_screen(pair, not args.no_flasher)
    if "wifi" in pair:
        print("After connecting over Bluetooth, see Settings → SSH for the Pi’s Wi-Fi address.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, EOFError, ValueError, KeyError, sp.CalledProcessError, lzma.LZMAError, KeyboardInterrupt) as exc:
        sys.exit(f"Installation stopped. {exc or 'Cancelled'}")
