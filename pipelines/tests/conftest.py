from collections.abc import Iterator

import psycopg
import pytest
from alembic.config import Config
from psycopg import sql

from fixtures.database import MIGRATION_SCHEMA, SEED_SCHEMA
from pipelines.db.schema import CAPTURES_VIEW, FEATURES_VIEW, Base


@pytest.fixture(autouse=True)
def unpaused_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every source host is asked, whatever the environment file pauses."""
    monkeypatch.setenv("SOURCE_PAUSED_HOSTS", "")


@pytest.fixture
def migrated_connection(migrated: Config, postgres_dsn: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(
        postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public"
    ) as connection:
        yield connection


@pytest.fixture
def issue_models(
    seeded_models: psycopg.Connection, postgres_dsn: str
) -> Iterator[psycopg.Connection]:
    """The built models over tables holding no public issue. What a test writes is given up."""
    with psycopg.connect(postgres_dsn, options=f"-csearch_path={SEED_SCHEMA},public") as connection:
        yield connection
        connection.rollback()


@pytest.fixture
def dbt_built(migrated: Config, postgres_dsn: str) -> Iterator[None]:
    """A migrated schema dbt builds into, cleared of the models and seeds before migrating down.

    The models are views and tables over the migrated tables, which cannot be dropped while views
    stand on them. Every table and view the migrations do not manage is one dbt built.
    """
    yield
    managed = set(Base.metadata.tables) | {"alembic_version"}
    with psycopg.connect(postgres_dsn, autocommit=True) as connection:
        views = connection.execute(
            "select table_name from information_schema.views where table_schema = %s",
            (MIGRATION_SCHEMA,),
        ).fetchall()
        schema = sql.Identifier(MIGRATION_SCHEMA)
        for (view,) in views:
            if view in (FEATURES_VIEW, CAPTURES_VIEW):
                continue
            connection.execute(
                sql.SQL("drop view if exists {}.{} cascade").format(schema, sql.Identifier(view))
            )
        tables = connection.execute(
            "select table_name from information_schema.tables"
            " where table_schema = %s and table_type = 'BASE TABLE'",
            (MIGRATION_SCHEMA,),
        ).fetchall()
        for (table,) in tables:
            if table not in managed:
                connection.execute(
                    sql.SQL("drop table {}.{}").format(schema, sql.Identifier(table))
                )
