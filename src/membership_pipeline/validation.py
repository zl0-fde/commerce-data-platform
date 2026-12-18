"""Eligibility decisions for normalized membership applications."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date, datetime

from membership_pipeline.normalization import NormalizedApplication

_AGE_CUTOFF = date(2004, 1, 1)
_EMAIL_PATTERN = re.compile(
    r"[^\s@]+@(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+(?:com|net)",
    re.IGNORECASE,
)
_MOBILE_PATTERN = re.compile(r"[0-9]{8}")


@dataclass(frozen=True)
class ApplicationDecision:
    """Eligibility result for one normalized application."""

    application: NormalizedApplication
    above_18: bool | None
    membership_id: str | None
    failure_reasons: tuple[str, ...]

    @property
    def is_successful(self) -> bool:
        return not self.failure_reasons


def classify_batch(
    applications: tuple[NormalizedApplication, ...],
) -> tuple[ApplicationDecision, ...]:
    """Evaluate each application independently, preserving input order."""
    return tuple(classify_application(application) for application in applications)


def classify_application(application: NormalizedApplication) -> ApplicationDecision:
    """Apply membership eligibility rules and create an ID only when eligible."""
    failure_reasons = list(application.normalization_issues)

    if not application.first_name or not application.last_name:
        failure_reasons.append("missing_name")
    if _MOBILE_PATTERN.fullmatch(application.mobile_no) is None:
        failure_reasons.append("invalid_mobile_no")
    if _EMAIL_PATTERN.fullmatch(application.email) is None:
        failure_reasons.append("invalid_email")

    above_18 = None
    if application.date_of_birth is None:
        if not application.normalization_issues:
            failure_reasons.append("invalid_date_of_birth")
    else:
        birth_date = datetime.strptime(application.date_of_birth, "%Y%m%d").date()
        above_18 = birth_date < _AGE_CUTOFF
        if not above_18:
            failure_reasons.append("not_over_18")

    membership_id = None
    if not failure_reasons and application.date_of_birth is not None:
        birthday_hash = hashlib.sha256(application.date_of_birth.encode("ascii")).hexdigest()
        membership_id = f"{application.last_name}_{birthday_hash[:5]}"

    return ApplicationDecision(
        application=application,
        above_18=above_18,
        membership_id=membership_id,
        failure_reasons=tuple(failure_reasons),
    )
