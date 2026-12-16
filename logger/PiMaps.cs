// MS43 Pi contributors, 2026-12-16. SPDX-License-Identifier: GPL-3.0-only
// Use the logger's DS2 line only between samples. No background session or keepalive.
using System;
using System.Buffers.Binary;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;
using System.Threading;
using MS43Logger.Core;
using MS43Logger.Core.LiveTuning;

namespace MS43Logger.AvaloniaApp;

internal sealed class PiMaps
{
    private sealed record Query(string id, string link, int slot, int expected, string? token)
    {
        internal long Received { get; } = Environment.TickCount64;
    }

    private sealed record Result(string mode, int? slot, string detail, string? token = null, bool changed = false);
    private Query? pending;
    private string? ticket;
    private string? link;
    private int observed;
    private long expires;

    internal void Submit(string json)
    {
        // The supervisor sends one request at a time. Never accumulate changes through a lost link.
        Interlocked.Exchange(ref pending, JsonSerializer.Deserialize<Query>(json));
    }

    internal void Poll(IDs2Line line, LiveSample sample)
    {
        if (Interlocked.Exchange(ref pending, null) is not { } query) return;
        Result result;
        try { result = Handle(line, sample, query); }
        catch (Exception ex) when (ex is IOException or TimeoutException or InvalidDataException
            or InvalidOperationException or ArgumentException or Ds2RefusedException)
        {
            result = new("unknown", null, "Could not verify the active slot. Check the ECU connection.");
        }
        if (result.token is null) ticket = null;
        Console.WriteLine("@map " + JsonSerializer.Serialize(new { query.id, result }));
    }

    private static int ReadSlot(IDs2Line line, MapSwitchInfo info)
    {
        var word = BinaryPrimitives.ReadUInt16LittleEndian(line.Read(info.SlotAddress, 2));
        var slot = OverlayMapSwitch.DecodeSlot(word);
        // An unreadable word is not proof that slot 1 is active.
        if (OverlayMapSwitch.EncodeSlot(slot) != word) throw new InvalidDataException();
        return slot;
    }

    private Result Handle(IDs2Line line, LiveSample sample, Query query)
    {
        if (link != query.link)
        {
            ticket = null;
            link = query.link;
        }
        var bytes = line.Read(OverlayContract.HeaderAddress, 16);
        var header = OverlayHeader.Parse(bytes);
        if (header is not { Version: 11, Minor: 1, CodeStart: 0xB55C })
            return new("unsupported", null, "Slot display requires firmware 0.5 with the three-slot map switch.");
        var maps = OverlayCatalogue.For(header);
        if (bytes[14] != OverlayProtocol.MagicLow(header) || bytes[15] != 0xC0 ||
            header.TableCount != maps.Count || header.CodeEnd <= header.CodeStart ||
            header.CodeEnd + maps.Count * 8 > header.DataEnd ||
            OverlayMapSwitch.Detect(line, header, out _) is not { } info)
            return new("unknown", null, "The firmware and calibration layout could not be verified.");
        var slot = ReadSlot(line, info);
        if (!info.SupportsBenchSelect)
            return info.Mode == MapSwitchMode.Live
                ? new("wheel", slot, "Use the steering-wheel controls to change slots.")
                : new("pedal", slot, "Use the pedal controls to change slots.");

        bool Zero(string id) => sample.Values.Any(v => v.Definition.Id == id && v.Value == 0);
        if (!Zero("N") || !Zero("VS"))
            return new("bench", slot, "Selection requires zero RPM and zero speed.");
        var now = Environment.TickCount64;
        if (query.slot == 0)
        {
            if (ticket is null || slot != observed || now >= expires)
                ticket = RandomNumberGenerator.GetHexString(16);
            observed = slot;
            expires = now + 3000;
            return new("bench", slot, "Isolated bench only. Clear live edits before switching.", ticket);
        }

        if (query.slot is < 1 or > 3 || query.slot == slot || query.expected != slot || observed != slot ||
            ticket is null || query.token != ticket || now >= expires || now - query.Received > 1000)
            return new("bench", slot, "Slot or connection changed. Review the current slot.");
        ticket = null;

        // Verify the actual catalogue before a change. Ordinary status reads only use DS2 memory reads.
        var tables = OverlayHeader.ParseTableList(line.Read(0xC0000 + header.CodeEnd, maps.Count * 8));
        if (!tables.SequenceEqual(maps.Select(m => (m.Address, m.Bytes, m.Flags))))
            return new("bench", slot, "The live map catalogue did not match.");
        var status = OverlayMemory.ReadStatus(line, header.Version, OverlayLayout.For(header));
        if (status.Running || status.Tables.Any(m => m.State != OverlayState.Free) ||
            status.Limiter is { Enabled: true } or { Confirmed: true })
            return new("bench", slot, "Stop the engine and clear all live edits in Tuner first.");
        bool Expired() => Environment.TickCount64 >= expires || Environment.TickCount64 - query.Received > 2000;
        if (ReadSlot(line, info) != slot || Expired())
            return new("unknown", null, "Slot check expired. Review the current slot.");

        // Bind a fresh session to the observed slot. No retry after an uncertain reply.
        uint session;
        do { session = BitConverter.ToUInt32(RandomNumberGenerator.GetBytes(4)); } while (session == 0);
        var opened = OverlayProtocol.Response(line.Request(OverlayProtocol.Open(session, slot)));
        if (opened.Reason != null || opened.Revision != 0)
            return new("unknown", null, "The ECU declined the session. Check the active slot.");
        if (Expired())
            return new("unknown", null, "Slot check expired. Review the current slot.");
        var reply = OverlayProtocol.SelectSlotResponse(line.Request(
            OverlayProtocol.SelectSlot(query.slot, session, opened.Revision)));
        var current = ReadSlot(line, info);
        if (reply.Reason != null || reply.Slot != query.slot || current != query.slot)
            return new("bench", current, "The ECU did not confirm the requested slot. Check the active slot.");
        return new("bench", current, $"Slot {current} verified.", changed: true);
    }
}
