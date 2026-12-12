# Data and permissions

The Android app talks to the Pi over Bluetooth Classic. It requests no Android internet permission. The Pi records locally and can run without a phone or network connection.

| Data | Where it goes | How to manage it |
|---|---|---|
| Bluetooth bond and pairing secret | The installer prints a unique device name, manual code and QR. Android keeps the Bluetooth address and protects the saved secret with an Android Keystore key. The Pi stores pairing state on its data partition. | **Forget saved Pi** removes the app’s saved link. Remove the Bluetooth bond separately in Android settings. A fresh SD-Card generates new credentials. |
| Camera | The optional scanner reads the installer QR on the phone. MS43 Pi stores no camera images. | Deny camera access and type the code manually. |
| Nearby devices | The app lists paired Bluetooth devices and connects to the selected Pi. | Use Android’s permission settings. Bluetooth access is required to connect. |
| ECU data | The Pi keeps CSV logs, uploaded files and saved reads on its data partition. They can contain identifying information. Recording can continue after the phone disconnects. | Use **Logs** and **Files** to save copies. The app uses the Android document picker. A cloud storage provider selected there may sync your files. |
| Activation | The Pi holds Flasher’s hardware ID, activation state and imported licence. **Copy hardware ID** uses the phone clipboard. **Generate licence** opens the [publisher’s site](https://activation.ms4x.net/) in a separate browser. | Share the ID only with the intended activation service. Keep the licence and exports private. |
| Wi-Fi and SSH | Ethernet uses local DHCP. Optional Wi-Fi saves the SSID and a derived WPA2 key on the SD-Card. The Pi stores the maintenance password hash and SSH host key locally. | Skip the SSID prompt to leave Wi-Fi disabled. The derived key can provide network access. Protect the SD-Card and backups. |
| Time | Android can send its clock value to the Pi. CSVs include elapsed time and a clock-sync indicator. | See **Settings → Diagnostics**. |

Building the kit downloads dependencies. SD-Card preparation downloads the optional official Flasher unless a local package or `--no-flasher` is selected. In **Settings → Credits and licences**, you can read the bundled notices offline or open the source links in your browser. External websites and document providers have their own privacy policies. MS43 Pi includes no remote log uploader, analytics service or cloud account.

For support, provide version numbers, a description and a minimal synthetic example. Review [security reporting](SECURITY.md) before sharing any diagnostics.
