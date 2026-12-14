using PKHeX.Core;
using PokeApp.Parser;
using System.Text.Json;
using static System.Buffers.Binary.BinaryPrimitives;

if (args.Length == 3 && args[0] == "--badge-egg-checks")
{
    BadgeEggChecks.Run(args[1], args[2]);
    return;
}

if (args.Length == 3 && args[0] == "--training-runtime-fixtures")
{
    ChecksRuntimeSmoke.Export(args[1], args[2]);
    return;
}

if (args.Length == 3 && args[0] == "--friendship-checks")
{
    FriendshipChecks.Run(args[1], args[2]);
    return;
}

if (args.Length == 3 && args[0] == "--box-level-checks")
{
    BoxLevelChecks.Run(args[1], args[2]);
    return;
}

if (args.Length == 3 && args[0] == "--training-checks")
{
    TrainingChecks.Run(args[1], args[2]);
    return;
}

if (args.Length == 3 && args[0] == "--training-signature-checks")
{
    TrainingChecks.SignatureRegression(args[1], args[2]);
    return;
}

if (args.Length == 3 && args[0] == "--training-service-fixtures")
{
    TrainingChecks.ExportServiceFixtures(args[1], args[2]);
    return;
}

if (args.Length == 3 && args[0] == "--training-foreign-fixture")
{
    TrainingChecks.ExportForeignFixture(args[1], args[2]);
    return;
}

if (args.Length == 3 && args[0] == "--party-transfer-checks")
{
    PartyTransferChecks.Run(args[1], args[2]);
    return;
}

if (args.Length == 3 && args[0] == "--audit-pouch-checks")
{
    AuditPouchChecks.Run(args[1], args[2]);
    return;
}

if (args.Length == 3 && args[0] == "--quick-item-checks")
{
    QuickItemChecks.Run(args[1], args[2]);
    return;
}

if (args.Length == 3 && args[0] == "--shop-item-checks")
{
    ShopItemChecks.Run(args[1], args[2]);
    return;
}

if (args.Length == 3 && args[0] == "--item-correction-checks")
{
    ItemCorrectionChecks.Run(args[1], args[2]);
    return;
}

if (args.Length == 2 && args[0] == "--transfer-compatibility")
{
    TransferChecks.Compatibility(args[1]);
    return;
}

if (args.Length == 3 && args[0] == "--transfer-checks")
{
    TransferChecks.Run(args[1], args[2]);
    return;
}

if (args.Length == 3 && args[0] == "--transport-forgeries")
{
    TransportForgeries.Run(args[1], args[2]);
    return;
}

if (args.Length == 3 && args[0] == "--phase085-fixtures")
{
    Phase085Fixtures.Run(args[1], args[2]);
    return;
}

if (args.Length == 3 && args[0] == "--revive-checks")
{
    ReviveChecks.Run(args[1], args[2]);
    return;
}

if (args.Length == 3 && args[0] == "--write-checks")
{
    WriteChecks.Run(args[1], args[2]);
    return;
}

if (args.Length == 2 && args[0] == "--progression")
{
    Directory.CreateDirectory(args[1]);
    ProgressionChecks.Run(args[1]);
    return;
}

if (args.Length == 2 && args[0] == "--identity-fixtures")
{
    Directory.CreateDirectory(args[1]);
    IdentityFixtures.Run(args[1]);
    return;
}

// Bounded Phase18 gate: existing X/Y regression plus ORAS, no historical matrix.
if (args.Length == 2 && args[0] is "--gen6" or "--gen7")
{
    Directory.CreateDirectory(args[1]);
    XYChecks.Run(args[1]);
    ORASChecks.Run(args[1]);
    if (args[0] == "--gen7") { SMChecks.Run(args[1]); USUMChecks.Run(args[1]); }
    return;
}

// Fixtures are generated here from blank save/PKM objects. No personal/third-party saves.
static void Check(bool condition, string name)
{
    if (!condition) throw new Exception(name);
    Console.WriteLine("PASS " + name);
}
static JsonElement Read(byte[] bytes) => JsonSerializer.SerializeToElement(Inspection.Inspect(bytes), Inspection.Json);
static byte[] Gen3Bytes()
{
    var bytes = new byte[0x20000];
    for (int group = 0; group < 2; group++)
        for (int sector = 0; sector < 14; sector++)
        {
            int offset = group * 0xE000 + sector * 0x1000;
            WriteUInt16LittleEndian(bytes.AsSpan(offset + 0xFF4), (ushort)sector);
            WriteUInt32LittleEndian(bytes.AsSpan(offset + 0xFF8), 0x08012025);
        }
    return bytes;
}
static SAV3E Emerald()
{
    var save = new SAV3E(Gen3Bytes()) { SecurityKey = 42 };
    save.Small[0x900] = 1; // Emerald data beyond the Ruby/Sapphire small block.
    return save;
}
static SAV4DP DiamondPearl()
    => new(Gen4Bytes(SAV4DP.GeneralSize));
