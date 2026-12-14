"""«Caja 4»: the real native writer through the real journaled engine.

The sources are derived in memory from the retained public contributor fixtures
(never a player's save) by the C# --box-level-checks gate, then copied into a
disposable folder. Box 4 holds the six growth curves at levels 10-50, one
Pokémon exactly at 55, one at 80 and an egg; Pokémon Y has six badges.
"""

import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import Mock

from test_launcher_stability import Harness

from app.domain.league_levels import BOX_LEVEL_MARGIN, NEXT_CHALLENGE_LEVELS, box_level_target
from app.launcher.backend import BackendError
from app.launcher.box_level import BoxLevelRefused, box_level_intent, describe, league_matchday
from app.launcher.runtime import BOX_LEVEL_ERRORS
from app.launcher.save_activity import SaveBusy
from app.launcher.write_engine import EngineeringCapability, LocalWriteEngine
from app.launcher.write_files import WindowsWriteFiles, WriteSafetyError
from app.save_parser.adapter import PkhexProcessParser
from app.save_parser.writer import NativeWriteError, PkhexProcessWriter

REPO = Path(__file__).resolve().parents[1]
PARSER = REPO / "companion/parser/PokeApp.Parser/bin/Release/net8.0/PokeApp.Parser.exe"
CHECKS = REPO / "companion/parser/PokeApp.Parser.Checks/bin/Release/net8.0/PokeApp.Parser.Checks.dll"
PUBLIC = Path(os.environ.get("POKEAPP_PUBLIC_FIXTURES", Path(os.environ.get("LOCALAPPDATA", "")) /
                             "PokeApp-migration-evidence/phase22/20261020/native-writes"))
DOTNET = os.environ.get("POKEAPP_DOTNET8") or shutil.which("dotnet") or r"C:\Program Files\dotnet\dotnet.exe"
BELOW = [0, 1, 7, 15, 22, 29]


class BoxLevelRuleTests(unittest.TestCase):
    def test_the_level_is_three_below_the_next_challenge_of_the_rulebook(self):
        # Owner examples: 6 badges -> cap 58 -> 55; 5 badges -> cap 50 -> 47.
        self.assertEqual((box_level_target("Y", 6, 3), box_level_target("X", 5, 3)), (55, 47))
        for matchday in (4, None):  # the last matchday, or no League at all
            self.assertEqual([box_level_target("Y", n, matchday) for n in range(9)],
                             [11, 27, 35, 38, 41, 47, 55, 67, 75])
        rulebook = (REPO / "web/src/features/normativa-content.ts").read_text(encoding="utf-8")
        levels = [int(v) for v in re.findall(r"\blevel: (\d+)", rulebook)]
        self.assertEqual(list(NEXT_CHALLENGE_LEVELS), levels[:9])  # leaders 1-8 and the Elite Four
        self.assertEqual(BOX_LEVEL_MARGIN, 3)

    def test_a_badge_won_early_never_passes_the_cap_of_the_current_matchday(self):
        # Owner rule: seven badges during matchday 3 still mean 58 -> 55, until it closes.
        self.assertEqual([box_level_target("Y", 7, day) for day in (1, 2, 3, 4)], [27, 41, 55, 67])
        self.assertEqual([box_level_target("Y", n, 3) for n in (5, 6, 7, 8)], [47, 55, 55, 55])
        self.assertEqual([box_level_target("Y", n, 1) for n in (0, 1, 2, 3)], [11, 27, 27, 27])

    def test_other_games_and_unknown_badges_have_no_level(self):
        for game, badges in (("OR", 6), ("US", None), (None, 6), ("Y", None), ("Y", 9), ("Y", -1), ("Y", True)):
            with self.subTest(game=game, badges=badges):
                self.assertIsNone(box_level_target(game, badges, 3))

    def test_the_journal_text_refuses_any_other_shape(self):
        change = {"kind": "level_box", "box_index": 3, "level": 55, "slot_indexes": [0, 4],
                  "attempt": "a4740000-0000-4000-8000-000000000004"}
        self.assertIn("Subir al nivel 55 2 Pokémon de la Caja 4", describe(change))
        for wrong in ({"box_index": 4}, {"level": 101}, {"slot_indexes": []}, {"slot_indexes": [4, 0]},
                      {"slot_indexes": [30]}, {"attempt": "x"}, {"extra": 1}):
            with self.subTest(wrong=wrong), self.assertRaises(WriteSafetyError):
                describe(change | wrong)


