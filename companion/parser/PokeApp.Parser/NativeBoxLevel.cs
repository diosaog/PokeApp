using PKHeX.Core;
using System.Numerics;
using System.Text.Json;
using static PokeApp.Parser.NativeWrite;

namespace PokeApp.Parser;

// «Caja 4» (owner request 2026-12-14): every Pokémon of ONE box below a level
// is raised to it, in place, as one change. The level itself is League policy
// (the next leader's cap minus three) and is decided by the caller; this
// component reports the box and the badges and transforms bytes.
// A boxed Gen 6/7 Pokémon keeps no level, only experience (0x10, 4 bytes): the
// game derives the level from it when the Pokémon leaves the box. So only that
// field and the Pokémon's checksum change. Nothing is ever lowered; eggs and
// locked slots are skipped; no move, evolution or legality is touched.
// It never opens or writes a file.
public static class NativeBoxLevel
{
    private const int StoredSize = 232, Slots = 30, Experience0 = 0x10;
    private static readonly string[] Games = ["X", "Y", "OR", "AS", "SN", "MN", "US", "UM"];
    private sealed record Mutation(int Box, int Level, int[] Slots, string Attempt);

    public static object Inspect(ReadOnlySpan<byte> request)
    {
        try
        {
            if (request.Length is 0 or > MaxRequestBytes) throw new Rejection("INVALID_REQUEST");
            using var document = JsonDocument.Parse(request.ToArray(), new JsonDocumentOptions { MaxDepth = 8 });
            var root = document.RootElement;
            Exact(root, ["schema_version", "source_base64", "box_index"]);
            if (Integer(root, "schema_version") != 1) throw new Rejection("INVALID_REQUEST");
            int box = Integer(root, "box_index");
            var bytes = Bytes(root, "source_base64");
            var save = Validate(bytes);
            RequireBox(save, box);
            // The party keeps both its experience and the level the game itself
            // computed: they prove that this (randomized) game still uses the
            // growth curves the target experience is taken from.
            var party = Enumerable.Range(0, save.PartyCount).Select(save.GetPartySlotAtIndex)
                .Where(p => NativeFriendship.Eligible(save, p) && p.Stat_Level is >= 1 and <= 100).ToArray();
            return new
            {
                SchemaVersion = 1, WriterVersion, Status = "inspected", Error = (string?)null,
                Game = save.Version.ToString(), TrainerKey = NativeWrite.TrainerKey(save),
                SourceSha256 = Hash(bytes), OutputSha256 = (string?)null, OutputBase64 = (string?)null,
                SemanticDiff = new
                {
                    BoxIndex = box,
                    // Alola has no gym badges.
                    Badges = save is SAV6 gen6 ? BitOperations.PopCount((uint)gen6.Badges & 0xFF) : (int?)null,
                    PartyLevels = party.Length,
                    PartyLevelMismatches = party.Count(p => p.CurrentLevel != p.Stat_Level),
                    Slots = Enumerable.Range(0, Slots).Select(slot => (slot, p: save.GetBoxSlotAtIndex(box, slot)))
                        .Where(e => e.p.Species != 0).Select(e => new
                        {
                            SlotIndex = e.slot, Species = (int)e.p.Species, e.p.IsEgg,
                            Eligible = Eligible(save, box, e.slot, e.p),
                            Level = e.p.IsEgg ? 0 : (int)e.p.CurrentLevel,
                        }).ToArray(),
                },
            };
        }
        catch (Rejection e) { return Failure(e.Code); }
        catch (JsonException) { return Failure("INVALID_REQUEST"); }
        catch (FormatException) { return Failure("INVALID_REQUEST"); }
        catch (OverflowException) { return Failure("INVALID_REQUEST"); }
        catch (Exception) { return Failure("WRITE_PREPARATION_FAILED"); }
    }

    internal static object Execute(JsonElement root, bool verify)
    {
        var intent = root.GetProperty("intent");
        Exact(intent, ["game", "expected_sha256", "trainer_key", "mutation"]);
        string game = Text(intent, "game"), trainer = Text(intent, "trainer_key"), expectedHash = Text(intent, "expected_sha256");
        if (!Games.Contains(game, StringComparer.Ordinal)) throw new Rejection("UNSUPPORTED_FORMAT");
        RequireHash(trainer); RequireHash(expectedHash);
        var m = ParseMutation(intent.GetProperty("mutation"));
        var original = Bytes(root, "source_base64");
        var source = Validate(original);
        if (Hash(original) != expectedHash) throw new Rejection("STALE_SOURCE");
        if (source.Version.ToString() != game) throw new Rejection("WRONG_GAME");
        if (NativeWrite.TrainerKey(source) != trainer) throw new Rejection("WRONG_TRAINER");
        RequireBox(source, m.Box);
        // Exactly the Pokémon below the level, all of them and no other.
        var below = Enumerable.Range(0, Slots).Where(slot =>
        {
            var p = source.GetBoxSlotAtIndex(m.Box, slot);
            return Eligible(source, m.Box, slot, p) && p.CurrentLevel < m.Level;
        }).ToArray();
        if (!below.SequenceEqual(m.Slots)) throw new Rejection("STALE_MUTATION");

