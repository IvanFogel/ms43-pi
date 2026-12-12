# Release checklist

Start with the exact commit you intend to share. Record its full hash and the tests performed. The current bench results apply to one MS43. No running engine or road testing has been performed.

## Before opening the source repository

- Check the default branch and read the rendered [README](../README.md), [installation guide](../INSTALL.md), [licence](../LICENSE) and [credits](../notices/THIRD_PARTY.md). Check each borrowed component against its original source, notice and change history.
- Review all branches, tags, history, author details, file paths and Git LFS objects. Scan the entire reachable history with a redacting secret scanner. Inspect findings manually. If a real secret leaked, revoke or rotate it before publishing.
- Review GitHub issues, comments, pull requests, release files, build logs, artifacts and links for private data. Follow [safe reporting](../SECURITY.md). Enable private vulnerability reporting when available.
- The development SSH login is deliberately documented. Check any Pi using it before sharing the project. Keep the network isolated and change the password over SSH as appropriate. Never publish active keys, pairing details or personalised images.
- Check the intended visibility separately. Publishing the source does not require uploading any binaries.

## Before sharing a binary build

1. Build from the reviewed commit using [the build guide](BUILD.md). Keep signing keys private. Verify signatures and checksums, test both installers on disposable media and exercise update confirmation and rollback. Record the [test scope](VERIFICATION.md) including skipped checks.
2. Check both ZIPs for matching source, notices and licences. [Regenerate the overlay catalogue](BUILD.md#live-overlay-catalogue) from the bundled table, check its digest against `image.json` and compare the rebuilt Tuner DLLs with the signed package. Arrange the corresponding sources and any required installation information for the exact versions shipped. A package list alone is insufficient.
3. Check that the OS image is blank and the APK contains the expected offline assets. Exclude the official Flasher executable and activation data, personal ECU files, Wi-Fi profiles, device identities, logs and private signing material.
4. Publish only the intended build files, matching checksums, applicable sources and release notes. Include the bench-only warning, known limitations, minimum SD-Card size and recovery steps.
