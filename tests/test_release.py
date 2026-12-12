"""Check the guides and notices that ship in both kits without needing external services."""
from pathlib import Path
import posixpath
import re
import tempfile
import unittest
from urllib.parse import unquote, urlsplit

from tools import credits, update_kit


class ReleaseDocsTest(unittest.TestCase):
    def test_links_resolve_in_both_bundles(self):
        names = set(credits.KIT_GUIDES) | {"notices/" + name for name in credits.ALL_NOTICES}
        self.assertLessEqual(names, update_kit.REQUIRED)
        files = {path: (credits.ROOT / path).read_text(encoding="utf-8") for path in names}
        for path, data in files.items():
            if not path.endswith(".md"):
                continue
            for href in re.findall(r"\]\(([^ )]+)\)", data):
                with self.subTest(path=path, link=href):
                    ref = urlsplit(href)
                    if ref.scheme:
                        self.assertEqual(ref.scheme, "https")
                        continue
                    target = posixpath.normpath(posixpath.join(posixpath.dirname(path), unquote(ref.path))) if ref.path else path
                    self.assertIn(target, names)
                    if ref.fragment:
                        headings = re.findall(r"^#+ (.+)$", files[target], re.MULTILINE)
                        anchors = {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings}
                        self.assertIn(unquote(ref.fragment), anchors)

    def test_explicit_notice_inventory(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)
            credits.copy_notices(dest, credits.ALL_NOTICES)
            self.assertEqual({p.name for p in dest.iterdir()}, set(credits.ALL_NOTICES))
            for p in dest.iterdir():
                self.assertEqual(p.read_bytes(), (credits.ROOT / "notices" / p.name).read_bytes())
            with self.assertRaises(ValueError):
                credits.copy_notices(dest, ["missing-notice.txt"])

    def test_offline_android_licences(self):
        root = credits.ROOT / "android/app"
        screen = (root / "src/main/java/net/ms43pi/app/Credits.kt").read_text(encoding="utf-8")
        assets = set(re.findall(r'to "((?:notices|novnc)/[^"]+)"', screen))
        for filename in (*credits.ANDROID_NOTICES, "GPL-3.0-only.txt"):
            self.assertIn("notices/" + filename, assets)
        self.assertIn("novnc/LICENSE.txt", assets)
        self.assertIn("novnc/vendor/pako/LICENSE", assets)
        built = root / "build/offlineAssets"
        if built.is_dir():
            for asset in assets:
                self.assertGreater((built / asset).stat().st_size, 0, asset)
