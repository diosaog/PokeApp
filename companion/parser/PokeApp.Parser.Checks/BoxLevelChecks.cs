using PKHeX.Core;
using PokeApp.Parser;
using System.Text.Json;
using System.Text.Json.Nodes;

// «Caja 4» on in-memory copies of the retained public contributor fixtures
// (never a player's save). Box 4 holds every growth curve, a randomized
// moveset, one exactly at the level, one above it and an egg; Boxes 3 and 5
// hold low-level neighbours. Proves that only those below the level rise, only
// their experience changes, nothing else in the save moves, and every refusal.
internal static class BoxLevelChecks
{
    private const int Box = 3, Level = 55;
    private static int checks;
    private static void Check(bool value, string label)
    {
        if (!value) throw new Exception(label);
        checks++;
    }
    private static JsonObject Node(object value) => JsonSerializer.SerializeToNode(value, Inspection.Json)!.AsObject();
    private static JsonObject Execute(JsonObject request, bool verify = false)
        => Node(NativeWrite.Execute(JsonSerializer.SerializeToUtf8Bytes(request), verify));
    private static string? Error(JsonObject response) => response["error"]?.GetValue<string>();
    private static JsonObject Inspect(byte[] source, int box = Box) => Node(NativeBoxLevel.Inspect(JsonSerializer.SerializeToUtf8Bytes(
        new JsonObject { ["schema_version"] = 1, ["source_base64"] = Convert.ToBase64String(source), ["box_index"] = box })));

    private static PKM Member(SaveFile save, ushort species, byte level, uint pid)
    {
        var p = TrainingChecks.Specimen(save);
        p.Species = species; p.PID = pid; p.EncryptionConstant = pid ^ 0x5A5A5A5A; p.Nickname = "Caja" + species; p.IsNicknamed = true;
        p.Move1 = 221; p.Move2 = 14; p.Move3 = 87; p.Move4 = 394; // moves it never learns, as in the League's saves
        p.EXP = Experience.GetEXP(level, p.PersonalInfo.EXPGrowth) + (level < 100 ? 1u : 0u); // mid-level progress
        p.HeldItem = 234; p.RefreshChecksum();
        return p;
    }
    private static void PutBox(SaveFile save, PKM? p, int box, int slot)
        => save.WriteBoxSlot(p ?? save.BlankPKM, save.Data.AsSpan(save.GetBoxSlotOffset(box, slot), 232));
    private static byte[] Write(SaveFile save) => (byte[])typeof(TrainingChecks).GetMethod("WriteFixture",
        System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static)!.Invoke(null, [save])!;

    private static JsonObject Request(byte[] source, int[] slots, int level = Level, int box = Box, Action<JsonNode>? edit = null)
    {
        var save = SaveUtil.GetVariantSAV((byte[])source.Clone())!;
        var request = new JsonObject
        {
            ["schema_version"] = 1, ["source_base64"] = Convert.ToBase64String(source),
            ["intent"] = new JsonObject
            {
                ["game"] = save.Version.ToString(), ["expected_sha256"] = NativeWrite.Hash(source),
                ["trainer_key"] = NativeWrite.TrainerKey(save),
                ["mutation"] = new JsonObject
                {
                    ["kind"] = "level_box", ["box_index"] = box, ["level"] = level,
                    ["slot_indexes"] = JsonSerializer.SerializeToNode(slots),
                    ["attempt"] = "a4740000-0000-4000-8000-000000000004",
                },
            },
        };
        edit?.Invoke(request["intent"]!);
        return request;
    }
    private static void Reject(JsonObject request, string code, string label, bool verify = false)
    {
        var response = Execute(request, verify);
        Check(response["status"]!.GetValue<string>() == "rejected" && response["output_base64"] is null
              && Error(response) == code, label + ": " + Error(response));
    }

