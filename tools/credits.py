"""Source-controlled notices shared by the APK, Pi application and development kits."""
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
KIT_GUIDES = ("LICENSE", "README.md", "INSTALL.md", "PRIVACY.md", "SECURITY.md", "CONTRIBUTING.md",
              "docs/BUILD.md", "docs/VERIFICATION.md", "docs/RELEASE.md")
ANDROID_NOTICES = ("Apache-2.0.txt", "ZXing-NOTICE.txt")
PI_NOTICES = ("TUNER_CHANGES.md", "Avalonia-MIT.txt", "Inter-OFL.txt", "MicroCom-MIT.txt",
              "Tmds.DBus-MIT.txt", "HRT-MIT.txt")
ALL_NOTICES = (*ANDROID_NOTICES, *PI_NOTICES, "Gradle-NOTICE.txt", "THIRD_PARTY.md")


def copy_notices(destination, names):
    """Use an explicit list so local additions never become release content."""
    destination.mkdir(parents=True, exist_ok=True)
    for name in names:
        source = ROOT / "notices" / name
        if not source.is_file() or source.is_symlink() or source.stat().st_size == 0:
            raise ValueError(f"Missing original notice: {name}")
        shutil.copyfile(source, destination / name)