class League:
    """A signed-in session whose server answers with this League."""

    ME = "10000000-0000-4000-8000-000000000001"
    SID = "40000000-0000-4000-8000-000000000004"

    def __init__(self, number=3, *, seasons=None, next_offset=None, player="active", error=None, **season):
        days = [{"id": f"day-{n}", "number": n, "status": "closed"} for n in range(1, (number or 0) + 1)]
        self._principal = Mock(trainer_id=self.ME)
        self.calls, self.error = [], error
        self.seasons = {"items": [{"id": self.SID, "status": "active"}] if seasons is None else seasons,
                        "next_offset": next_offset}
        self.overview = {
            "season": {"id": self.SID, "status": "active", "current_matchday_id": f"day-{number}" if number else None} | season,
            "days": days, "players": [{"trainer_id": "someone else", "status": "active"}]
            + ([{"trainer_id": self.ME, "status": player}] if player else [])}

    def request(self, method, path):
        self.calls.append((method, path))
        if self.error:
            raise self.error
        return self.overview if path.endswith("/overview") else self.seasons


class LeagueMatchdayTests(unittest.TestCase):
    def test_the_server_says_which_matchday_is_current(self):
        league = League(3)
        self.assertEqual(league_matchday(league), 3)
        self.assertEqual(league.calls, [("GET", "/v1/read/seasons"), ("GET", f"/v1/read/seasons/{League.SID}/overview")])
        self.assertEqual(league_matchday(League(4)), 4)
        # Started, with its first matchday still to be prepared.
        self.assertEqual(league_matchday(League(None)), 1)

    def test_without_a_league_of_their_own_only_the_badges_count(self):
        for league in (League(seasons=[]), League(seasons=[{"id": League.SID, "status": "finished"}]),
                       League(player=None), League(player="withdrawn")):
            self.assertIsNone(league_matchday(league))

    def test_an_unclear_answer_is_never_taken_as_no_limit(self):
        twice = [{"id": League.SID, "status": "active"}] * 2
        for league in (League(seasons=twice), League(seasons=[], next_offset=50), League(seasons=[{}]),
                       League(status="finished"), League(current_matchday_id="another"),
                       League(current_matchday_id=None), League(id="other"),
                       League(error=BackendError("BACKEND_UNAVAILABLE")), League(error=BackendError("FORBIDDEN"))):
            with self.assertRaises(BoxLevelRefused) as caught:
                league_matchday(league)
            self.assertEqual(caught.exception.code, "MATCHDAY_UNKNOWN")

    def test_it_reads_what_the_real_api_answers(self):
        from fastapi.testclient import TestClient
        from test_api_frontend_reads import DAY, PID, SID, ReadStore
        from test_api_phase8b import FakePrincipalRepository, FakeTokenVerifier, TRAINER_ID
        from app.api.config import APIConfig
        from app.api.dependencies import ApiContainer
        from app.api.main import create_app

        store = ReadStore()
        store.data["public_season_players"] = [
            {"id": PID, "season_id": SID, "trainer_id": TRAINER_ID, "status": "active"}]
        store.data["public_matchdays"] = [
            {"id": "50000000-0000-4000-8000-000000000002", "season_id": SID, "number": 2, "status": "closed"},
            {"id": DAY, "season_id": SID, "number": 3, "status": "open"}]
        api = TestClient(create_app(config=APIConfig(), container=ApiContainer(
            token_verifier=FakeTokenVerifier(), principal_repository=FakePrincipalRepository(),
            frontend_read_repository=store)))
        self.addCleanup(api.close)

        def request(method, path):
            answer = api.request(method, path, headers={"Authorization": "Bearer validated"})
            self.assertEqual(answer.status_code, 200, answer.text)
            return answer.json()

        session = Mock(_principal=Mock(trainer_id=request("GET", "/v1/me")["trainer_id"]), request=request)
        self.assertEqual(league_matchday(session), 3)

    def test_a_signed_out_launcher_says_so(self):
        out = League()
        out._principal = None
        for league in (out, League(error=BackendError("SESSION_REJECTED"))):
            with self.assertRaises(BoxLevelRefused) as caught:
                league_matchday(league)
            self.assertEqual(caught.exception.code, "LOGIN_REQUIRED")


