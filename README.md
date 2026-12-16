# MS43 Pi

An offline logger and Android companion for the Siemens MS43. The logger runs on a Raspberry Pi 3B+ and connects to the ECU through a USB K+DCAN cable. The phone connects to the Pi over Bluetooth Classic. The Pi can record with the phone disconnected and needs no screen.

> [!WARNING]
> **Experimental · Bench verification only · Use at your own risk**
>
> Our [hardware checks](docs/VERIFICATION.md) cover **one MS43 connected on a bench**. They do not establish safe operation with a running engine or on the road. **Any function can behave unexpectedly**, including logging, file transfers, tuning, flashing and updates. You could lose data, leave an ECU unusable or damage an engine. Keep verified backups and a recovery plan. Do not operate the app while driving. This software comes without warranty.

## What works on the bench

| Function | What we observed |
|---|---|
| Dashboard and logs | All 96 channels recorded on the bench. |
| Tuning | [MS43 Tuner by raph559](https://github.com/raph559/MS43_TUNER) opened on the Pi and detected the V10.4 live overlay. No live map changes were sent to the spare. |
| Flashing | The separately installed [MS4X Flasher](https://github.com/ms4x-net/ms4x_flasher) identified and read the unit. A separate authorized bench write was verified by reading the ECU back after a power cycle. |
| Maintenance | A signed Ethernet update survived two restarts with the licence, Bluetooth pairings and saved data intact. Optional Wi-Fi SSH has only been tested on virtual hardware. |

See the [test record and limitations](docs/VERIFICATION.md) before connecting hardware.

## Firmware 0.5 and map switching

The [v0.5.0 release of MS43X001_CUSTOM](https://github.com/raph559/MS43X001_CUSTOM/releases/tag/v0.5.0) builds **firmware 0.5** with three slots by default. The single-map build is **firmware 0.4**. Both use **overlay 11.1**. The Pi also supports overlay 10.4, 10.5 and 11.0. Updating the Pi or APK leaves ECU firmware untouched. No ECU BIN or XDF is included.

Open **Maps** while the standalone logger has the cable. On three-slot firmware the highlighted number is the slot read back from the ECU. A menu preview does not move the highlight. Steering-wheel and pedal builds use their own controls. On a single-map build or if the connection goes stale, the app leaves the slot unknown.

**Isolated bench only.** The [optional diagnostic selector](https://github.com/raph559/MS43X001_CUSTOM/blob/077c5de2f39ba8172ee52e33b1d14d9b138e6984/docs/map-switch.md) lets the Pi ask the ECU to change slots over the OBD cable. It works without steering-wheel buttons. With the engine stopped, speed zero, menu closed and live edits cleared, tap a different slot and confirm. The Pi checks the firmware and reads the slot back. A change affects RAM and leaves flash untouched. The three slots initially contain equal values. VE tables are shared.

The new Maps workflow has been tested with simulated ECU replies. No running engine or in-car test has been performed.

## Installation

**[Step-by-step installation guide for Windows, Linux and Android](INSTALL.md)** · [Build from source](docs/BUILD.md) · [Troubleshooting](INSTALL.md#troubleshooting)

You need a Raspberry Pi 3B+, a **2 GB or larger SD-Card** (microSD) and reader, a USB K+DCAN cable, a stable bench supply and an Android 8 or newer phone with Bluetooth Classic. No monitor, keyboard or internet connection is required on the Pi.

1. Get the complete **`MS43-Pi-dev.zip`** and its SHA-256 file from the [experimental releases](https://github.com/IvanFogel/ms43-pi/releases), or [build them](docs/BUILD.md). GitHub’s **Download ZIP** contains source code. It excludes the OS image and APK. Verify the kit, then extract the entire folder.
2. Install Python 3.11 or newer and [Raspberry Pi Imager](https://www.raspberrypi.com/software/). Open a terminal in the extracted folder. On [Windows](#windows) use Administrator PowerShell. On [Linux](#linux) unmount the SD-Card first.
3. [Run the installer](#prepare-an-sd-card). Select the SD-Card, choose its size, optionally enter Wi-Fi details and confirm the exact erase phrase. **All data on that SD-Card will be erased.** Wait for verification and save the Bluetooth name and code privately.
4. [Install the APK and pair](#pair-offline). Insert the SD-Card with the Pi off, connect the USB cable and power up. Pair in Android Bluetooth settings, then scan the installer QR or type the code in **MS43 Pi → Settings**. Tap **Connect securely**.
5. Check **Dashboard** and **Logs**. Recording starts automatically when the ECU supplies compatible data. [Flasher activation](#activate-ms4x-flasher) is optional for logging.

### Default SSH login

| Username | Password |
|---|---|
| `ms43pi` | `314159` |

This is the default for the MS43 Pi development image. A custom build can use a different password. Find the address in **Settings → SSH**, connect with `ssh ms43pi@<address>` and verify the host fingerprint. The Bluetooth pairing code is separate.

> [!IMPORTANT]
> The default password is public and the account has sudo access. Use a trusted, isolated network. Change the password with `passwd` over SSH before connecting to a shared network. Never forward port 22 to the internet. There is no password-change screen in the app or installer.

## Credits and licence

**[raph559](https://github.com/raph559)** created [MS43 Tuner](https://github.com/raph559/MS43_TUNER/tree/c2b186c267eef4d069f78fa51ace7731d53cfe45). We use its decoder for standalone recording and run its tuning workspaces on the Pi. The **[MS4X Dev Team](https://github.com/ms4x-net)** created the [MS43X001 logging definition](https://github.com/ms4x-net/MS43X-Custom-Firmware/blob/8782120b1917205728be0935c56f58d87f26e823/MS43X001/definitions/Siemens_MS43_MS43X001_Logging.adx) behind the dashboard and logger.

We generate Tuner’s 124 base map entries from [raph559’s firmware 0.5 live overlay table](https://github.com/raph559/MS43X001_CUSTOM/blob/077c5de2f39ba8172ee52e33b1d14d9b138e6984/overlay/src/live_overlay_catalogue.inc#L1-L126), based on [MS4X’s MS43X001 firmware](https://github.com/ms4x-net/MS43X-Custom-Firmware). Both kits include the [source and offline generator](docs/BUILD.md#live-overlay-catalogue). Thanks also to raph559 for the [MS43 emulator](https://github.com/raph559/MS43_EMULATOR).

[HRT Performance](https://github.com/HRT-Bin/MS43-Map-Switch-Patcher/tree/3e43e4c48a25e23f843ffe56e1fb5237918e9199) created the R1.2 map switch. [IvanFogel integrated it into MS43X001_CUSTOM](https://github.com/raph559/MS43X001_CUSTOM/pull/2). See the [original MIT notice](notices/HRT-MIT.txt).

The Android viewer uses [noVNC](https://github.com/novnc/noVNC) and [pako](https://github.com/nodeca/pako). The installer generates QR codes with [Project Nayuki’s library](https://www.nayuki.io/page/qr-code-generator-library). Android scans them with [ZXing](https://github.com/zxing/zxing) and [JourneyApps’ Android integration](https://github.com/journeyapps/zxing-android-embedded). See the [complete credits, source links and licence notices](notices/THIRD_PARTY.md) and [changes to MS43 Tuner](notices/TUNER_CHANGES.md). The APK also includes offline notices under **Settings → Credits and licences**.

Copyright © 2026 IvanFogel and MS43 Pi contributors. The original MS43 Pi code and documentation are licensed under the [GNU General Public License, version 3 only](LICENSE) (`GPL-3.0-only`). Third-party work retains its own terms. This independent project has no affiliation with or endorsement from BMW, Siemens or the upstream projects.

Raspberry Pi is a trademark of Raspberry Pi Ltd.

Each image release includes a separate **MS43-Pi-OS-Sources** index and ZIPs for the exact operating system packages. Download the ZIPs only if you want the source code. The normal installer needs just the full kit. See [finding and checking the sources](docs/BUILD.md#os-source-archives) and the [firmware terms](notices/THIRD_PARTY.md#firmware-on-the-sd-card).

[Contributing](CONTRIBUTING.md) · [Security and private reporting](SECURITY.md) · [Data and permissions](PRIVACY.md)

## Prepare an SD-Card

Use a separate SD-Card or make and verify a full backup first. Installation erases the selected drive. Keep other removable drives disconnected. The scripts need Python 3.11 or newer and [Raspberry Pi Imager](https://www.raspberrypi.com/software/) with its command-line interface. Extract the complete kit first, including its installer directory.

1. Check the ZIP against its accompanying SHA-256 file. On Linux, run `sha256sum -c MS43-Pi-dev.zip.sha256`. On Windows, compare `Get-FileHash .\MS43-Pi-dev.zip -Algorithm SHA256` with that file. Inside the extracted directory, `SHA256SUMS` covers the individual files.
2. Run the appropriate command below from that directory. With `--list`, only eligible removable media are displayed. On Linux unmount all of the SD-Card's partitions first. The installer will ask for elevated privileges when needed.
3. Choose a drive and a size. Optionally enter Wi-Fi details for SSH. Check the drive model and capacity, then type the exact erase phrase shown. Press Enter at the drive prompt to cancel. The installer verifies the archive, the expanded image and the final personalized file before starting Imager. Leave the SD-Card attached until verification finishes.
4. Save the **Bluetooth name and manual code** privately. The QR contains the same credentials. Every installation gets new credentials, so preparing two SD-Cards independently is preferable to cloning an SD-Card.

### Linux

```sh
./install-ms43pi.sh --list
./install-ms43pi.sh
```

If the extractor lost the executable bit, use `sh install-ms43pi.sh`. With a standalone CLI use `--imager /absolute/path/to/rpi-imager-cli`. With a desktop executable use `--imager /absolute/path/to/rpi-imager`.

### Windows

Open PowerShell as Administrator for the actual write. Use an up-to-date Python installation with the Python launcher or python.exe on PATH. The commands below use the [RemoteSigned policy](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_execution_policies?view=powershell-5.1) for the launched process only. If Windows marked the ZIP as downloaded, verify its source and SHA-256 first, then use **Properties → Unblock** on the trusted ZIP before extracting it. Respect any managed execution policy.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\Install-MS43Pi.ps1 --list
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\Install-MS43Pi.ps1
```

When necessary, specify the installed executable with `--imager "C:\Program Files\Raspberry Pi Ltd\Imager\rpi-imager.exe"`. The installer and Imager each check the target. If either rejects it, check the SD-Card lock, reinsert the reader and run `--list` again. Keep Imager's system-drive protection enabled.

### Choose a size

Use a **2 GB SD-Card (2,000 MB) or larger**. The image takes about **1,682 MB**. A larger SD-Card leaves more room for logs and files.

| Installer input | Option | Effect |
| --- | --- | --- |
| Enter or `auto` | `--size-mib auto` | Write the smallest image and expand the data partition to fill the SD-Card on first boot. |
| `min` | `--size-mib min` | Keep the smallest layout. This build takes 1,604 MiB total with 256 MiB for data before filesystem overhead. |
| A number such as `1792` | `--size-mib 1792` | Fix the **total image size** in MiB. The example reserves 444 MiB for data and leaves the rest of the SD-Card unallocated. |

The installer checks the available space and shows the valid size range in MiB. A fixed size requires that much temporary disk space plus 64 MiB. Auto uses the smallest temporary file. The optional Flasher, logs and files share the data partition.

### Optional Wi-Fi for SSH

Enter your Wi-Fi **SSID** and **password** once each, or press Enter at the SSID prompt to skip Wi-Fi. Use a WPA2-Personal network.

The Pi joins automatically at boot. Find the address in **Settings → SSH** or in your router’s DHCP leases under `ms43pi`. No screen is needed on the Pi.

The installer displays the detected region. If the Pi will be used elsewhere or detection fails, add `--wifi-country SE` for Sweden or use the appropriate two-letter code. See [Wi-Fi setup](INSTALL.md#4-write-the-sd-card) for details.

### Offline and test options

- `--dry-run` prepares and verifies a temporary copy without a target, displays no usable credentials and discards it. Example on Linux, `./install-ms43pi.sh --dry-run --size-mib min --no-flasher`.
- By default the installer fetches the official MS4X Flasher separately. For offline preparation, supply `--flasher-deb /path/to/ms4x-flasher_1.6.1_amd64.deb` using [the publisher's file](https://github.com/ms4x-net/ms4x_flasher/releases/tag/v1.6.1). The installer checks the package hash. The ARM-labelled Linux downloads we inspected contained the same x86-64 executable. This image runs the unchanged program with a private compatibility runtime. Cold start can take time.
- `--no-flasher` skips the optional download. Logging, dashboard, files and Tuning remain available. Adding Flasher later requires fresh SD-Card preparation. Back up files first.
- Run with `--list` to check the minimum size and see why a detected SD-Card was skipped. Leave write protection on during backup. For installation, unlock and reinsert the SD-Card and unmount its partitions on Linux. If a reader reports zero bytes, check that it supports the SD-Card type. The tool never chooses a target automatically.

## Pair offline

1. Copy `MS43-Pi.apk` to the phone. Open it and allow installation from that source. This test APK is signed with a development key.
2. Insert the verified SD-Card in the powered-off Pi. Attach a compatible USB adapter, then start the Pi. Allow time for first boot and storage setup.
3. Open **Settings → Allow Bluetooth**, grant Nearby devices access if Android asks, then open system Bluetooth settings. Pair the name printed by the installer within three minutes of Bluetooth startup. Restart the Pi to reopen the initial pairing window.
4. Return to the app, choose the matching device and type the 32 hexadecimal characters from the installer or scan the QR. If you scanned first, tap **Pair MS43Pi-… in Android**, pair the matching device and return to the app. Tap **Connect securely**. The phone protects the saved code with Android Keystore. **Forget saved Pi** removes it from the app. Remove the Bluetooth bond separately in Android settings if needed.

**Why camera access?** Only **Scan pairing QR** needs it. The scanner decodes the code locally. Declining camera access leaves manual pairing available. The app has no Android internet permission. It uses the system document picker for files and opens the activation site in the phone's external browser.

## Wired SSH and optional Wi-Fi

Use the onboard Ethernet port or the Wi-Fi network selected during SD-Card preparation. Both request local IPv4 addresses under `ms43pi`. The Pi does not install an internet gateway for either connection. The installer works offline with a local Flasher package.

1. In the connected Android app, open **Settings → SSH**. Select the command under Ethernet or Wi-Fi. Earlier APKs show only **Wired SSH**.
2. From the same local network, run `ssh ms43pi@<address>`. Check the Ed25519 host fingerprint against Settings before accepting it. Use the [default SSH login](#default-ssh-login) unless the password was changed or the builder supplied a different one.
3. This is a maintenance account with password-authenticated sudo. Keep it off untrusted networks and never forward port 22 to the internet.

The SSH login, host key and maintenance home directory persist on the SD-Card. The OS overlay resets on reboot. Reimaging creates a fresh SSH identity and resets the login. Root SSH and SSH forwarding are disabled. The Android app communicates over Bluetooth and has no SSH credentials.

## Update the Pi over Ethernet or Wi-Fi

Use the updater in an extracted kit on a trusted LAN. It requires Python 3.11+ and the OpenSSH client (`ssh` and `scp`). Enter an IPv4 address from **Settings → SSH**. Verify the SSH fingerprint on first use. OpenSSH and sudo may ask for the maintenance password separately.

The commands below show the normal sequence. Replace the example address with the Pi's address. Run one command at a time. On Windows with restricted local scripts, verify the ZIP and use a process-scoped invocation such as `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\Update-MS43Pi.ps1 192.0.2.1 --status`.

| Step | Linux | Windows PowerShell |
|---|---|---|
| Check the current version | `./update-ms43pi.sh 192.0.2.1 --status` | `.\Update-MS43Pi.ps1 192.0.2.1 --status` |
| Stage the signed package | `./update-ms43pi.sh 192.0.2.1` | `.\Update-MS43Pi.ps1 192.0.2.1` |
| Restart an idle Pi | `./update-ms43pi.sh 192.0.2.1 --reboot` | `.\Update-MS43Pi.ps1 192.0.2.1 --reboot` |
| Check the trial after reconnecting | `./update-ms43pi.sh 192.0.2.1 --status` | `.\Update-MS43Pi.ps1 192.0.2.1 --status` |
| Keep the running trial | `./update-ms43pi.sh 192.0.2.1 --confirm` | `.\Update-MS43Pi.ps1 192.0.2.1 --confirm` |

Staging verifies the transfer hash, signature, runtime compatibility and available space. It leaves the running version alone. Finish recording and file transfers, close Tuner and Flasher, and keep the power connected during restart. Check the trial revision against `sourceRevision` in `image.json`. Check the Android connection and the functions you use before confirming.

- Use `--cancel` to drop a pending update before restarting. An unconfirmed trial reverts on the following boot. If the trial cannot start, restart the Pi to return to the last confirmed release.
- After confirmation, `--rollback` stages the previous version, which can include the original factory software. Restart, check it and confirm it using the same steps.
- To install a separate signed file, add `--package /path/to/MS43-Pi.ms43`. Use `--known-hosts PATH` to require an existing pinned OpenSSH host key.

The package updates the Pi logger, Bluetooth application, Tuner code and board helper. It keeps the operating system, official Flasher, pairing, credentials, licences and recorded files in place. The Android APK is installed separately. SD-Cards need an update loader from the same builder. Earlier development images without a loader require migration first. See the [build notes](docs/BUILD.md).

## Pi supply and radio

On a Pi 3B+, the first kernel undervoltage alarm lowers the maximum CPU frequency to 900 MHz for the rest of that boot if the CPU supports it. A lower existing limit is respected. The normal limit returns at the next boot unless voltage drops again. **Settings → Diagnostics** displays the CPU limit and the time since the last alarm. A warning stays visible across all tabs and both desktops for 30 seconds after low voltage is detected.

Avoid ECU writes on unstable power. Lowering the clock may reduce load, but the absence of an alarm cannot guarantee adequate power. See [Raspberry Pi power requirements](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#power-supply). Shut down from Settings before disconnecting power.

After repeated controller reset timeouts the Pi can reinitialise its stalled onboard Bluetooth UART. This keeps the USB adapter, recording process and desktop session in place. The phone reconnects using its saved credentials.

## App tabs

| Tab | What to do |
| --- | --- |
| Dashboard | Choose Engine, Fuel, Ignition or VANOS. Edit the preset using the full list of 96 channels. Tap a gauge to graph it. Stale and unavailable readings are marked. Target AFR is the ECU command. This definition has no measured AFR. |
| Logs | Browse recorded sessions by duration and size. Download a CSV through Android's document picker. The app verifies the saved copy by SHA-256. A download of an active session is a snapshot. |
| Maps | Check the [active slot](#firmware-05-and-map-switching). Close Tuner or Flasher inside its desktop to return the cable to the logger. |
| Tuning | Open Tune, Compare, Live sensors, Live tuning, Performance or Fun in the actual Pi application. Upload a 512 KiB BIN and matching XDF for table editing. Compare uses a second full BIN. The available live controls depend on ECU firmware. |
| Flashing | Start the official program, use the activation steps below, or resume its existing session. Starting the viewer does not initiate a read or a write. |
| Files | Transfer 64 KiB calibration or 512 KiB full BINs, XDFs up to 32 MiB and saved reads. Choose the Pi's Files or Reads directory when saving in the desktop. Use short filenames with letters, digits, spaces, dots, underscores, hyphens or parentheses. |
| Settings | Pair, select the USB adapter, check storage, clock, sample count and current owner, or shut down the Pi. A single supported FTDI adapter is selected automatically. Choose manually when multiple candidates are present. |

The logger starts without the phone when a compatible ECU responds. Elapsed time is monotonic. The CSV marks clock sync separately so offline data recorded before the phone set the clock stays identifiable. Storage warnings begin below 10% or 96 MiB free, whichever is larger. Recording pauses below 64 MiB. Old drives stay on the SD-Card. Back up the data before maintenance.

Opening a desktop hands it exclusive control of USB. In Tuner, the appliance records incoming samples independently of Tuner’s own **Start log** control. Look for **Recording** in the Android app and confirm the current drive under **Logs**. Flasher suspends logging.

For **Tuning → Live tuning**, use a fresh 512 KiB read from the connected ECU and an XDF that matches that firmware. For three slots, use the XDF generated with that BIN. Verify the detected version and active slot before editing. A successful connection only establishes communication.

Flasher opens with its window enlarged and centred. Tap **Fit** to see the full desktop, including larger file dialogs, and **Focus** to return. Tuner opens on the full desktop. In either viewer, tap **Zoom** and drag with **Pan on**. Switch to **Pan off** to tap controls.

Leaving the viewer or losing Bluetooth leaves the desktop running. To release USB, finish any operation and close the program **inside the desktop**. The standalone logger resumes. Use **Settings → Shut down Pi** before disconnecting power.

## Activate MS4X Flasher

1. With the adapter and ECU connected, select **Flashing → Open activation in Flasher**. In the official window, select **Identify**, wait for the activation message, then tap **Check** in the viewer.
2. Return to **Flashing** and copy the hardware ID. If retrieval fails, use the ID visible in the official window. It must come from the target Pi.
3. Select **Generate licence ↗** to open [MS4X activation](https://activation.ms4x.net/) in the phone browser. This step requires internet on the phone. Download the licence and use **Import licence.lic** to send it to the Pi.
4. Resume Flasher and choose **Settings → Load License**. Use **Fill picker**, check the path and press **Select** or **Open** in the official picker. If needed, browse to `/var/lib/ms43/home/Activation/candidate.lic`.
5. Close the program in the desktop and open it again. Select **Identify**, then **Check**. The app keeps an imported file unverified until the official program provides evidence of acceptance. A rejected file can be replaced. Store licences and SD-Card backups privately.

## Further information

See [build instructions](docs/BUILD.md), [verification and outstanding hardware checks](docs/VERIFICATION.md) and [third-party notices](notices/THIRD_PARTY.md). The SD-Card stores the Bluetooth secret and application data locally. Physical access to it exposes that data. Keep credentials, captures, signatures, BINs and licence files out of version control.
