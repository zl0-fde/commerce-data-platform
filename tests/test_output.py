from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from membership_pipeline.ingestion import InputRecord
from membership_pipeline.normalization import normalize_record
from membership_pipeline.output import write_batch
from membership_pipeline.validation import classify_application


class OutputTests(unittest.TestCase):
    def test_writes_separate_consolidated_files_with_failure_reasons(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_directory = Path(temporary_directory)
            decisions = (
                _decision("Jane Smith", "jane@example.com", 2),
                _decision("Bob Lee", "bob@example.org", 3),
            )

            result = write_batch(decisions, output_directory, "20260923T0900")

            self.assertEqual((result.successful_count, result.unsuccessful_count), (1, 1))
            successful = _read_rows(result.successful_path)
            unsuccessful = _read_rows(result.unsuccessful_path)
            self.assertEqual(successful[0]["membership_id"], "Smith_2fa0f")
            self.assertEqual(successful[0]["above_18"], "true")
            self.assertEqual(unsuccessful[0]["failure_reasons"], "invalid_email")
            self.assertEqual(unsuccessful[0]["source_row"], "3")
            self.assertEqual(unsuccessful[0]["membership_id"], "")

    def test_rerunning_batch_replaces_only_its_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_directory = Path(temporary_directory)
            initial = (_decision("Jane Smith", "jane@example.com", 2),)
            write_batch(initial, output_directory, "20260923T0900")
            other_batch = write_batch(initial, output_directory, "20260923T1000")

            rerun = write_batch((), output_directory, "20260923T0900")

            self.assertEqual(_read_rows(rerun.successful_path), [])
            self.assertEqual(_read_rows(rerun.unsuccessful_path), [])
            self.assertEqual(len(_read_rows(other_batch.successful_path)), 1)
            self.assertEqual(list(output_directory.rglob("*.tmp")), [])

    def test_rejects_batch_ids_that_can_escape_the_output_directory(self) -> None:
        with (
            tempfile.TemporaryDirectory() as temporary_directory,
            self.assertRaisesRegex(ValueError, "Batch ID"),
        ):
            write_batch((), Path(temporary_directory), "../other")

    def test_reports_membership_id_collisions_without_changing_the_required_id(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            decisions = (
                _decision("Jane Smith", "jane@example.com", 2),
                _decision("John Smith", "john@example.net", 3),
            )

            result = write_batch(decisions, Path(temporary_directory), "sample")

            self.assertEqual(result.successful_count, 2)
            self.assertEqual(result.duplicate_membership_ids, ("Smith_2fa0f",))


def _decision(name: str, email: str, source_row: int):
    record = InputRecord(
        values={
            "name": name,
            "email": email,
            "date_of_birth": "2000-01-01",
            "mobile_no": "01234567",
        },
        source_file=Path("input.csv"),
        source_row=source_row,
    )
    return classify_application(normalize_record(record))


def _read_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))
