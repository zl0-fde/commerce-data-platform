"""Consolidated CSV output for one application batch."""

from __future__ import annotations

import csv
import os
import re
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from membership_pipeline.validation import ApplicationDecision

_BATCH_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_OUTPUT_COLUMNS = (
    "source_file",
    "source_row",
    "name",
    "first_name",
    "last_name",
    "email",
    "date_of_birth",
    "mobile_no",
    "above_18",
    "membership_id",
    "failure_reasons",
)


@dataclass(frozen=True)
class BatchOutput:
    """Locations and row counts for the two consolidated output files."""

    successful_path: Path
    unsuccessful_path: Path
    successful_count: int
    unsuccessful_count: int
    duplicate_membership_ids: tuple[str, ...]


def write_batch(
    decisions: tuple[ApplicationDecision, ...], output_directory: Path, batch_id: str
) -> BatchOutput:
    """Write both categories to stable batch paths, replacing prior runs of the same batch."""
    if _BATCH_ID_PATTERN.fullmatch(batch_id) is None:
        raise ValueError("Batch ID must contain only letters, digits, underscores, or hyphens")

    successful = tuple(decision for decision in decisions if decision.is_successful)
    unsuccessful = tuple(decision for decision in decisions if not decision.is_successful)
    if any(decision.membership_id is None for decision in successful):
        raise ValueError("A successful application is missing its membership ID")
    membership_id_counts = Counter(
        decision.membership_id for decision in successful if decision.membership_id is not None
    )
    duplicate_membership_ids = tuple(
        sorted(membership_id for membership_id, count in membership_id_counts.items() if count > 1)
    )
    successful_path = output_directory / "successful" / f"{batch_id}.csv"
    unsuccessful_path = output_directory / "unsuccessful" / f"{batch_id}.csv"

    staged_paths: list[Path] = []
    try:
        staged_successful = _stage_csv(successful_path, successful)
        staged_paths.append(staged_successful)
        staged_unsuccessful = _stage_csv(unsuccessful_path, unsuccessful)
        staged_paths.append(staged_unsuccessful)

        os.replace(staged_successful, successful_path)
        os.replace(staged_unsuccessful, unsuccessful_path)
    finally:
        for staged_path in staged_paths:
            staged_path.unlink(missing_ok=True)

    return BatchOutput(
        successful_path=successful_path,
        unsuccessful_path=unsuccessful_path,
        successful_count=len(successful),
        unsuccessful_count=len(unsuccessful),
        duplicate_membership_ids=duplicate_membership_ids,
    )


def _stage_csv(target_path: Path, decisions: tuple[ApplicationDecision, ...]) -> Path:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    staged_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            prefix=f".{target_path.stem}-",
            suffix=".tmp",
            dir=target_path.parent,
            delete=False,
        ) as handle:
            staged_path = Path(handle.name)
            writer = csv.DictWriter(handle, fieldnames=_OUTPUT_COLUMNS)
            writer.writeheader()
            for decision in decisions:
                writer.writerow(_output_row(decision))
    except Exception:
        if staged_path is not None:
            staged_path.unlink(missing_ok=True)
        raise
    assert staged_path is not None
    return staged_path


def _output_row(decision: ApplicationDecision) -> dict[str, str | int]:
    application = decision.application
    return {
        "source_file": application.source_file.name,
        "source_row": application.source_row,
        "name": application.name,
        "first_name": application.first_name,
        "last_name": application.last_name,
        "email": application.email,
        "date_of_birth": application.date_of_birth or "",
        "mobile_no": application.mobile_no,
        "above_18": "" if decision.above_18 is None else str(decision.above_18).lower(),
        "membership_id": decision.membership_id or "",
        "failure_reasons": "|".join(decision.failure_reasons),
    }
