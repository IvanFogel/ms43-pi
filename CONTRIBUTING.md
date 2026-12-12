# Contributing to MS43 Pi

Use a short-lived branch and describe one change per pull request. Open a discussion in an issue before making a large change to the Bluetooth protocol, storage format, firmware support or installer. See [security reporting](SECURITY.md) for private concerns.

## Before submitting

1. Read the [bench limitations](README.md) and [build notes](docs/BUILD.md). You can run most unit tests without a Pi or ECU. Build the Tuner, APK and blank image for the corresponding integration checks.
2. Run the tests relevant to the change. Include the environment, commands, results and any skipped checks. Distinguish an emulator, a virtual SD-Card, a physical bench ECU and an actual vehicle. No ECU write is needed for a contribution.
3. Keep personal files out of commits, examples and reports. Use synthetic data. Review `git diff --cached` before committing. Keep private credentials, activation IDs, ECU binaries, XDFs, logs, images and screenshots of pairing details out of the repository.
4. Preserve offline operation, authenticated pairing, exclusive USB ownership, recording continuity, explicit erase confirmation, protected-drive checks, signature verification and rollback. Changes to a data format need a compatibility or migration test.
5. Link every borrowed component to its author, exact source and licence in [third-party notices](notices/THIRD_PARTY.md). Preserve upstream notices and identify any changes with a date. Only submit material you have the right to contribute. Original contributions are under [GPL-3.0-only](LICENSE). Third-party work keeps its original terms.

## Typical checks

Run these from the repository root in a prepared build environment.

```sh
git diff --check
PYTHONPATH="$PWD/pi" python3 -m unittest discover -s tests -v
android/gradlew -p android :app:testDebugUnitTest :app:lintRelease
pwsh -NoLogo -NoProfile -NonInteractive -File tests/test_windows.ps1
```

See [verification](docs/VERIFICATION.md) for virtual media and hardware procedures. Never forward a real disk or USB adapter into a destructive test fixture. Avoid testing while driving.

Maintainers can use the [release checklist](docs/RELEASE.md) to review source and binary distributions separately.
