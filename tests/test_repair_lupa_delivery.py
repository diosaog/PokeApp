"""The offline correction must prove the precise historical one-item write."""

import unittest
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from tools.repair_lupa_delivery import prepare_replacement


class LupaRepairTests(unittest.TestCase):
    def setUp(self):
        self.source, self.delivered, self.corrected = b"source", b"delivered", b"corrected"
        self.receipt = {
            "status": "DELIVERED", "kind": "bag", "item_code": "zoom_lens",
            "game_item_id": 276, "game": "Y", "purchase_id": str(uuid4()),
            "operation_id": str(uuid4()),
            "source_sha256": sha256(self.source).hexdigest(),
            "output_sha256": sha256(self.delivered).hexdigest(),
        }
        self.writer = Mock()
        self.writer.prepare.side_effect = [
            SimpleNamespace(output=self.delivered), SimpleNamespace(output=self.corrected)
        ]
        self.writer.inventory.side_effect = [self.inventory(2, 1), self.inventory(3, 1), self.inventory(2, 2)]

    @staticmethod
    def inventory(telescopio, lupa):
        return {"game": "Y", "trainer_key": "a" * 64, "items": {
            "zoom_lens": {"count": telescopio}, "wide_lens": {"count": lupa}
        }}

    def test_existing_telescopios_and_lupas_are_preserved(self):
        output, report = prepare_replacement(self.writer, self.source, self.delivered, self.receipt)
        self.assertEqual(self.corrected, output)
        self.assertEqual({"zoom_lens": 2, "wide_lens": 2}, report["after_counts"])
        self.assertFalse(report["applied_to_player"])
        self.assertEqual(self.receipt["purchase_id"], self.writer.prepare.call_args.args[1].mutation["purchase_id"])

    def test_a_more_recent_save_is_rejected_without_writing(self):
        with self.assertRaisesRegex(ValueError, "DELIVERY_EVIDENCE_MISMATCH"):
            prepare_replacement(self.writer, self.source, self.delivered + b"progress", self.receipt)
        self.writer.prepare.assert_not_called()

    def test_a_different_source_is_rejected_without_writing(self):
        with self.assertRaisesRegex(ValueError, "DELIVERY_EVIDENCE_MISMATCH"):
            prepare_replacement(self.writer, self.source + b"other", self.delivered, self.receipt)
        self.writer.prepare.assert_not_called()

    def test_a_receipt_for_another_item_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "DELIVERY_EVIDENCE_MISMATCH"):
            prepare_replacement(self.writer, self.source, self.delivered, self.receipt | {"game_item_id": 265})
        self.writer.prepare.assert_not_called()

    def test_delivered_bytes_must_reproduce_the_one_item_write(self):
        self.writer.prepare.side_effect = [SimpleNamespace(output=b"different progress")]
        with self.assertRaisesRegex(ValueError, "DELIVERED_SAVE_HAS_OTHER_CHANGES"):
            prepare_replacement(self.writer, self.source, self.delivered, self.receipt)
        self.assertEqual(1, self.writer.prepare.call_count)

    def test_native_result_must_remove_exactly_one_telescopio(self):
        self.writer.inventory.side_effect = [self.inventory(2, 1), self.inventory(3, 1), self.inventory(1, 2)]
        with self.assertRaisesRegex(ValueError, "REPLACEMENT_VERIFICATION_FAILED"):
            prepare_replacement(self.writer, self.source, self.delivered, self.receipt)


if __name__ == "__main__":
    unittest.main()
