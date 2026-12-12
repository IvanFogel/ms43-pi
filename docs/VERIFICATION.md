# Bench verification

This is a development build. The checks below separate emulation from physical observations. No firmware or calibration was written to an ECU. Do not treat a simulated result as clearance to flash or to run an engine.

## Results on 12 December 2026

| Area | Evidence | Remaining test |
| --- | --- | --- |
| Image and sizes | The Pi kernel booted in QEMU using the 3B+ device tree. The 1,604 MiB image has a 512 MiB FAT boot partition, an 828 MiB SquashFS system, 256 MiB data and an 8 MiB start gap. A 1,792 MiB fixed layout yielded 444 MiB data. Automatic expansion on an 8 GiB virtual card yielded 6,844 MiB. | Actual Pi 3B+ boot, power and SD timing. |
| Persistence | Reboot retained the per-card identity, test bond and Flasher data, lost the test file written to the RAM overlay, and returned the expected partition sizes. The unprivileged service synchronized the emulated clock. Both shutdown cycles reached unmount and power-off. | Repeat on a physical card. |
| Linux installer | Imager 2.0.12 on clean Debian 13 in a VM wrote and verified a 1,792 MiB personalized image to a virtual removable USB disk. An independent comparison checked all 1,879,048,192 bytes. The installer excluded a write-protected card in a physical reader. Once unlocked, the physical card received the SSH-enabled 1,604 MiB automatic layout with Flasher. Imager verified the write and a separate uncached read matched all 1,681,915,904 image bytes. | Repeat the complete installation on a clean physical Linux host. |
| Wired maintenance | Two boots of a disposable Pi image with emulated Ethernet passed DHCP, host key pinning, password login and a password change through `passwd`. The new password, home file and Ed25519 host key persisted across the reboot. There was no default route. | Check the onboard port, DHCP address and host fingerprint against the physical Pi's authenticated Bluetooth status. |
| Windows installer | PowerShell parsed both scripts and produced the expected disk inventory with fixture Storage and CIM cmdlets. The launcher used Windows x64 Python 3.13.12 under Wine. A Windows fixture checked the target, command arguments, full 1,792 MiB file and SHA-256 without opening any disk. The minimum-size dry run also passed. | Clean Windows installation, real Storage cmdlets and Imager verification. |
| Android and offline link | The signed APK installed in an Android 15 emulator. With Wi-Fi and data disabled, it paired through Bluetooth Classic with camera denied and the manual code. It automatically reconnected after the virtual Pi power cycle. No Android INTERNET permission and no IP listeners on the virtual Pi without Ethernet. | A physical phone, the Pi's onboard Bluetooth and radio range. |
| Logging | The actual Tuner decoder and a simulated USB serial adapter supplied 96 MS43X001 channels. With Bluetooth disabled and the entire Android emulator suspended for 95 seconds, the same CSV gained 835 rows. The phone then resumed and reconnected. | Long recording on a compatible MS43X001 ECU with the phone powered off. |
| Transfers | The active CSV download contained 1,593 samples plus the header, 100 columns and 489,268 bytes. The saved document and the matching Pi snapshot had SHA-256 `6f07c088998172285e820f823bd391307fe4ede6a99cbf26671e45f485bf07b0`. Synthetic 64 KiB and 512 KiB BINs and an XDF were uploaded, removed from the Android downloads folder and downloaded again through the signed APK. All three SHA-256 values matched. | Repeat with an actual phone and the intended document provider. |
| Tuning and Flashing | The ARM64 Tuner and the official MS4X Flasher desktop were used over the emulated Bluetooth link. Viewer reconnection left the desktop running. USB handover finished the active CSV before Flasher opened. Closing it restarted the standalone logger in a new CSV. | Physical 3B+ startup time, interactive latency, memory and adapter recovery. |
| Activation | The app obtained the hardware ID from the official activation prompt. The official picker accepted a deliberately invalid test file for import. It stayed unverified after a reboot. Identify and Check showed **Licence rejected**. A separate local PC test exercised a valid existing licence and read controls. | Generate a genuine licence for the physical Pi using its own hardware ID and verify acceptance across another reboot. |
| Physical adapter | The publisher's Flasher 1.6.1 on the workstation identified a spare bench MS43. Two independent 65,536-byte partial reads matched byte for byte. The target identified as 430069 and the MS43X001 logger received no valid sample. The reads and licence stay outside the kit. | Repeat read-only identification and a calibration read through the Pi. A stock 430069 response does not test the MS43X001 logger. |

A test run with multithreaded CPU emulation stopped in early Linux startup, before the appliance service started. An identical retry passed. The boot harness now uses single-threaded TCG for its four virtual cores. All six repeat boots passed across the three size settings. The interactive test keeps the normal QEMU CPU configuration. Timing and stability on real hardware remain unverified.

## Reproduce the checks

See [build instructions](BUILD.md) for the unit, decoder, APK and boot commands. The tests inject a disposable boot script into a copy of the blank image. QEMU's raspi3b model lacks the onboard Bluetooth controller and watchdog. The harness disables those nodes only in its test device tree. The distributed boot files are unchanged.

