using PKHeX.Core;
using PokeApp.Parser;
using System.Text.Json;
using System.Text.Json.Nodes;

// Derived retained public fixtures only; never opens an installed player save.
internal static class BadgeEggChecks
{
    private static int checks;
    private const int Box = 5, Size = 232;
    private const string Reward = "f0000000-0000-4000-8000-000000000001";
    private static readonly string Seed = new('1', 64);
    private static readonly DateOnly Awarded = new(2026, 12, 1);
    private static void Check(bool ok, string label)
    { if (!ok) throw new Exception(label); checks++; }
    private static JsonObject Node(object value) => JsonSerializer.SerializeToNode(value, Inspection.Json)!.AsObject();
    private static JsonObject Copy(JsonObject value) => value.DeepClone().AsObject();
    private static JsonObject Apply(JsonObject request, bool verify = false)
        => Node(NativeWrite.Execute(JsonSerializer.SerializeToUtf8Bytes(request), verify));
    private static JsonObject Capacity(byte[] source) => Node(NativeEggReward.Capacity(JsonSerializer.SerializeToUtf8Bytes(
        new { schema_version = 1, source_base64 = Convert.ToBase64String(source) })));
    private static SaveFile Read(byte[] data) => SaveUtil.GetVariantSAV((byte[])data.Clone())!;
    private static void Put(SaveFile save, PKM p, int box, int slot)
    { p.RefreshChecksum(); save.WriteBoxSlot(p, save.Data.AsSpan(save.GetBoxSlotOffset(box, slot), Size)); }
    private static byte[] Fixture(SaveFile save)
    {
        var bytes = save.Write().ToArray();
        typeof(NativeTraining).GetMethod("NormalizeGeneratedSignature",
            System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static)!
            .Invoke(null, new object[] { bytes, save });
        Check(Node(Inspection.Inspect(bytes))["error"] is null, "strict disposable fixture inspection");
        return bytes;
    }
    private static JsonObject Request(byte[] source, int species = 443)
    {
        var save = Read(source);
        return new JsonObject
        {
            ["schema_version"] = 1, ["source_base64"] = Convert.ToBase64String(source),
            ["intent"] = new JsonObject
            {
                ["game"] = save.Version.ToString(), ["expected_sha256"] = NativeWrite.Hash(source),
                ["trainer_key"] = NativeWrite.TrainerKey(save),
                ["mutation"] = new JsonObject
                {
                    ["kind"] = "grant_badge_egg", ["reward_id"] = Reward, ["species_id"] = species,
                    ["egg_seed"] = Seed, ["awarded_on"] = Awarded.ToString("yyyy-MM-dd"),
                },
            },
        };
    }
    private static void Reject(JsonObject request, string code, string label, bool verify = false)
    {
        var result = Apply(request, verify);
        Check(result["status"]!.GetValue<string>() == "rejected" && result["error"]!.GetValue<string>() == code
            && result["output_base64"] is null, label + ": " + result["error"]);
    }
    private static (byte[] Output, JsonObject Response) Accept(JsonObject request, string label)
    {
        var result = Apply(request);
        Check(result["status"]!.GetValue<string>() == "prepared", label + " prepare: " + result["error"]);
        var output = Convert.FromBase64String(result["output_base64"]!.GetValue<string>());
        var verify = Copy(request); verify["output_base64"] = Convert.ToBase64String(output);
        var verified = Apply(verify, true);
        Check(verified["status"]!.GetValue<string>() == "verified", label + " verify: " + verified["error"]);
        Check(JsonNode.DeepEquals(result["semantic_diff"], verified["semantic_diff"]), label + " stable semantic proof");
        Check(Apply(request)["output_base64"]!.GetValue<string>() == Convert.ToBase64String(output), label + " exact deterministic regeneration");
        Check(Node(Inspection.Inspect(output))["error"] is null, label + " strict native inspection");
        return (output, result);
    }
    private static void Fence(byte[] source, byte[] output, SaveFile save, int slot, string label)
    {
        int offset = save.GetBoxSlotOffset(Box, slot);
        var beef = (SAV_BEEF)save;
        var block = beef.AllBlocks.Single(b => offset >= b.Offset && offset + Size <= b.Offset + b.Length);
        int checksum = source.Length - 0x200 + 0x14 + checked((int)block.ID * 8) + 6;
        int signature = save is SAV7USUM ? 0x6C000 + MemeCrypto.SaveFileSignatureOffset
            : save is SAV7SM ? 0x6BA00 + MemeCrypto.SaveFileSignatureOffset : -1;
        Check(source.Length == output.Length, label + " fixed save length");
        for (int i = 0; i < source.Length; i++)
            if (source[i] != output[i] && !(i >= offset && i < offset + Size || i == checksum || i == checksum + 1
                || signature >= 0 && i >= signature && i < signature + MemeCrypto.SaveFileSignatureLength))
                throw new Exception(label + " unrelated byte changed at " + i.ToString("x"));
        Check(true, label + " independent whole-file byte fence");
        Check(save is not SAV7 || NativeSignature.VerifySave(output), label + " Gen7 original-byte signature");
    }
    public static void Run(string fixtureRoot, string outputRoot)
    {
        Directory.CreateDirectory(outputRoot);
        var report = new List<object>();
        foreach (string game in new[] { "X", "Y", "OR", "AS", "SN", "MN", "US", "UM" })
        {
            string retainedPath = Path.Combine(fixtureRoot, game, "prepared");
            var retained = File.ReadAllBytes(retainedPath); string retainedHash = NativeWrite.Hash(retained);
            var derived = Read(retained); var specimen = TrainingChecks.Specimen(derived);
            // A disposable Y source with exactly two badges also exercises the
            // real server's automatic first milestone, without a player save.
            if (derived is SAV6XY && game == "Y") ((SAV6XY)derived).Badges = 3;
            for (int i = 0; i < 30; i++) Put(derived, derived.BlankPKM, Box, i);
            Put(derived, specimen.Clone(), Box, 0); Put(derived, specimen.Clone(), Box, 2);
            var source = Fixture(derived); var before = Read(source); var original = (byte[])source.Clone();
            var capacity = Capacity(source);
            Check(capacity["status"]!.GetValue<string>() == "inspected" && capacity["game"]!.GetValue<string>() == game
                && capacity["trainer_key"]!.GetValue<string>() == NativeWrite.TrainerKey(before)
                && capacity["source_sha256"]!.GetValue<string>() == NativeWrite.Hash(source), game + " capacity bound to source identity");
            Check(capacity["semantic_diff"]!["box_index"]!.GetValue<int>() == Box
                && capacity["semantic_diff"]!["slot_index"]!.GetValue<int>() == 1
                && capacity["semantic_diff"]!["can_insert"]!.GetValue<bool>(), game + " first free Box6 slot");
            byte[]? firstOutput = null, firstHatched = null; JsonObject? firstResponse = null;
            var hatchReport = new List<object>();
            foreach (int species in new[] { 443, 390, 137, 132, 201 })
            {
                string label = game + " species " + species;
                var request = Request(source, species); var (output, response) = Accept(request, label);
                var after = Read(output); var egg = after.GetBoxSlotAtIndex(Box, 1); var diff = response["semantic_diff"]!;
                Check(egg.Species == species && egg.Form == 0 && egg.IsEgg && egg.CurrentLevel == 1 && egg.EXP == 0
                    && egg.Ability == 54 && egg.AbilityNumber == 1 && egg.OriginalTrainerFriendship == 0
                    && egg.HandlingTrainerFriendship == 0 && egg.CurrentHandler == 0 && egg.ChecksumValid, label + " ready hatch Truant L1 egg");
                Check(egg.OriginalTrainerName == before.OT && egg.TID16 == before.TID16 && egg.SID16 == before.SID16
                    && egg.OriginalTrainerGender == before.Gender && egg.Language == before.Language && egg.Version == before.Version
                    && egg.EggMetDate == Awarded && egg.MetLocation == 0 && egg.MetLevel == 1, label + " immutable award metadata and exact trainer");
                Check(diff["reward_id"]!.GetValue<string>() == Reward && diff["species_id"]!.GetValue<int>() == species
                    && diff["egg_seed"]!.GetValue<string>() == Seed && diff["awarded_on"]!.GetValue<string>() == "2026-12-01"
                    && diff["box_index"]!.GetValue<int>() == Box && diff["slot_index"]!.GetValue<int>() == 1
                    && diff["pokemon_sha256"]!.GetValue<string>() == NativeWrite.Hash(egg.DecryptedBoxData)
                    && diff["ability_id"]!.GetValue<int>() == 54 && diff["hatch_counter"]!.GetValue<int>() == 0
                    && diff["preserved_unrelated"]!.GetValue<bool>() && diff["checksums_valid"]!.GetValue<bool>()
                    && diff["signature_valid"]!.GetValue<bool>(), label + " complete semantic proof");
                Check(before.BoxData.Zip(after.BoxData).Where((_, i) => i != Box * 30 + 1).All(p => p.First.Data.SequenceEqual(p.Second.Data))
                    && before.PartyData.Zip(after.PartyData).All(p => p.First.Data.SequenceEqual(p.Second.Data)), label + " all other Pokemon identical");
                Fence(source, output, before, 1, label);
                var hatched = egg.Clone(); hatched.ForceHatchPKM(after); hatched.RefreshChecksum();
                Check(!hatched.IsEgg && hatched.Species == egg.Species && hatched.Form == egg.Form && hatched.PID == egg.PID
                    && hatched.EncryptionConstant == egg.EncryptionConstant && hatched.Ability == 54 && hatched.AbilityNumber == 1
                    && hatched.Nature == egg.Nature && hatched.Gender == egg.Gender && hatched.CurrentLevel == 1
                    && Enumerable.Range(0, 6).All(i => hatched.GetIV(i) == egg.GetIV(i)) && hatched.ChecksumValid,
                    label + " pinned PKHeX hatch transform preserves chosen individual and ability");
                Check(hatched.OriginalTrainerName == egg.OriginalTrainerName && hatched.TID16 == egg.TID16 && hatched.SID16 == egg.SID16
                    && hatched.OriginalTrainerGender == egg.OriginalTrainerGender && hatched.CurrentHandler == 0
                    && hatched.EggLocation == egg.EggLocation && hatched.EggMetDate == egg.EggMetDate && hatched.MetLevel == 1
                    && hatched.MetLocation > 0 && hatched.MetDate >= Awarded,
                    label + " hatch preserves OT and egg metadata, sets valid hatch met metadata");
                hatchReport.Add(new { species, egg_location = egg.EggLocation, egg_met_date = egg.EggMetDate,
                    met_level = hatched.MetLevel, hatch_met_location = hatched.MetLocation, hatch_met_date = hatched.MetDate,
                    original_trainer_unchanged = true });
                var hatchFixture = Read(output); Put(hatchFixture, hatched, Box, 1); var hatchedBytes = Fixture(hatchFixture);
                var tamper = Copy(request); var badOutput = (byte[])output.Clone(); badOutput[0x10] ^= 1;
                tamper["output_base64"] = Convert.ToBase64String(badOutput); Reject(tamper, "UNEXPECTED_DIFF", label + " unrelated tamper rejected", true);
                foreach (var field in new[] { "egg_seed", "reward_id", "awarded_on", "species_id" })
                {
                    var changed = Copy(request); changed["output_base64"] = Convert.ToBase64String(output);
                    changed["intent"]!["mutation"]![field] = field switch
                    {
                        "egg_seed" => JsonValue.Create(new string('2', 64)), "reward_id" => JsonValue.Create("f0000000-0000-4000-8000-000000000002"),
                        "awarded_on" => JsonValue.Create("2026-12-02"), _ => JsonValue.Create(species == 443 ? 390 : 443),
                    };
                    Reject(changed, "UNEXPECTED_DIFF", label + " verify rejects altered " + field, true);
                }
                Reject(Request(output, species), "EGG_REWARD_COLLISION", label + " retry cannot duplicate reward");
                if (species == 443) { firstOutput = output; firstResponse = response; firstHatched = hatchedBytes; }
            }
            var chosen = Read(firstOutput!).GetBoxSlotAtIndex(Box, 1);
            // Legitimate source changes and a different free slot cannot reroll the reward.
            var moved = Read(source); Put(moved, moved.BlankPKM, Box, 0); var changedSource = Fixture(moved);
            var (changedOutput, _) = Accept(Request(changedSource), game + " changed source and destination");
            Check(Read(changedOutput).GetBoxSlotAtIndex(Box, 0).DecryptedBoxData.SequenceEqual(chosen.DecryptedBoxData), game + " source hash and slot independent PKM");
            foreach (bool pid in new[] { true, false })
            {
                var collision = Read(source); var other = TrainingChecks.Specimen(collision);
                if (pid) other.PID = chosen.PID; else other.EncryptionConstant = chosen.EncryptionConstant;
                Put(collision, other, 0, 3);
                Reject(Request(Fixture(collision)), "EGG_REWARD_COLLISION", game + " " + (pid ? "PID" : "EC") + " collision refuses without reroll");
            }
            var full = Read(source); for (int i = 0; i < 30; i++) Put(full, specimen.Clone(), Box, i);
            var fullBytes = Fixture(full); var fullCapacity = Capacity(fullBytes);
            Check(!fullCapacity["semantic_diff"]!["can_insert"]!.GetValue<bool>() && fullCapacity["semantic_diff"]!["slot_index"] is null,
                game + " full Box6 reports no slot");
            Reject(Request(fullBytes), "EGG_REWARD_BOX_FULL", game + " never falls back to another box");
            foreach (int species in new[] { 144, 150, 151, 489, 490, 493, 716 })
                Reject(Request(source, species), "UNSAFE_TARGET", game + " prohibited species " + species);
            if (before.Generation == 6) Reject(Request(source, 722), "UNSAFE_TARGET", game + " future species refused");
            else Accept(Request(source, 793), game + " Ultra Beast not silently excluded");
            foreach (var (field, value, code) in new[] { ("game", game == "X" ? "Y" : "X", "WRONG_GAME"),
                ("trainer_key", new string('a',64), "WRONG_TRAINER"), ("expected_sha256",new string('a',64),"STALE_SOURCE") })
            { var bad = Request(source); bad["intent"]![field] = value; Reject(bad, code, game + " " + code); }
            foreach (var (field, value) in new[] { ("egg_seed", new string('A',64)), ("egg_seed", "bad"),
                ("awarded_on","1999-12-01"), ("awarded_on","2026-02-30"), ("reward_id","bad") })
            { var bad = Request(source); bad["intent"]!["mutation"]![field] = value; Reject(bad,"INVALID_REQUEST",game + " malformed " + field); }
            var unknown = Request(source); unknown["intent"]!["mutation"]!["slot_index"] = 0;
            Reject(unknown, "INVALID_REQUEST", game + " caller cannot select destination");
            Check(source.SequenceEqual(original) && NativeWrite.Hash(File.ReadAllBytes(retainedPath)) == retainedHash, game + " retained original and caller source untouched");
            string folder = Path.Combine(outputRoot, game); Directory.CreateDirectory(folder);
            File.WriteAllBytes(Path.Combine(folder, "source"), source); File.WriteAllBytes(Path.Combine(folder, "expected"), firstOutput!);
            File.WriteAllBytes(Path.Combine(folder, "expected-hatched"), firstHatched!);
            File.WriteAllText(Path.Combine(folder, "request.json"), Request(source).ToJsonString());
            File.WriteAllText(Path.Combine(folder, "response.json"), firstResponse!.ToJsonString());
            if (game == "Y")
            {
                // Thin contributor-derived input for the real SQL/API proof:
                // Gible is genuinely absent from its entire ownership history.
                var thin = Read(source);
                for (int box = 0; box < thin.BoxCount; box++)
                    for (int slot = 0; slot < thin.BoxSlotCount; slot++) Put(thin, thin.BlankPKM, box, slot);
                thin.PartyData = [specimen.Clone()];
                Put(thin, specimen.Clone(), Box, 0); Put(thin, specimen.Clone(), Box, 2);
                var thinSource = Fixture(thin); var thinRequest = Request(thinSource);
                var (thinOutput, thinResponse) = Accept(thinRequest, "Y thin real-service fixture");
                var thinHatchSave = Read(thinOutput); var thinHatch = thinHatchSave.GetBoxSlotAtIndex(Box, 1);
                thinHatch.ForceHatchPKM(thinHatchSave); Put(thinHatchSave, thinHatch, Box, 1);
                string service = Path.Combine(folder, "service"); Directory.CreateDirectory(service);
                File.WriteAllBytes(Path.Combine(service, "source"), thinSource);
                File.WriteAllBytes(Path.Combine(service, "expected"), thinOutput);
                File.WriteAllBytes(Path.Combine(service, "expected-hatched"), Fixture(thinHatchSave));
                File.WriteAllText(Path.Combine(service, "request.json"), thinRequest.ToJsonString());
                File.WriteAllText(Path.Combine(service, "response.json"), thinResponse.ToJsonString());
            }
            report.Add(new { game, retained_sha256 = retainedHash, source_sha256 = NativeWrite.Hash(source),
                output_sha256 = NativeWrite.Hash(firstOutput!), hatched_sha256 = NativeWrite.Hash(firstHatched!),
                cases = new[] { "Gible", "Chimchar", "Porygon", "Ditto", "Unown" },
                hatch_samples = hatchReport });
        }
        File.WriteAllText(Path.Combine(outputRoot, "report.json"), JsonSerializer.Serialize(new { checks, games = report }, Inspection.Json));
        Console.WriteLine($"PASS badge eggs: {checks} assertions across 8 games; disposable public fixtures only.");
    }
}
