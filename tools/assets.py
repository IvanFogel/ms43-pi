"""Install the pinned noVNC browser modules in the APK at build time."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import tarfile
from credits import ANDROID_NOTICES, copy_notices

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "android/app/build/offlineAssets"
SHA = "32689f18d6abe96bc6530828a6bd0b9ae33bda07c083a6575ed255b5a8f2e903"
URL = "https://registry.npmjs.org/@novnc/novnc/-/novnc-1.7.0.tgz"


def allow_viewer_startup(module):
    """Backport noVNC #2053 to 1.7.0. Android may never finish probing H.264."""
    source = module.read_bytes()
    blocking = b"supportsWebCodecsH264Decode = await _checkWebCodecsH264DecodeSupport();"
    if source.count(blocking) != 1:
        raise ValueError("Review noVNC browser startup before changing the pinned version")
    module.write_bytes(source.replace(blocking, b"""// MS43 Pi, 2026-12-16. Adapted from zk-wz, https://github.com/novnc/noVNC/pull/2053
// Let RFB start with the default encodings even if the optional codec probe hangs or rejects.
_checkWebCodecsH264DecodeSupport().then((result) => {
    supportsWebCodecsH264Decode = result;
}).catch(() => {
    supportsWebCodecsH264Decode = false;
});"""))


def main():
    archive = ROOT / ".build/novnc.tgz"
    archive.parent.mkdir(parents=True, exist_ok=True)
    if not archive.exists():
        subprocess.run(["curl", "-fsSL", "--proto", "=https", "--retry", "3", URL, "-o", str(archive)], check=True)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA:
        raise ValueError("Unexpected noVNC digest")
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    copy_notices(OUT / "notices", ANDROID_NOTICES)
    shutil.copyfile(ROOT / "LICENSE", OUT / "notices/GPL-3.0-only.txt")
    shutil.copyfile(ROOT / "pi/ms43pi/channels.json", OUT / "channels.json")
    with tarfile.open(archive, "r:gz") as tgz:
        for member in tgz:
            rel = Path(member.name).relative_to("package")
            if not member.isfile() or ".." in rel.parts:
                continue
            if rel.parts[0] in ("core", "vendor", "AUTHORS") or rel.name.startswith("LICENSE"):
                dest = OUT / "novnc" / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(tgz.extractfile(member).read())
    if not (OUT / "novnc/core/rfb.js").is_file():
        raise ValueError("Missing offline RFB modules")
    allow_viewer_startup(OUT / "novnc/core/util/browser.js")


if __name__ == "__main__":
    main()
