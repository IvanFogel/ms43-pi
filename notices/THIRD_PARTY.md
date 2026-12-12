# Third-party credits and source map

Thank you to the authors and maintainers below. The [MS43 Pi licence](../LICENSE) covers our original work. Each upstream component keeps its own notices, copyrights and terms. A reference here identifies a dependency, tool or test input. It does not imply endorsement.

## ECU software and data

| Author and source | Use in MS43 Pi | Terms and location |
|---|---|---|
| [raph559 · MS43 Tuner v0.2.0](https://github.com/raph559/MS43_TUNER/tree/6152f7c83fd85b20de7371f29c10a096292617c9) | The actual Tuner UI, map and live data, MS43 decoder and automatic serial connection. We added a standalone recorder and a Pi bridge. | [GPL-3.0-only for upstream’s work](https://github.com/raph559/MS43_TUNER/blob/6152f7c83fd85b20de7371f29c10a096292617c9/NOTICE.md), copyright © 2026 raph559. See [dated modifications](TUNER_CHANGES.md). The build keeps the upstream licence and notice and exports the modified source. |
| [MS4X Dev Team · MS43X001 logging ADX v1.0.0](https://github.com/ms4x-net/MS43X-Custom-Firmware/blob/8782120b1917205728be0935c56f58d87f26e823/MS43X001/definitions/Siemens_MS43_MS43X001_Logging.adx) | The [copy in Tuner](https://github.com/raph559/MS43_TUNER/blob/6152f7c83fd85b20de7371f29c10a096292617c9/definitions/Siemens_MS43_MS43X001_Logging.adx) matches the upstream definition after line-ending normalization. On 12 December 2026 we extracted 96 channel names, identifiers, units, ranges and precision values into `pi/ms43pi/channels.json` with `tools/channels.py`. Android uses the same catalogue. | [MS4X GPL v3 licence](https://github.com/ms4x-net/MS43X-Custom-Firmware/blob/8782120b1917205728be0935c56f58d87f26e823/LICENSE). The modified Tuner source archive includes the original ADX. The three Extended Log definitions with no stated licence are excluded. |
| [raph559 · MS43X001_CUSTOM V10.4](https://github.com/raph559/MS43X001_CUSTOM/tree/9f4f593e051a1f7ce1429203f2ce71dc1026f25b), based on [MS4X custom firmware](https://github.com/ms4x-net/MS43X-Custom-Firmware) | The [byte map table](https://github.com/raph559/MS43X001_CUSTOM/blob/9f4f593e051a1f7ce1429203f2ce71dc1026f25b/overlay/src/live_overlay_v10.asm#L2464-L2589) supplies the base maps for live tuning. The overlay was tested on the spare MS43. | Copyright © 2026 raph559. [GPL-3.0-only](https://github.com/raph559/MS43X001_CUSTOM/blob/9f4f593e051a1f7ce1429203f2ce71dc1026f25b/README.md#license). No ECU binary, XDF or calibration is supplied. |
| [raph559 · MS43_EMULATOR](https://github.com/raph559/MS43_EMULATOR) | Separate offline verification of checksums and simulated drives. | [GPL-3.0-only](https://github.com/raph559/MS43_EMULATOR#license). Used for testing only. |
| [MS4X · MS4X Flasher 1.6.1](https://github.com/ms4x-net/ms4x_flasher/releases/tag/v1.6.1) | Optional official executable. The installer fetches the publisher’s package separately or accepts a local copy. | The publisher’s own terms and [activation](https://activation.ms4x.net/) apply. The reusable kit and repository exclude its executable, package, licence files and activation data. |

The Tuner export keeps its [input data](https://github.com/raph559/MS43_TUNER/blob/6152f7c83fd85b20de7371f29c10a096292617c9/definitions/ms43x001_live_inputs.json) and [map-use rules](https://github.com/raph559/MS43_TUNER/blob/6152f7c83fd85b20de7371f29c10a096292617c9/definitions/ms43x001_map_use.json). It excludes the upstream overlay JSON. The Pi build generates `definitions/ms43pi_overlay.json` from the credited V10.4 excerpt. Both source archives contain `logger/overlay_v10.inc`, `tools/overlay.py` and the [GPL text](../LICENSE). See the [dated changes](TUNER_CHANGES.md#live-overlay-map-source) and [rebuild instructions](../docs/BUILD.md#live-overlay-catalogue).

## Android and desktop viewer

- [The noVNC authors](https://github.com/novnc/noVNC/blob/v1.7.0/AUTHORS) provide [noVNC 1.7.0](https://github.com/novnc/noVNC/tree/v1.7.0). The APK bundles its JavaScript core unchanged under [MPL 2.0 and the stated component terms](https://github.com/novnc/noVNC/blob/v1.7.0/LICENSE.txt). It includes [pako](https://github.com/nodeca/pako) by Vitaly Puzrin and contributors with its MIT notice. The Bluetooth transport and viewer page are our separate files. The [original source archive](https://registry.npmjs.org/@novnc/novnc/-/novnc-1.7.0.tgz) is checked by `tools/assets.py`.
- Google and the Android Open Source Project provide [AndroidX and Jetpack Compose](https://android.googlesource.com/platform/frameworks/support/). JetBrains and contributors provide [Kotlin](https://github.com/JetBrains/kotlin), [coroutines](https://github.com/Kotlin/kotlinx.coroutines) and [annotations](https://github.com/JetBrains/java-annotations). Runtime dependencies also include Google’s [ListenableFuture](https://github.com/google/guava) and [JSpecify annotations](https://github.com/jspecify/jspecify). These use [Apache 2.0](Apache-2.0.txt).
- QR scanning uses [ZXing 3.5.3](https://github.com/zxing/zxing/tree/zxing-3.5.3) and [JourneyApps’ ZXing Android Embedded 4.3.0](https://github.com/journeyapps/zxing-android-embedded/tree/v4.3.0), including work by Ralf Kistner and contributors. See [Apache 2.0](Apache-2.0.txt) and the [ZXing notice](ZXing-NOTICE.txt).
- The [Gradle wrapper 8.11.1](https://github.com/gradle/gradle/tree/v8.11.1/gradle/wrapper) and generated launch scripts are from the Gradle project. See [Apache 2.0](Apache-2.0.txt), [Gradle notice](Gradle-NOTICE.txt) and [published checksums](https://gradle.org/release-checksums/). Android build and test dependencies are listed in `android/app/build.gradle.kts`.

## Tuner runtime and fonts

The two NuGet lock files in `logger/` record the exact resolved dependencies. The Pi integration uses [Microsoft .NET 10](https://github.com/dotnet/runtime), including System.IO.Ports. The .NET Foundation and contributors supply the MIT runtime and third-party notices. The published ARM64 build also uses the following components.

| Work | Source and attribution | Terms |
|---|---|---|
| Avalonia 11.3.12 | [AvaloniaUI and contributors](https://github.com/AvaloniaUI/Avalonia/tree/37fbd9655cc581ff5b1c6b1fb1be4e3118c889d0) | [MIT](Avalonia-MIT.txt) |
| Inter typeface | [Rasmus Andersson and the Inter Project Authors](https://github.com/rsms/inter) via Avalonia.Fonts.Inter | [SIL OFL 1.1](Inter-OFL.txt) |
| MicroCom.Runtime 0.11.0 | [Nikita Tsukanov](https://github.com/kekekeks/MicroCom) | [MIT](MicroCom-MIT.txt) |
| Tmds.DBus.Protocol 0.21.3 | [Tom Deseyn, Alp Toker and contributors](https://github.com/tmds/Tmds.DBus/tree/8cb04f66c330b64244e996ff68f685f27f7381a0) | [MIT](Tmds.DBus-MIT.txt) |
| SkiaSharp 2.88.9 and HarfBuzzSharp 8.3.1.1 | [SkiaSharp contributors](https://github.com/mono/SkiaSharp), [Skia](https://skia.org/) and [HarfBuzz](https://github.com/harfbuzz/harfbuzz) | MIT bindings. See the native package notices for their own terms. |

## Installer and operating system

- The installer includes [Project Nayuki’s QR Code generator 1.8.0](https://github.com/nayuki/QR-Code-generator/blob/v1.8.0/python/qrcodegen.py). Only trailing whitespace was removed. Its MIT notice is retained in `installer/qrcodegen.py`.
- The operator installs [Raspberry Pi Imager](https://github.com/raspberrypi/rpi-imager) separately. The base image comes from [Raspberry Pi OS Lite](https://www.raspberrypi.com/software/operating-systems/) and [Debian](https://www.debian.org/). The image includes the [Linux kernel](https://github.com/raspberrypi/linux) and [Raspberry Pi firmware](https://github.com/raspberrypi/firmware).
- The Pi uses [Python](https://www.python.org/), [cryptography](https://github.com/pyca/cryptography), [BlueZ](https://github.com/bluez/bluez), [D-Bus](https://www.freedesktop.org/wiki/Software/dbus/), [systemd](https://systemd.io/), [OpenSSH](https://www.openssh.com/), [wpa_supplicant](https://w1.fi/wpa_supplicant/), [TigerVNC](https://tigervnc.org/), [Openbox](https://openbox.org/), [QEMU](https://www.qemu.org/), [Pillow](https://python-pillow.org/), [Python Xlib](https://github.com/python-xlib/python-xlib), [xdotool](https://github.com/jordansissel/xdotool) and [Tesseract OCR](https://github.com/tesseract-ocr/tesseract). Each package keeps its own licence. The emulator for the official Flasher is confined to that application.

## Firmware on the SD-Card

The full kit retains the device manufacturers' terms in `notices/firmware/`. Read the applicable files before downloading or using the firmware. These components have separate licences. Keep the original binary files, notices, attribution and disclaimers together. Use firmware only with the hardware specified in its licence. No manufacturer endorses this project.

| Component | Origin and conditions | Files in the full kit under `notices/firmware/` |
|---|---|---|
| Raspberry Pi boot and EEPROM | [Broadcom and Raspberry Pi boot files](https://github.com/raspberrypi/firmware/blob/master/boot/LICENCE.broadcom) and [EEPROM project](https://github.com/raspberrypi/rpi-eeprom/blob/master/LICENSE). Redistribute the firmware binaries unchanged for Raspberry Pi use, with the original notices and disclaimers. The tools have their own terms. | `LICENCE.broadcom.txt`, `raspi-firmware.txt`, `rpi-eeprom.txt` |
| Keyboard firmware and tools | [Raspberry Pi keyboard package](https://archive.raspberrypi.com/debian/pool/main/r/rpi-keyboard-fw-update/). Retain the BSD three-clause notice and disclaimer. | `keyboard-LICENSE.txt`, `rpi-keyboard-fw-update.txt` |
| Bluetooth | [BlueZ firmware packaged for Raspberry Pi](https://github.com/RPi-Distro/bluez-firmware). Keep the Broadcom files with BlueZ. Cypress and Synaptics binary terms limit use to the respective chips. | `bluez-firmware.txt` |
| Wi-Fi, Bluetooth and network adapters | [Linux firmware](https://gitlab.com/kernel-firmware/linux-firmware) and [Raspberry Pi packaging](https://github.com/RPi-Distro/firmware-nonfree). Broadcom, Cypress, Synaptics, Marvell, NXP, MediaTek, Qualcomm, Realtek and other contributors set file-specific conditions. Retain the chipset restrictions, binary-only terms and accompanying notices where applicable. | `firmware-*.txt`, `WHENCE.txt`, `LICENCE.*`, `LICENSE.qcom.txt`, `LICENSE.qcom-2.txt` and the notices in `ath10k/`, `ath11k/`, `ath12k/`, `qca/` and `qcom/` |
| Audio topology and wireless rules | [ALSA topology](https://github.com/alsa-project/alsa-topology-conf) and [wireless-regdb](https://git.kernel.org/pub/scm/linux/kernel/git/wens/wireless-regdb.git/). Keep their package notices and the signed regulatory data. | `alsa-topology-conf.txt`, `wireless-regdb.txt` |

Use `firmware-files.tsv` to look up an installed path, package, SHA-256 or link target. Original notices are copied as text files for easy access. The `.notice` file for QCN9074 is named `upstream.notice.txt` in the kit. The distribution's source archives may also contain firmware for other hardware. Binary-only components remain subject to the supplied vendor terms. No proprietary firmware source is claimed or relicensed.

## Where to find the sources

- The Git checkout contains the integration source, build scripts and lock files. See [Building MS43 Pi](../docs/BUILD.md) and [verification](../docs/VERIFICATION.md).
- Built kits include `sources/ms43-pi.tar.gz`, `sources/ms43-tuner-pi.tar.gz`, `sources/novnc-1.7.0.tgz` and notices under `notices/ms43-tuner/`, `notices/novnc/` and `notices/nuget/`.
- Full image kits include `notices/os-packages.tsv`, `notices/os-sources.tsv` and `notices/os-copyright.tar.gz`. The SD-Card retains the terms in `/usr/share/doc`, `/usr/share/common-licenses` and `/opt/ms43-compat/amd64/usr/share/doc`.
- Each image release supplies [separate OS source ZIPs and a searchable index](../docs/BUILD.md#os-source-archives) alongside the kit. They include the matching distribution sources, build rules and patches from [Debian](https://deb.debian.org/debian/), [Debian Security](https://deb.debian.org/debian-security/) and the [Raspberry Pi archive](https://archive.raspberrypi.com/debian/). The [Debian snapshot archive](https://snapshot.debian.org/) also preserves historical files.

[Raspberry Pi is a trademark of Raspberry Pi Ltd](https://www.raspberrypi.com/trademark-rules/). BMW, Siemens, TunerPro, MS4X, Android and the other names are used for identification. Their owners retain their respective rights. This is an independent project.