The host suite covers installer paths, rejection of a personalized base card and a mismatch at the very last written byte. Six Android unit tests passed. Three clean Android builds using the same development signing key produced identical APKs. Android lint reported no errors. Its storage advisory concerns reclaimable cache space. The transfer code conservatively checks current free space without requesting eviction of other caches.

### Linux imaging

Use a Linux host with KVM, qemu-system-x86_64, qemu-img, xorriso and mkfs.ext4. Use the [Debian 13 generic amd64 cloud disk](https://cloud.debian.org/images/cloud/trixie/) and the Linux x86-64 CLI AppImage from [Imager 2.0.12](https://github.com/raspberrypi/rpi-imager/releases/tag/v2.0.12). The harness requires the exact SHA-256 values in `tools/linux_test.py` and an executable AppImage. A rotating cloud image can have a different hash. Verify the archive before changing an input. Run after building the kit.

```sh
python3 tools/linux_test.py --debian /path/to/debian-13-generic-amd64.qcow2 --imager /path/to/imager.AppImage
```

Add `--flasher-deb /path/to/ms4x-flasher_1.6.1_amd64.deb` to test offline Flasher preparation. The VM uses a fresh overlay, an isolated virtual hub and a regular-file USB fixture. The guest checks its hypervisor, machine product, disk capacity and fixture serial before confirming erasure. No USB device or host disk is forwarded.

### Wired maintenance login

Run `python3 tools/ssh_test.py` on Linux with OpenSSH, mtools and QEMU. Supply the initial build password at the private prompt. The harness boots a temporary copy with a restricted emulated Ethernet adapter. Only a loopback port reaches the guest. The guest checks its DHCP address, absence of a default route and the public-key fingerprint returned by the Bluetooth status handler. The client pins the console-provided host key before the first login. It runs `passwd` through a terminal and checks the new password, home directory and host key again after a reboot. The password change affects only this temporary card.

The separate boot test omits the Ethernet device. It checks that the maintenance service preserves per-card keys and that no network ports are open in that configuration.

### Bluetooth integration

Use a disposable Android 15 emulator with Bluetooth emulation and a dedicated ADB instance. The local emulator's [netsim HCI endpoint](https://google.github.io/bumble/transports/android_emulator.html) should be listed in `$XDG_RUNTIME_DIR/netsim.ini`. Turn off Wi-Fi and mobile data on that emulator, install the signed APK and run this command on a private terminal.

```sh
python3 tools/link_test.py --size-mib 1792 --flasher-deb /path/to/ms4x-flasher_1.6.1_amd64.deb --show-code
```

The test bridges only the simulated radio to BlueZ. A separate synthetic serial fixture supplies MS43X001 responses. No physical adapter is accessible to the guest. The log shows CSV counts, active sessions, bond counts and desktop state. Use the temporary name and code to pair. Check Dashboard, download a CSV, upload synthetic BIN/XDF files, open Tuner, interrupt Bluetooth and resume the same desktop. Close the program in its desktop. For activation testing, use a throwaway invalid fixture. Do not reuse a licence from another machine.

Use Settings to shut down the Pi. The test starts the same virtual card again and keeps the simulated Bluetooth controller. Confirm automatic reconnection and retention of the imported state. Reopen Flasher, identify the simulated unit and check that the invalid licence cannot lead to Activated. Shut down the Pi again to end the test. The test card and code are discarded.

### Optional camera check

The scanner was tested separately with the camera denied, with an image-file camera and after revoking the grant. Manual entry and QR scanning both authenticated with no Android default network. On Android 15 the camera operation ended when the scanner returned to Settings. The dashboard reconnected with CAMERA revoked.

To repeat with Android Emulator 37.3.10, use an isolated runtime directory and ADB server shared between two terminals. Use a disposable API 35 AVD with a 90-degree rear camera, no front camera and ADB on PATH. Start the following command first. It converts the actual terminal QR into a temporary test frame using ImageMagick and waits up to five minutes for the named emulator.

```sh
python3 tools/link_test.py --cycles 1 --camera-fixture emulator-5580 --size-mib min
```

In the other terminal, start the AVD with `-port 5580 -no-snapshot` and the printed `-camera-back imagefile:…` option. Install the APK and pair in Android Bluetooth settings. Use **Scan pairing QR**, allow camera access on the emulator, check the matched Bluetooth name and connect. No webcam is used. Revoke CAMERA and reopen the dashboard. Use Settings to shut down the test Pi before stopping the AVD.

## Physical acceptance before release

1. Use dedicated test media. To retain an existing installation, back up the entire original device, verify length and hashes against a fresh read and the decoded backup, and retain the image outside the source tree. A partial backup cannot restore an entire card.
2. On both clean Windows and Linux hosts, confirm protected disks stay absent, cancellation leaves the fixture unchanged, and Imager verifies a separate test card. Compare the written content and check the printed QR and manual code agree.
3. On the 3B+, confirm first boot without internet, data size, pairing, reboot, clock sync, standalone logging, low storage handling and CSV hashes. Check recovery after a phone shutdown and after USB removal between sessions.
4. Measure Tuner and Flasher responsiveness, try the genuine Pi activation flow and confirm its persisted result. On a powered bench unit, limit the ECU check to identification and a read. No flashing is required.
