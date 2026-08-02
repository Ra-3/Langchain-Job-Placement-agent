#!/usr/bin/env python3
"""One-time, non-destructive import from the legacy SQLite store.

The source file is read-only. The importer creates missing application tables
in PostgreSQL, refuses to merge into non-empty target tables, copies rows in
foreign-key order, resets PostgreSQL sequences, and verifies every row count.
The pgvector company tables are outside SQLAlchemy's application metadata and
are left untouched.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.engine import Connection, make_url
from sqlalchemy.exc import SQLAlchemyError

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import settings  # noqa: E402
from app.db import models  # noqa: E402,F401 - register ORM tables
from app.db.database import Base  # noqa: E402

DEFAULT_SOURCE = PROJECT_ROOT / "data" / "jobagent.db"


class MigrationError(RuntimeError):
    pass


def _application_tables():
    return tuple(Base.metadata.sorted_tables)


def _counts(connection: Connection, tables) -> dict[str, int]:
    return {
        table.name: int(
            connection.execute(select(func.count()).select_from(table)).scalar_one()
        )
        for table in tables
    }


def _source_counts(connection: Connection, tables) -> dict[str, int]:
    available = set(inspect(connection).get_table_names())
    missing = [table.name for table in tables if table.name not in available]
    if missing:
        raise MigrationError(
            "Legacy SQLite database is missing expected tables: " + ", ".join(missing)
        )
    return _counts(connection, tables)


def _target_counts(connection: Connection, tables) -> dict[str, int]:
    available = set(inspect(connection).get_table_names())
    return {
        table.name: (
            int(connection.execute(select(func.count()).select_from(table)).scalar_one())
            if table.name in available
            else 0
        )
        for table in tables
    }


def _reset_postgres_sequences(connection: Connection, tables) -> None:
    for table in tables:
        if "id" not in table.c:
            continue
        sequence = connection.execute(
            text("SELECT pg_get_serial_sequence(:table_name, 'id')"),
            {"table_name": table.name},
        ).scalar_one()
        if not sequence:
            continue
        # The table identifier comes exclusively from registered ORM metadata.
        connection.execute(
            text(
                f"""
                SELECT setval(
                    pg_get_serial_sequence(:table_name, 'id')::regclass,
                    COALESCE(MAX(id), 1),
                    MAX(id) IS NOT NULL
                )
                FROM "{table.name}"
                """
            ),
            {"table_name": table.name},
        )


def migrate(source_path: Path, target_url: str, dry_run: bool = False) -> dict[str, int]:
    source_path = source_path.expanduser().resolve()
    if not source_path.is_file():
        raise MigrationError(f"SQLite source does not exist: {source_path}")

    parsed_target = make_url(target_url)
    if parsed_target.get_backend_name() != "postgresql":
        raise MigrationError("The migration target must be PostgreSQL.")

    source_uri = f"{source_path.as_uri()}?mode=ro"
    source_engine = create_engine(
        "sqlite://",
        creator=lambda: sqlite3.connect(source_uri, uri=True),
        future=True,
    )
    target_engine = create_engine(target_url, future=True, pool_pre_ping=True)
    tables = _application_tables()

    try:
        with source_engine.connect() as source:
            source.exec_driver_sql("PRAGMA query_only = ON")
            integrity = source.exec_driver_sql("PRAGMA integrity_check").scalar_one()
            if integrity != "ok":
                raise MigrationError(f"SQLite integrity check failed: {integrity}")
            foreign_key_errors = source.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
            if foreign_key_errors:
                raise MigrationError(
                    f"SQLite has {len(foreign_key_errors)} foreign-key violation(s)."
                )
            source_counts = _source_counts(source, tables)

            with target_engine.connect() as target:
                target_counts = _target_counts(target, tables)

            occupied = {name: count for name, count in target_counts.items() if count}
            if occupied:
                details = ", ".join(f"{name}={count}" for name, count in occupied.items())
                raise MigrationError(
                    "PostgreSQL application tables are not empty "
                    f"({details}). No rows were changed."
                )

            if dry_run:
                return source_counts

            # PostgreSQL supports transactional DDL. Schema creation, copy,
            # sequence repair, and verification therefore commit together.
            with target_engine.begin() as target:
                Base.metadata.create_all(target)
                # Re-check inside the write transaction in case another process
                # inserted rows after the initial safety check.
                occupied = {
                    name: count
                    for name, count in _counts(target, tables).items()
                    if count
                }
                if occupied:
                    details = ", ".join(f"{name}={count}" for name, count in occupied.items())
                    raise MigrationError(
                        "PostgreSQL application tables became non-empty "
                        f"({details}). No rows were changed."
                    )

                for table in tables:
                    rows = [
                        dict(row)
                        for row in source.execute(select(table)).mappings().all()
                    ]
                    if rows:
                        target.execute(table.insert(), rows)
                _reset_postgres_sequences(target, tables)

                migrated_counts = _counts(target, tables)
                if migrated_counts != source_counts:
                    raise MigrationError(
                        "Post-migration verification failed: "
                        f"source={source_counts}, target={migrated_counts}"
                    )
                return migrated_counts
    finally:
        source_engine.dispose()
        target_engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Import the legacy local SQLite app data into PostgreSQL."
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_SOURCE,
        help=f"SQLite file to read (default: {DEFAULT_SOURCE})",
    )
    parser.add_argument(
        "--target-url",
        default=settings.database_url,
        help="PostgreSQL SQLAlchemy URL (defaults to DATABASE_URL)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate both stores and print source counts without writing rows.",
    )
    args = parser.parse_args()

    display_url = make_url(args.target_url).render_as_string(hide_password=True)
    mode = "Dry run" if args.dry_run else "Migration"
    print(f"{mode}: {args.source.expanduser().resolve()} -> {display_url}")
    try:
        counts = migrate(args.source, args.target_url, dry_run=args.dry_run)
    except (MigrationError, OSError, SQLAlchemyError, ValueError) as error:
        print(f"Stopped safely: {error}", file=sys.stderr)
        return 1

    for table, count in counts.items():
        print(f"  {table}: {count}")
    if args.dry_run:
        print("Dry run passed; no rows were changed.")
    else:
        print("Migration verified. The SQLite source was preserved as an inactive backup.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
