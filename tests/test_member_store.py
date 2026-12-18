from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path

from membership_pipeline.member_store import read_successful_csv

HEADER = (
    "source_file,source_row,first_name,last_name,email,date_of_birth,"
    "mobile_no,above_18,membership_id,failure_reasons\n"
)
ROW = "applications.csv,2,Jane,Smith,jane@example.com,20000101,01234567,true,Smith_12345,\n"


class MemberStoreTests(unittest.TestCase):
    def _read(self, content: str):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "batch.csv"
            path.write_text(content, encoding="utf-8")
            return read_successful_csv(path)

    def test_reads_successful_row_and_keeps_source_identity(self) -> None:
        applications = self._read(HEADER + ROW)

        self.assertEqual(len(applications), 1)
        self.assertEqual(applications[0].batch_id, "batch")
        self.assertEqual(applications[0].source_row, 2)
        self.assertEqual(applications[0].date_of_birth, date(2000, 1, 1))
        self.assertEqual(applications[0].mobile_no, "01234567")

    def test_rejects_failed_row_in_successful_file(self) -> None:
        with self.assertRaisesRegex(ValueError, "not a successful"):
            self._read(HEADER + ROW.replace(",true,", ",false,"))

    def test_rejects_duplicate_source_identity(self) -> None:
        with self.assertRaisesRegex(ValueError, "duplicate source provenance"):
            self._read(HEADER + ROW + ROW)

    def test_rejects_changed_header(self) -> None:
        with self.assertRaisesRegex(ValueError, "membership_id"):
            self._read(HEADER.replace("membership_id,", "") + ROW.replace("Smith_12345,", ""))

    def test_rejects_invalid_birth_date(self) -> None:
        with self.assertRaisesRegex(ValueError, "day is out of range"):
            self._read(HEADER + ROW.replace("20000101", "20000230"))
