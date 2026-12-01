"""An incomplete or forged native envelope never authorizes a Box 6 change."""
from copy import deepcopy
from hashlib import sha256
import unittest
from unittest.mock import Mock
from uuid import uuid4

from app.save_parser.native_sizes import NATIVE_SIZES
from app.save_parser.write_models import WriteIntent
from app.save_parser.writer import NativeWriteError, PkhexProcessWriter, WRITER_VERSION


class BadgeEggNativeContractTests(unittest.TestCase):
    def case(self):
        source = bytes(NATIVE_SIZES["Y"])
        output = b"x" + source[1:]
        intent = WriteIntent.create(expected_sha256=sha256(source).hexdigest(), game="Y", trainer_key="b"*64,
            mutation=dict(kind="grant_badge_egg", reward_id=str(uuid4()), species_id=443,
                          egg_seed="1"*64, awarded_on="2026-12-01"))
        diff = intent.mutation | dict(box_index=5, slot_index=0, ability_id=54, hatch_counter=0,
            pokemon_sha256="c"*64, preserved_unrelated=True, checksums_valid=True, signature_valid=True)
        response = dict(status="prepared", game="Y", trainer_key="b"*64, source_sha256=sha256(source).hexdigest(),
                        output_sha256=sha256(output).hexdigest(), semantic_diff=diff)
        return source, output, intent, response

    def test_exact_native_proof_required(self):
        source, output, intent, response = self.case()
        PkhexProcessWriter._validate(response, source, output, intent, "prepared")
        for changes in ({"box_index": 4}, {"box_index": True}, {"slot_index": 30}, {"slot_index": False},
                        {"ability_id": 55}, {"hatch_counter": 1}, {"hatch_counter": False},
                        {"pokemon_sha256": "z"*64}, {"preserved_unrelated": 1},
                        {"checksums_valid": False}, {"unexpected": 1}, {"reward_id": str(uuid4())}):
            candidate = deepcopy(response)
            candidate["semantic_diff"].update(changes)
            with self.assertRaises(NativeWriteError):
                PkhexProcessWriter._validate(candidate, source, output, intent, "prepared")

    def test_capacity_full_means_no_slot_and_exact_source_identity(self):
        source = bytes(NATIVE_SIZES["Y"])
        response = dict(schema_version=1, writer_version=WRITER_VERSION, status="inspected", error=None,
            game="Y", trainer_key="b"*64, source_sha256=sha256(source).hexdigest(), output_sha256=None,
            output_base64=None, semantic_diff=dict(box_index=5, slot_index=None, can_insert=False))
        writer = object.__new__(PkhexProcessWriter)
        writer._run = Mock(return_value=response)
        self.assertFalse(writer.egg_reward_capacity(source)["can_insert"])
        for changes in ({"can_insert": 0}, {"slot_index": 1}, {"box_index": 4}):
            candidate = deepcopy(response)
            candidate["semantic_diff"].update(changes)
            writer._run.return_value = candidate
            with self.assertRaises(NativeWriteError):
                writer.egg_reward_capacity(source)


if __name__ == "__main__":
    unittest.main()
