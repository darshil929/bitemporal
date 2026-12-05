"""A database no flow has written gains the source registry and the marts first-run setup reads;
one a flow has written is left as it is."""

from collections.abc import Sequence
from datetime import date

import psycopg
import pytest
from alembic.config import Config

from fixtures.database import MIGRATION_SCHEMA, PointedDatabase
from pipelines import first_run_preparation
from pipelines.first_run_preparation import SETUP_MARTS, prepare
from pipelines.sources.registry import load_definitions, sync_registry


def schema(dsn: str) -> psycopg.Connection:
    return psycopg.connect(dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public")


def test_an_unwritten_database_reads_the_registry_and_an_empty_history(
    first_run_prepared: Sequence[str], postgres_dsn: str
) -> None:
    with schema(postgres_dsn) as connection:
        first_days = dict(
            connection.execute(
                "select source_id, first_day from mart_sources where source_id like '%bhavcopy%'"
            ).fetchall()
        )
        counts = [
            connection.execute(f"select count(*) from {mart}").fetchone()
            for mart in SETUP_MARTS[1:]
        ]

    assert first_run_prepared == SETUP_MARTS
    assert first_days == {
        "bse_bhavcopy_equity": date(2016, 12, 12),
        "nse_bhavcopy_equity": date(2011, 6, 22),
    }
    assert counts == [(0,), (0,), (0,)]


def test_a_database_a_flow_has_written_is_left_as_it_is(
    migrated: Config, postgres_dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = PointedDatabase(dsn=postgres_dsn)
    with database.connect() as connection:
        sync_registry(connection, load_definitions())
        connection.commit()

    def built(*_: object) -> None:
        pytest.fail("the marts were built over a written database")

    monkeypatch.setattr(first_run_preparation, "build_marts", built)

    assert prepare(database, MIGRATION_SCHEMA) == ()
    with schema(postgres_dsn) as connection:
        assert connection.execute("select to_regclass('mart_sources')").fetchone() == (None,)
