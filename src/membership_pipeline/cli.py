"""Command-line entry point for membership-application batch processing."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from membership_pipeline.ingestion import InputContractError, load_batch
from membership_pipeline.normalization import normalize_batch
from membership_pipeline.output import write_batch
from membership_pipeline.validation import classify_batch


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser for one application batch."""
    parser = argparse.ArgumentParser(
        description="Discover and validate a batch of membership-application CSV files."
    )
    parser.add_argument(
        "--input-dir",
        required=True,
        type=Path,
        help="Directory containing the CSV files for one processing batch.",
    )
    parser.add_argument(
        "--output-dir",
        required=True,
        type=Path,
        help="Parent directory for successful and unsuccessful batch outputs.",
    )
    parser.add_argument(
        "--batch-id",
        required=True,
        help="Stable identifier for this batch, such as 20260923T0900.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Classify a batch and print a machine-readable processing summary."""
    parser = build_parser()
    arguments = parser.parse_args(argv)

    try:
        batch = load_batch(arguments.input_dir)
    except InputContractError as error:
        parser.error(str(error))

    normalized_records = normalize_batch(batch)
    decisions = classify_batch(normalized_records)
    try:
        output = write_batch(decisions, arguments.output_dir, arguments.batch_id)
    except ValueError as error:
        parser.error(str(error))

    summary = {
        "input_directory": str(arguments.input_dir.resolve()),
        "source_file_count": len(batch.source_files),
        "source_files": [path.name for path in batch.source_files],
        "input_row_count": batch.record_count,
        "batch_id": arguments.batch_id,
        "normalization_issue_count": sum(
            len(record.normalization_issues) for record in normalized_records
        ),
        "successful_application_count": output.successful_count,
        "unsuccessful_application_count": output.unsuccessful_count,
        "successful_output": str(output.successful_path.resolve()),
        "unsuccessful_output": str(output.unsuccessful_path.resolve()),
        "duplicate_membership_ids": output.duplicate_membership_ids,
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0
