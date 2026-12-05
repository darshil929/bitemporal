"""Prepares a database no flow has written for the application's first-run setup.

    python -m pipelines.first_run_preparation

The setup reads the data status, the history load's estimate and its progress from marts that only
a flow's models step builds, over a source registry that only a flow writes. On a database whose
source registry is empty, this writes the registry from its definitions and builds those marts over
the empty tables, so the setup reads an empty history and requests the whole of it. A database a
flow has written is left as it is.
"""

import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import psycopg

from pipelines.config.settings import DatabaseSettings
from pipelines.resources import Database
from pipelines.sources.registry import load_definitions, sync_registry

DBT_DIR = Path(__file__).resolve().parents[2] / "dbt"
SETUP_MARTS = ("mart_sources", "mart_source_days", "mart_trading_days", "mart_fetch_attempts")


def is_unwritten(connection: psycopg.Connection) -> bool:
    """Every flow writes the source registry first, so an empty one means no flow ran."""
    row = connection.execute("select not exists (select from source_registry)").fetchone()
    return bool(row and row[0])


def build_marts(target: str, environment: dict[str, str] | None = None) -> None:
    """The setup's marts and the staging views beneath them, one at a time, as a flow builds them."""
    selection = " ".join(f"+{mart}" for mart in SETUP_MARTS)
    subprocess.run(
        ["dbt", "run", "--profiles-dir", ".", "--target", target, "--threads", "1"]
        + ["--select", selection],
        cwd=DBT_DIR,
        env={**os.environ, **(environment or {})},
        check=True,
    )


def prepare(
    database: Database, target: str, environment: dict[str, str] | None = None
) -> Sequence[str]:
    """Write the registry and build the setup's marts on an unwritten database; the marts built."""
    with database.connect() as connection:
        if not is_unwritten(connection):
            return ()
        sync_registry(connection, load_definitions())
        connection.commit()
    build_marts(target, environment)
    return SETUP_MARTS


def main() -> int:
    target = DatabaseSettings().data_env
    built = prepare(Database(), target)
    if built:
        print(f"{target}: source registry written, built {', '.join(built)} for first-run setup")
    else:
        print(f"{target}: a flow has written this database; nothing prepared")
    return 0


if __name__ == "__main__":
    sys.exit(main())