@unittest.skipUnless(os.name == "nt" and PARSER.exists() and CHECKS.exists() and (PUBLIC / "Y/prepared").exists(),
                     "build the parser and its checks (Release) and keep the public fixtures")
class BoxLevelEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = tempfile.TemporaryDirectory(prefix="pokeapp-boxlevel-fixture-")
        subprocess.run([DOTNET, str(CHECKS), "--box-level-checks", str(PUBLIC), cls.fixtures.name],
                       check=True, capture_output=True, timeout=600)
        cls.source = (Path(cls.fixtures.name) / "Y-source.sav").read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.fixtures.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="pokeapp-boxlevel-")
        self.root = Path(self.tmp.name)
        self.target = self.root / "main"
        self.target.write_bytes(self.source)
        self.native = PkhexProcessWriter(PARSER)

    def tearDown(self):
        for path in self.root.rglob("*"):
            if path.is_file() and not path.is_symlink():
                path.chmod(stat.S_IWRITE | stat.S_IREAD)
        self.tmp.cleanup()

    def engine(self, *, enabled=False, fault_hook=None):
        return LocalWriteEngine(
            self.root / "profile", self.native, files=WindowsWriteFiles(process_names=list),
            engineering_capability=EngineeringCapability.for_fixture_root(self.root) if enabled else None,
            fault_hook=fault_hook,
        )

    def levels(self, data=None):
        data = self.target.read_bytes() if data is None else data
        return {s["slot_index"]: s["level"] for s in self.native.inspect_box_level(data, 3)["slots"]}

    def apply(self, engine, intent):
        receipt = engine.prepare(engine.enroll(self.target), intent, closed_emulator_confirmed=True)
        self.assertEqual(receipt.status, "AWAITING_CONFIRMATION")
        self.assertEqual(self.target.read_bytes(), self.source)
        result = engine.confirm(intent.operation_id, closed_emulator_confirmed=True)
        self.assertEqual(result.status, "APPLIED_VERIFIED", result.error)

    def test_production_raises_only_those_below_in_box_4_and_can_be_restored(self):
        engine = self.engine()
        intent = box_level_intent(self.native, self.source, 3)
        self.assertEqual((intent.mutation["box_index"], intent.mutation["level"], intent.mutation["slot_indexes"]),
                         (3, 55, BELOW))
        parser = PkhexProcessParser(PARSER)
        before = parser.parse(self.source)
        self.apply(engine, intent)
        self.assertEqual(self.levels(), {s: 55 for s in BELOW} | {2: 55, 3: 80, 4: 0})
        after = parser.parse(self.target.read_bytes())
        self.assertEqual(after.party, before.party)
        self.assertEqual([b for b in after.boxes if b.number != 4], [b for b in before.boxes if b.number != 4])
        backup = self.root / "profile/write-backups" / (intent.operation_id + ".original")
        self.assertEqual(backup.read_bytes(), self.source)
        # A second click finds nobody below the level and writes nothing.
        with self.assertRaises(BoxLevelRefused) as caught:
            box_level_intent(self.native, self.target.read_bytes(), 3)
        self.assertEqual((caught.exception.code, caught.exception.level), ("NOTHING_TO_RAISE", 55))
        self.assertEqual(engine.restore(intent.operation_id, closed_emulator_confirmed=True).status, "RESTORED_VERIFIED")
        self.assertEqual(self.target.read_bytes(), self.source)
        # A restored save is the same bytes again: the next click still works.
        self.apply(engine, box_level_intent(self.native, self.target.read_bytes(), 3))
        self.assertEqual(self.levels()[0], 55)

    def test_an_interrupted_write_is_recovered_from_the_journal(self):
        intent = box_level_intent(self.native, self.source, 3)
        interrupted = self.engine(enabled=True, fault_hook=lambda at: (_ for _ in ()).throw(OSError("power cut"))
                                  if at == "after_publish" else None)
        interrupted.prepare(interrupted.enroll(self.target), intent, closed_emulator_confirmed=True)
        self.assertEqual(interrupted.confirm(intent.operation_id, closed_emulator_confirmed=True).status,
                         "RECOVERY_REQUIRED")
        self.assertEqual(self.engine().reconcile(intent.operation_id).status, "APPLIED_VERIFIED")
        self.assertEqual(self.levels()[0], 55)

    def test_games_without_level_caps_are_refused_and_never_written(self):
        for game in ("OR", "US"):
            data = (Path(self.fixtures.name) / f"{game}-source.sav").read_bytes()
            with self.subTest(game=game), self.assertRaises(BoxLevelRefused) as caught:
                box_level_intent(self.native, data, 3)
            self.assertEqual(caught.exception.code, "LEVEL_CAP_UNKNOWN")

    def test_native_failures_stay_sanitized(self):
        with self.assertRaises(NativeWriteError) as caught:
            self.native.inspect_box_level(b"x" * len(self.source), 3)
        self.assertEqual(caught.exception.code, "CORRUPT_SAVE")
        with self.assertRaises(NativeWriteError) as caught:
            self.native.inspect_box_level(self.source, 31)
        self.assertEqual(caught.exception.code, "UNSAFE_TARGET")


