"""Reproduce the offline image inputs. Never touches a block device."""
import hashlib
import pathlib
import subprocess
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parents[1]
CACHE = ROOT / ".build"
BASE = "https://downloads.raspberrypi.com/raspios_lite_arm64/images/raspios_lite_arm64-2026-12-11/2026-12-11-raspios-trixie-arm64-lite.img.xz"
BASE_SHA = "90ecad90745ae6eaaed5d3ae1641496ad076d77a9117a752ed98afbbd6ad92d4"
RAW_SHA = "a4cdca1aa23cf8cf0dc759be2daf3a1a9f5cb412700cd548435336ec21bbce6d"
KERNEL = "6.12.117+deb13-arm64"
TOOLS = [
    (BASE_SHA, BASE, "base.img.xz"),
    ("73805585385c78e048e63fdfba66da36bab724c2cdebd96a3055a8a4f1ae287a",
     f"https://deb.debian.org/debian/pool/main/l/linux-signed-arm64/linux-image-{KERNEL}_6.12.117-1_arm64.deb", "kernel.deb"),
    ("c833be48abfa16bc19c4966ec93e289ff1ce5d2f1476cad3a57bd105378cd15c",
     "https://deb.debian.org/debian/pool/main/b/busybox/busybox-static_1.37.0-6+b9_arm64.deb", "busybox-static.deb"),
]


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def fetch(item):
    expected, url, dest = item
    target = CACHE / dest
    if target.is_file() and digest(target) == expected:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(target.suffix + ".part")
    subprocess.run(["curl", "-fsSL", "--proto", "=https", "--retry", "4", "--connect-timeout", "20",
                    "--max-time", "1800", url, "-o", str(part)], check=True)
    if digest(part) != expected:
        raise ValueError(f"Bad digest for {url}")
    part.replace(target)


def packages(group="packages"):
    directory = "debs" if group == "packages" else group
    for line in (ROOT / f"image/{group}.lock").read_text().splitlines():
        sha, url = line.split()
        yield sha, url, directory + "/" + url.rsplit("/", 1)[1]


def main():
    inputs = TOOLS + list(packages()) + list(packages("compat"))
    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(fetch, inputs))
    print(f"Verified {len(inputs)} inputs")


if __name__ == "__main__":
    main()
