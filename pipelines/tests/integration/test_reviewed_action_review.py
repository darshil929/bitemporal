"""The reviewed capital actions are checked against the history the database holds."""

import os
import subprocess
from pathlib import Path

from fixtures.database import MIGRATION_SCHEMA, PointedDatabase, dbt_environment

DBT_DIR = Path(__file__).resolve().parents[2] / "dbt"
CHECK = "assert_reviewed_capital_actions_name_a_venue_record"

# An instrument with a reviewed split on 2016-08-11 that no stored venue record names.
REVIEWED_ISIN = "INE096L01025"


def dbt(dsn: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    """Run dbt against the schema the tests migrate, in the test container."""
    command = [
        "dbt",
        *arguments,
        "--profiles-dir",
        ".",
        "--target",
        MIGRATION_SCHEMA,
    ]
    return subprocess.run(
        command,
        cwd=DBT_DIR,
        env={**os.environ, **dbt_environment(dsn)},
        capture_output=True,
        text=True,
        check=False,
    )


def hold(dsn: str, days: list[str]) -> None:
    """Store the instrument and one complete session at NSE on each day."""
    database = PointedDatabase(dsn=dsn)
    with database.connect() as connection:
        connection.execute(
            "insert into instrument_master (isin, name, country, instrument_type)"
            " values (%s, 'Kesar Terminals', 'IN', 'equity')",
            (REVIEWED_ISIN,),
        )
        for day in days:
            connection.execute(
                "insert into trading_day"
                " (venue, trade_date, as_of_date, is_complete, bars, divergent_instruments)"
                " values ('NSE', %s, %s, true, 1, 0)",
                (day, day),
            )
        connection.commit()


def check(dsn: str) -> subprocess.CompletedProcess[str]:
    return dbt(
        dsn,
        "build",
        "--select",
        f"+{CHECK}",
        "--exclude",
        "test_type:unit",
        "--indirect-selection",
        "empty",
    )


def test_an_action_before_the_history_held_is_not_asked_for(
    dbt_built: None, postgres_dsn: str
) -> None:
    """A bootstrap reads the two most recent years first, holding no venue's record of an earlier
    action.
    """
    hold(postgres_dsn, ["2026-09-24", "2026-09-25"])

    checked = check(postgres_dsn)

    assert checked.returncode == 0, checked.stdout[-3000:]


def test_an_action_inside_the_history_held_names_a_venue_record(
    dbt_built: None, postgres_dsn: str
) -> None:
    hold(postgres_dsn, ["2016-08-10", "2026-09-25"])

    checked = check(postgres_dsn)

    assert checked.returncode != 0
    assert CHECK in checked.stdout
