using PKHeX.Core;
using System.Text.Json;
using static System.Buffers.Binary.BinaryPrimitives;
using static PokeApp.Parser.NativeWrite;

namespace PokeApp.Parser;

// Bytes-only correction of the proven historical Lupa delivery mistake. The
// server owns authorization and idempotence; the local engine owns the backup,
// emulator lock and atomic replacement. Never touches a Pokemon-held object.
public static class NativeItemCorrection
{
    private const ushort WrongId = 276, CorrectId = 265;

    private static MyItem Bag(SAV_BEEF save) => save switch
    {
        SAV6 g6 => g6.Items,
        SAV7 g7 => g7.Items,
        _ => throw new Rejection("UNSUPPORTED_FORMAT"),
    };

    private static int BagOffset(SAV_BEEF save)
    {
        if (!save.Data.AsSpan().Overlaps(Bag(save).Data, out int offset)
            || offset < 0 || Bag(save).Data.Length > save.Data.Length - offset)
            throw new Rejection("UNSUPPORTED_FORMAT");
        return offset;
    }

    // In the pinned X..UM layouts the Items pocket starts at bag byte zero,
    // with four bytes per entry. Check every slot before using this layout;
    // unsupported encodings fail closed instead of guessing an offset.
    private static void ValidateLayout(SAV_BEEF save, InventoryPouch pouch)
    {
        bool gen7 = save.Generation == 7;
        if (pouch.Type != InventoryType.Items
            || (gen7 ? pouch is not InventoryPouch7 : pouch is not InventoryPouch4)
            || Bag(save).Data.Length < pouch.Items.Length * 4)
            throw new Rejection("UNSUPPORTED_FORMAT");
        for (int i = 0; i < pouch.Items.Length; i++)
        {
            var raw = Bag(save).Data.Slice(i * 4, 4);
            uint value = ReadUInt32LittleEndian(raw);
            int id = gen7 ? (int)(value & 0x3FF) : ReadUInt16LittleEndian(raw);
            int count = gen7 ? (int)((value >> 10) & 0x3FF) : ReadUInt16LittleEndian(raw[2..]);
            if (id != pouch.Items[i].Index || count != pouch.Items[i].Count)
                throw new Rejection("UNSUPPORTED_FORMAT");
        }
    }

    private static void SetSlot(SAV_BEEF save, int slot, ushort id, int count, bool preserveDetails)
    {
        var raw = Bag(save).Data.Slice(slot * 4, 4);
        if (save.Generation == 7)
        {
            // Existing new/free-space/reserved bits stay byte-identical. An
            // emptied or newly occupied slot starts with neutral details.
            uint details = preserveDetails ? ReadUInt32LittleEndian(raw) & 0xFFF00000u : 0;
            WriteUInt32LittleEndian(raw, details | id | ((uint)count << 10));
        }
        else
        {
            WriteUInt16LittleEndian(raw, id);
            WriteUInt16LittleEndian(raw[2..], checked((ushort)count));
        }
    }

    internal static object Execute(JsonElement root, bool verify)
    {
        var intent = root.GetProperty("intent");
        Exact(intent, ["game", "expected_sha256", "trainer_key", "mutation"]);
        var m = intent.GetProperty("mutation");
        bool hasAttempt = m.TryGetProperty("attempt", out _);
        Exact(m, hasAttempt
            ? ["kind", "from_item", "to_item", "expected_from_count", "expected_to_count", "purchase_id", "correction_id", "attempt"]
            : ["kind", "from_item", "to_item", "expected_from_count", "expected_to_count", "purchase_id", "correction_id"]);
        var kind = Text(m, "kind");
        var from = Text(m, "from_item");
        var to = Text(m, "to_item");
        if (kind != "correct_item_delivery" || from != "zoom_lens" || to != "wide_lens")
            throw new Rejection("UNSAFE_TARGET");
        var purchase = Text(m, "purchase_id");
        var correction = Text(m, "correction_id");
        string? attempt = hasAttempt ? Text(m, "attempt") : null;
        int expectedFrom = Integer(m, "expected_from_count"), expectedTo = Integer(m, "expected_to_count");
        if (!NativeItems.IsUuid(purchase) || !NativeItems.IsUuid(correction)
            || hasAttempt && !NativeItems.IsUuid(attempt!) || expectedFrom < 0 || expectedTo < 0)
            throw new Rejection("INVALID_REQUEST");

        var original = Bytes(root, "source_base64");
        var source = NativeItems.Gen67(original);
        var game = Text(intent, "game");
        var trainer = Text(intent, "trainer_key");
        if (Hash(original) != Text(intent, "expected_sha256")) throw new Rejection("STALE_SOURCE");
        if (game != source.Version.ToString()) throw new Rejection("WRONG_GAME");
        if (trainer != TrainerKey(source)) throw new Rejection("WRONG_TRAINER");

