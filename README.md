# MS43 Pi

Offline Raspberry Pi 3B+ appliance and native Android companion for Siemens MS43.
This private development branch is for bench testing. Physical Pi acceptance is pending.

The Pi runs the standalone logger, MS43 Tuner and an optional separately acquired
MS4X Flasher. The phone uses Bluetooth Classic for live gauges, transfers and a
private desktop. All ECU traffic stays on the Pi’s USB cable.

- **Dashboard** has 96 channels from the MS43X001 definition and four editable presets.
- **Logs** downloads CSV snapshots and checks the saved document against the Pi’s SHA-256.
- **Tuning** opens Tune, Compare, Live sensors, Live tuning, Performance and Fun in MS43 Tuner.
- **Flashing** assists with the official licence workflow and opens the official desktop.
- **Files** transfers calibrations, XDF definitions and saved reads.
- **Settings** handles pairing, USB selection, storage, clock status and shutdown.

The installer supports automatic growth, the smallest fixed image and a fixed
total size in MiB. Pairing credentials are generated individually for each card.
The repository excludes images, personal BINs, saved reads, keys and licences.
