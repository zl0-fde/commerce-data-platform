"""Load successful membership-application batches into the commerce PostgreSQL database."""

from __future__ import annotations

import argparse
import csv
import getpass
import json
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

REQUIRED_COLUMNS = frozenset(
    {
        "source_file",
        "source_row",
        "first_name",
        "last_name",
        "email",
        "date_of_birth",
        "mobile_no",
        "above_18",
        "membership_id",
        "failure_reasons",
    }
)


@dataclass(frozen=True)
class StoredApplication:
    batch_id: str
    source_file: str
    source_row: int
    membership_id: str
    first_name: str
    last_name: str
    email: str
    date_of_birth: date
    mobile_no: str

    @property
    def values(self) -> tuple[object, ...]:
        return (
            self.batch_id,
            self.source_file,
            self.source_row,
            self.membership_id,
            self.first_name,
            self.last_name,
            self.email,
            self.date_of_birth,
            self.mobile_no,
        )


def read_successful_csv(path: Path) -> tuple[StoredApplication, ...]:
    """Validate the successful-output contract before writing any database rows."""
    if not path.is_file() or path.suffix.lower() != ".csv":
        raise ValueError(f"Expected a successful CSV file: {path}")
    applications: list[StoredApplication] = []
    source_keys: set[tuple[str, int]] = set()
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = reader.fieldnames or []
        if len(columns) != len(set(columns)):
            raise ValueError(f"Duplicate CSV columns: {path}")
        missing = REQUIRED_COLUMNS.difference(columns)
        if missing:
            raise ValueError(f"Missing CSV columns: {', '.join(sorted(missing))}")
        for csv_row, row in enumerate(reader, start=2):
            try:
                if None in row or row["above_18"] != "true" or row["failure_reasons"]:
                    raise ValueError("not a successful application row")
                source_file = row["source_file"]
                source_row = int(row["source_row"])
                birth_text = row["date_of_birth"]
                birth_date = date.fromisoformat(
                    f"{birth_text[:4]}-{birth_text[4:6]}-{birth_text[6:]}"
                )
                if len(birth_text) != 8 or not birth_text.isdigit():
                    raise ValueError("date_of_birth must be YYYYMMDD")
                if source_row < 2 or not source_file:
                    raise ValueError("invalid source provenance")
                if (source_file, source_row) in source_keys:
                    raise ValueError("duplicate source provenance")
                if not all(
                    row[field] for field in ("first_name", "last_name", "email", "membership_id")
                ):
                    raise ValueError("missing required application value")
                if (
                    len(row["mobile_no"]) != 8
                    or not row["mobile_no"].isascii()
                    or not row["mobile_no"].isdigit()
                ):
                    raise ValueError("mobile_no must contain 8 ASCII digits")
                source_keys.add((source_file, source_row))
                applications.append(
                    StoredApplication(
                        path.stem,
                        source_file,
                        source_row,
                        row["membership_id"],
                        row["first_name"],
                        row["last_name"],
                        row["email"],
                        birth_date,
                        row["mobile_no"],
                    )
                )
            except (TypeError, ValueError) as error:
                raise ValueError(f"{path.name} CSV record {csv_row}: {error}") from error
    return tuple(applications)


def import_applications(connection, applications: tuple[StoredApplication, ...]) -> dict[str, int]:
    """Store one batch atomically; replays must match the original source rows."""
    inserted = 0
    with connection.cursor() as cursor:
        # Serialize importers so the global collision check sees a stable set.
        cursor.execute("SELECT pg_advisory_xact_lock(23002)")
        for application in applications:
            cursor.execute(
                """
                INSERT INTO commerce.membership_application (
                    batch_id, source_file, source_row, membership_id, first_name,
                    last_name, email, date_of_birth, mobile_no
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (batch_id, source_file, source_row) DO NOTHING
                RETURNING application_id
                """,
                application.values,
            )
            if cursor.fetchone() is not None:
                inserted += 1
                continue
            cursor.execute(
                """
                SELECT batch_id, source_file, source_row, membership_id, first_name,
                       last_name, email, date_of_birth, mobile_no
                FROM commerce.membership_application
                WHERE batch_id = %s AND source_file = %s AND source_row = %s
                """,
                application.values[:3],
            )
            if cursor.fetchone() != application.values:
                raise ValueError(
                    f"Source row changed after import: {application.batch_id}/"
                    f"{application.source_file}:{application.source_row}"
                )

        cursor.execute(
            """
            INSERT INTO commerce.member (application_id)
            SELECT a.application_id
            FROM commerce.membership_application AS a
            WHERE NOT EXISTS (
                SELECT 1 FROM commerce.member AS m
                WHERE m.application_id = a.application_id
            )
            ON CONFLICT (application_id) DO NOTHING
            """
        )
        new_members = cursor.rowcount
        cursor.execute(
            """
            SELECT COUNT(*) FROM (
                SELECT membership_id
                FROM commerce.membership_application
                GROUP BY membership_id HAVING COUNT(*) > 1
            ) AS collisions
            """
        )
        ambiguous_ids = cursor.fetchone()[0]
    return {
        "input_rows": len(applications),
        "inserted_applications": inserted,
        "existing_applications": len(applications) - inserted,
        "new_members": new_members,
        "ambiguous_membership_ids": ambiguous_ids,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input", type=Path, required=True, help="Successful-applications CSV from the pipeline"
    )
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=5433)
    parser.add_argument("--database", default=os.environ.get("POSTGRES_DB", "commerce"))
    parser.add_argument("--user", default="postgres")
    args = parser.parse_args()
    applications = read_successful_csv(args.input)
    password = os.environ.get("PGPASSWORD") or getpass.getpass("PostgreSQL password: ")

    import psycopg

    with psycopg.connect(
        host=args.host,
        port=args.port,
        dbname=args.database,
        user=args.user,
        password=password,
    ) as connection:
        summary = import_applications(connection, applications)
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
