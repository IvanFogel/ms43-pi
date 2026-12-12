"""Use disposable WPA2 data only. Neither host radios nor physical disks are required."""
from contextlib import redirect_stdout
import ctypes
import getpass
import io
from pathlib import Path
import secrets
import shutil
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import warnings

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "installer"))
sys.path.insert(0, str(ROOT))
import install
import seed
from image.system.provision import provision_wifi


class WifiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dest = Path(self.tmp.name) / "wifi.conf"
        self.name = ' Å "quoted" #test \\ '
        self.password = secrets.token_urlsafe(24)
        self.profile = install.wifi_profile(self.name, self.password, "se")

    def test_enter_skips_the_password_and_preserves_a_wired_seed(self):
        with redirect_stdout(io.StringIO()), patch.object(install, "local_wifi_country", self.fail):
            self.assertIsNone(install.choose_wifi(lambda _: "", self.fail))
        pair = seed.generate()
        provision_wifi({"wifi": self.profile}, self.dest)
        provision_wifi(pair, self.dest)
        self.assertFalse(self.dest.exists())
        self.assertNotIn("wifi", seed.unpack(io.BytesIO(seed.encode(pair, b"")))[0])

    def test_password_is_hidden_or_setup_aborts(self):
        def fallback(_):
            warnings.warn("password may be echoed", getpass.GetPassWarning)
            self.fail("attempted insecure fallback")

        with redirect_stdout(io.StringIO()):
            with self.assertRaises(ValueError) as error:
                install.choose_wifi(lambda _: self.name, fallback, country="SE")
            self.assertNotIn(self.password, str(error.exception))

    def test_only_ssid_and_one_hidden_password(self):
        ask, secret = Mock(side_effect=[self.name]), Mock(side_effect=[self.password])
        output = io.StringIO()
        with redirect_stdout(output), patch.object(install, "local_wifi_country", return_value="SE"):
            self.assertEqual(install.choose_wifi(ask, secret), self.profile)
        ask.assert_called_once_with("Wi-Fi SSID, or Enter to skip: ")
        secret.assert_called_once_with("Wi-Fi password (hidden): ")
        self.assertIn("Wi-Fi country: SE", output.getvalue())
        self.assertNotIn(self.name, output.getvalue())
        self.assertNotIn(self.password, output.getvalue())

    def test_no_country_guess_and_optional_override(self):
        with redirect_stdout(io.StringIO()), patch.object(install, "local_wifi_country", return_value=None):
            with self.assertRaisesRegex(ValueError, "--wifi-country"):
                install.choose_wifi(lambda _: self.name, self.fail)
        with redirect_stdout(io.StringIO()), patch.object(install, "local_wifi_country", self.fail):
            result = install.choose_wifi(lambda _: self.name, lambda _: self.password, country=" se ")
            self.assertEqual(self.profile, result)
            for value in ("ZZ", "S\nE", "00", "USA"):
                with self.assertRaises(ValueError):
                    install.choose_wifi(lambda _: self.name, self.fail, country=value)

    def test_linux_zone_table_and_unknown_locations(self):
        table = Path(self.tmp.name) / "zone.tab"
        table.write_text("# comment\nSE\t+5920+01803\tEurope/Stockholm\nUS\t+4000-07500\tAmerica/New_York\n"
                         "CA,US\t+1000-01000\tTest/Both\n")
        for zone, expected in (("Europe/Stockholm", "SE"), ("America/New_York", "US"),
                               ("Test/Both", None), ("UTC", None), ("", None), ("../some-file", None)):
            self.assertEqual(install.zone_country(zone, table), expected)
        table.unlink()
        self.assertIsNone(install.zone_country("Europe/Stockholm", table))

    def test_windows_uses_regional_setting_and_rejects_non_country_regions(self):
        api = Mock()
        with patch.object(install.sys, "platform", "win32"), patch.object(ctypes, "windll", api, create=True):
            for region, expected in (("SE", "SE"), ("gb", "GB"), ("150", None), ("XX", None)):
                def geo_name(buffer, size):
                    buffer.value = region
                    return len(region) + 1
                api.kernel32.GetUserDefaultGeoName.side_effect = geo_name
                self.assertEqual(install.local_wifi_country(), expected)
            api.kernel32.GetUserDefaultGeoName.side_effect = OSError("no region")
            self.assertIsNone(install.local_wifi_country())

    def test_no_passphrase_in_seed_pairing_qr_or_messages(self):
        capture = io.StringIO()
        with redirect_stdout(capture), patch.object(install.QrCode, "encode_text",
                                                   wraps=install.QrCode.encode_text) as qr:
            profile = install.choose_wifi(Mock(side_effect=[self.name]),
                                          Mock(side_effect=[self.password]), country="SE")
            pair = dict(seed.generate(), wifi=profile)
            install.pairing_screen(pair, False)
        self.assertEqual(profile, self.profile)
        self.assertEqual(qr.call_args.args[0], f"MS43PI1|{pair['name']}|{pair['code'].upper()}")
        encoded = seed.encode(pair, b"")
        self.assertNotIn(self.password.encode(), encoded)
        self.assertEqual(seed.unpack(io.BytesIO(encoded))[0]["wifi"], profile)
        for secret in (self.name, self.password, profile["ssid"], profile["psk"]):
            self.assertNotIn(secret, capture.getvalue())

    def test_runtime_config_has_restricted_permissions_and_literal_hex_fields(self):
        provision_wifi({"wifi": self.profile}, self.dest)
        self.assertEqual(self.dest.stat().st_mode & 0o777, 0o600)
        config = self.dest.read_text()
        self.assertIn("country=SE\n", config)
        self.assertIn("ssid=" + self.name.encode().hex() + "\n", config)
        self.assertIn("psk=" + self.profile["psk"] + "\n", config)
        self.assertNotIn(self.password, config)
        self.assertNotIn(self.name, config)

    @unittest.skipUnless(shutil.which("wpa_passphrase"), "reference wpa_passphrase not installed")
    def test_key_agrees_with_wpa_passphrase(self):
        reference = sp.check_output(["wpa_passphrase", self.name], input=self.password + "\n", text=True)
        self.assertIn("\tpsk=" + self.profile["psk"] + "\n", reference)

    def test_byte_lengths_and_country(self):
        raw = secrets.token_hex(32)
        self.assertEqual(install.wifi_profile("å"*16, raw.upper(), "SE")["psk"], raw)
        for name, password, country in [("", self.password, "SE"), ("å"*17, self.password, "SE"),
                                        ("a\nb", self.password, "SE"), ("a", "x"*7, "SE"),
                                        ("a", "x"*64, "SE"), ("a", self.password, "ZZ"),
                                        ("a", self.password, "S\nE"), ("a", self.password, "")]:
            with self.assertRaises(ValueError):
                install.wifi_profile(name, password, country)

    def test_malformed_optional_profile_is_ignored_at_boot(self):
        for value in [False, {}, None, dict(self.profile, psk=[]), dict(self.profile, country="SE\nfoo=1"),
                      dict(self.profile, ssid="00\n}"), dict(self.profile, extra="x")]:
            pair = dict(seed.generate(), wifi=value)
            with self.assertRaises(ValueError):
                seed.encode(pair, b"")
            with redirect_stdout(io.StringIO()):
                provision_wifi(pair, self.dest)
            self.assertFalse(self.dest.exists())

    @unittest.skipUnless((ROOT / "out/ms43pi.img").exists(), "build the image first")
    def test_image_changes_wifi_flag_only_for_opt_in_and_checks_the_seed(self):
        with tempfile.TemporaryDirectory(dir=ROOT / ".build") as directory:
            for include in (False, True):
                card = Path(directory) / str(include)
                sp.run(["cp", "--reflink=auto", ROOT / "out/ms43pi.img", card], check=True)
                with card.open("r+b") as output:
                    fat = seed.BootVolume(output)
                    original = fat.read(b"CONFIG  TXT")
                    self.assertIn(seed.WIFI_OFF, original)
                    pair = seed.generate()
                    if include:
                        pair["wifi"] = self.profile
                    fat.provision(pair, b"")
                    config = fat.read(b"CONFIG  TXT")
                    metadata = seed.unpack(io.BytesIO(fat.read(b"MS43    DAT")))[0]
                    self.assertEqual(metadata.get("wifi"), self.profile if include else None)
                    self.assertEqual(config, original.replace(seed.WIFI_OFF, seed.WIFI_ON) if include else original)
                    self.assertEqual(b"dtoverlay=disable-wifi" in config, not include)
                    self.assertNotIn(self.password.encode(), config)
