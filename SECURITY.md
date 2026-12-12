# Security and safe reporting

MS43 Pi is experimental. Physical ECU testing is limited to one bench-connected MS43. No running engine or vehicle has been tested. Any function can behave unexpectedly. Use at your own risk.

## Reporting a problem privately

Use **Security → Report a vulnerability** on the [repository](https://github.com/IvanFogel/ms43-pi) when [private reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability) is available. If that option is missing, open an issue asking **only** for a private contact channel. Keep the details private until a maintainer responds.

Include the software revision, APK version, Pi model, affected feature, expected and observed behavior, impact and a minimal reproduction using synthetic inputs. Avoid reproducing a problem on a vehicle or by initiating an ECU write. This is a development project with no supported production release. The current development branch is the target for fixes.

Never post VINs, ECU dumps, calibration files, traces, activation IDs or licences, pairing codes or QR images, SSH credentials, signing keys, Wi-Fi details, full logs or SD-Card images. Check screenshots for device names, network details and file paths.

## Protect your installation

- Use the Pi on an isolated, trusted network. The [documented default login](README.md#default-ssh-login) has sudo access. Change its password with `passwd` over SSH, verify the host fingerprint against the authenticated Android display and keep SSH off the public internet.
- Treat the pairing QR and manual code like a key. An authenticated phone can operate Tuner and Flasher. Android Bluetooth pairing and the app’s pairing secret are separate. If the code leaks, preserve any required data privately and prepare a fresh SD-Card to rotate the secret.
- Treat the SD-Card, a full backup and any personalized image as confidential. They may contain Wi-Fi credentials, licence material and identifiable ECU data. See [Data and permissions](PRIVACY.md).
- Install only builds from a trusted source. Check the kit checksum through a trusted channel. Pin the Pi’s SSH key and verify the signed update and running revision before confirmation.
- Keep Android and Pi update signing keys outside the repository. Never include a private key or the password hash used for the operator’s image in source archives, reports or CI output.
- Close an idle desktop inside the remote application before maintenance. Disconnecting the phone leaves the application running. Never cut power to interrupt a flash or restart the Pi mid-operation.