static byte[] Gen4Bytes(int generalSize)
{
    var bytes = new byte[0x80000];
    foreach (int offset in new[] { 0, 0x40000 })
    {
        WriteUInt32LittleEndian(bytes.AsSpan(offset + generalSize - 12), (uint)generalSize);
        WriteUInt32LittleEndian(bytes.AsSpan(offset + generalSize - 8), SAV4.MAGIC_JAPAN_INTL);
    }
    return bytes;
}
static byte[] Fixture(SaveFile save)
{
    save.OT = "Fixture"; save.TID16 = 123; save.SID16 = 456; save.Language = 2;
    if (save is SAV5BW) save.Version = GameVersion.B;
    if (save is SAV5B2W2) save.Version = GameVersion.B2;
    PKM p = save.BlankPKM;
    p.Species = 25; p.PID = 123456; p.TID16 = 123; p.SID16 = 456;
    p.OriginalTrainerName = "Fixture"; p.Language = 2;
    p.Version = save.Generation == 3 ? GameVersion.E : save.Generation == 4 ? GameVersion.D : GameVersion.B2;
    p.CurrentLevel = 20; p.Nickname = "Sparky"; p.Move1 = 85; p.Move1_PP = 15;
    p.IV_HP = 20; p.RefreshChecksum();
    save.PartyData = new[] { p };
    var other = p.Clone(); other.PID = 654321; other.RefreshChecksum();
    save.SetBoxSlotAtIndex(other, 0, 0);
    return save.Write();
}
var output = args.Length == 1 ? Path.GetFullPath(args[0]) : null;
if (output is not null) Directory.CreateDirectory(output);
foreach (var save in new SaveFile[] { Emerald(), DiamondPearl(), new SAV5B2W2() })
{
    var bytes = Fixture(save);
    var result = Read(bytes);
    if (result.GetProperty("error").ValueKind != JsonValueKind.Null)
        throw new Exception($"gen{save.Generation}: {result}");
    var observation = result.GetProperty("observation");
    Check(observation.GetProperty("generation").GetInt32() == save.Generation, $"Gen{save.Generation} real binary inspection");
    var party = observation.GetProperty("party");
    Check(party.GetArrayLength() == 6 && party[1].ValueKind == JsonValueKind.Null, "party preserves empty slots");
    Check(party[0].GetProperty("identity").GetProperty("pid").GetUInt32() == 123456, "023 evidence exported");
    Check(party[0].GetProperty("identity").GetProperty("encryption_constant").ValueKind == JsonValueKind.Null, "no invented EC identity");
    var boxes = observation.GetProperty("boxes");
    Check(boxes.GetArrayLength() == save.BoxCount && boxes[0].GetProperty("slots").GetArrayLength() == 30, "full boxes preserved");
    Check(boxes[0].GetProperty("slots")[0].GetProperty("identity").GetProperty("pid").GetUInt32() == 654321, "box Pokemon exported");
    var progress = observation.GetProperty("progress");
    Check(progress.GetProperty("schema_version").GetInt32() == 1
        && progress.GetProperty("regions")[0].GetProperty("badge_flags").EnumerateArray().All(flag => !flag.GetBoolean()),
        "observed zero badges exported explicitly");
    if (output is not null) File.WriteAllBytes(Path.Combine(output, $"gen{save.Generation}.sav"), bytes);
    // Corrupt a byte in the trainer block without regenerating checksums.
    var broken = (byte[])bytes.Clone(); broken[0x100] ^= 0x80;
    Check(Read(broken).GetProperty("error").ValueKind == JsonValueKind.String, "corruption is not an empty success");
}
var fireRed = new SAV3FRLG(Gen3Bytes());
WriteUInt32LittleEndian(fireRed.Small.AsSpan(0xAC), 1);
foreach (var save in new SaveFile[] {
    new SAV3RS(Gen3Bytes()), Emerald(), fireRed, DiamondPearl(),
    new SAV4Pt(Gen4Bytes(SAV4Pt.GeneralSize)), new SAV4HGSS(Gen4Bytes(SAV4HGSS.GeneralSize)),
    new SAV5BW(), new SAV5B2W2(),
})
{
    const int flags = 0b10100101; // Deliberately sparse: no inferred contiguous progression.
    switch (save)
    {
        case SAV3 s: s.Badges = flags; break;
        case SAV4HGSS s: s.Badges = flags; s.Badges16 = 0b01011010; break;
        case SAV4 s: s.Badges = flags; break;
        case SAV5 s: s.Misc.Badges = flags; break;
    }
    var progressBytes = Fixture(save);
    var result = Read(progressBytes);
    if (output is not null && save is SAV5B2W2)
    {
        File.WriteAllBytes(Path.Combine(output, "gen5-progress.sav"), progressBytes);
        save.Money = 1234; // A later original file with unchanged competitive facts.
        File.WriteAllBytes(Path.Combine(output, "gen5-later.sav"), save.Write());
    }
    Check(result.GetProperty("error").ValueKind == JsonValueKind.Null, $"{save.GetType().Name} progress binary accepted");
    var progress = result.GetProperty("observation").GetProperty("progress");
    var expectedRegion = save switch {
        SAV3FRLG => "kanto", SAV3 => "hoenn", SAV4HGSS => "johto", SAV4 => "sinnoh", _ => "unova",
    };
    var regions = progress.GetProperty("regions");
    Check(progress.GetProperty("primary_region").GetString() == expectedRegion
        && regions[0].GetProperty("region").GetString() == expectedRegion
        && regions[0].GetProperty("badge_flags").EnumerateArray().Select(flag => flag.GetBoolean())
            .SequenceEqual(Enumerable.Range(0, 8).Select(bit => (flags & (1 << bit)) != 0)),
        $"{save.GetType().Name} exact regional badge flags preserved");
    if (save is SAV4HGSS hgss)
    {
        Check(regions.GetArrayLength() == 2 && regions[1].GetProperty("region").GetString() == "kanto"
            && regions[1].GetProperty("badge_flags").EnumerateArray().Select(flag => flag.GetBoolean())
                .SequenceEqual(Enumerable.Range(0, 8).Select(bit => (0b01011010 & (1 << bit)) != 0)),
            "HGSS exports separate Kanto flags");
        hgss.Badges = 0;
        hgss.Badges16 = 255;
        var bytes = Fixture(hgss);
        var kantoOnly = Read(bytes).GetProperty("observation").GetProperty("progress");
        Check(kantoOnly.GetProperty("regions")[0].GetProperty("badge_flags").EnumerateArray().All(flag => !flag.GetBoolean())
            && kantoOnly.GetProperty("regions")[1].GetProperty("badge_flags").EnumerateArray().All(flag => flag.GetBoolean()),
            "HGSS Kanto medals cannot invent Johto progression");
        if (output is not null)
        {
            var folder = Path.Combine(output, "progress");
            Directory.CreateDirectory(folder);
            File.WriteAllBytes(Path.Combine(folder, "hgss-kanto-only.sav"), bytes);
        }
    }
    else Check(regions.GetArrayLength() == 1, $"{save.GetType().Name} no invented second region");
    switch (save)
    {
        case SAV3 s: s.Badges = 255; break;
        case SAV4 s: s.Badges = 255; break;
        case SAV5 s: s.Misc.Badges = 255; break;
    }
    if (save is SAV5BW bw) bw.EventWork.SetEventFlag(2400, true); // Ghetsis is not Alder.
    Check(!Read(Fixture(save)).GetProperty("observation").GetProperty("progress")
        .GetProperty("champion_defeated").GetBoolean(), $"{save.GetType().Name} eight badges/game clear alone do not prove Champion");
    switch (save)
    {
        case SAV3RS s: s.SetEventFlag(0x804, true); break;
        case SAV3E s: s.SetEventFlag(2148, true); break;
        case SAV3FRLG s: s.SetEventFlag(2092, true); break;
        case SAV4 s: s.SetEventFlag(2404, true); break;
        case SAV5B2W2 s: s.EventWork.SetEventFlag(2400, true); break;
        case SAV5BW s: s.PlayerData.IsMagicHallOfFame = true; s.PlayerData.CountHallOfFame = 1; break;
    }
    Check(Read(Fixture(save)).GetProperty("observation").GetProperty("progress")
        .GetProperty("champion_defeated").GetBoolean(), $"{save.GetType().Name} native Champion proof survives binary roundtrip");
    if (save is SAV5BW inconsistent)
    {
        inconsistent.PlayerData.CountHallOfFame = 0;
        Check(Read(Fixture(save)).GetProperty("observation").GetProperty("progress")
            .GetProperty("champion_defeated").ValueKind == JsonValueKind.Null, "inconsistent BW Hall evidence is unknown");
    }
}
Check(Read(new byte[20]).GetProperty("error").GetString() == "TRUNCATED_SAVE", "truncation explicit");
var invalidVersion = new SAV5BW();
_ = Fixture(invalidVersion);
invalidVersion.Version = GameVersion.Any;
Check(Read(invalidVersion.Write()).GetProperty("error").GetString() == "UNSUPPORTED_VERSION", "unobserved Gen5 game ID fails closed");
invalidVersion.Version = GameVersion.B2;
Check(Read(invalidVersion.Write()).GetProperty("error").GetString() == "UNSUPPORTED_VERSION", "mismatched Gen5 family fails closed");
Check(Read(new byte[0x80000]).GetProperty("error").GetString() == "CORRUPT_SAVE", "unknown binary rejected");
var unsupported = new byte[SaveUtil.SIZE_G7SM];
WriteUInt32LittleEndian(unsupported.AsSpan(unsupported.Length - 0x1F0), SaveUtil.BEEF);
Check(Read(unsupported).GetProperty("error").GetString() == "UNSUPPORTED_GAME", "unsupported recognized game");
XYChecks.Run(output);
Console.WriteLine("RESULT OK; generated Gen3/4/5 parser checks");
