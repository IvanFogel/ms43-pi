"""Packaging tests use tiny local fixtures and never fetch anything."""
import hashlib
from pathlib import Path
import tempfile
import unittest

from tools import debian_sources as deb


POOL = "https://deb.debian.org/debian/pool/main/a/alpha/"
KEY = ("alpha", "1:2.0-1")
DSC = "alpha_2.0-1.dsc"
TAR = "alpha_2.0.orig.tar.gz"
PAYLOAD = b"example source"
DEB = """Package: libalpha
Architecture: arm64
Multi-Arch: same
Version: 1:2.0-1+b9
Source: alpha (1:2.0-1)
Status: install ok installed
Description: text
 Source: ignored
"""
MANIFEST = "libalpha:arm64\t1:2.0-1+b9\n"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def descriptor(payload=PAYLOAD, name=TAR):
    return (f"-----BEGIN PGP SIGNED MESSAGE-----\nHash: SHA256\n\nFormat: 3.0 (quilt)\n"
            f"Source: alpha\nVersion: 1:2.0-1\nChecksums-Sha256:\n {sha(payload)} {len(payload)} {name}\n"
            f"Files:\n {'0' * 32} {len(payload)} {name}\n\n-----BEGIN PGP SIGNATURE-----\n"
            "example\n-----END PGP SIGNATURE-----\n").encode()


def line(data, name=DSC):
    return f"{sha(data)} {len(data)} alpha 1:2.0-1 {POOL}{name}\n"


class InventoryTest(unittest.TestCase):
    def test_bin_nmu_epoch_and_second_architecture_have_distinct_sources(self):
        compat = "Package: libalpha\nArchitecture: amd64\nVersion: 1:2.0-2\nSource: alpha\n"
        records = deb.inventory(DEB, MANIFEST, [compat])
        self.assertEqual(records, [("os", "libalpha", "arm64", "1:2.0-1+b9", "alpha", "1:2.0-1"),
                                   ("compat", "libalpha", "amd64", "1:2.0-2", "alpha", "1:2.0-2")])
        self.assertEqual(deb.parse_inventory(deb.inventory_text(records), MANIFEST), records)

    def test_manifest_mismatch_duplicate_or_uninstalled_package_cannot_pass(self):
        for status, manifest in [(DEB, MANIFEST.replace("+b9", "")), (DEB, MANIFEST * 2),
                                 (DEB + "\n" + DEB, MANIFEST), (DEB.replace("installed", "unpacked"), MANIFEST),
                                 (DEB.replace("alpha (1:2.0-1)", "../bad"), MANIFEST)]:
            with self.subTest(status=status, manifest=manifest), self.assertRaises(ValueError):
                deb.inventory(status, manifest, [])

    def test_missing_source_field_uses_binary_name_and_version(self):
        status = "Package: beta\nVersion: 1.2\nArchitecture: all\nStatus: install ok installed\n"
        self.assertEqual(deb.inventory(status, "beta\t1.2\n", []),
                         [("os", "beta", "all", "1.2", "beta", "1.2")])


class SourceMetadataTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pool = Path(tmp.name)
        self.dsc = descriptor()
        (self.pool / DSC).write_bytes(self.dsc)
        (self.pool / TAR).write_bytes(PAYLOAD)
        self.lock = deb.read_lock(line(self.dsc))

    def test_complete_locked_package_includes_descriptor_and_original_tar(self):
        files = deb.resolve(self.lock, self.pool, offline=True)
        self.assertEqual(set(files), {KEY})
        self.assertEqual({f.name: f.sha256 for f in files[KEY]}, {DSC: sha(self.dsc), TAR: sha(PAYLOAD)})

    def test_version_without_epoch_keeps_the_whole_dsc_filename(self):
        plain = deb.read_lock(line(self.dsc).replace("1:2.0-1", "2.0-1"))
        self.assertEqual(plain["alpha", "2.0-1"].name, DSC)

    def test_signature_headers_are_not_package_fields(self):
        signed = self.dsc.replace(b"\nexample\n", b"\nVersion: GnuPG v1\n\nexample\n")
        files = deb.parts(KEY, deb.read_lock(line(signed))[KEY], signed)
        self.assertEqual([f.name for f in files], [DSC, TAR])

    def test_missing_mismatched_symlinked_or_unlisted_data_cannot_pass(self):
        for name in (DSC, TAR):
            path = self.pool / name
            good = path.read_bytes()
            path.unlink()
            with self.assertRaises(ValueError):
                deb.resolve(self.lock, self.pool, offline=True)
            path.write_bytes(b"0" * len(good))
            with self.assertRaises(ValueError):
                deb.resolve(self.lock, self.pool, offline=True)
            other = self.pool / ("other-" + name)
            other.write_bytes(good)
            path.unlink()
            path.symlink_to(other)
            with self.assertRaises(ValueError):
                deb.resolve(self.lock, self.pool, offline=True)
            path.unlink()
            path.write_bytes(good)

    def test_version_or_source_substitution_fails_even_for_matching_descriptor_digest(self):
        for wrong in (self.dsc.replace(b"alpha\n", b"beta\n"), self.dsc.replace(b"1:2.0-1", b"1:2.0-2"),
                      self.dsc.replace(b"Checksums-Sha256:", b"Other:"), self.dsc.replace(
                          b"\n\n-----BEGIN PGP SIGNATURE", b"\n " + b"0"*32 + b" 2 missing.diff\n\n-----BEGIN PGP SIGNATURE")):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                deb.parts(KEY, self.lock[KEY], wrong)

    def test_unsafe_duplicate_and_off_site_metadata_fails_before_download(self):
        text = line(self.dsc)
        for bad in (text * 2, text.replace("https:", "http:"), text.replace("debian.org", "debian.org.example"),
                    text.replace("/alpha/", "/../"), text.replace(DSC, "extra.deb"), ""):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                deb.read_lock(bad)
        for name in ("../escape", "/abs", "bad%2Fname", "a\\b", ".env", "alpha_2.dsc"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                deb.parts(KEY, self.lock[KEY], descriptor(name=name))


class IndexTest(unittest.TestCase):
    def setUp(self):
        from tools import source_lock
        self.index = source_lock
        self.dsc = descriptor()
        self.stanza = (f"Package: alpha\nVersion: 1:2.0-1\nDirectory: pool/main/a/alpha\n"
                       f"Checksums-Sha256:\n {sha(self.dsc)} {len(self.dsc)} {DSC}\n"
                       f" {sha(PAYLOAD)} 14 {TAR}\n")
        self.base = "https://deb.debian.org/debian"

    def test_exact_package_only_and_correct_signed_digest_field(self):
        older = self.stanza.replace("2.0-1", "2.0-0")
        rows = self.index.select(self.base, older + "\n" + self.stanza, {KEY})
        self.assertEqual(self.index.lock_text(rows, {KEY}).splitlines()[-1], line(self.dsc).strip())
        self.assertEqual(deb.read_lock(self.index.lock_text(rows, {KEY})), deb.read_lock(line(self.dsc)))

    def test_unmatched_malformed_duplicate_or_incomplete_index_cannot_make_pins(self):
        for text in (self.stanza.replace("1:2.0-1", "2.0-1"), self.stanza.replace(DSC, "file.tar"),
                     self.stanza + "\n" + self.stanza, self.stanza.replace("main/a", "../a")):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.index.lock_text(self.index.select(self.base, text, {KEY}), {KEY})

    def test_wrong_distribution_or_unhashed_sources_index_rejected(self):
        url = self.base + "/dists/trixie/main/source/Sources.xz"
        release = f"Codename: trixie\nSHA256:\n {sha(PAYLOAD)} 14 main/source/Sources.xz\n"
        self.assertEqual(self.index.index_file(release, "trixie", url), deb.File(sha(PAYLOAD), 14, url))
        for bad in (release.replace("trixie", "testing"), release.replace("SHA256", "MD5Sum"),
                    release.replace("Sources.xz", "Packages.xz")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.index.index_file(bad, "trixie", url)


class FirmwareTest(unittest.TestCase):
    def setUp(self):
        from tools import firmware
        self.fw = firmware
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_only_text_and_not_firmware_payloads_are_exported(self):
        import tarfile
        orig = self.root / "upstream.tar"
        src = self.root / "files"
        src.mkdir()
        (src / "LICENSE.qcom").write_bytes(b"keep the agreement")
        (src / "binary.bin").write_bytes(b"firmware")
        (src / "ath10k").mkdir()
        (src / "ath10k/Notice.txt").write_bytes(b"retain this too")
        (src / "ath10k/.notice").write_bytes(b"additional statement")
        (src / "qcom").mkdir()
        (src / "qcom/NOTICE.txt").write_bytes(b"other notice")
        with tarfile.open(orig, "w") as archive:
            archive.add(src, "firmware-nonfree-123")
        docs = self.fw.notices(orig, self.fw.wireless_notice)
        self.assertEqual(docs, {"LICENSE.qcom.txt": b"keep the agreement", "ath10k/Notice.txt": b"retain this too",
                                "ath10k/upstream.notice.txt": b"additional statement", "qcom/NOTICE.txt": b"other notice"})

    def test_firmware_tree_rejects_modified_missing_extra_and_retargeted_files(self):
        fw = self.root / "usr/lib/firmware"
        fw.mkdir(parents=True)
        a, b = fw / "radio", fw / "alias"
        expected = {"usr/lib/firmware/radio": sha(b"same"), "usr/lib/firmware/alias": "link:radio"}
        a.write_bytes(b"same")
        b.symlink_to("radio")
        self.fw.check_tree(self.root, expected)
        a.write_bytes(b"diff")
        with self.assertRaises(ValueError):
            self.fw.check_tree(self.root, expected)
        a.write_bytes(b"same")
        b.unlink()
        with self.assertRaises(ValueError):
            self.fw.check_tree(self.root, expected)
        b.symlink_to("/elsewhere")
        with self.assertRaises(ValueError):
            self.fw.check_tree(self.root, expected)
        b.unlink()
        b.symlink_to("radio")
        (fw / "unreviewed").write_bytes(b"new")
        with self.assertRaises(ValueError):
            self.fw.check_tree(self.root, expected)

    def test_firmware_pins_must_match_archived_versions(self):
        line = f"libalpha\t1:2.0-1+b9\t{sha(PAYLOAD)}\t14\t{POOL}libalpha_2.0-1+b9_arm64.deb\n"
        records = deb.inventory(DEB, MANIFEST, [])
        self.assertEqual(self.fw.pins(line, records)["libalpha"].sha256, sha(PAYLOAD))
        for bad in (line + line, line.replace("+b9", "+b8"), line.replace("https", "http")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.fw.pins(bad, records)

    def test_selected_wifi_firmware_cannot_point_to_an_outside_file(self):
        fw = self.root / "usr/lib/firmware/cypress"
        fw.mkdir(parents=True)
        name = "cyfmac43455-sdio.bin"
        (fw / name).symlink_to("/etc/alternatives/" + name)
        (fw / "cyfmac43455-sdio-standard.bin").write_bytes(b"radio")
        link = self.root / "etc/alternatives" / name
        link.parent.mkdir(parents=True)
        link.symlink_to("/usr/lib/firmware/cypress/cyfmac43455-sdio-standard.bin")
        expected = {"usr/lib/firmware/cypress/" + name: "link:/etc/alternatives/" + name,
                    "usr/lib/firmware/cypress/cyfmac43455-sdio-standard.bin": sha(b"radio"),
                    "etc/alternatives/" + name: "link:/usr/lib/firmware/cypress/cyfmac43455-sdio-standard.bin"}
        self.fw.check_tree(self.root, expected)
        link.unlink()
        link.symlink_to("/different/file")
        with self.assertRaises(ValueError):
            self.fw.check_tree(self.root, expected)


class BundleTest(unittest.TestCase):
    def setUp(self):
        from tools import os_sources
        self.os = os_sources
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.pool = self.root / "pool"
        self.pool.mkdir()
        (self.pool / DSC).write_bytes(descriptor())
        (self.pool / TAR).write_bytes(PAYLOAD)
        (self.pool / "personal.key").write_bytes(b"never include this")
        self.kit = self.root / "MS43-Pi-dev.zip"
        self.write_kit()

    def write_kit(self, *, status=DEB, pin=None, image=b"image"):
        import io
        import json
        import tarfile
        import zipfile
        from tools.credits import KIT_GUIDES, ALL_NOTICES
        source = io.BytesIO()
        with tarfile.open(fileobj=source, mode="w:gz") as tgz:
            lock = (pin or line(descriptor())).encode()
            entry = tarfile.TarInfo("ms43-pi/image/os-sources.lock")
            entry.size = len(lock)
            tgz.addfile(entry, io.BytesIO(lock))
        records = deb.inventory(status, MANIFEST, [])
        data = {"ms43pi.img.xz": image,
                "image.json": json.dumps({"sourceRevision": "3" * 40, "sha256": sha(b"image"),
                                           "rawSha256": sha(b"expanded")}).encode(),
                "notices/os-packages.tsv": MANIFEST.encode(),
                "notices/os-sources.tsv": deb.inventory_text(records).encode(),
                "notices/os-copyright.tar.gz": b"copyright", "notices/THIRD_PARTY.md": b"credits",
                "notices/firmware/LICENSE.qcom.txt": b"original hardware terms",
                "notices/firmware/firmware-files.tsv": b"firmware", "LICENSE": b"project licence",
                "sources/ms43-pi.tar.gz": source.getvalue(), "sources/ms43-tuner-pi.tar.gz": b"logger",
                "sources/novnc-1.7.0.tgz": b"viewer", "docs/BUILD.md": b"build"}
        for name in (*KIT_GUIDES, *("notices/" + n for n in ALL_NOTICES)):
            data.setdefault(name, b"kit documentation")
        data["SHA256SUMS"] = "".join(f"{sha(v)}  {k}\n" for k, v in data.items()).encode()
        with zipfile.ZipFile(self.kit, "w") as archive:
            for name, blob in data.items():
                archive.writestr("MS43-Pi-dev/" + name, blob)
            archive.writestr("MS43-Pi-dev/notices/firmware/private.key", b"private")
        self.kit.with_suffix(".zip.sha256").write_text(f"{deb.digest(self.kit)}  {self.kit.name}\n")

    def test_round_trip_accepts_only_matched_sources_and_works_without_download_cache(self):
        import shutil
        import zipfile
        folder = self.os.assemble(self.kit, self.pool, offline=True)
        archive, = folder.glob("*.zip")
        with zipfile.ZipFile(archive) as z:
            prefix = archive.stem + "/"
            self.assertEqual(z.read(prefix + "pool/alpha/" + TAR), PAYLOAD)
            self.assertEqual(z.read(prefix + "pool/alpha/" + DSC), descriptor())
            self.assertIn(b"1:2.0-1+b9", z.read(prefix + "packages.tsv"))
            self.assertIn(archive.name.encode(), z.read(prefix + "packages.tsv"))
            self.assertIn(b"original hardware terms", z.read(prefix + "project/notices/firmware/LICENSE.qcom.txt"))
            self.assertEqual(z.read(prefix + "project/README.md"), b"kit documentation")
            self.assertEqual(z.read(prefix + "project/notices/TUNER_CHANGES.md"), b"kit documentation")
            self.assertEqual(z.read(prefix + "project/docs/VERIFICATION.md"), b"kit documentation")
            self.assertFalse(any(name.endswith((".key", ".xz", ".deb")) for name in z.namelist()))
        digest = deb.digest(archive)
        other = self.root / "other"
        other.mkdir()
        shutil.copyfile(self.kit, other / self.kit.name)
        shutil.copyfile(self.kit.with_suffix(".zip.sha256"), other / self.kit.with_suffix(".zip.sha256").name)
        other_folder = self.os.assemble(other / self.kit.name, self.pool, offline=True)
        self.assertEqual(deb.digest(other_folder / archive.name), digest)
        shutil.rmtree(self.pool)
        self.os.verify(self.kit)
        archive.unlink()
        with self.assertRaises((ValueError, FileNotFoundError)):
            self.os.verify(self.kit)

    def test_changed_release_missing_pin_or_damaged_cache_prevents_output(self):
        self.write_kit(image=b"stale")
        with self.assertRaises(ValueError):
            self.os.assemble(self.kit, self.pool, offline=True)
        self.write_kit(status=DEB.replace("1:2.0-1)", "1:2.0-3)"))
        with self.assertRaises(ValueError):
            self.os.assemble(self.kit, self.pool, offline=True)
        self.write_kit()
        (self.pool / TAR).write_bytes(b"damaged")
        with self.assertRaises(ValueError):
            self.os.assemble(self.kit, self.pool, offline=True)
        self.assertFalse(list(self.root.glob("MS43-Pi-OS-Sources-*")))

    def test_edited_archive_fails_even_with_rewritten_outer_checksums(self):
        import zipfile
        folder = self.os.assemble(self.kit, self.pool, offline=True)
        archive, = folder.glob("*.zip")
        old = deb.digest(archive)
        with zipfile.ZipFile(archive) as z:
            files = {f.filename: z.read(f) for f in z.infolist()}
        with zipfile.ZipFile(archive, "w") as z:
            for name, payload in files.items():
                z.writestr(name, b"x" * len(payload) if name.endswith(TAR) else payload)
        sums, = folder.glob("*.sha256")
        sums.write_text(sums.read_text().replace(old, deb.digest(archive)))
        with self.assertRaises(ValueError):
            self.os.verify(self.kit)

    def test_split_keeps_all_versions_and_shared_upstream_files_together(self):
        def file(name, size, char="a"):
            return deb.File(char * 64, size, POOL + name)
        common = file("alpha.orig.tar.gz", 8)
        packages = {("alpha", "1"): [file("alpha_1.dsc", 1), common],
                    ("alpha", "2"): [file("alpha_2.dsc", 1), common],
                    ("beta", "1"): [file("beta_1.dsc", 2), file("beta.orig.tar.gz", 1)]}
        self.assertEqual(self.os.groups(packages, limit=10), [["alpha"], ["beta"]])
        with self.assertRaises(ValueError):
            self.os.groups(packages, limit=9)
        packages["alpha", "2"][1] = file("alpha.orig.tar.gz", 8, "b")
        with self.assertRaises(ValueError):
            self.os.groups(packages)