def slot(index, level, egg=False):
    return {"slot_index": index, "species": 25, "is_egg": egg, "eligible": not egg, "level": 0 if egg else level}


class BoxLevelRuntimeTests(Harness):
    READING = {"game": "Y", "trainer_key": "b" * 64, "source_sha256": sha256(b"save").hexdigest(),
               "box_index": 3, "badges": 6, "party_levels": 6, "party_level_mismatches": 0,
               "slots": [slot(0, 30), slot(1, 54), slot(2, 55), slot(3, 60), slot(4, 1, egg=True)]}

    def runtime_with(self, league=None, **reading):
        runtime = self.runtime()
        runtime.session = league or League(3)
        engine = Mock()
        engine.files = Mock(unsafe=True)  # its real method is named assert_closed
        engine.pending.return_value = ()
        engine.native.inspect_box_level.return_value = self.READING | reading
        engine.files.read_path.return_value = b"save"
        engine.allows.side_effect = lambda kind: kind == "level_box"
        runtime.writes.engine = engine
        runtime.writes.selected = Mock(return_value=str(self.ready(runtime)))
        runtime.writes.offer = Mock()
        runtime.writes.state = Mock(return_value={"status": "AWAITING_CONFIRMATION", "operation_id": "op"})
        runtime.writes.confirm = Mock(return_value={"status": "APPLIED_VERIFIED"})
        runtime._load_local = Mock()
        return runtime

    def click(self, runtime):
        before = runtime.value["box_level_seq"]
        runtime._box_level_step()
        self.assertEqual(runtime.value["box_level_seq"], before + 1)
        return runtime.value["box_level_result"]

    def test_one_click_applies_and_says_how_many_and_to_which_level(self):
        runtime = self.runtime_with()
        result = self.click(runtime)
        self.assertEqual((result["ok"], result["raised"], result["level"]), (True, 2, 55))
        self.assertEqual(result["message"], "2 Pokémon de la Caja 4 subidos al nivel 55.")
        mutation = runtime.writes.offer.call_args.args[0].mutation
        self.assertEqual((mutation["box_index"], mutation["level"], mutation["slot_indexes"]), (3, 55, [0, 1]))
        runtime.writes.engine.native.inspect_box_level.assert_called_once_with(b"save", 3)

    def test_seven_badges_wait_for_the_matchday_to_close(self):
        # The same save before and after the League moves from matchday 3 to 4.
        for day, level, slots in ((3, 55, [0, 1]), (4, 67, [0, 1, 2, 3])):
            with self.subTest(day=day):
                runtime = self.runtime_with(League(day), badges=7)
                self.assertEqual(self.click(runtime)["level"], level)
                mutation = runtime.writes.offer.call_args.args[0].mutation
                self.assertEqual((mutation["level"], mutation["slot_indexes"]), (level, slots))

    def test_without_knowing_the_matchday_nothing_is_read_or_written(self):
        for error, code in (("BACKEND_UNAVAILABLE", "MATCHDAY_UNKNOWN"), ("SESSION_REJECTED", "LOGIN_REQUIRED")):
            with self.subTest(error=error):
                runtime = self.runtime_with(League(error=BackendError(error)), badges=7)
                result = self.click(runtime)
                self.assertEqual((result["ok"], result["message"]), (False, BOX_LEVEL_ERRORS[code]))
                runtime.writes.engine.files.read_path.assert_not_called()
                runtime.writes.offer.assert_not_called()

    def test_every_refusal_explains_itself_and_writes_nothing(self):
        cases = (
            ({"slots": []}, BOX_LEVEL_ERRORS["BOX_EMPTY"]),
            ({"slots": [slot(0, 1, egg=True)]}, BOX_LEVEL_ERRORS["BOX_ONLY_EGGS"]),
            ({"slots": [slot(0, 55), slot(1, 70)]}, "Todos los Pokémon de la Caja 4 ya están al nivel 55 o por encima."),
            ({"game": "OR"}, BOX_LEVEL_ERRORS["LEVEL_CAP_UNKNOWN"]),
            ({"party_level_mismatches": 4}, BOX_LEVEL_ERRORS["LEVEL_CURVES_DIFFER"]),
            ({"source_sha256": "0" * 64}, BOX_LEVEL_ERRORS["STALE_SOURCE"]),
        )
        for reading, message in cases:
            with self.subTest(reading=reading):
                runtime = self.runtime_with(**reading)
                result = self.click(runtime)
                self.assertEqual((result["ok"], result["message"]), (False, message))
                runtime.writes.offer.assert_not_called()

    def test_an_open_emulator_is_told_before_reading_the_old_box(self):
        runtime = self.runtime_with(slots=[])
        runtime.writes.engine.files.assert_closed.side_effect = WriteSafetyError("EMULATOR_RUNNING")
        self.assertEqual(self.click(runtime)["message"], BOX_LEVEL_ERRORS["EMULATOR_RUNNING"])
        runtime.writes.offer.assert_not_called()

    def test_a_write_that_did_not_finish_is_never_reported_as_done(self):
        runtime = self.runtime_with()
        runtime.writes.confirm.return_value = {"status": "REJECTED"}
        runtime.writes.engine.status.return_value.error = "FILE_LOCKED_OR_ACCESS_DENIED"
        self.assertEqual(self.click(runtime)["message"], BOX_LEVEL_ERRORS["FILE_LOCKED_OR_ACCESS_DENIED"])
        runtime.writes.confirm.return_value = {"status": "RECOVERY_REQUIRED"}
        runtime.writes.engine.pending.return_value = [Mock(status="RECOVERY_REQUIRED")]
        result = self.click(runtime)
        self.assertFalse(result["ok"])
        self.assertIn("No se pudo verificar", result["message"])
        # With that change still unresolved, the next click says where to look.
        runtime.writes.offer.side_effect = SaveBusy()
        self.assertIn("Revísalo en Saves y Launcher", self.click(runtime)["message"])

    def test_the_command_takes_no_argument(self):
        runtime = self.runtime_with()
        for args in ({"level": 100}, {"box_index": 0}, {"trainer_id": "x"}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                runtime.command("box_level_apply", args)
        self.assertEqual(runtime.command("box_level_apply", {})["status"], "QUEUED")


if __name__ == "__main__":
    unittest.main()
