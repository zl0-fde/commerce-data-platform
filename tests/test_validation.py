from __future__ import annotations

import unittest
from pathlib import Path

from membership_pipeline.ingestion import InputRecord
from membership_pipeline.normalization import normalize_record
from membership_pipeline.validation import classify_application


class ValidationTests(unittest.TestCase):
    def test_successful_application_receives_required_membership_id(self) -> None:
        decision = classify_application(_application())

        self.assertTrue(decision.is_successful)
        self.assertTrue(decision.above_18)
        self.assertEqual(decision.membership_id, "Smith_2fa0f")
        self.assertEqual(decision.failure_reasons, ())

    def test_exactly_eighteen_is_not_over_eighteen(self) -> None:
        decision = classify_application(_application(date_of_birth="2004-01-01"))

        self.assertFalse(decision.is_successful)
        self.assertFalse(decision.above_18)
        self.assertEqual(decision.failure_reasons, ("not_over_18",))
        self.assertIsNone(decision.membership_id)

    def test_previous_day_is_over_eighteen(self) -> None:
        decision = classify_application(_application(date_of_birth="2003-12-31"))

        self.assertTrue(decision.is_successful)
        self.assertTrue(decision.above_18)

    def test_invalid_fields_produce_independent_failure_reasons(self) -> None:
        decision = classify_application(
            _application(name="  ", email="not-an-email", mobile_no="1234567")
        )

        self.assertFalse(decision.is_successful)
        self.assertEqual(
            decision.failure_reasons,
            ("missing_name", "invalid_mobile_no", "invalid_email"),
        )
        self.assertIsNone(decision.membership_id)

    def test_invalid_birth_date_has_unknown_age_and_no_membership_id(self) -> None:
        decision = classify_application(_application(date_of_birth="2000-02-30"))

        self.assertFalse(decision.is_successful)
        self.assertIsNone(decision.above_18)
        self.assertEqual(decision.failure_reasons, ("invalid_date_of_birth",))
        self.assertIsNone(decision.membership_id)

    def test_com_and_net_provider_domains_are_accepted(self) -> None:
        for email in ("jane@gmail.com", "jane@hotmail.com", "jane@mail.example.NET"):
            with self.subTest(email=email):
                self.assertTrue(classify_application(_application(email=email)).is_successful)

    def test_other_top_level_domains_are_rejected(self) -> None:
        for email in ("jane@small-business.biz", "jane@example.org", "jane@example.com.au"):
            with self.subTest(email=email):
                decision = classify_application(_application(email=email))
                self.assertEqual(decision.failure_reasons, ("invalid_email",))
                self.assertIsNone(decision.membership_id)


def _application(**overrides: str):
    values = {
        "name": "Jane Smith",
        "email": "jane@example.com",
        "date_of_birth": "2000-01-01",
        "mobile_no": "01234567",
    }
    values.update(overrides)
    record = InputRecord(values=values, source_file=Path("source.csv"), source_row=2)
    return normalize_record(record)