        var clone = source.Clone();
        int start = clone.GetBoxSlotOffset(m.Box, 0);
        foreach (int slot in m.Slots)
        {
            var before = source.GetBoxSlotAtIndex(m.Box, slot);
            int offset = clone.GetBoxSlotOffset(m.Box, slot);
            if (offset != start + slot * StoredSize) throw new Rejection("UNSUPPORTED_FORMAT");
            // Raw native serialization in place: no import helper may adjust
            // handler, records, forms or the Pokédex.
            clone.WriteBoxSlot(Raised(before, m.Level), clone.Data.AsSpan(offset, StoredSize));
        }
        var expected = clone.Write();
        NativeTraining.NormalizeGeneratedSignature(expected, source);
        var output = verify ? Bytes(root, "output_base64") : expected;
        if (original.Length != output.Length || original.AsSpan().SequenceEqual(output)
            || !expected.AsSpan().SequenceEqual(output)) throw new Rejection("UNEXPECTED_DIFF");
        var result = Validate(output);
        if (result.GetType() != source.GetType() || result.Version.ToString() != game
            || NativeWrite.TrainerKey(result) != trainer || result.PartyCount != source.PartyCount
            || result.BoxCount != source.BoxCount || result.GetBoxSlotOffset(m.Box, 0) != start)
            throw new Rejection("VERIFICATION_FAILED");
        // Re-read every slot of the box: the raised ones differ only in their
        // experience; every other slot is byte-identical.
        for (int slot = 0; slot < Slots; slot++)
        {
            int at = start + slot * StoredSize;
            if (!m.Slots.Contains(slot))
            {
                if (!original.AsSpan(at, StoredSize).SequenceEqual(output.AsSpan(at, StoredSize))) throw new Rejection("UNEXPECTED_DIFF");
                continue;
            }
            ValidatePokemonDiff(source.GetBoxSlotAtIndex(m.Box, slot), result.GetBoxSlotAtIndex(m.Box, slot), m.Level);
        }
        // Outside this box only its block checksum and (Gen 7) the signature
        // may differ: the party and every other box are untouched.
        NativeTraining.VerifySaveDiff(original, output, source, start, Slots * StoredSize);
        return new
        {
            SchemaVersion = 1, WriterVersion, Status = verify ? "verified" : "prepared", Error = (string?)null,
            Game = game, TrainerKey = trainer, SourceSha256 = Hash(original), OutputSha256 = Hash(output),
            OutputBase64 = verify ? null : Convert.ToBase64String(output),
            SemanticDiff = new
            {
                Kind = "level_box", BoxIndex = m.Box, m.Level, SlotIndexes = m.Slots, m.Attempt,
                PreservedUnrelated = true, ChecksumsValid = true, SignatureValid = true,
            },
        };
    }

    private static bool Eligible(SaveFile save, int box, int slot, PKM p)
        => !save.IsBoxSlotOverwriteProtected(box, slot) && NativeFriendship.Eligible(save, p);

    private static PKM Raised(PKM before, int level)
    {
        var after = before.Clone();
        after.EXP = Experience.GetEXP((byte)level, before.PersonalInfo.EXPGrowth);
        after.RefreshChecksum();
        ValidatePokemonDiff(before, after, level);
        return after;
    }

    private static void ValidatePokemonDiff(PKM before, PKM after, int level)
    {
        if (before.GetType() != after.GetType() || before.Data.Length != after.Data.Length || !after.ChecksumValid
            || before.CurrentLevel >= level || after.CurrentLevel != level
            || after.EXP != Experience.GetEXP((byte)level, before.PersonalInfo.EXPGrowth)) throw new Rejection("UNEXPECTED_DIFF");
        for (int i = 0; i < before.Data.Length; i++)
            if (before.Data[i] != after.Data[i] && i is not (6 or 7) && i is not (>= Experience0 and < Experience0 + 4))
                throw new Rejection("UNEXPECTED_DIFF");
    }

    private static void RequireBox(SaveFile save, int box)
    {
        if (save.BoxSlotCount != Slots) throw new Rejection("UNSUPPORTED_FORMAT");
        if (box < 0 || box >= save.BoxCount) throw new Rejection("UNSAFE_TARGET");
    }

    private static Mutation ParseMutation(JsonElement m)
    {
        Exact(m, ["kind", "box_index", "level", "slot_indexes", "attempt"]);
        if (Text(m, "kind") != "level_box") throw new Rejection("INVALID_REQUEST");
        int box = Integer(m, "box_index"), level = Integer(m, "level");
        var list = m.GetProperty("slot_indexes");
        if (box is < 0 or > 31 || level is < 2 or > 100 || list.ValueKind != JsonValueKind.Array
            || list.GetArrayLength() is < 1 or > Slots) throw new Rejection("INVALID_REQUEST");
        var slots = list.EnumerateArray().Select(v => v.ValueKind == JsonValueKind.Number && v.TryGetInt32(out int n)
            && n is >= 0 and < Slots ? n : throw new Rejection("INVALID_REQUEST")).ToArray();
        if (slots.Zip(slots.Skip(1)).Any(pair => pair.First >= pair.Second)) throw new Rejection("INVALID_REQUEST");
        var attempt = Text(m, "attempt");
        if (!Guid.TryParseExact(attempt, "D", out var id) || id == Guid.Empty || id.ToString("D") != attempt)
            throw new Rejection("INVALID_REQUEST");
        return new(box, level, slots, attempt);
    }

    private static void RequireHash(string hash)
    {
        if (hash.Length != 64 || hash.Any(c => !char.IsAsciiHexDigit(c) || char.IsUpper(c)))
            throw new Rejection("INVALID_REQUEST");
    }
}
