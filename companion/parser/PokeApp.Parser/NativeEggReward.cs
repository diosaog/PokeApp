using PKHeX.Core;
using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using static System.Buffers.Binary.BinaryPrimitives;
using static PokeApp.Parser.NativeWrite;

namespace PokeApp.Parser;

// One immutable server-adjudicated reward, into the first empty slot of Box 6.
// No entitlement or randomness is decided by this bytes-only transformation.
public static class NativeEggReward
{
    private const int Box = 5, StoredSize = 232;
    private const int Truant = 54;
    private sealed record Spec(string Reward, ushort Species, string Seed, string Awarded, DateOnly Date);

    private static int FreeSlot(SAV_BEEF save)
    {
        if (save.BoxCount <= Box || save.BoxSlotCount != 30) throw new Rejection("UNSUPPORTED_FORMAT");
        for (int slot = 0; slot < save.BoxSlotCount; slot++)
            if (!save.IsBoxSlotOverwriteProtected(Box, slot) && save.GetBoxSlotAtIndex(Box, slot).Species == 0)
                return slot;
        return -1;
    }

    public static object Capacity(ReadOnlySpan<byte> request)
    {
        try
        {
            if (request.Length is 0 or > MaxRequestBytes) throw new Rejection("INVALID_REQUEST");
            using var document = JsonDocument.Parse(request.ToArray(), new JsonDocumentOptions { MaxDepth = 4 });
            var root = document.RootElement;
            Exact(root, ["schema_version", "source_base64"]);
            if (Integer(root, "schema_version") != 1) throw new Rejection("INVALID_REQUEST");
            var original = Bytes(root, "source_base64");
            var source = NativeItems.Gen67(original);
            int slot = FreeSlot(source);
            return new
            {
                SchemaVersion = 1, WriterVersion, Status = "inspected", Error = (string?)null,
                Game = source.Version.ToString(), TrainerKey = NativeWrite.TrainerKey(source), SourceSha256 = Hash(original),
                OutputSha256 = (string?)null, OutputBase64 = (string?)null,
                SemanticDiff = new { BoxIndex = Box, SlotIndex = slot < 0 ? (int?)null : slot, CanInsert = slot >= 0 },
            };
        }
        catch (Rejection e) { return Failure(e.Code); }
        catch (JsonException) { return Failure("INVALID_REQUEST"); }
        catch (FormatException) { return Failure("INVALID_REQUEST"); }
        catch (Exception) { return Failure("WRITE_PREPARATION_FAILED"); }
    }

    private static Spec Parse(JsonElement mutation)
    {
        Exact(mutation, ["kind", "reward_id", "species_id", "egg_seed", "awarded_on"]);
        if (Text(mutation, "kind") != "grant_badge_egg") throw new Rejection("INVALID_REQUEST");
        string reward = Text(mutation, "reward_id"), seed = Text(mutation, "egg_seed"), awarded = Text(mutation, "awarded_on");
        int species = Integer(mutation, "species_id");
        if (!NativeItems.IsUuid(reward) || seed.Length != 64 || seed.Any(c => !char.IsAsciiHexDigit(c) || char.IsUpper(c))
            || species is <= 0 or > ushort.MaxValue
            || !DateOnly.TryParseExact(awarded, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var date)
            || date.Year is < 2000 or > 2099)
            throw new Rejection("INVALID_REQUEST");
        return new Spec(reward, (ushort)species, seed, awarded, date);
    }

    // Frozen v1 stream. No source hash, free slot or clock enters this key, so
    // retries after legitimate gameplay preserve the same individual Pokemon.
    private sealed class Draw(string context)
    {
        private readonly byte[] key = SHA256.HashData(Encoding.UTF8.GetBytes(context));
        private byte[] block = [];
        private int offset;
        private uint counter;

        public uint Word()
        {
            if (offset >= block.Length)
            {
                Span<byte> message = stackalloc byte[36];
                key.CopyTo(message);
                WriteUInt32LittleEndian(message[32..], counter++);
                block = SHA256.HashData(message);
                offset = 0;
            }
            uint result = ReadUInt32LittleEndian(block.AsSpan(offset, 4));
            offset += 4;
            return result;
        }

        public int Next(int maximum)
        {
            uint range = checked((uint)maximum), threshold = unchecked(0u - range) % range;
            uint value;
            do { value = Word(); } while (value < threshold);
            return (int)(value % range);
        }
    }

