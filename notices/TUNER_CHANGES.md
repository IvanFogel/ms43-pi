# MS43 Pi changes to MS43 Tuner

**Modified 16 December 2026 by the MS43 Pi contributors.** The upstream work is copyright © 2026 [raph559](https://github.com/raph559). The Tuner code and our changes are licensed under GNU GPL version 3 only (`GPL-3.0-only`). There is no warranty.

We start with [MS43 Tuner at c2b186c](https://github.com/raph559/MS43_TUNER/tree/c2b186c267eef4d069f78fa51ace7731d53cfe45). The build keeps the original [licence](https://github.com/raph559/MS43_TUNER/blob/c2b186c267eef4d069f78fa51ace7731d53cfe45/LICENSE) and [notice](https://github.com/raph559/MS43_TUNER/blob/c2b186c267eef4d069f78fa51ace7731d53cfe45/NOTICE.md) in the source export and installed application. The original notice describes the full upstream project. This export contains only the files needed for the Pi edition.

| File in the export | Pi integration |
|---|---|
| `MS43Logger.Core/BundledDefinitions.cs` | Select only the MS4X Dev Team’s MS43X001 ADX. The three Extended Log definitions with no stated licence are excluded. |
| `MS43Logger.Core/LiveTuning/OverlayCatalogue.cs` | Load `definitions/ms43pi_overlay.json` generated from the firmware 0.5 byte map table. Keep upstream’s version-specific layouts, sparse VE zones and reserved IDs. |
| `MS43Logger.Core/Ds2Session.cs` | Use monotonic deadlines and [read buffered DS2 replies in blocks](https://github.com/raph559/MS43_TUNER/pull/11). The source patch is in `logger/ds2-block-reads.patch`. |
| Desktop project, App, MainWindow and MapWindow resources | Preserve the assembly name and resource paths expected by the app host already installed on the Pi. |
| `MS43Logger.AvaloniaApp/PiMaps.cs` | Read the active H4SW slot between samples and verify confirmed isolated bench selections. |
| `MS43Logger.AvaloniaApp/MainWindowViewModel.cs` | Select the MS43X001 variant, use the Pi-selected serial port and send samples to the logger. |
| `MS43Logger.AvaloniaApp/MainWindow.axaml.cs` | Use the Pi bridge to launch the workspace. |
| `MS43Logger.AvaloniaApp/Program.cs` | Add standalone recording and catalogue entry points alongside the desktop. |
| `MS43Logger.AvaloniaApp/PiBridge.cs` | New bridge for recording, channel and map descriptions, workspace selection and file references. |
| `Directory.Build.props` and NuGet lock files | Pin dependencies and build settings for the ARM64 appliance and x64 tests. |

The export omits the upstream CLI, tests, scripts, documentation, overlay JSON and unrelated definitions. It preserves the MS43X001 ADX, live inputs, map-use rules, UI and icon under the terms documented by their authors. No ECU binary or XDF is supplied.

## Live overlay map source

The [firmware 0.5 byte map table](https://github.com/raph559/MS43X001_CUSTOM/blob/077c5de2f39ba8172ee52e33b1d14d9b138e6984/overlay/src/live_overlay_catalogue.inc#L1-L126) is copyright © 2026 [raph559](https://github.com/raph559), based on the [MS4X project’s MS43X001](https://github.com/ms4x-net/MS43X-Custom-Firmware). The [overlay licence](https://github.com/raph559/MS43X001_CUSTOM/blob/077c5de2f39ba8172ee52e33b1d14d9b138e6984/README.md#license) is GPL-3.0-only. The GPL text is included in `LICENSE`.

On 16 December 2026 the MS43 Pi contributors extracted the table header and 124 unmodified rows into `logger/overlay_byte_maps.inc`, retaining the copyright notice and adding source information. Our generator converts the page and offset to a byte address and exports only the ID, name, address and byte count. Both source archives include the excerpt and generator. Run `python3 tools/overlay.py` from either archive’s root to print the generated JSON offline.

## Source archives

The integration source contains `tools/tuner.py`, `tools/channels.py` and `logger/`. In a built kit, `sources/ms43-tuner-pi.tar.gz` contains the resulting modified sources. `sources/ms43-pi.tar.gz` contains the integration scripts and `docs/BUILD.md`. The ADX is provided by the [MS4X Dev Team](https://github.com/ms4x-net/MS43X-Custom-Firmware/blob/8782120b1917205728be0935c56f58d87f26e823/MS43X001/definitions/Siemens_MS43_MS43X001_Logging.adx).
