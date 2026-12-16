#!/usr/bin/env python3
"""Build the pinned, slot-aware MS43 Tuner for the Pi and the host test rig."""
import argparse
from pathlib import Path
import shutil
import subprocess as sp
import tarfile

from channels import ROOT, ADX, catalogue
from credits import PI_NOTICES, copy_notices
import overlay

REV = "08c18552047249063d06bacfa6c1431907410bdc"
URL = "https://github.com/raph559/MS43_TUNER.git"
DEFINITIONS = (ADX, "ms43x001_live_inputs.json", "ms43x001_map_use.json")
BUILD = ROOT / ".build"
TREE = BUILD / "tuner.git"
PROJECTS = ("src/MS43Logger.Core", "src/MS43Logger.AvaloniaApp")
BRIDGE = ("PiBridge.cs", "PiMaps.cs")
SRC = BUILD / "tuner-source"
CHANGE_NOTICE = "Modified by MS43 Pi contributors on 2026-12-16. See TUNER_CHANGES.md. GPL-3.0-only."


def run(*args, **kwargs):
    return sp.run(args, check=True, **kwargs)


def replace(path, old, new, count=1):
    text = path.read_text()
    if text.count(old) != count:
        raise ValueError(f"Tuner source changed in {path.name}: {old[:36]}")
    path.write_text(text.replace(old, new))


