"""Prove badge eggs from frozen Launcher bytecode and its shipped native worker.

Only the eight derived public fixtures exported by --badge-egg-checks are read.
All generated files live in a fresh evidence directory; focused coordinator
regressions own their synthetic temporary files and in-memory server doubles.
No installed profile, emulator, player save or production endpoint is used.
"""

import argparse
from dataclasses import asdict, replace
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

from tools.validate_shop_delivery_package import PackagedApplication, portable_code

ROOT = Path(__file__).resolve().parents[1]
GAMES = ("X", "Y", "OR", "AS", "SN", "MN", "US", "UM")
MODULES = (
    "app.launcher.badge_eggs", "app.launcher.runtime", "app.launcher.write_engine",
    "app.launcher.write_control", "app.launcher.write_files", "app.launcher.save_activity",
    "app.save_parser.writer", "app.save_parser.write_models", "app.save_parser.adapter",
    "app.domain.pokemon_identity", "app.launcher.badge_egg_review", "app.launcher.trusted_sync",
)
SUITES = ("tests.test_launcher_badge_eggs", "tests.test_badge_egg_write_safety",
          "tests.test_badge_egg_native_contract", "tests.test_badge_egg_review",
          "tests.test_badge_egg_receipt_recovery")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--build", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--fixtures", type=Path, default=ROOT / "data/validation/badge-eggs-native-2026-12-01")
    args = cli.parse_args()
    build, fixtures, output = args.build.resolve(strict=True), args.fixtures.resolve(strict=True), args.out.resolve()
    if output.exists():
        raise ValueError("Use a fresh evidence directory")
    if output == fixtures or fixtures.is_relative_to(output) or output.is_relative_to(fixtures):
        raise ValueError("Evidence output must be separate from input fixtures")
    fixture_report = json.loads((fixtures / "report.json").read_text(encoding="utf-8"))
    records = {row["game"]: row for row in fixture_report["games"]}
    if set(records) != set(GAMES) or fixture_report["checks"] < 1000:
        raise ValueError("Expected the retained eight-game native badge-egg evidence")
    runtime = build / "release/win-unpacked/resources/runtime"
    importer = PackagedApplication(runtime / "core/PokeApp.Core.exe")
    report = {"status": "RUNNING", "checks": [], "bytecode_equals_source": [], "games": [],
              "production_requests": 0, "files": "derived public inputs and synthetic temporary files only"}
    output.mkdir(parents=True)

    def check(value, label):
        if not value:
            raise AssertionError(label)
        report["checks"].append(label)
        print("PASS", label, flush=True)

    try:
        for module in MODULES:
            source = ROOT / (module.replace(".", "/") + ".py")
            check(portable_code(importer.archive.extract(module)) == portable_code(compile(
                source.read_bytes(), str(source), "exec")), module + " packaged bytecode equals final source")
            report["bytecode_equals_source"].append(module)
        with ZipFile(runtime / "licenses/parser-corresponding-source.zip") as source_zip:
            for name in ("NativeEggReward.cs", "NativeWrite.cs", "Program.cs"):
                check(source_zip.read("adapter/" + name) == (ROOT / "companion/parser/PokeApp.Parser" / name).read_bytes(),
                      name + " corresponding native source accompanies the package")
        if any(name == "app" or name.startswith("app.") for name in sys.modules):
            raise RuntimeError("An application module was loaded outside the package")
        sys.meta_path.insert(0, importer)
        sys.path.insert(0, str(ROOT))
        from app.save_parser.adapter import PkhexProcessParser
        from app.save_parser.writer import NativeWriteError, PkhexProcessWriter
        from app.save_parser.write_models import WriteIntent
        from app.domain.pokemon_identity import badge_egg_identity_proven, trusted_native_identity

        # A self-contained worker must not rely on any locally installed SDK.
        os.environ["PATH"] = str(Path(os.environ["SystemRoot"]) / "System32")
        os.environ["DOTNET_ROOT"] = str(output / "unavailable-dotnet")
        os.environ["DOTNET_MULTILEVEL_LOOKUP"] = "0"
        native_path = runtime / "parser/PokeApp.Parser.exe"
        native, parser = PkhexProcessWriter(native_path), PkhexProcessParser(native_path)
        for game in GAMES:
            folder = (fixtures / game).resolve(strict=True)
            if not folder.is_relative_to(fixtures):
                raise ValueError("Fixture link escapes evidence")
            paths = [folder / name for name in ("source", "expected", "request.json", "expected-hatched")]
            if any(not p.resolve(strict=True).is_relative_to(fixtures) for p in paths):
                raise ValueError("Fixture file link escapes evidence")
            original, expected = paths[0].read_bytes(), paths[1].read_bytes()
            source_hash = sha256(original).hexdigest()
            check(source_hash == records[game]["source_sha256"] and sha256(expected).hexdigest() == records[game]["output_sha256"],
                  game + " exact derived public fixture hashes admitted")
            request = json.loads(paths[2].read_text(encoding="utf-8"))
            intent = WriteIntent.create(**request["intent"])
            capacity = native.egg_reward_capacity(original)
            check(capacity == dict(game=game, trainer_key=intent.trainer_key, source_sha256=source_hash,
                                  box_index=5, slot_index=1, can_insert=True), game + " frozen adapter reads first free Box6 slot")
            prepared = native.prepare(original, intent)
            check(prepared.output == expected and prepared.source_hash == source_hash,
                  game + " packaged native regenerates exact expected immutable egg")
            native.verify(original, prepared.output, intent, prepared)
            check(native.prepare(original, intent).output == expected, game + " repeated preparation is deterministic")
            observed = parser.parse(expected)
            placed = [(loc, p) for loc, p in observed.occupied() if loc.source == "box" and loc.box_number == 6 and loc.slot_number == 2]
            check(observed.game == game and len(placed) == 1 and placed[0][1].species_id == 443
                  and placed[0][1].is_egg and placed[0][1].form == 0 and placed[0][1].level == 1
                  and placed[0][1].ability_id == 54, game + " shipped parser reads Gible Truant egg in Box6 slot2")
            hatched_bytes = paths[3].read_bytes()
            check(sha256(hatched_bytes).hexdigest() == records[game]["hatched_sha256"], game + " retained native hatch fixture hash admitted")
            hatch_observed = parser.parse(hatched_bytes)
            hatch_placed = [(loc, p) for loc, p in hatch_observed.occupied()
                            if loc.source == "box" and loc.box_number == 6 and loc.slot_number == 2]
            check(len(hatch_placed) == 1 and not hatch_placed[0][1].is_egg and hatch_placed[0][1].species_id == 443
                  and hatch_placed[0][1].ability_id == 54 and hatch_placed[0][1].level == 1,
                  game + " shipped parser reads hatched Gible with retained Truant")
            egg_evidence = trusted_native_identity(placed[0][1].identity, trainer=observed.trainer, is_egg=True)
            hatch_evidence = trusted_native_identity(hatch_placed[0][1].identity, trainer=hatch_observed.trainer, is_egg=False)
            proof = dict(reward_id=intent.mutation["reward_id"], pokemon_entity_id="e0000000-0000-4000-8000-000000000001",
                         egg_evidence=asdict(egg_evidence))
            check(badge_egg_identity_proven(egg_evidence, proof) and badge_egg_identity_proven(hatch_evidence, proof),
                  game + " frozen identity accepts exact real native egg-to-hatch transition")
            forged_hatch = replace(hatch_evidence, encryption_constant=(hatch_evidence.encryption_constant + 1) % 2**32)
            check(not badge_egg_identity_proven(forged_hatch, proof), game + " altered hatch identity is refused")
            diff = prepared.semantic_diff
            check(diff["box_index"] == 5 and diff["slot_index"] == 1 and diff["ability_id"] == 54
                  and diff["hatch_counter"] == 0 and all(diff[k] is True for k in (
                      "preserved_unrelated", "checksums_valid", "signature_valid")), game + " exact semantic native proof validated")
            retry = WriteIntent.create(expected_sha256=sha256(expected).hexdigest(), game=game,
                trainer_key=intent.trainer_key, mutation=intent.mutation)
            try:
                native.prepare(expected, retry)
                raise AssertionError(game + " duplicate reward was admitted")
            except NativeWriteError as error:
                check(error.code == "EGG_REWARD_COLLISION", game + " duplicate seed refuses without another insertion")
            destination = output / game
            destination.mkdir()
            (destination / "generated").write_bytes(prepared.output)
            check(paths[0].read_bytes() == original and paths[1].read_bytes() == expected, game + " fixture inputs remain untouched")
            report["games"].append({"game": game, "source_sha256": source_hash,
                "output_sha256": prepared.output_hash, "pokemon_sha256": diff["pokemon_sha256"]})
        suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(name) for name in SUITES)
        result = unittest.TextTestRunner(verbosity=1).run(suite)
        report["tests"] = {"modules": list(SUITES), "run": result.testsRun,
                           "failures": len(result.failures), "errors": len(result.errors), "skipped": len(result.skipped)}
        check(result.wasSuccessful() and not result.skipped, "frozen egg coordinator and journal boundary regression suites pass")
        check(all(getattr(sys.modules[name], "__file__", "").startswith("packaged-core/")
                  for name in MODULES if name in sys.modules), "application modules executed exclusively from frozen archive")
        report["status"] = "PASS"
    except Exception as error:
        report["status"] = "FAIL"
        report["failure_type"] = type(error).__name__
        raise
    finally:
        (output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": report["status"], "checks": len(report["checks"]),
                          "games": len(report["games"]), "tests": report.get("tests")}))


if __name__ == "__main__":
    main()
