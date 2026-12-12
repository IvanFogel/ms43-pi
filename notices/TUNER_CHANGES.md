# MS43 Pi changes to MS43 Tuner

**Modified 12 December 2026 by the MS43 Pi contributors.** The upstream work is copyright © 2026 [raph559](https://github.com/raph559). The Tuner code and our changes are licensed under GNU GPL version 3 only (`GPL-3.0-only`). There is no warranty.

We start with [MS43 Tuner v0.2.0](https://github.com/raph559/MS43_TUNER/tree/6152f7c83fd85b20de7371f29c10a096292617c9). The build keeps the original [licence](https://github.com/raph559/MS43_TUNER/blob/6152f7c83fd85b20de7371f29c10a096292617c9/LICENSE) and [notice](https://github.com/raph559/MS43_TUNER/blob/6152f7c83fd85b20de7371f29c10a096292617c9/NOTICE.md) in the source export and installed application. The original notice describes the full upstream project. This export contains only the files needed for the Pi edition.

| File in the export | Pi integration |
|---|---|
| `MS43Logger.Core/BundledDefinitions.cs` | Select only the MS4X Dev Team’s MS43X001 ADX. The three Extended Log definitions with no stated licence are excluded. |
| `MS43Logger.Core/Ds2Session.cs` | Use monotonic time for serial deadlines so a clock correction cannot extend a read. |
| `MS43Logger.AvaloniaApp/MainWindowViewModel.cs` | Select the MS43X001 variant, use the Pi-selected serial port and send samples to the logger. |
| `MS43Logger.AvaloniaApp/MainWindow.axaml.cs` | Use the Pi bridge to launch the workspace. |
| `MS43Logger.AvaloniaApp/Program.cs` | Add standalone recording and catalogue entry points alongside the desktop. |
| `MS43Logger.AvaloniaApp/PiBridge.cs` | New bridge for recording, channel descriptions, workspace selection and file references. |
| `Directory.Build.props` and NuGet lock files | Pin dependencies and build settings for the ARM64 appliance and x64 tests. |

The export omits the upstream CLI, tests, scripts, documentation and unrelated definitions. It preserves the MS43X001 ADX, map data, UI and icon under the terms documented by their authors. No ECU binary or XDF is supplied.

The integration source contains `tools/tuner.py`, `tools/channels.py` and `logger/`. In a built kit, `sources/ms43-tuner-pi.tar.gz` contains the resulting modified sources. `sources/ms43-pi.tar.gz` contains the integration scripts and `docs/BUILD.md`. The ADX is provided by the [MS4X Dev Team](https://github.com/ms4x-net/MS43X-Custom-Firmware/blob/8782120b1917205728be0935c56f58d87f26e823/MS43X001/definitions/Siemens_MS43_MS43X001_Logging.adx).
