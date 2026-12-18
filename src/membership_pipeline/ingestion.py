"""CSV discovery and input-contract validation for application batches."""

from __future__ import annotations

import csv
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

REQUIRED_COLUMNS = ("name", "email", "date_of_birth", "mobile_no")


class InputContractError(ValueError):
    """Raised when a source batch cannot be read according to its contract."""


@dataclass(frozen=True)
class InputRecord:
    """One untransformed application row with source traceability metadata."""

    values: Mapping[str, str]
    source_file: Path
    source_row: int


@dataclass(frozen=True)
class InputBatch:
    """The discovered source files and raw records for one processing batch."""

    source_files: tuple[Path, ...]
    records: tuple[InputRecord, ...]

    @property
    def record_count(self) -> int:
        return len(self.records)


def discover_csv_files(input_directory: Path) -> tuple[Path, ...]:
    """Return CSV files in a deterministic order or raise an input-contract error."""
    if not input_directory.exists():
        raise InputContractError(f"Input directory does not exist: {input_directory}")
    if not input_directory.is_dir():
        raise InputContractError(f"Input path is not a directory: {input_directory}")

    files = tuple(
        sorted(
            (
                path
                for path in input_directory.iterdir()
                if path.is_file() and path.suffix.lower() == ".csv"
            ),
            key=lambda path: path.name.casefold(),
        )
    )
    if not files:
        raise InputContractError(f"No CSV files found in input directory: {input_directory}")
    return files


def load_batch(input_directory: Path) -> InputBatch:
    """Discover, validate, and load all raw records for an input batch."""
    source_files = discover_csv_files(input_directory)
    records: list[InputRecord] = []

    for source_file in source_files:
        records.extend(_load_file(source_file))

    return InputBatch(source_files=source_files, records=tuple(records))


def _load_file(source_file: Path) -> list[InputRecord]:
    with source_file.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        _validate_header(source_file, reader.fieldnames)

        return [
            InputRecord(
                values={column: value or "" for column, value in row.items() if column is not None},
                source_file=source_file,
                source_row=row_number,
            )
            for row_number, row in enumerate(reader, start=2)
        ]


def _validate_header(source_file: Path, fieldnames: list[str] | None) -> None:
    if fieldnames is None:
        raise InputContractError(f"Missing CSV header in source file: {source_file.name}")

    duplicated_columns = sorted(
        {column for column in fieldnames if fieldnames.count(column) > 1}
    )
    if duplicated_columns:
        duplicates = ", ".join(duplicated_columns)
        raise InputContractError(f"Duplicate columns in {source_file.name}: {duplicates}")

    missing_columns = sorted(set(REQUIRED_COLUMNS).difference(fieldnames))
    if missing_columns:
        missing = ", ".join(missing_columns)
        raise InputContractError(f"Missing required columns in {source_file.name}: {missing}")
