"""Select an hourly input folder and run the membership pipeline."""

from __future__ import annotations

import argparse
import re
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

from membership_pipeline.cli import main as run_batch


def completed_hour_batch_id(now: datetime) -> str:
    """Name the most recently completed local-clock hour."""
    hour_start = now.replace(minute=0, second=0, microsecond=0)
    return (hour_start - timedelta(hours=1)).strftime("%Y%m%dT%H%M")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Process the previous hourly input folder.")
    parser.add_argument("--input-root", type=Path, default=Path("data/input"))
    parser.add_argument("--output-dir", type=Path, default=Path("data/output"))
    parser.add_argument(
        "--batch-id",
        help="Process a specified hour instead of the previous hour (for reruns).",
    )
    arguments = parser.parse_args(argv)

    batch_id = arguments.batch_id or completed_hour_batch_id(datetime.now(UTC).astimezone())
    if re.fullmatch(r"\d{8}T(?:[01]\d|2[0-3])00", batch_id) is None:
        parser.error("Batch ID must be an hourly folder name such as 20260923T0900")
    return run_batch(
        [
            "--input-dir",
            str(arguments.input_root / batch_id),
            "--output-dir",
            str(arguments.output_dir),
            "--batch-id",
            batch_id,
        ]
    )


if __name__ == "__main__":
    raise SystemExit(main())
