from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from membership_pipeline.ingestion import InputContractError, discover_csv_files, load_batch

VALID_HEADER = "name,email,date_of_birth,mobile_no\n"


class IngestionTests(unittest.TestCase):
    def test_load_batch_discovers_csv_files_in_name_order_and_preserves_traceability(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            input_directory = Path(temporary_directory)
            (input_directory / "b.csv").write_text(
                VALID_HEADER + "Bee Example,bee@example.com,2000-01-01,01234567\n",
                encoding="utf-8",
            )
            (input_directory / "a.CSV").write_text(
                VALID_HEADER + "Ay Example,ay@example.com,1999-01-01,76543210\n",
                encoding="utf-8",
            )
            (input_directory / "notes.txt").write_text("ignore me", encoding="utf-8")

            batch = load_batch(input_directory)

            self.assertEqual([path.name for path in batch.source_files], ["a.CSV", "b.csv"])
            self.assertEqual(batch.record_count, 2)
            self.assertEqual(batch.records[0].source_row, 2)
            self.assertEqual(batch.records[0].values["mobile_no"], "76543210")

    def test_discover_csv_files_rejects_directory_without_csv_files(self) -> None:
        with (
            tempfile.TemporaryDirectory() as temporary_directory,
            self.assertRaisesRegex(InputContractError, "No CSV files found"),
        ):
            discover_csv_files(Path(temporary_directory))

    def test_load_batch_rejects_missing_required_columns(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            source_file = Path(temporary_directory) / "applications.csv"
            source_file.write_text(
                "name,email,mobile_no\nExample Person,person@example.com,12345678\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(InputContractError, "date_of_birth"):
                load_batch(Path(temporary_directory))

    def test_load_batch_rejects_duplicate_columns(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            source_file = Path(temporary_directory) / "applications.csv"
            source_file.write_text(
                "name,email,date_of_birth,mobile_no,email\n"
                "Example Person,person@example.com,2000-01-01,12345678,duplicate@example.com\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(InputContractError, "Duplicate columns"):
                load_batch(Path(temporary_directory))