def export():
    if not TREE.exists():
        run("git", "init", "--bare", "--quiet", TREE)
    if sp.run(["git", "-C", TREE, "cat-file", "-e", REV], capture_output=True).returncode:
        run("git", "-C", TREE, "fetch", "--depth=1", "--no-tags", URL, REV)
    if run("git", "-C", TREE, "rev-parse", REV + "^{commit}", text=True, capture_output=True).stdout.strip() != REV:
        raise ValueError("Wrong upstream revision")
    if SRC.exists():
        shutil.rmtree(SRC)
    SRC.mkdir()
    with sp.Popen(["git", "-C", TREE, "archive", REV, *PROJECTS, "LICENSE", "NOTICE.md",
                   *("definitions/" + name for name in DEFINITIONS)], stdout=sp.PIPE) as archive:
        with tarfile.open(fileobj=archive.stdout, mode="r|") as tf:
            tf.extractall(SRC, filter="data")
        if archive.wait():
            raise ValueError("Export failed")
    import json
    if catalogue(SRC / "definitions" / ADX) != json.loads((ROOT / "pi/ms43pi/channels.json").read_text()):
        raise ValueError("Run tools/channels.py after reviewing the ADX")
    for source in overlay.SOURCES:
        (SRC / source).parent.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / source, SRC / source)
    (SRC / "definitions" / overlay.NAME).write_bytes(overlay.generate(SRC / overlay.TABLE))
    core = SRC / "src/MS43Logger.Core"
    app = SRC / "src/MS43Logger.AvaloniaApp"
    loader = core / "LiveTuning/OverlayCatalogue.cs"
    replace(loader, '"live_overlay_byte_maps.json"', f'"{overlay.NAME}"')
    # The existing signed loader replaces two DLLs. Its apphost, resource URIs
    # and immutable .deps.json must keep the original Pi assembly name.
    project = app / "MS43Logger.AvaloniaApp.csproj"
    replace(project, "<AssemblyName>MS43Tuner</AssemblyName>",
            "<AssemblyName>MS43Logger.AvaloniaApp</AssemblyName>")
    resources = {"App.axaml": 3, "App.axaml.cs": 1, "MainWindow.axaml": 1, "Views/MapWindow.axaml": 1}
    for path, count in resources.items():
        replace(app / path, "avares://MS43Tuner/", "avares://MS43Logger.AvaloniaApp/", count)
    for variant in ["22", "25", "30"]:
        replace(core / "BundledDefinitions.cs",
                f'            ["b{variant}"] = "Siemens_MS43_Extended_Log_v2.9_M54B{variant}.adx",\n', '')
    # Keep serial reads inside the current frame while draining buffered replies.
    run("git", "apply", "--no-index", "--unidiff-zero", "--directory=" + str(SRC.relative_to(ROOT)),
        "logger/ds2-block-reads.patch", cwd=ROOT)
    # Clock correction from the phone must never lengthen a timeout.
    replace(core / "Ds2Session.cs", "DateTime.UtcNow.AddMilliseconds(expectedResponse.ListenTimeout)",
            "Environment.TickCount64 + expectedResponse.ListenTimeout")
    replace(core / "Ds2Session.cs", "DateTime.UtcNow <= deadline", "Environment.TickCount64 <= deadline", 4)
    replace(core / "Ds2Session.cs", "DateTime deadline", "long deadline", 3)
    vm = app / "MainWindowViewModel.cs"
    replace(vm, '"b22", "b25", "b30", "ms43x"', '"ms43x"')
    replace(vm, '_selectedVariant = "b30"', '_selectedVariant = "ms43x"')
    replace(vm, 'ports ?? SerialPort.GetPortNames', 'ports ?? PiBridge.Ports')
    replace(vm, "            WriteCsvRow(sample.Values, sample.Payload);",
            "            PiBridge.Emit(sample);\n            WriteCsvRow(sample.Values, sample.Payload);")
    replace(app / "MainWindow.axaml.cs", "await Shell.StartAsync();", "await PiBridge.Start(Shell);")
    replace(app / "Program.cs", """public static void Main(string[] args) => BuildAvaloniaApp()
        .StartWithClassicDesktopLifetime(args);""", """public static int Main(string[] args)
    {
        if (args is ["--record", var port]) return PiBridge.Record(port).GetAwaiter().GetResult();
        if (args is ["--catalogue"]) return PiBridge.Describe();
        return BuildAvaloniaApp().StartWithClassicDesktopLifetime(args);
    }""")
    for path in (loader, core / "BundledDefinitions.cs", core / "Ds2Session.cs", vm,
                 app / "MainWindow.axaml.cs", app / "Program.cs", project, *(app / path for path in resources)):
        source = path.read_text(encoding="utf-8-sig")
        notice = "// " + CHANGE_NOTICE if path.suffix == ".cs" else f"<!-- {CHANGE_NOTICE} -->"
        path.write_text(notice + "\n" + source, encoding="utf-8")
    shutil.copyfile(ROOT / "notices/TUNER_CHANGES.md", SRC / "TUNER_CHANGES.md")
    for source in BRIDGE:
        shutil.copyfile(ROOT / "logger" / source, app / source)
    shutil.copyfile(ROOT / "logger/Directory.Build.props", SRC / "src/Directory.Build.props")
    for folder in (app, core):
        shutil.copyfile(ROOT / "logger" / (folder.name + ".lock.json"), folder / "packages.lock.json")
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", action="store_true", help="Also build native binaries for local tests")
    args = parser.parse_args()
    app = export()
    for rid, dest in [("linux-arm64", "publish")] + ([("linux-x64", "host")] if args.host else []):
        target = BUILD / dest
        if target.exists():
            shutil.rmtree(target)
        run("dotnet", "restore", app, "--locked-mode")
        run("dotnet", "publish", app, "-c", "Release", "--self-contained", "true", "-r", rid,
            "--no-restore", "-o", target, "-p:DebugType=None", "-p:ContinuousIntegrationBuild=true",
            "-p:PathMap=" + str(SRC) + "=/src")
        overlay.check_core((target / "MS43Logger.Core.dll").read_bytes())
        for file in ("LICENSE", "NOTICE.md", "TUNER_CHANGES.md"):
            shutil.copyfile(SRC / file, target / file)
        copy_notices(target / "notices", PI_NOTICES)


if __name__ == "__main__":
    main()
