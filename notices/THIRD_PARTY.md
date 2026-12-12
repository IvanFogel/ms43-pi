# Software and data notices

This is a private integration and verification kit. It includes upstream software under separate terms. The source checkout contains the build recipes. The following archives and inventories refer to the assembled kit.

## Tuner and data definitions

[MS43 Tuner](https://github.com/raph559/MS43_TUNER/tree/6152f7c83fd85b20de7371f29c10a096292617c9), copyright 2026 raph559, is licensed under GPL-3.0-only for the project's own work. The upstream licence and notice are in `notices/ms43-tuner/`. The integration adds a standalone logging entry point, a sample bridge and workspace selection, uses a monotonic timeout and limits the build to MS43X001. The modifications to Tuner in this kit are provided under GPL-3.0-only. See `sources/ms43-tuner-pi.tar.gz` for the modified source and `sources/ms43-pi.tar.gz` for integration code and build scripts.

The single MS43X001 ADX definition is from the [MS4X Dev Team](https://github.com/ms4x-net/MS43X-Custom-Firmware) via Tuner. The upstream notice identifies it as GPL-3.0. The logger and Android channel catalogue use this definition. The three other ADX files mentioned in the upstream notice are excluded. This kit contains no ECU firmware, live overlay firmware or personal calibration.

The ARM64 build uses the self-contained .NET runtime, Avalonia and other packages identified by the two NuGet lock files. See `notices/nuget/` for the .NET licence, third-party notices and available package notices, and the original Tuner notice for dependency attributions.

## Android companion and installer

- [noVNC 1.7.0](https://github.com/novnc/noVNC/tree/v1.7.0) is bundled locally with its source modules, pako and upstream notices. See `notices/novnc/` and the unmodified `sources/novnc-1.7.0.tgz` for authors, MPL-2.0 and component licences. The project's viewer and native transport are separate files in the Android source.
- [AndroidX and Jetpack Compose](https://github.com/androidx/androidx), [Kotlin](https://github.com/JetBrains/kotlin), [kotlinx.coroutines](https://github.com/Kotlin/kotlinx.coroutines), [ZXing](https://github.com/zxing/zxing), [ZXing Android Embedded](https://github.com/journeyapps/zxing-android-embedded) and the [Gradle wrapper](https://github.com/gradle/gradle/tree/v8.11.1) use the Apache License 2.0. See `notices/Apache-2.0.txt` and the dependency declarations in `android/`.
- [QR Code generator library](https://www.nayuki.io/page/qr-code-generator-library) by Project Nayuki, version 1.8.0, is included under the MIT licence with the original notice in `installer/qrcodegen.py`.

## Operating system

The card is based on [Raspberry Pi OS Lite](https://www.raspberrypi.com/software/operating-systems/) and [Debian](https://www.debian.org/). It includes BlueZ, TigerVNC, Openbox, QEMU user-mode emulation, Tesseract and their dependencies. Copyright and licence information is retained in the image under `/usr/share/doc`, `/usr/share/common-licenses` and `/opt/ms43-compat/amd64/usr/share/doc`. The kit includes a copy of the regular notice files in `notices/os-copyright.tar.gz` and the package inventory in `notices/os-packages.tsv`. Additional compatibility packages and hashes are in `image/compat.lock`. Package sources can be located in the [Debian source archive](https://sources.debian.org/), [Debian snapshots](https://snapshot.debian.org/) and [Raspberry Pi archive](https://archive.raspberrypi.com/debian/).

## Separately acquired software

[Raspberry Pi Imager](https://github.com/raspberrypi/rpi-imager) is installed by the operator. [MS4X Flasher 1.6.1](https://github.com/ms4x-net/ms4x_flasher/releases/tag/v1.6.1) is acquired separately during preparation if selected. The reusable kit excludes the Flasher installer, executable and licence files. Its own terms and official activation process apply. Keep personalized cards and backups private. Review all source and redistribution obligations before any external release.

BMW, Siemens, TunerPro, MS4X, Raspberry Pi, Android and other names belong to their respective owners. Use of a name describes compatibility and implies no endorsement.
