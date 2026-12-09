using PKHeX.Core;
using PokeApp.Parser;
using System.Text.Json;
using System.Text.Json.Nodes;

// Administración › Avisos reads every pouch: a watched object is seen wherever
// it sits, also where the game would never put it (an Ability Capsule among the
// Key Items, the Medicine or the Berries). Derived copies of public fixtures only.
internal static class AuditPouchChecks
{
    private const ushort AbilityCapsule = 645;

    public static void Run(string fixtureRoot, string outputRoot)
    {
        int checks = 0;
        void Check(bool ok, string label) { if (!ok) throw new Exception(label); checks++; }
        JsonNode Snapshot(byte[] save) => JsonSerializer.SerializeToNode(NativeAudit.Snapshot(JsonSerializer.SerializeToUtf8Bytes(
            new JsonObject { ["schema_version"] = 1, ["source_base64"] = Convert.ToBase64String(save) })), Inspection.Json)!;
        int Count(JsonNode snapshot, string? pouch = null) => snapshot["semantic_diff"]!["pouches"]!.AsArray()
            .Where(p => pouch is null || p!["type"]!.GetValue<string>() == pouch)
            .SelectMany(p => p!["items"]!.AsArray())
            .Where(i => i!["id"]!.GetValue<int>() == AbilityCapsule)
            .Sum(i => i!["count"]!.GetValue<int>());

        var games = new List<object>();
        int resignRejected = 0;
        foreach (var game in new[] { "X", "Y", "OR", "AS", "SN", "MN", "US", "UM" })
        {
            var source = File.ReadAllBytes(Path.Combine(fixtureRoot, game, "prepared"));
            var baseline = Snapshot(source);
            Check(baseline["status"]!.GetValue<string>() == "inspected", game + " baseline read");
            int before = Count(baseline);
            var seen = new List<string>();
            foreach (var type in SaveUtil.GetVariantSAV((byte[])source.Clone())!.Inventory.Select(p => p.Type).Distinct().ToArray())
            {
                // Gen7 re-signing is content-dependent: try a few counts and
                // keep the first output the parser accepts as an intact save.
                JsonNode? read = null;
                int placed = 0;
                foreach (var count in new[] { 1, 2, 3, 4, 5 })
                {
                    var save = SaveUtil.GetVariantSAV((byte[])source.Clone())!;
                    var pouches = save.Inventory;
                    var pouch = pouches.First(p => p.Type == type);
                    // A full pouch (some fixtures own every TM and Berry) gives up its last slot.
                    var slot = pouch.Items.FirstOrDefault(i => i.Index == 0) ?? pouch.Items.LastOrDefault();
                    if (slot is null || slot.Index == AbilityCapsule) break;
                    slot.Index = AbilityCapsule;
                    slot.SetNewDetails(count);
                    slot.Count = count;
                    save.Inventory = pouches;
                    var snapshot = Snapshot(save.Write());
                    if (snapshot["status"]!.GetValue<string>() != "inspected") { resignRejected++; continue; }
                    read = snapshot;
                    placed = count;
                    break;
                }
                if (read is null) continue;
                Check(Count(read, type.ToString()) >= placed, $"{game} capsule in {type} is read in that pouch");
                Check(Count(read) == before + placed, $"{game} capsule in {type} adds exactly {placed}");
                seen.Add(type.ToString());
            }
            Check(seen.Contains("KeyItems") && seen.Contains("Medicine") && seen.Contains("Berries"), game + " unusual pouches covered");
            games.Add(new { game, baseline_capsules = before, pouches = seen });
        }
        Directory.CreateDirectory(outputRoot);
        File.WriteAllText(Path.Combine(outputRoot, "audit-pouch-checks.json"),
            JsonSerializer.Serialize(new { status = "PASS", checks, gen7_resign_retries = resignRejected, games }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"PASS {checks} audit pouch checks across 8 titles; {resignRejected} Gen7 re-sign retries");
    }
}
