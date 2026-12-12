# MS43 Pi

Private development kit for a Raspberry Pi 3B+ and an Android 8 or newer phone with Bluetooth Classic. The Pi records data over USB K+DCAN and hosts [MS43 Tuner](https://github.com/raph559/MS43_TUNER/tree/v0.2.0) and the optional [MS4X Flasher](https://github.com/ms4x-net/ms4x_flasher/releases/tag/v1.6.1). The phone displays the data and controls the desktop over Bluetooth.

**Bench build.** Tested on a physical Raspberry Pi 3B+ with an Android 15 emulator. The 96-channel logger requires the **MS43X001** logging definition and a compatible ECU. Stock 430069 did not produce samples on either the PC or Pi. No ECU write is part of installation or verification. See [bench results and remaining checks](docs/VERIFICATION.md).

## Prepare a card

Use a separate card or make and verify a full backup first. Installation erases the selected drive. Keep other removable drives disconnected. The scripts need Python 3.11 or newer and [Raspberry Pi Imager](https://www.raspberrypi.com/software/) with its command-line interface. The source checkout alone lacks the built image. Extract the complete kit first, including its installer directory.

1. Check the ZIP against its accompanying SHA-256 file. On Linux, run `sha256sum -c MS43-Pi-dev.zip.sha256`. On Windows, compare `Get-FileHash .\MS43-Pi-dev.zip -Algorithm SHA256` with that file. Inside the extracted directory, `SHA256SUMS` covers the individual files.
2. Run the appropriate command below from that directory. With `--list`, only eligible removable media are displayed. On Linux unmount all of the card's partitions first. The installer will ask for elevated privileges when needed.
3. Choose a drive and a size. Optionally enter Wi-Fi details for SSH. Check the drive model and capacity, then type the exact erase phrase shown. Press Enter at the drive prompt to cancel. The installer verifies the archive, the expanded image and the final personalized file before starting Imager. Leave the card attached until verification finishes.
4. Save the **Bluetooth name and manual code** privately. The QR contains the same credentials. Every installation gets new credentials, so preparing two cards independently is preferable to cloning a card.

### Linux

```sh
./install-ms43pi.sh --list
./install-ms43pi.sh
```

If the extractor lost the executable bit, use `sh install-ms43pi.sh`. With a standalone CLI use `--imager /absolute/path/to/rpi-imager-cli`. With a desktop executable use `--imager /absolute/path/to/rpi-imager`.

### Windows

Open PowerShell as Administrator for the actual write. Use an up-to-date Python installation with the Python launcher or python.exe on PATH.

```powershell
.\Install-MS43Pi.ps1 --list
.\Install-MS43Pi.ps1
```

When necessary, specify the installed executable with `--imager "C:\Program Files\Raspberry Pi Imager\rpi-imager.exe"`. The scripts use the Windows Storage and CIM cmdlets. Physical Windows installation remains an acceptance test.

### Choose a size

| Installer input | Option | Effect |
| --- | --- | --- |
| Enter or `auto` | `--size-mib auto` | Write the smallest image and expand the data partition to fill the card on first boot. |
| `min` | `--size-mib min` | Keep the smallest layout. This build takes 1,604 MiB total with 256 MiB for data before filesystem overhead. |
| A number such as `1792` | `--size-mib 1792` | Fix the **total image size** in MiB. The example reserves 444 MiB for data and leaves the rest of the card unallocated. |

The installer calculates the lower and upper limits from the actual image and device. A card reporting at least 1,681,915,904 bytes fits this build. Large fixed sizes also need that much temporary disk space plus 64 MiB. Auto uses the smallest temporary file. The optional Flasher, logs and files share the data partition. Small cards have less recording time.

### Optional Wi-Fi for SSH

Both installers ask for a Wi-Fi **SSID** after the size prompt. Press Enter to keep Wi-Fi disabled. To join a trusted WPA2-Personal network, type its exact name, your two-letter country code (for example `SE` for Sweden), then the Wi-Fi password twice. The password stays hidden. Use 8–63 UTF-8 bytes or a 64-digit hexadecimal key. WPA3-only, enterprise and open networks are unsupported.

The Pi joins automatically at boot. Ethernet and Bluetooth work independently, even outside Wi-Fi range. Find the address in **Settings → SSH** or in your router’s DHCP leases under `ms43pi`. No screen is needed on the Pi.

The installer derives a WPA2 key locally. **Keep the personalized card private.** Anyone with physical access could recover the network key from the boot partition. The original passphrase stays off the card. Only the Bluetooth name and pairing code appear in the QR. The installer never asks for an SSH password.

Use `--no-wifi` to skip this step or `--dry-run --wifi --no-flasher` to try it without writing a card. Dry runs and redirected input skip the Wi-Fi prompt unless `--wifi` is set. Use an interactive terminal for password entry. The stock image contains no Wi-Fi profile. Older Ethernet-only cards need a newly prepared image to gain this option.

### Offline and test options

- `--dry-run` prepares and verifies a temporary copy without a target, displays no usable credentials and discards it. Example on Linux, `./install-ms43pi.sh --dry-run --size-mib min --no-flasher`.
- By default the installer fetches the official MS4X Flasher separately. For offline preparation, supply `--flasher-deb /path/to/ms4x-flasher_1.6.1_amd64.deb` using [the publisher's file](https://github.com/ms4x-net/ms4x_flasher/releases/tag/v1.6.1). The installer checks the package hash. The ARM-labelled Linux downloads we inspected contained the same x86-64 executable. This image runs the unchanged program with a private compatibility runtime. Cold start can take time.
- `--no-flasher` skips the optional download. Logging, dashboard, files and Tuning remain available. Adding Flasher later requires fresh card preparation. Back up files first.
- Run with `--list` to check the minimum size and see why a detected card was skipped. Leave write protection on during backup. For installation, unlock and reinsert the card and unmount its partitions on Linux. If a reader reports zero bytes, check that it supports the card type. The tool never chooses a target automatically.

## Pair offline

1. Copy `MS43-Pi.apk` to the phone. Open it and allow installation from that source. This test APK is signed with a development key.
2. Insert the verified card in the powered-off Pi. Attach a compatible USB adapter, then start the Pi. Allow time for first boot and storage setup.
3. Open **Settings → Allow Bluetooth**, grant Nearby devices access if Android asks, then open system Bluetooth settings. Pair the name printed by the installer within three minutes of Bluetooth startup. Restart the Pi to reopen the initial pairing window.
4. Return to the app, choose the matching device and type the 32 hexadecimal characters from the installer or scan the QR. If you scanned first, tap **Pair MS43Pi-… in Android**, pair the matching device and return to the app. Tap **Connect securely**. The phone protects the saved code with Android Keystore. **Forget saved Pi** removes it from the app. Remove the Bluetooth bond separately in Android settings if needed.

**Why camera access?** Only **Scan pairing QR** needs it. The scanner decodes the code locally. Declining camera access leaves manual pairing available. The app has no Android internet permission. It uses the system document picker for files and opens the activation site in the phone's external browser. Normal Wi-Fi and mobile data settings can stay as they are.

## Wired SSH and optional Wi-Fi

Use the onboard Ethernet port or the Wi-Fi network selected during card preparation. Both request local IPv4 addresses under `ms43pi`. The Pi does not install an internet gateway for either connection. The installer works offline with a local Flasher package.

1. In the connected Android app, open **Settings → SSH**. Select the command under Ethernet or Wi-Fi. Earlier APKs show only **Wired SSH**.
2. From the same local network, run `ssh ms43pi@<address>`. Check the Ed25519 host fingerprint against Settings before accepting it. Use the initial password supplied with your build.
3. This is a maintenance account with password-authenticated sudo. Keep it off untrusted networks and never forward port 22 to the internet.

The SSH login, host key and maintenance home directory persist on the card. The OS overlay resets on reboot. Reimaging creates a fresh SSH identity and resets the login. Root SSH and SSH forwarding are disabled. The Android app communicates over Bluetooth and has no SSH credentials.

## Update the Pi over Ethernet or Wi-Fi

Use the updater in an extracted kit on a trusted LAN. It requires Python 3.11+ and the OpenSSH client (`ssh` and `scp`). Enter an IPv4 address from **Settings → SSH**. Verify the SSH fingerprint on first use. OpenSSH and sudo may ask for the maintenance password separately.

The commands below show the normal sequence. Replace the example address with the Pi's address. Run one command at a time.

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

The package updates the Pi logger, Bluetooth application, Tuner code and board helper. It keeps the operating system, official Flasher, pairing, credentials, licences and recorded files in place. The Android APK is installed separately. Cards need an update loader from the same builder. Earlier development images without a loader require migration first. See the [build notes](docs/BUILD.md).

## Pi supply and radio

On a Pi 3B+, the first kernel undervoltage alarm lowers the maximum CPU frequency to 900 MHz for the rest of that boot if the CPU supports it. A lower existing limit is respected. The normal limit returns at the next boot unless voltage drops again. **Settings → Diagnostics** displays the CPU limit and the time since the last alarm. A warning stays visible across all tabs and both desktops for 30 seconds after low voltage is detected.

Avoid ECU writes on unstable power. Lowering the clock may reduce load, but the absence of an alarm cannot guarantee adequate power. See [Raspberry Pi power requirements](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#power-supply). Shut down from Settings before disconnecting power.

After repeated controller reset timeouts the Pi can reinitialise its stalled onboard Bluetooth UART. This keeps the USB adapter, recording process and desktop session in place. The phone reconnects using its saved credentials.

## Use the six tabs

| Tab | What to do |
| --- | --- |
| Dashboard | Choose Engine, Fuel, Ignition or VANOS. Edit the preset using the full list of 96 channels. Tap a gauge to graph it. Stale and unavailable readings are marked. Target AFR is the ECU command. This definition has no measured AFR. |
| Logs | Browse recorded sessions by duration and size. Download a CSV through Android's document picker. The app verifies the saved copy by SHA-256. A download of an active session is a snapshot. |
| Tuning | Open Tune, Compare, Live sensors, Live tuning, Performance or Fun in the actual Pi application. Upload a 512 KiB BIN and matching XDF for table editing. Compare uses a second full BIN. The available live controls depend on ECU firmware. |
| Flashing | Start the official program, use the activation steps below, or resume its existing session. Starting the viewer does not initiate a read or a write. |
| Files | Transfer 64 KiB calibration or 512 KiB full BINs, XDFs up to 32 MiB and saved reads. Choose the Pi's Files or Reads directory when saving in the desktop. Use short filenames with letters, digits, spaces, dots, underscores, hyphens or parentheses. |
| Settings | Pair, select the USB adapter, check storage, clock, sample count and current owner, or shut down the Pi. A single supported FTDI adapter is selected automatically. Choose manually when multiple candidates are present. |

The logger starts without the phone when a compatible ECU responds. Elapsed time is monotonic. The CSV marks clock sync separately so offline data recorded before the phone set the clock stays identifiable. Storage warnings begin below 10% or 96 MiB free, whichever is larger. Recording pauses below 64 MiB. Old drives stay on the card. Back up the data before maintenance.

Opening a desktop hands it exclusive control of USB. In Tuner, the appliance records incoming samples independently of Tuner’s own **Start log** control. Look for **Recording** in the Android app and confirm the current drive under **Logs**. Flasher suspends logging.

Use the viewer toolbar for landscape, zoom, touch and keyboard. When zoomed, drag with **Pan on** and switch to **Pan off** to tap controls. Leaving the viewer or losing Bluetooth leaves the desktop running. To release USB, finish any operation and close the program **inside the desktop**. The standalone logger resumes. Use **Settings → Shut down Pi** before disconnecting power.

## Activate MS4X Flasher

1. With the adapter and ECU connected, select **Flashing → Open activation in Flasher**. In the official window, select **Identify**, wait for the activation message, then tap **Check** in the viewer.
2. Return to **Flashing** and copy the hardware ID. If retrieval fails, use the ID visible in the official window. It must come from the target Pi.
3. Select **Generate licence ↗** to open [MS4X activation](https://activation.ms4x.net/) in the phone browser. This step requires internet on the phone. Download the licence and use **Import licence.lic** to send it to the Pi.
4. Resume Flasher and choose **Settings → Load License**. Use **Fill picker**, check the path and press **Select** or **Open** in the official picker. If needed, browse to `/var/lib/ms43/home/Activation/candidate.lic`.
5. Close the program in the desktop and open it again. Select **Identify**, then **Check**. The app keeps an imported file unverified until the official program provides evidence of acceptance. A rejected file can be replaced. Store licences and card backups privately.

## Further information

See [build instructions](docs/BUILD.md), [verification and outstanding hardware checks](docs/VERIFICATION.md) and [third-party notices](notices/THIRD_PARTY.md). The card stores the Bluetooth secret and application data locally. Physical access to it exposes that data. Keep credentials, captures, signatures, BINs and licence files out of version control.
