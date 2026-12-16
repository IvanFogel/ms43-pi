# Building MS43 Pi

Use a clean Linux x86-64 checkout with a case-sensitive filesystem and plenty of temporary space. Budget roughly 30 GiB for a full build and more for simultaneous emulators. All SD-Card construction takes place in regular files as an unprivileged user. No loop devices, host mounting, root access, ECU or SD-Card reader are needed. Never run the scripts inside `image/guest` or `image/system` directly on a workstation.

## Build tools

- Python 3.12+ with cryptography, dbus-python and PyGObject for the appliance and tests. The distributed installer itself needs only Python 3.11+ with its standard library.
- Bash, Git, curl, a recent GNU coreutils, bsdtar, xz, cpio, kmod, e2fsprogs, squashfs-tools with tar and Zstandard support, QEMU system AArch64 with the virt and raspi3b machines, mtools and the device tree compiler tools. Use gpgv when refreshing the OS source pins.
- [.NET SDK 10](https://dotnet.microsoft.com/download/dotnet/10.0) with the 10.0.16 runtime packs. This build used 10.0.405. NuGet lock files cover the Tuner projects. Use the same SDK for the closest match.
- JDK 17, Android SDK platform 35 and Build Tools 35.0.0. Set ANDROID_HOME and put its build-tools/35.0.0 directory on PATH. The Gradle wrapper pins 8.11.1, the Android plugin is 8.9.2 and Kotlin is 2.1.10.
- For the extended tests, install Xvnc from TigerVNC, xauth, dbus-run-session, zbarimg, ImageMagick 7, OpenSSH, Node.js 22.7+ and PowerShell 7. Check the unittest report for skipped integration tests.

The build fetches pinned upstream software. The appliance itself works offline. Run commands at the root of the checkout. The paths in these instructions are relative to that directory.

## Tuner and Android

```sh
python3 tools/tuner.py --host
android/gradlew -p android :app:clean :app:testDebugUnitTest :app:lintRelease :app:assembleRelease
node --test tests/viewer_startup.mjs
bash tools/sign-test.sh
```

The Tuner export comes from [MS43 Tuner v0.5.0](https://github.com/raph559/MS43_TUNER/tree/c2b186c267eef4d069f78fa51ace7731d53cfe45). The script checks the exact commit, exports a clean tree and applies the changes in `tools/tuner.py` and `logger/`. It verifies the 96-channel catalogue, removes the three other ADX entries, adds the standalone recorder and desktop bridge and uses monotonic serial timeouts. The main output is `.build/publish` for ARM64. The optional native output in `.build/host` lets the tests use the real serial decoder with a synthetic pseudo-terminal. The kit includes the modified Tuner source, lock files and ADX. To rebuild that export directly from its root, run the following.

```sh
dotnet restore src/MS43Logger.AvaloniaApp --locked-mode
dotnet publish src/MS43Logger.AvaloniaApp -c Release -r linux-arm64 --self-contained true --no-restore -p:DebugType=None -p:ContinuousIntegrationBuild=true "-p:PathMap=$PWD=/src" -o publish
```

The Tuner projects use a fixed informational version so .NET cannot append the surrounding Git checkout's revision. A separate build from the exported source reproduced both the core and desktop DLLs byte for byte. The kit records its integration, Tuner and overlay revisions in `image.json`.

Gradle runs `tools/assets.py` to validate and bundle the pinned noVNC JavaScript and channel catalogue in the APK. The build applies [the Android startup fix](../notices/THIRD_PARTY.md#android-and-desktop-viewer) to the extracted noVNC module. The Node.js tests use that module with a stalled, rejected or absent video decoder. No CDN is required. The signing helper creates or reuses a development-only identity under the current user's private XDG state directory, outside the project. It checks the signature, alignment and absence of INTERNET in the installed permissions. Keep the signing directory private. Keeping the same key allows an APK update over a previous build. A production signing identity is outside this kit.

### Live overlay catalogue

The Tuner build selects the MS43X001 ADX and the two JSON files named in [Tuner’s notice](https://github.com/raph559/MS43_TUNER/blob/c2b186c267eef4d069f78fa51ace7731d53cfe45/NOTICE.md#what-the-gpl-covers). It generates a separate `definitions/ms43pi_overlay.json` from the [firmware 0.5 byte map table](https://github.com/raph559/MS43X001_CUSTOM/blob/077c5de2f39ba8172ee52e33b1d14d9b138e6984/overlay/src/live_overlay_catalogue.inc#L1-L126). See the [credits and changes](../notices/TUNER_CHANGES.md#live-overlay-map-source).

Both source archives contain the same table excerpt and Python generator. From the root of the extracted `sources/ms43-tuner-pi.tar.gz`, verify the export offline with Python 3 and standard Linux tools.

```sh
python3 tools/overlay.py > regenerated.json
cmp regenerated.json definitions/ms43pi_overlay.json
sha256sum regenerated.json
```

Compare the digest with `overlayCatalogueSha256` in the kit’s `image.json`. To regenerate the build input, move the verified file to `definitions/ms43pi_overlay.json` before the .NET build above. No ECU dump, XDF, assembler or network access is needed for generation.

The generator verifies the excerpt’s SHA-256 and converts its 16 KiB page numbers and offsets into byte addresses. Tuner adds aliases and version-specific entries to the 124 common rows. The catalogue contains 143 entries for 10.4 and 10.5, 151 for 11.0, and 183 for 11.1. Firmware 0.4 and 0.5 share overlay protocol 11.1, with 1,264 bytes of live space and four sparse sizes for each of the eight VE tables. The host tests compare all four binary table digests with assembled firmware. The ARM64 build checks the catalogue alongside the separate 96-channel logging definition.

The build applies [the serial read change proposed upstream](https://github.com/raph559/MS43_TUNER/pull/11) before substituting monotonic deadlines. It keeps the original Pi assembly name so signed updates remain compatible with installed launchers. With the host build present, run `PYTHONPATH=pi:tests python3 -m unittest -v test_logger test_maps` for the synthetic serial tests. These use private pseudo-terminals and require no cable.

## SD-Card image

The image builder prompts for the initial `ms43pi` password. Use the [documented development default](../README.md#default-ssh-login) to reproduce that login or supply a unique password for your build. The builder uses OpenSSL to make a salted SHA-512 crypt hash and sends it only to the isolated guest. For unattended builds set `MS43_SSH_HASH_FILE` to an owner-only file containing one such hash generated with `openssl passwd -6`. Keep that file outside the source tree. No host SSH keys are baked into the image.

```sh
python3 image/fetch.py
python3 image/build.py all
PYTHONPATH="$PWD/pi" python3 -m unittest discover -s tests -v
pwsh -NoLogo -NoProfile -NonInteractive -File tests/test_windows.ps1
python3 tools/boot_test.py --size-mib min
python3 tools/boot_test.py --size-mib auto --flasher-deb /absolute/path/to/ms4x-flasher_1.6.1_amd64.deb
python3 tools/boot_test.py --size-mib 1792
python3 tools/boot_test.py --size-mib min --wifi
python3 tools/ssh_test.py
python3 tools/update_test.py
```

1. The input list in `image/fetch.py` pins the [2026-12-11 Raspberry Pi OS Lite 64-bit image](https://downloads.raspberrypi.com/raspios_lite_arm64/images/raspios_lite_arm64-2026-12-11/), its expanded SHA-256, a temporary builder kernel and BusyBox. `image/packages.lock` and `image/compat.lock` pin Debian binaries by URL and SHA-256. A changed input causes a hard failure. Keep the verified cache if mirrors retire a version.
2. The packages stage expands the base OS in a private file, creates an empty data partition, installs the locked packages in an ARM guest with no NIC and rebuilds initramfs for the Pi kernel. The reusable intermediate is `.build/packages.img`. Changing the base, dependencies or packages stage requires rebuilding it.
3. The install stage copies the intermediate, exports the private compatibility libraries and installs the service, Tuner, storage rules and Bluetooth configuration. It smoke-tests the service user, supports a single logging definition and checks the units. The guest exports the filesystem to a private virtual device. SquashFS stores the OS. The Pi mounts boot read-only and overlays the OS with RAM. Writable data lives on the third partition. For changes confined to the final layer, run `python3 image/build.py install`.
4. The resulting `out/ms43pi.img` contains an empty 36 MiB boot reservation and a placeholder machine identity. Do not copy this image directly to an SD-Card. The installer supplies a unique machine ID, Bluetooth name and 128-bit secret. It can put the separately obtained official Flasher package into the reservation. First boot checks the hashes before extracting it into the data partition. The executable runs with a local QEMU user-mode interpreter and a private library prefix. The OS has no global foreign-architecture handler.
5. On first boot the Pi creates a per-installation Ed25519 host key and an independent `ms43pi` home. Separate [systemd sockets](https://manpages.debian.org/trixie/systemd/systemd.socket.5.en.html) bind to `eth0` and, on opted-in SD-Cards, `wlan0`. Both start the same [OpenSSH service in inetd mode](https://manpages.debian.org/trixie/openssh-server/sshd.8.en.html). Both [network profiles](https://manpages.debian.org/trixie/systemd/systemd.network.5.en.html) ignore DHCP gateways, DNS and NTP. The logger keeps its separate service account and network restrictions.
6. Only the Wi-Fi option removes the fixed `disable-wifi` overlay from the temporary image. The installer stores the country, hex SSID and derived WPA2 key in the private seed. On every boot, provisioning validates these fields and writes a root-only [supplicant configuration](https://manpages.debian.org/trixie/wpasupplicant/wpa_supplicant.conf.5.en.html) under `/run`. No application, Bluetooth or Ethernet startup step waits for association. The virtual Wi-Fi test uses two kernel simulation radios and an access point in a private namespace, with no host adapter.

The recipe fixes inputs and layout. Filesystem identifiers, build timestamps, signatures and compression can differ across builds. The checksums describe a particular output. Rebuild and retest after changes. Each prepared SD-Card deliberately has its own hash. For an APK rebuild from the source archive, put the bundled noVNC tarball at `.build/novnc.tgz` and use the same toolchain and signing identity. Use a clean build to avoid incremental DEX differences.

## Signed Ethernet updates

The first image build creates a dedicated Ed25519 signing key at `$XDG_STATE_HOME/ms43-pi/signing/update-ed25519.key`, normally under `~/.local/state`. Keep that directory private and make a secure backup outside the repository. The Pi receives the public key in `MS43UP.PY`. A builder without the original key cannot sign updates for those SD-Cards. The SSH host key, Android signing key, Bluetooth pairing code and update key have different roles.

On a clean checkout, build the ARM64 Tuner as above. These commands create and stage the update.

```sh
python3 image/update_release.py
./update-ms43pi.sh 192.0.2.1 --package out/MS43-Pi.ms43
```

Replace the example address with a local address from Android Settings. This produces the same application package as the full kit. The standalone command refuses to create a replacement key. Use the [update procedure](../README.md#update-the-pi-over-ethernet-or-wi-fi) to restart and confirm. Use `python3 tools/update_test.py --kit dist/MS43-Pi-dev` to test the packaged client and signed file in an isolated virtual Pi. The test only connects to a loopback port forwarded to a disposable virtual Ethernet adapter.

The loader verifies the Ed25519 signature before opening the ZIP, checks the Tuner runtime manifest hash and restricts extracted files to the project code. It stages on the writable data partition, preserves the recording reserve and checks the package again on every boot. The provision unit applies it to the RAM overlay before the logger starts. A trial records its boot ID before any new code runs. Confirmation checks the marker, boot ID, logger, login service and wired SSH socket. The previously confirmed package stays available for rollback. An unsuccessful trial reverts on the next boot. The original SquashFS system remains available even if a stored release is corrupted.

Changes to the kernel, operating system, updater, SSH configuration, bundled runtime or official Flasher need a new image or a separately reviewed migration. Full kit assembly compares the loader and build public key to the actual boot partition before packaging.

### Original Ethernet development image

Only the old `77369a2` SD-Card requires a one-time migration for this deployment. `tools/bootstrap_updates.py` checks the original provision service, mount layout, SD-Card identity, exact boot line, voltage sensor and idle state. It defaults to a dry run. The applied migration saves the original boot line in the root-only update directory, verifies the loader and appends a boot hook within the original sector before returning the FAT partition to read-only mode. The hook passes a [systemd boot credential](https://manpages.debian.org/trixie/systemd/systemd.1.en.html) containing a [service drop-in](https://manpages.debian.org/trixie/systemd/systemd-debug-generator.8.en.html) for the existing provision service. The command line contains no signing secret. Normal updates never remount FAT. Test the migration with `python3 tools/update_test.py --legacy /path/to/blank-77369a2.img`. The harness requires the exact unpersonalized image hash.

## Pi 3B+ fault handling

`ms43-board.service` watches this boot's kernel messages. It runs separately from the unprivileged logger. The service records the time of a Pi voltage alarm under `/run/ms43-board` and can lower the CPU ceiling through the kernel's frequency policy. The app combines the monotonic event time with the [kernel voltage alarm](https://docs.kernel.org/hwmon/raspberrypi-hwmon.html). On other boards the helper exits without changing system settings.

Radio recovery requires three recent HCI reset timeouts in 20 seconds, the onboard Broadcom serial device, an unblocked radio and confirmation from BlueZ that the controller is off. Attempts are spaced at least two minutes apart and limited to three per helper run. The service can write only the CPU ceiling and the Broadcom driver bind and unbind controls under sysfs. It cannot reset a USB adapter. Ordinary Bluetooth disconnects leave the controller alone.

## Package the kit

```sh
python3 tools/kit.py
python3 tools/update_kit.py
python3 tools/os_sources.py
python3 tools/os_sources.py --verify
(cd dist && sha256sum -c MS43-Pi-dev.zip.sha256)
(cd dist/MS43-Pi-dev && sha256sum -c SHA256SUMS)
dist/MS43-Pi-dev/install-ms43pi.sh --dry-run --size-mib min --no-flasher
```

Use a clean Git checkout for packaging. The script checks the image layout and blank seed, APK, embedded components and expanded archive. It archives the current commit, the modified Tuner export, pinned noVNC source, OS package list and component notices. It generates `dist/MS43-Pi-dev/`, the matching ZIP and an external SHA-256. Generated files under `.build/`, `out/` and `dist/` stay out of version control. To work from the kit, extract `sources/ms43-pi.tar.gz` for the source tree. Use the named Git revision in `image.json` when you need the original history.

For an existing installation, `python3 tools/update_kit.py` creates `dist/MS43-Pi-Ethernet-<revision>.zip` and its SHA-256 from the extracted full kit. It checks the release inventory, keeps the signed Pi update, APK, update clients, instructions, notices and sources, and leaves out the SD-Card image. The compact bundle preserves the original application revision even if the current checkout contains later documentation. It can be assembled without the private signing key. Always check the hash of the full kit against a trusted copy before repackaging it.

For isolated emulator and bench procedures see [verification](VERIFICATION.md).

## OS source archives

The optional `MS43-Pi-OS-Sources-…` downloads accompany the full image on the same release page. The installer uses only the full kit. To find one source package, open the tab-separated `.tsv` index in a spreadsheet. Search the **Package** column and check **Architecture** and **Version**. Download the ZIP named in **Archive**. Its **Descriptor** path points to the exact Debian source package. Each ZIP can be extracted independently.

Verify the downloads against the accompanying `.sha256` file from a trusted source. With all parts and the index in one folder, run `sha256sum -c MS43-Pi-OS-Sources-*.sha256` there. Inside an extracted ZIP run `sha256sum -c SHA256SUMS`. On Debian with `dpkg-dev` installed, change to the descriptor's directory, then run `dpkg-source -x filename.dsc` using the selected filename. The adjacent files include all original tarballs and distribution patches named by the descriptor. See `debian/control` for dependencies and `debian/rules` for build instructions. A maintainer signature requires its own trusted public key.

### Packaging a release

Allow about 7 GiB of extra working space for this release. The kit builder reads the actual OS package database, checks it against the installed package list, recreates the compatibility runtime from the checked binaries and compares the files and links with the image. It also checks the firmware against the 11 packages in `image/firmware.lock` and copies the original [firmware notices](../notices/THIRD_PARTY.md#firmware-on-the-sd-card). The firmware check downloads about 460 MB the first time, including the distribution archives that supply additional licence texts.

`python3 tools/os_sources.py` uses the full ZIP, its checksum and the exact `image/os-sources.lock` inside the kit's project source. Each pin names a source package, version, URL, byte length and SHA-256 for the `.dsc`. The descriptor authenticates its remaining files by length and SHA-256. The builder keeps all versions of a source together and checks every ZIP against the [GitHub release asset limit](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases). Its output directory in `dist/` contains the source ZIPs, the package index and checksums. Attach all these files to the same release as the kit.

- Use `--kit /path/to/MS43-Pi-dev.zip` to select an archived kit. Keep its matching `.zip.sha256` file alongside it.
- Use `--offline` to build using only `.build/os-sources/pool/`. For a retired version, restore the pinned file from an earlier release or trusted archive under its original filename. The tool always checks the digest.
- Use `--verify` to check a downloaded release with no cache, signing key or network. Put the source assets in a folder named after the index without its `.tsv` extension, next to the full ZIP. This check reads all members, checks the package-to-source mapping and rejects missing, additional or altered files. A second build targeting an existing folder verifies it in place. Move the old folder aside before replacing a kit at the same revision.

### Changing the OS or firmware

For a new base or changed dependencies, build the image and run `python3 tools/source_lock.py` before committing the new pins. It uses gpgv with hash-pinned public keyrings from the image to verify the Debian stable, updates, security and Raspberry Pi release metadata. It checks each compressed source index against the signed SHA-256 and selects exact source versions, including epochs and binary-only rebuilds. `--offline` replays the archived signed indexes in `.build/os-sources/indices/` for historical builds. It permits expired metadata only for that replay. Review the diff before packaging. A missing version never falls back to a newer one.

When firmware changes, check its new distribution terms and notice files. Review each package version in the signed `main/binary-arm64/Packages` indexes, then update `image/firmware.lock` with its exact SHA-256, size and upstream URL. Check the selected alternatives, manufacturer licence texts, boot partition and file inventory in the resulting kit. Keep the original signed repository metadata and source pool with the release backups.
