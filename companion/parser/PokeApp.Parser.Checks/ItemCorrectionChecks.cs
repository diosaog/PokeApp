using PKHeX.Core;
using PokeApp.Parser;
using System.Text.Json;
using System.Text.Json.Nodes;

// Derived retained public fixtures only. No live save or account is opened.
internal static class ItemCorrectionChecks
{
    public static void Run(string fixtureRoot, string outputRoot)
    {
        int checks = 0;
        void Check(bool ok, string label) { if (!ok) throw new Exception(label); checks++; }
        JsonNode Node(object value) => JsonSerializer.SerializeToNode(value, Inspection.Json)!;
        string Error(JsonNode result) => result["status"]!.GetValue<string>() == "rejected" ? result["error"]!.GetValue<string>() : "OK";
        JsonObject Request(byte[] source, string game, int wrong, int right)
        {
            var save = SaveUtil.GetVariantSAV((byte[])source.Clone())!;
            return new JsonObject
            {
                ["schema_version"] = 1, ["source_base64"] = Convert.ToBase64String(source),
                ["intent"] = new JsonObject
                {
                    ["game"] = game, ["expected_sha256"] = NativeWrite.Hash(source), ["trainer_key"] = NativeWrite.TrainerKey(save),
                    ["mutation"] = new JsonObject
                    {
                        ["kind"] = "correct_item_delivery", ["from_item"] = "zoom_lens", ["to_item"] = "wide_lens",
                        ["expected_from_count"] = wrong, ["expected_to_count"] = right,
                        ["purchase_id"] = "c0000000-0000-4000-8000-000000000001",
                        ["correction_id"] = "d0000000-0000-4000-8000-000000000002",
                    },
                },
            };
        }
        JsonNode Apply(JsonObject request, bool verify = false) => Node(NativeWrite.Execute(JsonSerializer.SerializeToUtf8Bytes(request), verify));
        int Count(SaveFile save, int id) => save.Inventory.SelectMany(p => p.Items).Where(i => i.Index == id).Sum(i => i.Count);
        byte[] Fixture(byte[] source, int wrong, int right, bool full = false, bool held = false)
        {
            var save = SaveUtil.GetVariantSAV((byte[])source.Clone())!;
            var pouches = save.Inventory;
            var pouch = pouches.Single(p => p.CanContain(276));
            foreach (var slot in pouch.Items.Where(i => i.Index is 276 or 265)) slot.Clear();
            if (wrong > 0)
            {
                var target = pouch.Items.First(i => i.Index == 0);
                target.Index = 276; target.SetNewDetails(wrong); target.Count = wrong;
            }
            if (right > 0)
            {
                var target = pouch.Items.First(i => i.Index == 0);
                target.Index = 265; target.SetNewDetails(right); target.Count = right;
            }
            if (full)
                foreach (var slot in pouch.Items.Where(i => i.Index == 0))
                {
                    slot.Index = 234; slot.SetNewDetails(1); slot.Count = 1;
                }
            save.Inventory = pouches;
            if (held)
            {
                var party = save.PartyData;
                party[0].HeldItem = 276; party[0].RefreshChecksum(); save.PartyData = party;
            }
            return save.Write();
        }
        var games = new List<object>();
        foreach (var game in new[] { "X", "Y", "OR", "AS", "SN", "MN", "US", "UM" })
        {
            var retained = File.ReadAllBytes(Path.Combine(fixtureRoot, game, "expected"));
            foreach (var (wrong, right, full) in new[] { (1, 0, false), (3, 2, false), (2, 0, false), (1, 2, false), (1, 0, true) })
            {
                var source = Fixture(retained, wrong, right, full);
                var original = (byte[])source.Clone();
                var request = Request(source, game, wrong, right);
                var prepared = Apply(request);
                Check(Error(prepared) == "OK", $"{game} {wrong}/{right} full={full} prepare {Error(prepared)}");
                var output = Convert.FromBase64String(prepared["output_base64"]!.GetValue<string>());
                request["output_base64"] = Convert.ToBase64String(output);
                Check(Error(Apply(request, true)) == "OK", game + " independent native verify");
                var after = SaveUtil.GetVariantSAV((byte[])output.Clone())!;
                Check(Count(after, 276) == wrong - 1 && Count(after, 265) == right + 1, game + " exactly one replaced");
                var before = SaveUtil.GetVariantSAV((byte[])source.Clone())!;
                for (int p = 0; p < before.Inventory.Count; p++)
                    Check(before.Inventory[p].Items.Where(i => i.Index is not (276 or 265)).SequenceEqual(
                          after.Inventory[p].Items.Where(i => i.Index is not (276 or 265)))
                          // A newly emptied/occupied slot is allowed; native byte fence independently preserves every other slot.
                          || before.Inventory[p].Items.Where(i => i.Index != 0 && i.Index is not (276 or 265)).SequenceEqual(
                             after.Inventory[p].Items.Where(i => i.Index != 0 && i.Index is not (276 or 265))), game + " other inventory preserved");
                Check(before.PartyData.Zip(after.PartyData).All(p => p.First.Data.SequenceEqual(p.Second.Data))
                    && before.BoxData.Zip(after.BoxData).All(p => p.First.Data.SequenceEqual(p.Second.Data)), game + " all Pokemon bytes preserved");
                Check(source.SequenceEqual(original), game + " caller source untouched");
                var replay = Request(output, game, wrong, right);
                Check(Error(Apply(replay)) is "STALE_MUTATION" or "CORRECTION_ITEM_MISSING", game + " replay refused");
                var tampered = (byte[])output.Clone(); tampered[0x10] ^= 1;
                request["output_base64"] = Convert.ToBase64String(tampered);
                Check(Error(Apply(request, true)) == "UNEXPECTED_DIFF", game + " unrelated tamper refused");
                var diff = prepared["semantic_diff"]!;
                Check(diff["purchase_id"]!.GetValue<string>() == "c0000000-0000-4000-8000-000000000001"
                    && diff["correction_id"]!.GetValue<string>() == "d0000000-0000-4000-8000-000000000002"
                    && diff["preserved_unrelated"]!.GetValue<bool>(), game + " correction provenance echoed");
            }
            var valid = Fixture(retained, 2, 1);
            var withAttempt = Request(valid, game, 2, 1);
            withAttempt["intent"]!["mutation"]!["attempt"] = "e0000000-0000-4000-8000-000000000003";
            var attempted = Apply(withAttempt);
            Check(Error(attempted) == "OK" && attempted["semantic_diff"]!["attempt"]!.GetValue<string>()
                == "e0000000-0000-4000-8000-000000000003", game + " optional attempt echoed");
            Check(attempted["output_base64"]!.GetValue<string>() == Apply(Request(valid, game, 2, 1))["output_base64"]!.GetValue<string>(),
                game + " attempt does not change native output");
            withAttempt["intent"]!["mutation"]!["attempt"] = "bad";
            Check(Error(Apply(withAttempt)) == "INVALID_REQUEST", game + " malformed optional attempt refused");
            var staleFrom = Request(valid, game, 3, 1);
            Check(Error(Apply(staleFrom)) == "STALE_MUTATION", game + " stale wrong count refused");
            Check(Error(Apply(Request(valid, game, 2, 2))) == "STALE_MUTATION", game + " stale right count refused");
            foreach (var (field, value, error) in new[] {
                ("game", game == "X" ? "Y" : "X", "WRONG_GAME"),
                ("trainer_key", new string('b', 64), "WRONG_TRAINER"),
                ("expected_sha256", new string('a', 64), "STALE_SOURCE") })
            {
                var bad = Request(valid, game, 2, 1); bad["intent"]![field] = value;
                Check(Error(Apply(bad)) == error, game + " " + error);
            }
            var wrongPair = Request(valid, game, 2, 1); wrongPair["intent"]!["mutation"]!["to_item"] = "leftovers";
            Check(Error(Apply(wrongPair)) == "UNSAFE_TARGET", game + " arbitrary pair refused");
            var missing = Request(valid, game, 2, 1); missing["intent"]!["mutation"]!.AsObject().Remove("correction_id");
            Check(Error(Apply(missing)) == "INVALID_REQUEST", game + " correction id required");
            var malformed = Request(valid, game, 2, 1); malformed["intent"]!["mutation"]!["purchase_id"] = "invalid";
            Check(Error(Apply(malformed)) == "INVALID_REQUEST", game + " malformed purchase refused");
            var countType = Request(valid, game, 2, 1); countType["intent"]!["mutation"]!["expected_from_count"] = true;
            Check(Error(Apply(countType)) == "INVALID_REQUEST", game + " noninteger count refused");
            var noWrong = Fixture(retained, 0, 0);
            Check(Error(Apply(Request(noWrong, game, 0, 0))) == "CORRECTION_ITEM_MISSING", game + " no wrong object refused");
            var onlyHeld = Fixture(retained, 0, 0, held: true);
            Check(Error(Apply(Request(onlyHeld, game, 0, 0))) == "CORRECTION_ITEM_MISSING", game + " held object never taken");
            var max = Fixture(retained, 1, 999);
            Check(Error(Apply(Request(max, game, 1, 999))) == "INVENTORY_LIMIT", game + " full correct stack refused");
            var noSlot = Fixture(retained, 2, 0, full: true);
            Check(Error(Apply(Request(noSlot, game, 2, 0))) == "INVENTORY_FULL", game + " no free slot refused without removal");
            games.Add(new { game, status = "PASS" });
        }
        Directory.CreateDirectory(outputRoot);
        File.WriteAllText(Path.Combine(outputRoot, "item-correction-checks.json"),
            JsonSerializer.Serialize(new { status = "PASS", checks, games }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"PASS {checks} atomic item-correction checks across eight titles");
    }
}
