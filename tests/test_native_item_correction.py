"""The native bridge accepts only the tightly scoped correction contract."""

import unittest
from uuid import uuid4

from app.save_parser.writer import NativeWriteError, PkhexProcessWriter


class CorrectionContractTests(unittest.TestCase):
    def setUp(self):
        self.mutation = {
            "kind": "correct_item_delivery",
            "from_item": "zoom_lens",
            "to_item": "wide_lens",
            "expected_from_count": 1,
            "expected_to_count": 0,
            "purchase_id": str(uuid4()),
            "correction_id": str(uuid4()),
        }

    def test_exact_correction_contract_is_accepted(self):
        PkhexProcessWriter._validate_correction(self.mutation)

    def test_only_historical_lupa_pair_is_accepted(self):
        for field in ("from_item", "to_item"):
            with self.subTest(field=field), self.assertRaises(NativeWriteError):
                PkhexProcessWriter._validate_correction(self.mutation | {field: "leftovers"})

    def test_missing_or_additional_fields_are_refused(self):
        for field in self.mutation:
            mutation = self.mutation.copy()
            del mutation[field]
            with self.subTest(field=field), self.assertRaises(NativeWriteError):
                PkhexProcessWriter._validate_correction(mutation)
        with self.assertRaises(NativeWriteError):
            PkhexProcessWriter._validate_correction(self.mutation | {"quantity": 2})

    def test_counts_are_nonnegative_integers(self):
        for field in ("expected_from_count", "expected_to_count"):
            for value in (True, -1, "1", 1.0, None):
                with self.subTest(field=field, value=value), self.assertRaises(NativeWriteError):
                    PkhexProcessWriter._validate_correction(self.mutation | {field: value})

    def test_provenance_requires_canonical_uuids(self):
        for field in ("purchase_id", "correction_id"):
            for value in ("bad", None, str(uuid4()).upper(), 1):
                with self.subTest(field=field, value=value), self.assertRaises(NativeWriteError):
                    PkhexProcessWriter._validate_correction(self.mutation | {field: value})

    def test_missing_object_has_a_stable_native_error(self):
        self.assertEqual("CORRECTION_ITEM_MISSING", NativeWriteError("CORRECTION_ITEM_MISSING").code)

    def test_optional_attempt_is_a_canonical_uuid(self):
        PkhexProcessWriter._validate_correction(self.mutation | {"attempt": str(uuid4())})
        for value in ("bad", None, str(uuid4()).upper(), 1):
            with self.subTest(value=value), self.assertRaises(NativeWriteError):
                PkhexProcessWriter._validate_correction(self.mutation | {"attempt": value})


if __name__ == "__main__":
    unittest.main()