    public static void Run(string fixtureRoot, string outputRoot)
    {
        Directory.CreateDirectory(outputRoot);
        // One species per growth curve: medium fast, erratic, fluctuating, medium slow, fast, slow.
        ushort[] curves = [25, 313, 314, 1, 35, 149];
        foreach (string game in new[] { "X", "Y", "OR", "AS", "SN", "MN", "US", "UM" })
        {
            var derived = SaveUtil.GetVariantSAV(File.ReadAllBytes(Path.Combine(fixtureRoot, game, "prepared")))!;
            Check(derived.Version.ToString() == game, game + " fixture game");
            for (int slot = 0; slot < 30; slot++) { PutBox(derived, null, Box, slot); }
            var growths = new HashSet<byte>();
            int[] slots = [0, 1, 7, 15, 22, 29];
            for (int i = 0; i < curves.Length; i++)
            {
                var p = Member(derived, curves[i], (byte)(10 + i * 8), 0x11110000u + (uint)i);
                growths.Add(p.PersonalInfo.EXPGrowth);
                PutBox(derived, p, Box, slots[i]);
            }
            Check(growths.Count == 6, game + " fixture covers the six growth curves");
            PutBox(derived, Member(derived, 448, Level, 0x22220001), Box, 2);      // exactly at the level (+1 exp)
            PutBox(derived, Member(derived, 445, 80, 0x22220002), Box, 3);         // above the level: never lowered
            var egg = Member(derived, 175, 1, 0x22220003); egg.IsEgg = true; egg.RefreshChecksum();
            PutBox(derived, egg, Box, 4);
            PutBox(derived, Member(derived, 25, 5, 0x22220004), Box - 1, 29);      // neighbours stay as they are
            PutBox(derived, Member(derived, 25, 5, 0x22220005), Box + 1, 0);
            if (derived is SAV6XY xy) xy.Badges = 0b0011_1111;
            if (derived is SAV6AO ao) ao.Badges = 0b0000_0001;
            derived.PartyData = [TrainingChecks.Specimen(derived)];
            var source = Write(derived);
            var parsed = SaveUtil.GetVariantSAV((byte[])source.Clone())!;

            var info = Inspect(source)["semantic_diff"]!;
            var seen = info["slots"]!.AsArray();
            Check(info["badges"]?.GetValue<int>() == (parsed is SAV6XY ? 6 : parsed is SAV6AO ? 1 : null), game + " badges");
            Check(info["party_levels"]!.GetValue<int>() == 1 && info["party_level_mismatches"]!.GetValue<int>() == 0,
                  game + " the game's own party level agrees with the growth curve");
            Check(seen.Select(e => e!["slot_index"]!.GetValue<int>()).SequenceEqual([0, 1, 2, 3, 4, 7, 15, 22, 29])
                  && seen.Select(e => e!["level"]!.GetValue<int>()).SequenceEqual([10, 18, 55, 80, 0, 26, 34, 42, 50])
                  && seen.Single(e => !e!["eligible"]!.GetValue<bool>())!["is_egg"]!.GetValue<bool>(),
                  game + " Box 4 lists its occupied slots with their level; the egg is not eligible");

            var request = Request(source, slots);
            var response = Execute(request);
            Check(response["status"]!.GetValue<string>() == "prepared", game + " prepared: " + Error(response));
            var output = Convert.FromBase64String(response["output_base64"]!.GetValue<string>());
            var verify = request.DeepClone().AsObject(); verify["output_base64"] = Convert.ToBase64String(output);
            Check(Execute(verify, true)["status"]!.GetValue<string>() == "verified", game + " independent verify");
            var after = SaveUtil.GetVariantSAV((byte[])output.Clone())!;
            foreach (int slot in slots)
            {
                var before = parsed.GetBoxSlotAtIndex(Box, slot); var now = after.GetBoxSlotAtIndex(Box, slot);
                Check(now.CurrentLevel == Level && now.ChecksumValid
                      && now.EXP == Experience.GetEXP(Level, before.PersonalInfo.EXPGrowth)
                      && Experience.GetLevel(now.EXP - 1, before.PersonalInfo.EXPGrowth) == Level - 1,
                      game + $" slot {slot} is exactly at the start of level {Level}");
                Check(Enumerable.Range(0, before.Data.Length).Where(i => before.Data[i] != now.Data[i])
                      .All(i => i is 6 or 7 or >= 0x10 and < 0x14), game + $" slot {slot} only experience (+checksum) changed");
                Check(now.Species == before.Species && now.PID == before.PID && now.Move1 == 221 && now.Move4 == 394
                      && now.HeldItem == 234 && now.Nickname == before.Nickname && now.CurrentFriendship == before.CurrentFriendship,
                      game + $" slot {slot} identity, moves, item and friendship preserved");
            }
            Check(Enumerable.Range(0, parsed.BoxCount).All(b => Enumerable.Range(0, 30).All(s => b == Box && slots.Contains(s)
                      || parsed.GetBoxSlotAtIndex(b, s).Data.AsSpan().SequenceEqual(after.GetBoxSlotAtIndex(b, s).Data)))
                  && Enumerable.Range(0, parsed.PartyCount).All(i =>
                      parsed.GetPartySlotAtIndex(i).Data.AsSpan().SequenceEqual(after.GetPartySlotAtIndex(i).Data)),
                  game + " party, every other box, the egg and those at or above the level unchanged");
            Check(after is not SAV7 || NativeSignature.VerifySave(output), game + " signature valid");

            // Every refusal: nothing is prepared.
            Reject(Request(output, slots), "STALE_MUTATION", game + " repeat: nobody is below the level any more");
            Reject(Request(source, [0, 1, 7, 15, 22]), "STALE_MUTATION", game + " one of them left out");
            Reject(Request(source, [0, 1, 2, 7, 15, 22, 29]), "STALE_MUTATION", game + " one already at the level");
            Reject(Request(source, [0, 1, 3, 7, 15, 22, 29]), "STALE_MUTATION", game + " one above the level is never lowered");
            Reject(Request(source, [0, 1, 4, 7, 15, 22, 29]), "STALE_MUTATION", game + " an egg");
            Reject(Request(source, [0, 1, 5, 7, 15, 22, 29]), "STALE_MUTATION", game + " an empty slot");
            Reject(Request(source, slots, box: 4), "STALE_MUTATION", game + " another box");
            Reject(Request(source, slots, edit: i => i["expected_sha256"] = new string('0', 64)), "STALE_SOURCE", game + " save changed since read");
            Reject(Request(source, slots, edit: i => i["trainer_key"] = new string('0', 64)), "WRONG_TRAINER", game + " another trainer's save");
            foreach (var (level, box, list, label) in new (int, int, int[], string)[]
                { (1, Box, slots, "level 1"), (101, Box, slots, "level 101"), (Level, 32, slots, "box 33"), (Level, Box, [], "no slot"),
                  (Level, Box, [1, 0], "unordered"), (Level, Box, [0, 0], "repeated"), (Level, Box, [0, 30], "slot 31") })
                Reject(Request(source, list, level, box), "INVALID_REQUEST", game + " " + label);
            Reject(Request(source, slots, edit: i => i["mutation"]!["attempt"] = "x"), "INVALID_REQUEST", game + " attempt");

            // Forged outputs with valid checksums are refused by the verifier.
            foreach (var (label, forge) in new (string, Action<SaveFile>)[]
            {
                ("one level more", s => Tamper(s, Box, 0, p => p.EXP = Experience.GetEXP(Level + 1, p.PersonalInfo.EXPGrowth))),
                ("a move changed", s => Tamper(s, Box, 0, p => p.Move1 = 57)),
                ("the egg hatched", s => Tamper(s, Box, 4, p => p.IsEgg = false)),
                ("a neighbour box raised", s => Tamper(s, Box + 1, 0, p => p.EXP = Experience.GetEXP(Level, p.PersonalInfo.EXPGrowth))),
            })
            {
                var forged = SaveUtil.GetVariantSAV((byte[])output.Clone())!;
                forge(forged);
                var bad = request.DeepClone().AsObject(); bad["output_base64"] = Convert.ToBase64String(Write(forged));
                Reject(bad, "UNEXPECTED_DIFF", game + " forged: " + label, true);
            }
            if (game is "Y" or "OR" or "US") File.WriteAllBytes(Path.Combine(outputRoot, game + "-source.sav"), source);
        }
        Console.WriteLine($"PASS box level: {checks} checks across 8 games");
    }

    private static void Tamper(SaveFile save, int box, int slot, Action<PKM> change)
    {
        var p = save.GetBoxSlotAtIndex(box, slot); change(p); p.RefreshChecksum(); PutBox(save, p, box, slot);
    }
}
