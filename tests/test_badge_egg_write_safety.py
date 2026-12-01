"""Real NTFS journal abandonment, preserving external resaves and replacements."""
import os
import stat
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from app.launcher.write_engine import PairedApplyPermit
from app.launcher.write_files import WriteSafetyError
from app.save_parser.write_models import WriteIntent
from tests.test_phase22_write_engine import SOURCE, TRAINER, engine_at


@unittest.skipUnless(os.name == "nt", "requires Windows NTFS")
class BadgeEggAbandonTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="pokeapp-egg-safety-")
        self.root = Path(self.tmp.name)
        self.target = self.root / "main"
        self.target.write_bytes(SOURCE)
        self.engine = engine_at(self.root)
        from hashlib import sha256
        self.intent = WriteIntent.create(expected_sha256=sha256(SOURCE).hexdigest(),
            game="X", trainer_key=TRAINER, mutation=dict(kind="grant_badge_egg",
                reward_id=str(uuid4()), species_id=443, egg_seed="1"*64, awarded_on="2026-12-01"))
        self.engine.prepare(self.engine.enroll(self.target), self.intent, closed_emulator_confirmed=True)
        self.permit = PairedApplyPermit(self.intent.operation_id)

    def tearDown(self):
        for path in self.root.rglob("*"):
            if path.is_file() and not path.is_symlink():
                path.chmod(stat.S_IWRITE | stat.S_IREAD)
        self.tmp.cleanup()

    def test_external_resave_is_preserved_and_journal_abandoned(self):
        newest = SOURCE + b"NEWEST EMULATOR SAVE"
        self.target.write_bytes(newest)
        receipt = self.engine.abandon_unapplied_badge_egg(self.intent.operation_id, paired_permit=self.permit)
        self.assertEqual("REJECTED", receipt.status)
        self.assertEqual(newest, self.target.read_bytes())
        self.assertEqual((), self.engine.pending())
        backup = self.root / "profile/write-backups" / (self.intent.operation_id + ".original")
        self.assertEqual(SOURCE, backup.read_bytes())

    def test_atomic_replacement_and_missing_path_never_trigger_restore(self):
        displaced = self.root / "game-backup"
        self.target.rename(displaced)
        self.target.write_bytes(b"new file from emulator")
        self.engine.abandon_unapplied_badge_egg(self.intent.operation_id, paired_permit=self.permit)
        self.assertEqual(b"new file from emulator", self.target.read_bytes())
        self.assertEqual(SOURCE, displaced.read_bytes())
        self.target.unlink()
        self.engine.abandon_unapplied_badge_egg(self.intent.operation_id, paired_permit=self.permit)
        self.assertFalse(self.target.exists())

    def test_commit_started_cannot_be_abandoned_or_faked_permit(self):
        with self.assertRaises(WriteSafetyError):
            self.engine.abandon_unapplied_badge_egg(self.intent.operation_id, paired_permit={"operation_id": self.intent.operation_id})
        record = self.engine._load(self.intent.operation_id)
        record["commit_started"] = True
        self.engine._save(record)
        with self.assertRaises(WriteSafetyError):
            self.engine.abandon_unapplied_badge_egg(self.intent.operation_id, paired_permit=self.permit)
        self.assertEqual(SOURCE, self.target.read_bytes())

    def test_rearm_after_safe_abort_preserves_same_candidate_and_newest_source(self):
        self.engine.abandon_unapplied_badge_egg(self.intent.operation_id, paired_permit=self.permit)
        # A same-byte emulator replacement still gets a fresh NTFS identity.
        old = self.root / "emulator-old"
        self.target.rename(old)
        self.target.write_bytes(SOURCE)
        receipt = self.engine.rearm_unapplied_badge_egg(self.intent.operation_id,
            target=self.engine.enroll(self.target), paired_permit=self.permit)
        self.assertEqual("AWAITING_CONFIRMATION", receipt.status)
        self.assertEqual(SOURCE, self.target.read_bytes())
        result = self.engine.confirm(self.intent.operation_id, closed_emulator_confirmed=True,
                                     paired_permit=self.permit)
        self.assertEqual("APPLIED_VERIFIED", result.status, result.error)
        self.assertEqual(SOURCE, old.read_bytes())

    def test_rearm_refuses_corrupt_stage_and_newer_source_without_touching_either(self):
        self.engine.abandon_unapplied_badge_egg(self.intent.operation_id, paired_permit=self.permit)
        record = self.engine._load(self.intent.operation_id)
        stage = self.engine._handoff_path(record, ".stage")
        stage.write_bytes(b"external stage occupant")
        with self.assertRaises(WriteSafetyError):
            self.engine.rearm_unapplied_badge_egg(self.intent.operation_id,
                target=self.engine.enroll(self.target), paired_permit=self.permit)
        self.assertEqual(b"external stage occupant", stage.read_bytes())
        self.target.write_bytes(SOURCE + b"new gameplay")
        with self.assertRaises(WriteSafetyError):
            self.engine.rearm_unapplied_badge_egg(self.intent.operation_id,
                target=self.engine.enroll(self.target), paired_permit=self.permit)
        self.assertEqual(SOURCE + b"new gameplay", self.target.read_bytes())


if __name__ == "__main__":
    unittest.main()