        var before = source.Inventory;
        var (fromPouch, wrong) = NativeItems.Find(before, WrongId);
        var (toPouch, right) = NativeItems.Find(before, CorrectId);
        if (fromPouch != toPouch) throw new Rejection("UNSUPPORTED_FORMAT");
        var pouch = before[fromPouch];
        ValidateLayout(source, pouch);
        int fromCount = wrong?.Count ?? 0, toCount = right?.Count ?? 0;
        if (wrong is null || fromCount < 1) throw new Rejection("CORRECTION_ITEM_MISSING");
        if (fromCount != expectedFrom || toCount != expectedTo) throw new Rejection("STALE_MUTATION");
        if (fromCount > pouch.MaxCount || toCount >= pouch.MaxCount) throw new Rejection("INVENTORY_LIMIT");
        int fromSlot = Array.IndexOf(pouch.Items, wrong);
        int toSlot = right is not null ? Array.IndexOf(pouch.Items, right)
            : fromCount == 1 ? fromSlot : Array.FindIndex(pouch.Items, i => i.Index == 0);
        if (toSlot < 0) throw new Rejection("INVENTORY_FULL");

        var clone = (SAV_BEEF)source.Clone();
        int bagOffset = BagOffset(source);
        if (BagOffset(clone) != bagOffset) throw new Rejection("UNSUPPORTED_FORMAT");
        if (fromSlot == toSlot)
            SetSlot(clone, fromSlot, CorrectId, 1, preserveDetails: true);
        else
        {
            SetSlot(clone, fromSlot, fromCount == 1 ? (ushort)0 : WrongId, fromCount - 1, preserveDetails: fromCount > 1);
            SetSlot(clone, toSlot, CorrectId, toCount + 1, preserveDetails: right is not null);
        }
        var expectedOutput = clone.Write();
        byte[] output = verify ? Bytes(root, "output_base64") : expectedOutput;
        if (original.Length != output.Length || original.AsSpan().SequenceEqual(output)
            || !output.AsSpan().SequenceEqual(expectedOutput)) throw new Rejection("UNEXPECTED_DIFF");
        var result = NativeItems.Gen67(output);
        if (result.Version.ToString() != game || TrainerKey(result) != trainer) throw new Rejection("VERIFICATION_FAILED");
        var after = result.Inventory;
        var (_, remaining) = NativeItems.Find(after, WrongId);
        var (_, corrected) = NativeItems.Find(after, CorrectId);
        if ((remaining?.Count ?? 0) != fromCount - 1 || corrected?.Count != toCount + 1)
            throw new Rejection("VERIFICATION_FAILED");
        if (after.Count != before.Count) throw new Rejection("UNEXPECTED_DIFF");
        for (int p = 0; p < before.Count; p++)
        {
            var old = before[p].Items.Where(i => i.Index != 0 && i.Index != WrongId && i.Index != CorrectId).Select(i => (i.Index, i.Count));
            var now = after[p].Items.Where(i => i.Index != 0 && i.Index != WrongId && i.Index != CorrectId).Select(i => (i.Index, i.Count));
            if (!old.SequenceEqual(now)) throw new Rejection("UNEXPECTED_DIFF");
        }
        if (source.PartyCount != result.PartyCount || source.Money != result.Money
            || !source.BoxData.Zip(result.BoxData).All(x => x.First.Data.AsSpan().SequenceEqual(x.Second.Data))
            || !source.PartyData.Zip(result.PartyData).All(x => x.First.Data.AsSpan().SequenceEqual(x.Second.Data)))
            throw new Rejection("UNEXPECTED_DIFF");

        int fromOffset = bagOffset + fromSlot * 4, toOffset = bagOffset + toSlot * 4;
        var blocks = source.AllBlocks.Where(b => fromOffset >= b.Offset && fromOffset + 4 <= b.Offset + b.Length
            && toOffset >= b.Offset && toOffset + 4 <= b.Offset + b.Length).ToArray();
        if (blocks.Length != 1) throw new Rejection("UNSUPPORTED_FORMAT");
        int checksum = original.Length - 0x200 + 0x14 + checked((int)blocks[0].ID * 8) + 6;
        int sig = source is SAV7USUM ? 0x6C000 + MemeCrypto.SaveFileSignatureOffset
                : source is SAV7SM ? 0x6BA00 + MemeCrypto.SaveFileSignatureOffset : -1;
        for (int i = 0; i < original.Length; i++)
        {
            if (original[i] == output[i] || i >= fromOffset && i < fromOffset + 4
                || i >= toOffset && i < toOffset + 4 || i == checksum || i == checksum + 1
                || sig >= 0 && i >= sig && i < sig + MemeCrypto.SaveFileSignatureLength) continue;
            throw new Rejection("UNEXPECTED_DIFF");
        }
        var diff = new Dictionary<string, object>
        {
            ["kind"] = kind, ["from_item"] = from, ["to_item"] = to,
            ["expected_from_count"] = expectedFrom, ["expected_to_count"] = expectedTo,
            ["purchase_id"] = purchase, ["correction_id"] = correction,
            ["preserved_unrelated"] = true, ["checksums_valid"] = true, ["signature_valid"] = true,
        };
        if (hasAttempt) diff["attempt"] = attempt!;
        return new
        {
            SchemaVersion = 1, WriterVersion, Status = verify ? "verified" : "prepared", Error = (string?)null,
            Game = game, TrainerKey = trainer, SourceSha256 = Hash(original), OutputSha256 = Hash(output),
            OutputBase64 = verify ? null : Convert.ToBase64String(output),
            SemanticDiff = diff,
        };
    }
}