    private static PKM Egg(SAV_BEEF source, Spec spec, string game, string trainer)
    {
        // These are custom randomized-ROM rewards, so Ditto and Unown are
        // allowed even though retail breeding would not create their eggs.
        if (spec.Species > source.MaxSpeciesID || !source.Personal.IsPresentInGame(spec.Species, 0)
            || SpeciesCategory.IsLegendary(spec.Species) || SpeciesCategory.IsSubLegendary(spec.Species)
            || SpeciesCategory.IsMythical(spec.Species)) throw new Rejection("UNSAFE_TARGET");
        var draw = new Draw(string.Join('\0', "pokeapp-badge-egg/v1", spec.Seed, spec.Reward, game, trainer,
            spec.Species.ToString(CultureInfo.InvariantCulture)));
        var egg = source.BlankPKM;
        egg.Species = spec.Species;
        egg.Form = 0;
        egg.Version = source.Version;
        egg.Language = source.Language;
        egg.OriginalTrainerName = source.OT;
        egg.TID16 = source.TID16;
        egg.SID16 = source.SID16;
        egg.OriginalTrainerGender = source.Gender;
        egg.CurrentHandler = 0;
        egg.PID = draw.Word();
        egg.EncryptionConstant = draw.Word();
        egg.Nature = (Nature)draw.Next(25);
        egg.Gender = egg.PersonalInfo.Gender switch
        {
            0 => 0, 254 => 1, 255 => 2,
            var ratio => (byte)(draw.Next(256) < ratio ? 1 : 0),
        };
        egg.IV_HP = draw.Next(32); egg.IV_ATK = draw.Next(32); egg.IV_DEF = draw.Next(32);
        egg.IV_SPA = draw.Next(32); egg.IV_SPD = draw.Next(32); egg.IV_SPE = draw.Next(32);
        egg.EXP = 0;
        egg.Ability = Truant;
        egg.AbilityNumber = 1;
        egg.Ball = (byte)Ball.Poke;
        egg.IsEgg = true;
        egg.Nickname = SpeciesName.GetEggName(source.Language, source.Generation);
        egg.IsNicknamed = true;
        egg.OriginalTrainerFriendship = 0;
        egg.HandlingTrainerFriendship = 0;
        egg.EggLocation = Locations.GetDaycareLocation(source.Generation, source.Version);
        egg.EggMetDate = spec.Date;
        egg.MetLocation = 0;
        egg.MetLevel = 1;
        var learn = GameData.GetLearnSource(source.Version).GetLearnset(spec.Species, 0);
        egg.SetMoves(learn.GetBaseEggMoves(1));
        egg.RelearnMove1 = egg.Move1; egg.RelearnMove2 = egg.Move2;
        egg.RelearnMove3 = egg.Move3; egg.RelearnMove4 = egg.Move4;
        egg.HealPP();
        egg.RefreshChecksum();
        return egg;
    }

    internal static object Execute(JsonElement root, bool verify)
    {
        var intent = root.GetProperty("intent");
        Exact(intent, ["game", "expected_sha256", "trainer_key", "mutation"]);
        var spec = Parse(intent.GetProperty("mutation"));
        var original = Bytes(root, "source_base64");
        var source = NativeItems.Gen67(original);
        string game = Text(intent, "game"), trainer = Text(intent, "trainer_key");
        if (Hash(original) != Text(intent, "expected_sha256")) throw new Rejection("STALE_SOURCE");
        if (game != source.Version.ToString()) throw new Rejection("WRONG_GAME");
        if (trainer != NativeWrite.TrainerKey(source)) throw new Rejection("WRONG_TRAINER");
        int slot = FreeSlot(source);
        if (slot < 0) throw new Rejection("EGG_REWARD_BOX_FULL");
        var egg = Egg(source, spec, game, trainer);
        if (source.BoxData.Concat(source.PartyData).Any(p => p.Species != 0
            && (p.PID == egg.PID || p.EncryptionConstant == egg.EncryptionConstant)))
            throw new Rejection("EGG_REWARD_COLLISION");
        int offset = source.GetBoxSlotOffset(Box, slot);
        var clone = (SAV_BEEF)source.Clone();
        clone.WriteBoxSlot(egg, clone.Data.AsSpan(offset, StoredSize));
        var expected = clone.Write();
        NativeTraining.NormalizeGeneratedSignature(expected, source);
        var output = verify ? Bytes(root, "output_base64") : expected;
        if (original.Length != output.Length || original.AsSpan().SequenceEqual(output)
            || !expected.AsSpan().SequenceEqual(output)) throw new Rejection("UNEXPECTED_DIFF");
        var result = NativeItems.Gen67(output);
        if (result.Version.ToString() != game || NativeWrite.TrainerKey(result) != trainer)
            throw new Rejection("VERIFICATION_FAILED");
        var inserted = result.GetBoxSlotAtIndex(Box, slot);
        if (!inserted.DecryptedBoxData.AsSpan().SequenceEqual(egg.DecryptedBoxData))
            throw new Rejection("VERIFICATION_FAILED");
        NativeTraining.VerifySaveDiff(original, output, source, offset, StoredSize);
        return new
        {
            SchemaVersion = 1, WriterVersion, Status = verify ? "verified" : "prepared", Error = (string?)null,
            Game = game, TrainerKey = trainer, SourceSha256 = Hash(original), OutputSha256 = Hash(output),
            OutputBase64 = verify ? null : Convert.ToBase64String(output),
            SemanticDiff = new
            {
                Kind = "grant_badge_egg", RewardId = spec.Reward, SpeciesId = spec.Species,
                EggSeed = spec.Seed, AwardedOn = spec.Awarded, BoxIndex = Box, SlotIndex = slot,
                PokemonSha256 = Hash(egg.DecryptedBoxData), AbilityId = Truant, HatchCounter = 0,
                PreservedUnrelated = true, ChecksumsValid = true, SignatureValid = true,
            },
        };
    }
}
