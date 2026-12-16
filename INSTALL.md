# Install MS43 Pi

> [!WARNING]
> **Bench verification covers one MS43 only.** Operation with a running engine or on the road remains unverified. Every function can behave unexpectedly. Use at your own risk. Installation erases the entire selected SD-Card. Back it up first.

These steps take you from a complete development kit to your first recording. The Pi needs no screen. Installing the Pi software does not program the ECU.

## 1. Get the right files

| What you have | What to do |
|---|---|
| `MS43-Pi-dev.zip` and its matching `.sha256` | Follow the steps below for a new SD-Card. |
| `MS43-Pi-OS-Sources-…` ZIPs and index | Optional [OS source downloads](docs/BUILD.md#os-source-archives). Installation skips these files. |
| A Git checkout or GitHub’s source ZIP | Follow [Building MS43 Pi](docs/BUILD.md) from a Git checkout. Use the resulting ZIP in `dist/`. |
| `MS43-Pi-Ethernet-….zip` and an existing compatible SD-Card | Follow [Update the Pi](README.md#update-the-pi-over-ethernet-or-wi-fi). A software update preserves your data. |
| An Android-only release and an already prepared Pi | Open the versioned APK on the phone and choose **Update** to keep your saved pairing. For a first installation, follow [Install the Android app](#5-install-the-android-app) and use the pairing details saved when the SD-Card was written. |

Use a trusted build and obtain its checksum from a trusted source. Set aside a **2 GB SD-Card (2,000 MB) or larger** in microSD format, a reader, a Pi 3B+, a stable power supply, a compatible USB K+DCAN cable and an Android 8 or newer phone with Bluetooth Classic. Disconnect other removable storage. Keep the ECU disconnected while you prepare the SD-Card.

The kit contains device firmware for use with its designated hardware. Review the [firmware terms](notices/THIRD_PARTY.md#firmware-on-the-sd-card) and the original notices in `notices/firmware/` before use.

## 2. Install the computer tools

Install [Python 3.11 or newer](https://www.python.org/downloads/) and [Raspberry Pi Imager](https://www.raspberrypi.com/software/) with its command-line interface. The kit supplies its own installer. Leave the Imager desktop app closed. On Windows, ensure the Python launcher or `python.exe` is on PATH.

The installer normally downloads and verifies [MS4X Flasher 1.6.1](https://github.com/ms4x-net/ms4x_flasher/releases/tag/v1.6.1) from the publisher. For offline preparation append one option to the install command in step 3.

- `--no-flasher` skips the optional program. Logging, the dashboard and Tuner still work.
- `--flasher-deb "path/to/ms4x-flasher_1.6.1_amd64.deb"` uses the official local package. Use the specified AMD64 package even for this ARM Pi. The kit includes a private compatibility runtime for that version.

## 3. Verify and run the installer

Pick your computer’s operating system. Stop if the checksum differs. Back up the entire SD-Card, unlock it and insert it in the reader.

### Windows

1. Open PowerShell in the folder containing the two downloaded files. Run the following and compare the two SHA-256 values, ignoring letter case.

   ```powershell
   Get-FileHash .\MS43-Pi-dev.zip -Algorithm SHA256
   Get-Content .\MS43-Pi-dev.zip.sha256
   ```

2. If the verified ZIP has an **Unblock** checkbox under **Properties**, select it before extracting. Choose **Extract All**. Open an Administrator PowerShell terminal in the extracted folder containing `Install-MS43Pi.ps1`, `image.json` and `MS43-Pi.apk`.
3. List eligible SD-Cards. These commands apply [RemoteSigned](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_execution_policies?view=powershell-5.1) only to the launched process.

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\Install-MS43Pi.ps1 --list
   ```

4. If the correct SD-Card appears, start the interactive installer.

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\Install-MS43Pi.ps1
   ```

### Linux

1. Open a terminal in the folder containing the ZIP and checksum. Run these commands one at a time. Continue only if the first prints **OK**.

   ```sh
   sha256sum --check MS43-Pi-dev.zip.sha256
   unzip MS43-Pi-dev.zip
   cd MS43-Pi-dev
   ```

2. Unmount every partition on the target SD-Card using your desktop’s disk manager. Leave the reader connected. List eligible SD-Cards.

   ```sh
   ./install-ms43pi.sh --list
   ```

3. If the correct SD-Card appears, run the installer as your normal user. It requests elevated access when needed.

   ```sh
   ./install-ms43pi.sh
   ```

   If the extracted script lost its executable bit, use `sh install-ms43pi.sh`.

## 4. Write the SD-Card

1. Match the displayed **device path, model and capacity** to the SD-Card. Type its list number. Press Enter at this prompt to cancel if you are unsure.
2. Choose a **total image size**. Press Enter for automatic expansion to the entire SD-Card at first boot. Type `min` to keep the smallest layout or a number such as `1792` to reserve that many MiB and leave the rest unallocated. The installer reports the actual minimum. Smaller layouts leave less space for logs.
3. For optional Wi-Fi SSH, enter the WPA2-Personal SSID and password once each. The password stays hidden. Press Enter at the SSID prompt to skip Wi-Fi.
4. Review the selected target again. Type the exact erase phrase shown by the installer. Wait for **Image written and verified**. Decline any operating-system prompt to format partitions.
5. Save the **Bluetooth device name, manual code and QR** privately before closing the terminal. The QR contains the same pairing secret. The code is unique to this installation. Safely eject the SD-Card.

The [Pi 3B+ needs a Wi-Fi region](https://www.raspberrypi.com/documentation/computers/configuration.html#enable-wireless-networking-set-wlan-country). Check the region shown before the write. It comes from Windows regional settings or the Linux time zone. If the installer cannot determine it or the Pi will be used elsewhere, run the command again with `--wifi-country SE` for Sweden or the appropriate two-letter code. Use `--no-wifi` to skip Wi-Fi or `--dry-run --wifi --no-flasher` to try setup without writing an SD-Card.

## 5. Install the Android app

1. Copy `MS43-Pi.apk` from the extracted kit to the phone, for example to **Downloads** using USB file transfer.
2. Open it from the phone’s file manager. If prompted, allow that file manager to install apps from this source, then tap **Install**. You can turn that permission back off afterwards.
3. Open **MS43 Pi → Settings**. Tap **Allow Bluetooth** and grant Nearby devices access if requested. The camera is optional and used only to scan the installer QR.

For an upgrade, install the new APK over the existing one using the same builder’s signing identity. Uninstalling first clears the app’s saved pairing information.

## 6. Boot and pair without a screen

1. With the Pi off, insert the verified SD-Card. Plug the USB cable into the Pi. Connect the other end to the bench ECU. Power the Pi and allow time for first boot and storage setup.
2. In Android **Bluetooth → Pair new device**, select the exact `MS43Pi-…` name printed by the installer and confirm pairing on the phone. The pairing window lasts three minutes from Bluetooth startup.
3. Return to MS43 Pi **Settings**, tap **Refresh** and select that same paired device. Scan the installer QR or type the 32 hexadecimal characters from the manual code. Tap **Connect securely**. If you scanned first, use **Pair MS43Pi-… in Android**, then return to the app.
4. Look for **Authenticated** and check **USB adapter**. One supported FTDI adapter is selected automatically.

## 7. Check the first recording

Power the bench ECU and look at **Dashboard**. On a stationary bench, zero RPM is expected. Check that the sample count increases in **Settings → Diagnostics** and a CSV appears in **Logs**.

For Tuner, use **Files** to supply your own matching files and open **Tuning**. For the official Flasher, follow [licence activation](README.md#activate-ms4x-flasher). Neither is needed to verify the logger. Close desktop applications inside their viewer to return the cable to the logger.

Before removing Pi power, finish transfers and any ECU operation, close the desktop and use **Settings → Shut down Pi**.

## Optional SSH access

See the [default SSH login](README.md#default-ssh-login). Use a trusted network and check the Pi’s host fingerprint in **Settings → SSH**. Connect to the Ethernet or Wi-Fi address shown there. Run `passwd` in your SSH session to choose your own password. It persists across restarts. A fresh SD-Card resets the login and creates a new host key.

## Check the active map

Install the matching APK and Pi update together. When **Dashboard** shows fresh samples, open **Maps**. Close Tuner or Flasher inside its desktop first. On firmware 0.5 with three slots, the tab shows the ECU's confirmed slot. On steering-wheel and pedal builds, use the vehicle controls. Single-map firmware has no slot to show.

Only the separate isolated bench build accepts slot changes from Android. See [map switching and limits](README.md#firmware-05-and-map-switching). For three-slot editing, upload the XDF generated alongside the full BIN. The matching XDF may still use the FW04 layout name. The installer and Ethernet updater never install ECU firmware.

## Troubleshooting

| Symptom | Check |
|---|---|
| The SD-Card is absent or protected | Check the lock, reinsert the reader and run `--list`. On Linux unmount all SD-Card partitions first. Keep Imager’s system-drive checks enabled. |
| Imager cannot be found | Add `--imager "full path to the executable"`. On Windows, look for `C:\Program Files\Raspberry Pi Ltd\Imager\rpi-imager.exe`. |
| The Pi is missing from Bluetooth | Stay near the Pi. If the initial pairing window expired, restart the idle Pi to reopen it. A screen on the Pi is unnecessary. |
| **Connect securely** stays grey | The app needs both a code and a matching **paired** device. Confirm the bond in Android, return to Settings, tap Refresh and select the name from this SD-Card. |
| The old pairing stopped working after reimaging | Forget the old Pi in the app and Android Bluetooth settings. Pair the new device using its new code. |
| No data despite a Bluetooth connection | Check ECU power, cable selection, compatible firmware and whether a desktop still owns USB. Closing the viewer alone leaves the program running. |
| No Wi-Fi address | Check the installer settings and use Ethernet for maintenance. Earlier Ethernet-only images need fresh SD-Card preparation for Wi-Fi. |
| Low voltage warning | Finish the current operation safely and check the supply and cable. Avoid beginning an ECU write while power is unstable. |
