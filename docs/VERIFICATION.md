# Bench verification

This is a development build. Standard verification ends with read-only checks. The [separate programming test](#authorized-spare-ecu-test) used one spare MS43 on a bench. No engine ran. These results establish communication and data integrity only.

## Android Flasher view dev.10 · 16 December 2026

The signed dev.10 APK retained the dev.9 pairing on an Android 15 emulator and resumed Flasher on a virtual Pi over simulated Bluetooth. The signing certificate and permissions matched dev.9. On a 1080 × 2400 display the centred window grew from 526 to 789 pixels wide in portrait. **Fit** restored the full desktop and **Focus** enlarged the window again.

The test covered rotation, the keyboard toolbar, manual zoom and pan, and opening the Flasher menu by touch. Closing the window returned the simulated adapter to the logger, which opened a new CSV. This test used no physical phone or ECU.

## Android viewer dev.9 · 16 December 2026

The viewer in dev.8 waited for an optional H.264 decoder check before connecting to the Pi. With a simulated decoder that never finished, the packaged page in Chromium gave no response to the RFB greeting. The dev.9 page answered the same greeting while the decoder was still pending. The [noVNC backport](../notices/THIRD_PARTY.md#android-and-desktop-viewer) also handles a rejected check. Run `node --test tests/viewer_startup.mjs` after building the APK to exercise the generated module.

Android 15 on an emulator accepted the signed dev.9 APK over dev.8. The signing certificate and permissions matched. The app retained the saved pairing and displayed the existing MS4X Flasher window on a virtual ARM Pi over simulated Bluetooth. This check covered the viewer only. It used no physical ECU or phone.

## Firmware 0.5 and Android Maps · 16 December 2026

The [firmware v0.5.0 release](https://github.com/raph559/MS43X001_CUSTOM/releases/tag/v0.5.0) builds firmware 0.5 with three slots by default. Tuner uses the H4SW marker to distinguish it from single-map firmware 0.4. Both use overlay 11.1. The checks below use simulated ECU responses or emulated firmware. They provide no engine or vehicle validation. The physical ECU results further down this page are for earlier software.

| Check | Result |
|---|---|
| Catalogue and logger | The host tests matched the assembled table digests for 10.4, 10.5, 11.0 and 11.1. The new layout has 183 catalogue entries and a 1,264-byte live pool. The separate 96-channel logging definition is unchanged. |
| Native Tuner | The desktop opened both three-slot BIN/XDF pairs and navigated all six workspaces. The packaged decoder matched all 42 switchable definitions in each extra slot. No calibration or XDF is included. |
| Tuner live data | For each simulated slot, Tuner identified firmware 0.5, matched 183 entries and reported 1,264 bytes free. The virtual ECU supplies synthetic calibration bytes and an idle watch record. Its 88-byte reply carries the same channels as the logger's 77-byte reply. |
| Physical Pi 3B+ | The packaged ARM64 logger and supervisor ran from temporary storage with a private device namespace. They recorded synthetic samples, checked slot selection and readback and recovered after simulated power loss and USB replug. No physical cable or ECU was involved in this check. |
| Installation | A clean Debian 13 VM ran Raspberry Pi Imager offline and verified all 1,879,048,192 bytes on virtual USB media. The minimum layout passed two virtual Pi boots with Wi-Fi and SSH. The Ethernet updater passed five virtual boots including unconfirmed rollback, confirmation and cancellation of a staged rollback. |
| Map switching | A pseudo-terminal connected the actual Pi logger code to a local [MS43 Emulator](https://github.com/raph559/MS43_EMULATOR/tree/aa4736dbe86b5334662fe4f966905f082df6fb49) harness. It supplied synthetic sensor samples and read emulated memory. The assembled firmware ran the steering and selector routines. The logger followed 1 → 2 → 3 → 1 on wheel firmware and verified the same sequence through the isolated bench selector. |
| Refusals | Synthetic tests covered pedal and wheel modes, mismatched markers, corrupt slot words and catalogue data, expired or reused confirmations, changed slots, reconnects, voltage alarms, movement, nonzero RPM, live edits, desktop ownership, refused requests and conflicting readback. A failed selection was never retried automatically. |
| Signed APK | Android 15 accepted dev.8 over dev.7. Signing certificate and permissions matched. On a virtual Pi over emulated Bluetooth Classic, the app cancelled a change, then selected 2, 3 and 1 while the same log grew. Disconnecting Bluetooth during a confirmation cleared the slot and the dialog. Reconnection showed the original slot without sending the pending request. |
| Serial timing | In six host trials on an immediate-response pseudo-terminal, four checks expired before [the block read change](https://github.com/raph559/MS43_TUNER/pull/11). With the change, all six completed in 159–165 ms on the v0.5.0 build. This measures a simulated transaction, including selection and readback. Actual cable latency is unmeasured. |

On Linux, Tuner v0.5.0 had seven repeatable failures with and without the serial change. Six expected Windows path formatting and one checked the performance view at 1024 × 680. Both new serial tests passed. Another mobile test intermittently failed when the simulated serial port recorded a frame during an assertion. It reproduced on unmodified v0.5.0 and with the serial change. With the [separate test fixture fix](https://github.com/raph559/MS43_TUNER/pull/12), all 124 mobile tests passed and the individual test passed five consecutive runs. The combined suite passed 1,411 tests, skipped 178 and had the same seven failures. These checks used a CRLF checkout of the upstream definition. The Pi application omits that file.

## Results on 12 December 2026

| Area | Evidence | Remaining test |
| --- | --- | --- |
| Image and sizes | The Pi kernel booted in QEMU using the 3B+ device tree. The 1,604 MiB image has a 512 MiB FAT boot partition, an 828 MiB SquashFS system, 256 MiB data and an 8 MiB start gap. A 1,792 MiB fixed layout yielded 444 MiB data. Automatic expansion on an 8 GiB virtual SD-Card yielded 6,844 MiB. | More physical SD-Cards and repeated cold starts. |
| Persistence | Reboot retained the per-installation identity, test bond and Flasher data, lost the test file written to the RAM overlay, and returned the expected partition sizes. The unprivileged service synchronized the emulated clock. Both shutdown cycles reached unmount and power-off. The physical board retained a valid licence and two Bluetooth bonds through two restarts. | Test additional SD-Cards and hardware. |
| Linux installer | Imager 2.0.12 on clean Debian 13 in a VM wrote and verified a 1,792 MiB personalized image to a virtual removable USB disk. An independent comparison checked the complete image (about 1,879 MB). The installer excluded a write-protected SD-Card in a physical reader. Once unlocked, the physical SD-Card received the SSH-enabled 1,604 MiB automatic layout with Flasher. Imager verified the write and a separate uncached read matched the complete image (about 1,682 MB). | Repeat the complete installation on a clean physical Linux host. |
| Wired maintenance | Two boots of a disposable Pi image with emulated Ethernet passed DHCP, host key pinning, password login and a password change through `passwd`. The new password, home file and Ed25519 host key persisted across the reboot. There was no default route. | Additional hardware and LANs. |
| Windows installer | Clean offline Windows 11 25H2 VMs ran Windows PowerShell, Storage and CIM cmdlets, Python 3.13.12 and Imager 2.0.12. The script offered only the removable 4 GiB test drive. Independent readback matched both 1,792 MiB layouts (about 1,879 MB), with and without Wi-Fi. | Test a physical SD-Card reader on Windows. |
| Android and offline link | The signed APK installed in an Android 15 emulator. With Wi-Fi and data disabled, it paired through Bluetooth Classic with camera denied and the manual code. It automatically reconnected after the virtual Pi power cycle. No Android INTERNET permission and no IP listeners on the virtual Pi without Ethernet. | In-car radio range and reconnection on a physical phone. |
| Logging | With Bluetooth disabled and the Android emulator suspended for 95 seconds the simulated adapter supplied 835 more rows. The app reconnected. The physical MS43X001 spare supplied 1,563 complete samples across standalone logging, Tuner and return to standalone logging. | A longer run with the physical phone powered off and repeated ECU starts. |
| Transfers | The active CSV download contained 1,593 samples plus the header, 100 columns and 489,268 bytes. The saved document and the matching Pi snapshot had SHA-256 `6f07c088998172285e820f823bd391307fe4ede6a99cbf26671e45f485bf07b0`. Synthetic 64 KiB and 512 KiB BINs and an XDF were uploaded, removed from the Android downloads folder and downloaded again through the signed APK. All three SHA-256 values matched. | Repeat with an actual phone and the intended document provider. |
| Tuning and Flashing | The ARM64 Tuner and the official MS4X Flasher desktop were used over the emulated Bluetooth link. Viewer reconnection left the desktop running. USB handover finished the active CSV before Flasher opened. Closing it restarted the standalone logger in a new CSV. | Interactive latency and reconnection on a real phone. |
| Generated overlay catalogue | All four fields matched for each of the 124 [V10.4 base maps](BUILD.md#live-overlay-catalogue). The previous build (`f8af381`) and the generated build returned identical serialised lists of all 143 entries on x64 and emulated ARM64. | The generated build has not been run on the physical Pi or MS43. |
| Activation | The app obtained the hardware ID from the official activation prompt. A deliberately invalid test import stayed unverified after a reboot. Identify and Check showed **Licence rejected**. The official client accepted a genuine licence on the physical Pi. The licence files, activation record and authenticated status survived both restarts. | Repeat with a second board and its own licence. |
| Physical adapter | Flasher 1.6.1 on the workstation and Pi read the same 65,536-byte calibration from the spare. The stock 430069 software supplied no MS43X001 samples. The same cable worked with the spare after the separate V10.4 programming test, including live overlay detection. | Test additional adapters and a physical USB replug between sessions. |

A test run with multithreaded CPU emulation stopped in early Linux startup, before the appliance service started. An identical retry passed. The boot harness now uses single-threaded TCG for its four virtual cores. All six repeat boots passed across the three size settings. The interactive test keeps the normal QEMU CPU configuration. The physical results below cover a single 3B+.

Virtual SD-Cards matching the reader sizes of approximately 7,948 MB and 125,829 MB each passed two boots with automatic sizing and two with an explicit size filling the SD-Card. Data partitions measured 6,232 MiB and 118,652 MiB respectively.

## Physical Pi 3B+ bench results

The SSH-enabled base image at `77369a2` booted on a Model B Plus Rev 1.3. We tested the subsequent power, radio and SSH session changes in the board's RAM overlay. The development kit incorporates those changes in the read-only system. The initial read-only tests used a real FTDI cable and stock 430069 bench ECU.

- **Storage and login** — The physical SD-Card reported 125,829 MB. Its data partition expanded to 124,416 MB. The OS used a read-only SquashFS lower layer and the boot partition was read-only. The Pi received a wired DHCP address with no default route. A workstation paired over Bluetooth, authenticated with the SD-Card secret and synchronised the clock. The SSH public key matched the Bluetooth fingerprint and the installed machine identity matched the prepared SD-Card.
- **Android** — The signed APK ran on a disposable Android 15 emulator with mobile data and Wi-Fi off. A local test radio connected the emulator to the workstation's Bluetooth Classic connection to the physical Pi. The two links used separate secrets. The app displayed the actual Pi's adapter, capacity, wired SSH address, fingerprint, last voltage alarm and CPU limit. This setup includes an extra radio bridge and does not measure phone-only latency.
- **Voltage** — The Pi initially reported `0x50005` through [vcgencmd](https://www.raspberrypi.com/documentation/computers/os.html#get_throttled). In 26-second logger trials with half-second sampling, the alarm was asserted in 28 and 32 of 52 samples at the 1.4 GHz ceiling, four of 52 in both 900 MHz trials and zero of 52 at 600 MHz. These counts describe the kernel alarm, not independent voltage measurements. At 900 MHz we subsequently ran both desktops and the recording test for over 20 minutes without a new kernel voltage alarm. The board helper automatically lowered a 1 GHz test ceiling to 900 MHz using this boot's alarms. Vehicle power quality remains untested.
- **Tuning** — At 900 MHz the first Tuner window appeared about 39 seconds after the request. All six workspaces rendered. After a controller fault, the same desktop resumed on Compare. The next five tab selections produced a visible screen change in 0.55 to 2.05 seconds including ADB input and screen capture. Closing the program returned the adapter to the logger.
- **Radio recovery** — The first fault produced a hardware error and repeated reset timeouts. A manual rebind of the onboard Bluetooth UART recovered the connection. In a separate controlled check we powered off the Pi radio and replayed three recorded timeout messages into the recovery code. Android reconnected in about three seconds. The logger supervisor PID stayed the same and pairing closed again. A spontaneous recurrence of the original fault is still needed to test unattended recovery end to end.
- **Flasher** — The official program mapped its window about 26 seconds after executable startup. Its Identify action returned the activation prompt. The APK displayed the exact hardware ID from the official client and retained the awaiting-activation state. The ID stays outside the kit. Closing the program returned USB to the logger. The subsequent licensed check is recorded below.
- **Files** — Synthetic 64 KiB and 512 KiB BINs and an XDF uploaded from Android matched the Pi's SHA-256 values. After deleting the emulator inputs we downloaded all three through the Android picker. All hashes matched. The 512 KiB download took about 11.5 seconds.
- **Offline recording** — The real 430069 unit supplied no valid MS43X001 samples at any tested CPU limit. Separately, with the emulator app stopped and its Bluetooth off, a private pseudo-terminal on the physical Pi supplied synthetic MS43X001 responses to the installed ARM logger. The test process could not see USB devices. The CSV had 524 data rows, 100 columns and 100,780 ms of elapsed time. The 160,922-byte file downloaded through the app matched SHA-256 `139e99af51e7116c494d132d3630a949347ef6612ce1e464ab03458a696a2a9d`. The test files were removed from the Pi.

### Headless pairing and the licensed Pi read

A physical Android phone paired with the headless board and opened Flasher over Bluetooth. The pairing window closed after authentication. The official application imported a genuine hardware-specific licence and recognized it on a fresh application launch. The app protocol reported activation. The first Ethernet deployment predated the licence. The second tested its persistence.

The first licensed Flasher session stalled while opening the serial connection. A fresh session identified software 430069 and successfully read the calibration. The 65,536 bytes saved to Reads matched both independent workstation backups. A subsequent download over the authenticated Bluetooth protocol matched all three byte for byte. The downloads, hardware ID and licence remain outside this project. Another connection attempt stalled before the full read. The follow-up tests below isolated a repeatable stall.

### Recovery on the bench

The D-CAN USB interface stayed enumerated when power to both the adapter's OBD side and the spare was cycled. Once communication resumed, Flasher identified 430069 and saved two matching 524,288-byte OBD reads. Their calibration matched the earlier 65,536-byte reads. These files stay outside the repository. The [publisher's OBD documentation](https://www.ms4x.net/index.php?title=How_to_connect) explains which protected bytes the interface omits.

The same Flasher process later stalled on its menu. An isolated test on the 3B+ reproduced the stall after six open/close cycles with no physical serial devices visible. Its Linux pending signal count reached 2,687 of 2,687. Limiting the interpreter to one pending signal via `prlimit` let the same test complete 80 cycles. Both runs had background garbage collection disabled. The packaged launcher leaves garbage collection at its default and completed another 32 cycles with no adapter, then 18 after three attempts to identify an unresponsive pseudo-terminal. The limit applies only to the official executable and leaves the parent service, Tuner and logger unchanged.

The host integration tests use the compiled decoder and check two kinds of power loss. A silent serial endpoint with USB still present causes the logger to close its file and reconnect automatically. A returning adapter on a different device node with the same USB identity also starts a fresh recording. Neither test runs a viewer.

### Physical Ethernet deployment of `83d23bd`

We installed the update over the wired connection on the original `77369a2` SD-Card. The one-time migration saved and verified the previous boot configuration, installed the update loader and returned the boot partition to read-only mode. The OpenSSH client transferred the signed 740,455-byte package. The Pi accepted SHA-256 `c42553d34f37d3291288807ce64004d528d3718c5a302eb3cb6785f6dc26b665`.

| Check | Result |
|---|---|
| Trial | A new boot ID, the original SSH host key and the same Bluetooth bond. The APK showed the running revision and trial warning. Confirming over SSH cleared the warning on the open Settings screen. |
| Confirmation | A second distinct boot ID and the same active revision. No trial or pending update. All 14 running files matched the signed contents after each restart. The underlying OS remained on its original read-only image. |
| User data | Checksums matched for SD-Card identity, SSH, Bluetooth bond, settings, logs, activation folder, files, saved reads and Flasher data. The log, calibration and licence folders were empty for this first deployment. |
| Supply | The kernel reported low voltage during both starts. The power helper automatically limited the CPU to 900 MHz. The final normalisation events were about 65 and 58 seconds into the respective boots. The second boot had eight low readings among 120 half-second samples taken as SSH returned. This does not qualify vehicle power. |
| Standalone logger | With the Android emulator stopped and its Bluetooth off, the isolated ARM test produced 525 complete rows in 100,687 ms from simulated MS43X001 data. All 96 channels were present. None of the 219 half-second voltage samples taken alongside it showed an alarm. The process had a private device namespace and the test data was discarded. |

The original and new blank images both passed the separate five-boot virtual update test, including reversion of an unconfirmed trial. The released kit passed two clean Debian virtual imaging runs with and without Flasher. The minimum, 1,792 MiB, automatic and full-size SD-Card layouts each passed repeat boots. The last two used virtual disks matching the two physical SD-Cards' reported capacities of approximately 7,948 MB and 125,829 MB.

### Authorized spare ECU test

This was a separate, one-time test on the spare. No programming step belongs in the installer or acceptance procedure. Three independent 512 KiB OBD reads of the original unit were identical. The genuine licensed Flasher on the Pi reported success for both the program and calibration. After power to the spare and the OBD side of the cable was cycled together, a fresh 512 KiB read verified every byte against the following sources.

| Region | Length | Matched |
|---|---:|---|
| `0x00000–0x0FFFF` | 65,536 bytes | The spare’s pre-write OBD read |
| `0x10000–0x6FFFF` | 393,216 bytes | The intended MS43X001 V10.4 program |
| `0x70000–0x7FFFF` | 65,536 bytes | The selected calibration |

The first region accounted for every difference from the proposed full image. All five checksums passed on the unmodified readback. The Tuner running on the Pi detected **Overlay 10.4**, 135 maps and seven settings groups. It displayed zero of 896 bytes used. We sent no live changes to the spare. The drive scenarios and a map change ran only in the emulator. All personal BINs, XDFs, captures and credentials remain outside the project.

| Physical recording | Samples | Duration | Mean rate |
|---|---:|---:|---:|
| Standalone | 838 | 117.969 s | 7.10 Hz |
| Tuner | 498 | 121.152 s | 4.10 Hz |
| Standalone after closing Tuner | 227 | 32.071 s | 7.05 Hz |

Each row had four metadata fields and 96 finite numeric values. Engine speed was zero throughout. A Bluetooth controller error interrupted one download. The connection recovered without restarting the logger. An authenticated retry returned a 221,679-byte snapshot covering 737 rows plus the header. It matched the start of the completed CSV byte for byte. Recording continued during transfer.

### Physical Ethernet deployment of `40798fa`

With the shared bench supply off and the Pi idle, the installed loader accepted the 740,829-byte signed package over Ethernet. The first restart loaded the trial. After confirmation the second restart kept the release active with `83d23bd` available for rollback. There was no pending update or trial. Both restarts produced distinct boot IDs and all 14 installed files matched the signed contents each time.

- The boot partition and underlying OS remained read-only. The boot line, update loader, machine identity, SSH keys and login state matched the baseline. Both Bluetooth link keys, both copies of the genuine licence, the activation record, three logs, five saved reads and two uploaded files passed the same comparisons.
- The pinned SSH connection and authenticated Bluetooth link worked after each restart. The link reported activation and the expected running revision. Clock synchronisation succeeded. Low voltage recurred at startup and the board capped its CPU at 900 MHz. The alarm cleared before the follow-up checks.
- Flasher opened with a soft pending signal limit of one and no temporary garbage-collection override. The saved licence still matched the import. Closing the idle window returned control to the logger, and all stored files passed a final comparison. This update made no ECU changes.

## OS source verification

The 12 December 2026 image lists 838 installed packages. The separate Flasher compatibility runtime uses 43 inputs including QEMU. The combined inventory contains 526 source versions across 523 source package names. Three libraries have different versions for the two architectures. The release index keeps both versions of glibc, libdrm and OpenSSL.

The checked Debian and Raspberry Pi repository signatures authenticated the source indexes. Each source descriptor matched the exact name, version and SHA-256. All 1,662 different files matched the repository digests. In an isolated environment without network access, Debian's `dpkg-source` extracted all 526 packages. Each had `debian/control`, `debian/rules` and a changelog matching its version. This check covers source availability and extraction. No complete OS rebuild from these sources was attempted.

The firmware comparison covered 739 regular files under `/usr/lib/firmware` and `/usr/lib/raspi-firmware`, their links, the selected Wi-Fi and regulatory alternatives, and the 11 original package notices. The boot partition's Broadcom licence, boot code, fixup and start files matched the packaged copies. Review the [firmware terms](../notices/THIRD_PARTY.md#firmware-on-the-sd-card) when changing hardware or package versions.

## Reproduce the checks

See [build instructions](BUILD.md) for the unit, decoder, APK and boot commands. The tests inject a disposable boot script into a copy of the blank image. QEMU's raspi3b model lacks the onboard Bluetooth controller and watchdog. The harness disables those nodes only in its test device tree. The distributed boot files are unchanged.

All 111 host tests passed, including source archive verification, firmware matching, overlay generation and loading, Imager discovery, rejection of a personalized base SD-Card, a mismatch at the very last written byte, signed update validation, migration readback and rollback. Eleven Android unit tests passed. Three clean builds of the initial APK with the same development signing key produced identical files. Android lint reported no errors. Its storage advisory concerns reclaimable cache space. The transfer code conservatively checks current free space without requesting eviction of other caches.

The [offline generator](BUILD.md#live-overlay-catalogue) in each source archive reproduced the bundled JSON byte for byte. After regenerating that file, a separate build of the exported Tuner reproduced both the core and desktop DLLs on ARM64 and x64. Rebuilding the APK from the integration archive with the same signing key also reproduced the distributed APK. The updated credits and GPL text were visible offline in the Android 15 emulator.

The Android 15 emulator accepted APK `1.0.0-dev.7` over an earlier development APK. The signing certificate and permissions matched the previous build. All ten offline notices matched their sources. The **Settings → Credits and licences** screen opened the GPL text offline. The Tuning and Flashing screens displayed the bench warning.

### Linux imaging

Use a Linux host with KVM, qemu-system-x86_64, qemu-img, xorriso and mkfs.ext4. Use the [Debian 13 generic amd64 cloud disk](https://cloud.debian.org/images/cloud/trixie/) and the Linux x86-64 CLI AppImage from [Imager 2.0.12](https://github.com/raspberrypi/rpi-imager/releases/tag/v2.0.12). The harness requires the exact SHA-256 values in `tools/linux_test.py` and an executable AppImage. A rotating cloud image can have a different hash. Verify the archive before changing an input. Run after building the kit.

```sh
python3 tools/linux_test.py --debian /path/to/debian-13-generic-amd64.qcow2 --imager /path/to/imager.AppImage
```

Add `--flasher-deb /path/to/ms4x-flasher_1.6.1_amd64.deb` to test offline Flasher preparation and interactive Wi-Fi setup. A pseudo-terminal checks automatic country selection from the Stockholm time zone and a single password prompt with echo disabled. The host checks the resulting profile. The VM uses a fresh overlay, an isolated virtual hub and a regular-file USB fixture. The guest checks its hypervisor, machine product, disk capacity and fixture serial before confirming erasure. No USB device or host disk is forwarded.

### Windows imaging

We tested the extracted kit in a path containing a space on a fresh Windows 11 Home 25H2 guest (build 26200.6584). The VM used no network adapter, host disks or forwarded USB devices. The OS disk was separate from the two file-backed USB test drives. Windows' default client execution policy blocked direct invocation. The process-scoped `RemoteSigned` command in the [Windows instructions](../README.md#windows) worked for both the launcher and the child inventory script.

1. Check the guest disk inventory against the hypervisor. Include the boot disk, a 2 GiB read-only USB disk and a 4 GiB removable USB disk. Confirm only the latter is offered by `--list`. Cancel once at the drive prompt and verify neither disk received a write.
2. Keep Imager's system-drive protection enabled. Imager rejected the generic QEMU hard disk model before writing any bytes. Its [Windows inventory](https://github.com/raspberrypi/rpi-imager/blob/v2.0.12/src/drivelist/drivelist_windows.cpp) classifies that model as a virtual hard disk. For the removable SD-Card test use a separate USB bulk-only transport with a clearly labelled removable SCSI disk. Recheck its number, serial, bus, capacity and write protection in the guest.
3. Use the extracted launcher with `--size-mib 1792 --no-wifi` and the local official Flasher package. Select only the verified disposable SD-Card and supply its exact confirmation phrase. Check the exit status and keep the final pairing display private.
4. Shut the guest down. Reconstruct the expected image from its fresh identity using the same byte comparison as `tools/linux_test.py`. Check the optional package and compare the entire image. Recreate the pairing display, normalise line endings and compare its SHA-256 with the guest output. Decode the QR and compare the name and manual code with the SD-Card.
5. On a fresh disposable target repeat the Windows test without `--no-wifi` or `--imager`. Use a test region different from the Windows display language. Enter a synthetic SSID and one randomly generated password. Check the detected region, password masking, selected USB disk and exact erase prompt. Reconstruct the expected image with the corresponding Wi-Fi profile and verify the protected drive separately.

The first run matched the complete image and the pairing display hash. The decoded credentials agreed with the SD-Card. The separate minimum-size dry run, simulated inventory checks and launcher tests also passed.

On the second run, Imager was outside PATH in `C:\Program Files\Raspberry Pi Ltd\Imager`. The updated installer found it automatically. Windows used English with the home region set to Sweden. The installer displayed `SE` and asked for the SSID and one hidden password. Independent readback matched the complete image, including the derived Wi-Fi profile and official Flasher package. The unallocated space remained zero. Both tests left all 2 GiB of the protected disk untouched.

### Wired maintenance login

Run `python3 tools/ssh_test.py` on Linux with OpenSSH, mtools and QEMU. Supply the initial build password at the private prompt. The harness boots a temporary copy with a restricted emulated Ethernet adapter. Only a loopback port reaches the guest. The guest checks its DHCP address, absence of a default route and the public-key fingerprint returned by the Bluetooth status handler. The client pins the console-provided host key before the first login. It runs `passwd` through a terminal and checks the new password, home directory and host key again after a reboot. The password change affects only this temporary SD-Card.

The separate boot test omits the Ethernet device. It checks that the maintenance service preserves per-installation keys and that no network ports are open in that configuration.

The upgrade tests also ran against the original `77369a2` SD-Card image and the Wi-Fi-capable base image. Each passed five virtual boots covering staging, automatic rollback of an unconfirmed trial, restaging, confirmation, persistence, rollback selection and cancellation.

### Optional Wi-Fi

Run `python3 tools/boot_test.py --wifi --size-mib min` on a Linux host with the image test tools. On both boots the isolated ARM guest uses two mac80211_hwsim radios. A WPA2 access point and DHCP server run in a separate network namespace. The real image starts its Wi-Fi service and a device-bound SSH socket. The test checks the restricted configuration, absence of an IPv4 default route, reported Wi-Fi address and an authenticated SSH command using a disposable key. First the test logs in over Wi-Fi alone. It then adds a virtual Ethernet port, checks both SSH sockets and repeats the Wi-Fi login. The default test checks that an SD-Card without credentials starts without a Wi-Fi configuration or listener.

Both Wi-Fi boots passed. With `tools/link_test.py --wifi`, the Android 15 emulator displayed the same Wi-Fi address in Settings over Bluetooth while the simulated drive was recording. Android Wi-Fi and mobile data were off. A real access point and onboard Pi WLAN remain to be tested.

### Ethernet updates

Run `python3 tools/update_test.py --kit dist/MS43-Pi-dev` after packaging. The harness provisions a fresh copy, pins the guest key from its console, transfers the signed package with the shipped client and checks the following sequence across five boots.

1. Stage the package and restart. Staging leaves the current session on the existing version.
2. Verify a trial, then restart without confirmation.
3. Check that the previous version returned. Stage the update again and restart.
4. Verify the trial, confirm it and restart.
5. Check the confirmed release. Stage a rollback and cancel it. Verify a clean final unmount.

The test compares the machine ID, pairing data, login hash, host key, loader and boot line between boots. With `--legacy /path/to/blank-77369a2.img`, the guest also tests one-time enrollment, an idempotent retry and the original read-only root. The virtual board lacks the 3B+ supply sensor. Check voltage and Bluetooth on hardware separately.

### Bluetooth integration

Use a disposable Android 15 emulator with Bluetooth emulation and a dedicated ADB instance. The local emulator's [netsim HCI endpoint](https://google.github.io/bumble/transports/android_emulator.html) should be listed in `$XDG_RUNTIME_DIR/netsim.ini`. Turn off Wi-Fi and mobile data on that emulator, install the signed APK and run this command on a private terminal.

```sh
python3 tools/link_test.py --size-mib 1792 --flasher-deb /path/to/ms4x-flasher_1.6.1_amd64.deb --show-code
```

The test bridges only the simulated radio to BlueZ. A separate synthetic serial fixture supplies MS43X001 responses. No physical adapter is accessible to the guest. The log shows CSV counts, active sessions, bond counts and desktop state. Use the temporary name and code to pair. Check Dashboard, download a CSV, upload synthetic BIN/XDF files, open Tuner, interrupt Bluetooth and resume the same desktop. Close the program in its desktop. For activation testing, use a throwaway invalid fixture. Do not reuse a licence from another machine.

Use Settings to shut down the Pi. The test starts the same virtual SD-Card again and keeps the simulated Bluetooth controller. Confirm automatic reconnection and retention of the imported state. Reopen Flasher, identify the simulated unit and check that the invalid licence cannot lead to Activated. Shut down the Pi again to end the test. The test SD-Card and code are discarded.

To test the Maps UI, run `python3 tools/link_test.py --maps --cycles 1 --size-mib min` on a disposable board with the signed APK installed on the test emulator. This option injects only a synthetic stopped ECU. Confirm the three numbered slots, cancel a change and check that the active slot stays the same. Change to another slot and wait for readback. Disable Bluetooth with a confirmation open and check that no change occurs after reconnection. These files are never part of the blank image.

### Optional camera check

The Android 15 emulator reproduced a lost code when scanning before pairing. The APK now guides the user to the matching Bluetooth device and protects an unfinished code with Android Keystore. In build 6 the emulator stopped the process when the one-time camera grant expired in system settings. Returning to MS43 Pi restored the masked code and device, enabled **Connect securely** and authenticated without another scan. Installing over the previous development APK also retained the authenticated link.

The scanner was tested separately with the camera denied, with an image-file camera and after revoking the grant. Manual entry and QR scanning both authenticated with no Android default network. On Android 15 the camera operation ended when the scanner returned to Settings. The dashboard reconnected with CAMERA revoked.

To repeat with Android Emulator 37.3.10, use an isolated runtime directory and ADB server shared between two terminals. Use a disposable API 35 AVD with a 90-degree rear camera, no front camera and ADB on PATH. Start the following command first. It converts the actual terminal QR into a temporary test frame using ImageMagick and waits up to five minutes for the named emulator.

```sh
python3 tools/link_test.py --cycles 1 --camera-fixture emulator-5580 --size-mib min
```

In the other terminal, start the AVD with `-port 5580 -no-snapshot` and the printed `-camera-back imagefile:…` option. Install the APK and pair in Android Bluetooth settings. Use **Scan pairing QR**, allow camera access on the emulator, check the matched Bluetooth name and connect. No webcam is used. Revoke CAMERA and reopen the dashboard. Use Settings to shut down the test Pi before stopping the AVD.

## Physical acceptance before release

1. Use dedicated test media. To retain an existing installation, back up the entire original device, verify length and hashes against a fresh read and the decoded backup, and retain the image outside the source tree. A partial backup cannot restore an entire SD-Card.
2. On both clean Windows and Linux hosts, confirm protected disks stay absent, cancellation leaves the fixture unchanged, and Imager verifies a separate test SD-Card. Compare the written content and check the printed QR and manual code agree.
3. On the 3B+, confirm first boot without internet, data size, pairing, reboot, clock sync, standalone logging, low storage handling and CSV hashes. Check recovery after a phone shutdown and after USB removal between sessions.
4. Measure Tuner and Flasher responsiveness, try the genuine Pi activation flow and confirm its persisted result. On a powered bench unit, limit the ECU check to identification and a read. No flashing is required.
