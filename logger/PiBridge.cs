// MS43 Pi contributors, 2026-12-16. Integration for raph559/MS43_TUNER c2b186c.
// SPDX-License-Identifier: GPL-3.0-only
// The logger and desktop use the same decoder and emit the same sample stream.
using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using Avalonia.Threading;
using MS43Logger.Core;
using MS43Logger.Core.LiveTuning;

namespace MS43Logger.AvaloniaApp;

internal static class PiBridge
{
    static string? Runtime => Environment.GetEnvironmentVariable("MS43_RUNTIME");
    static string? Port => Environment.GetEnvironmentVariable("MS43_PORT");

    internal static string[] Ports() => Port is { Length: > 0 } path && File.Exists(path) ? [path] : [];

    internal static void Emit(LiveSample sample)
    {
        var row = sample.Values.Where(x => double.IsFinite(x.Value))
            .ToDictionary(x => x.Definition.Id, x => Math.Round(x.Value, Math.Clamp(x.Definition.DigitCount, 0, 6)));
        Console.WriteLine("@sample " + JsonSerializer.Serialize(row));
    }

    // One session per process. The supervisor re-enumerates USB before retrying,
    // so even a replug that changes the tty number is handled without a phone.
    internal static async Task<int> Record(string port)
    {
        var definition = BundledDefinitions.Load("ms43x");
        using var cancel = new CancellationTokenSource();
        var maps = new PiMaps();
        _ = Task.Run(() => {
            try
            {
                while (Console.ReadLine() is { } line && line.StartsWith("@map ", StringComparison.Ordinal))
                    maps.Submit(line[5..]);
            }
            finally { cancel.Cancel(); }
        });
        try
        {
            using var session = Ds2Session.Create(definition, port);
            session.Connect();
            var logger = new LiveLogger();
            logger.SampleReceived += (_, sample) => {
                Emit(sample);
                if (!cancel.IsCancellationRequested) maps.Poll(session, sample);
            };
            logger.Failed += (_, error) => Console.Error.WriteLine("Poll stopped: " + error.GetType().Name);
            await logger.RunAsync(session, definition, definition.Values, cancel.Token);
            return cancel.IsCancellationRequested ? 0 : 1;
        }
        catch (Exception error) when (error is IOException or TimeoutException or InvalidOperationException
                or UnauthorizedAccessException or ArgumentException)
        {
            Console.Error.WriteLine("Adapter unavailable: " + error.GetType().Name);
            return 2;
        }
    }

    internal static int Describe()
    {
        var def = BundledDefinitions.Load("ms43x");
        var headers = new[] { (10, 4), (10, 5), (11, 0), (11, 1) }
            .Select(v => new OverlayHeader(v.Item1, 0, 0, 0, 0, v.Item2))
            .Where(OverlayProtocol.IsCurrent);
        Console.WriteLine(JsonSerializer.Serialize(new {
            variants = BundledDefinitions.Variants, channels = def.Values.Select(x => x.Id),
            sha256 = BundledDefinitions.Sha256("ms43x"),
            baseMapCount = OverlayCatalogue.BaseMaps.Count, maxWrite = OverlayProtocol.MostWrite,
            overlays = headers.ToDictionary(h => $"{h.Version}.{h.Minor}", h => new {
                name = h.Name, magic = 0xC000 | OverlayProtocol.MagicLow(h),
                switchName = h is { Version: 11, Minor: 1 } ? (h with { HasMapSwitch = true }).Name : null,
                budget = OverlayLayout.For(h).Budget, maps = OverlayCatalogue.For(h)
            })
        }));
        return 0;
    }

    // Commands are limited to navigation and opening local files. Sending edits,
    // saving a calibration or clearing a diagnostic always requires the original UI.
    private sealed record Navigation(string id, string page, string? bin, string? xdf, string? compare);

    internal static async Task Start(ShellViewModel shell)
    {
        if (Runtime is not { } dir) { await shell.StartAsync(); return; }
        var inbox = Path.Combine(dir, "tune.json");
        var result = Path.Combine(dir, "tune-result.json");
        var timer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(400) };
        string? last = null;
        bool busy = false;
        int retries = 0;
        bool tried = false;
        async Task Tick()
        {
            if (busy) return;
            busy = true;
            try
            {
                if (File.Exists(inbox))
                {
                    var n = JsonSerializer.Deserialize<Navigation>(await File.ReadAllTextAsync(inbox));
                    if (n is not null && n.id != last)
                    {
                        last = n.id;
                        var message = await Navigate(shell, n);
                        await File.WriteAllTextAsync(result + ".tmp", JsonSerializer.Serialize(new { n.id, message }));
                        File.Move(result + ".tmp", result, true);
                    }
                }
                var live = shell.Live;
                if (live.IsConnected || live.IsReconnecting) tried = true;
                // Retry a failed initial connection. Upstream reconnects after
                // a successful session and honours an intentional Disconnect.
                if (!tried && !live.IsConnecting && Port is { Length: > 0 } && retries-- <= 0)
                {
                    retries = 7;
                    live.RefreshPorts();
                    if (live.SelectedPort is not null)
                        await live.ConnectAsync();
                    if (live.IsConnected) tried = true;
                }
            }
            catch (Exception error)
            {
                Console.Error.WriteLine("Tuner navigation: " + error.GetType().Name);
            }
            finally { busy = false; }
        }
        timer.Tick += async (_, _) => await Tick();
        timer.Start();
        await Tick();
    }

    private static async Task<string> Navigate(ShellViewModel shell, Navigation request)
    {
        if (request.bin is not null)
        {
            if (shell.Tune.HasUnsavedChanges || shell.Tune.IsBusy)
                return "Save or finish the current edit in Tuner first.";
            string? path = request.bin;
            await shell.Tune.OpenAsync(path, request.xdf);
            if (shell.Tune.Document is null || shell.Tune.HasErrorBanner || shell.Tune.NeedsXdf)
            {
                shell.SelectedTab = ShellViewModel.TuneTab;
                return "Check the BIN and XDF in Tuner.";
            }
        }
        shell.SelectedTab = request.page switch {
            "compare" => ShellViewModel.CompareTab, "live" => ShellViewModel.LiveTuningTab,
            "fun" => ShellViewModel.FunTab, "performance" => ShellViewModel.PerformanceTab,
            "sensors" => ShellViewModel.LiveTab, _ => ShellViewModel.TuneTab
        };
        if (request.compare is not null && !shell.Compare.OpenB(request.compare))
            return "Check the comparison file in Tuner.";
        return shell.SelectedTab;
    }
}
