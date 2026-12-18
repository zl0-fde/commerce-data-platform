from __future__ import annotations

import unittest
from pathlib import Path

from membership_pipeline.ingestion import InputRecord
from membership_pipeline.normalization import normalize_record


class NormalizationTests(unittest.TestCase):
    def test_normalizes_each_supported_birth_date_format(self) -> None:
        test_cases = {
            "1986-01-10": "19860110",
            "1986/01/10": "19860110",
            "01/10/1986": "19860110",
            "10-01-1986": "19860110",
        }

        for raw_date, expected_date in test_cases.items():
            with self.subTest(raw_date=raw_date):
                application = normalize_record(_record(date_of_birth=raw_date))

                self.assertEqual(application.date_of_birth, expected_date)
                self.assertEqual(application.normalization_issues, ())

    def test_marks_missing_or_invalid_birth_dates_as_normalization_issues(self) -> None:
        test_cases = {
            "": "missing_date_of_birth",
            "2021-02-29": "invalid_date_of_birth",
            "1986.01.10": "invalid_date_of_birth",
        }

        for raw_date, expected_issue in test_cases.items():
            with self.subTest(raw_date=raw_date):
                application = normalize_record(_record(date_of_birth=raw_date))

                self.assertIsNone(application.date_of_birth)
                self.assertEqual(application.normalization_issues, (expected_issue,))

    def test_normalizes_whitespace_and_ignores_honorifics_and_suffixes(self) -> None:
        application = normalize_record(_record(name="  Dr.  Jane  Mary  Smith,  PhD  "))

        self.assertEqual(application.name, "Dr. Jane Mary Smith, PhD")
        self.assertEqual(application.first_name, "Jane")
        self.assertEqual(application.last_name, "Smith")

    def test_uses_a_single_name_token_for_both_components(self) -> None:
        application = normalize_record(_record(name="  Cher  "))

        self.assertEqual(application.first_name, "Cher")
        self.assertEqual(application.last_name, "Cher")

    def test_preserves_source_traceability_and_trims_contact_fields(self) -> None:
        application = normalize_record(
            _record(email="  person@example.com ", mobile_no=" 01234567 ")
        )

        self.assertEqual(application.source_file, Path("source.csv"))
        self.assertEqual(application.source_row, 7)
        self.assertEqual(application.email, "person@example.com")
        self.assertEqual(application.mobile_no, "01234567")


def _record(**overrides: str) -> InputRecord:
    values = {
        "name": "Jane Smith",
        "email": "jane@example.com",
        "date_of_birth": "1986-01-10",
        "mobile_no": "01234567",
    }
    values.update(overrides)
    return InputRecord(values=values, source_file=Path("source.csv"), source_row=7)
