"""Normalization of raw membership-application fields."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from membership_pipeline.ingestion import InputBatch, InputRecord

_DATE_FORMATS = (
    (re.compile(r"^\d{4}-\d{2}-\d{2}$"), "%Y-%m-%d"),
    (re.compile(r"^\d{4}/\d{2}/\d{2}$"), "%Y/%m/%d"),
    (re.compile(r"^\d{2}/\d{2}/\d{4}$"), "%m/%d/%Y"),
    (re.compile(r"^\d{2}-\d{2}-\d{4}$"), "%d-%m-%Y"),
)
_HONORIFICS = frozenset({"mr", "mrs", "ms", "miss", "dr", "prof"})
_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv", "md", "dds", "dvm", "phd"})


@dataclass(frozen=True)
class NormalizedApplication:
    """An application with normalized fields and retained source traceability."""

    source_file: Path
    source_row: int
    name: str
    first_name: str
    last_name: str
    email: str
    date_of_birth: str | None
    mobile_no: str
    normalization_issues: tuple[str, ...]


def normalize_batch(batch: InputBatch) -> tuple[NormalizedApplication, ...]:
    """Normalize all records in an input batch without applying business rules."""
    return tuple(normalize_record(record) for record in batch.records)


def normalize_record(record: InputRecord) -> NormalizedApplication:
    """Normalize one input record while preserving invalid values as issues."""
    name, first_name, last_name = _normalize_name(record.values["name"])
    date_of_birth, date_issue = _normalize_date_of_birth(record.values["date_of_birth"])

    issues = (date_issue,) if date_issue else ()
    return NormalizedApplication(
        source_file=record.source_file,
        source_row=record.source_row,
        name=name,
        first_name=first_name,
        last_name=last_name,
        email=record.values["email"].strip(),
        date_of_birth=date_of_birth,
        mobile_no=record.values["mobile_no"].strip(),
        normalization_issues=issues,
    )


def _normalize_name(value: str) -> tuple[str, str, str]:
    normalized_name = " ".join(value.split())
    tokens = normalized_name.split()

    while tokens and _normalized_token(tokens[0]) in _HONORIFICS:
        tokens.pop(0)
    while tokens and _normalized_token(tokens[-1]) in _SUFFIXES:
        tokens.pop()

    tokens = [_display_token(token) for token in tokens]
    if not tokens:
        return normalized_name, "", ""
    if len(tokens) == 1:
        return normalized_name, tokens[0], tokens[0]
    return normalized_name, tokens[0], tokens[-1]


def _normalized_token(token: str) -> str:
    return _display_token(token).casefold()


def _display_token(token: str) -> str:
    return token.strip(".,")


def _normalize_date_of_birth(value: str) -> tuple[str | None, str | None]:
    raw_value = value.strip()
    if not raw_value:
        return None, "missing_date_of_birth"

    for pattern, date_format in _DATE_FORMATS:
        if not pattern.fullmatch(raw_value):
            continue
        try:
            return datetime.strptime(raw_value, date_format).strftime("%Y%m%d"), None
        except ValueError:
            return None, "invalid_date_of_birth"

    return None, "invalid_date_of_birth"
