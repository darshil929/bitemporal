"""Public issues are stored under a key of their own, with facts that are added to and never changed."""

from collections.abc import Iterator
from datetime import UTC, date, datetime

import psycopg
import pytest
from alembic.config import Config

from fixtures.database import MIGRATION_SCHEMA

SOURCE = "bse_public_issues"
READ_AT = datetime(2026, 12, 9, 13, 30, tzinfo=UTC)
READ_ON = date(2026, 12, 9)
ATOMBERG_CIN = "U72900MH2012PLC229788"
TONBO_CIN = "U72900KA2004PLC034151"


@pytest.fixture
def schema(migrated: Config, postgres_dsn: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(
        postgres_dsn, options=f"-csearch_path={MIGRATION_SCHEMA},public"
    ) as connection:
        yield connection


def add_issue(
    connection: psycopg.Connection, board: str = "mainboard", previous: int | None = None
) -> int:
    row = connection.execute(
        "insert into ipo_issue (board, first_seen_at, previous_issue_id) values (%s, %s, %s)"
        " returning issue_id",
        (board, READ_AT, previous),
    ).fetchone()
    assert row is not None
    return int(row[0])


def add_fact(connection: psycopg.Connection, table: str, issue: int, **values: object) -> None:
    row = {
        "issue_id": issue,
        "source_id": SOURCE,
        "observed_at": READ_AT,
        "as_of_date": READ_ON,
        **values,
    }
    connection.execute(
        f"insert into {table} ({', '.join(row)}) values ({', '.join(['%s'] * len(row))})",
        list(row.values()),
    )


FACTS: dict[str, dict[str, object]] = {
    "ipo_issue_identifier": {"kind": "name", "value": "Atomberg Technologies Limited"},
    "ipo_state_transition": {"state": "rhp_filed"},
    "ipo_terms": {"price_low": 120, "price_high": 127, "lot_size": 118, "minimum_shares": 118},
}


@pytest.mark.parametrize("table", FACTS)
def test_what_was_read_of_an_issue_cannot_be_changed(
    schema: psycopg.Connection, table: str
) -> None:
    add_fact(schema, table, add_issue(schema), **FACTS[table])

    with pytest.raises(psycopg.errors.RestrictViolation):
        schema.execute(f"update {table} set source_id = 'another_source'")


@pytest.mark.parametrize("table", FACTS)
def test_a_fact_is_not_dated_after_the_day_in_india_it_was_read(
    schema: psycopg.Connection, table: str
) -> None:
    """19:00 in London on 9 December is already 10 December in India."""
    late_evening = datetime(2026, 12, 9, 19, 0, tzinfo=UTC)
    next_day = {**FACTS[table], "observed_at": late_evening, "as_of_date": date(2026, 12, 10)}
    issue = add_issue(schema)
    add_fact(schema, table, issue, **next_day)

    with pytest.raises(psycopg.errors.CheckViolation, match="known_once_read"):
        add_fact(schema, table, issue, **{**next_day, "as_of_date": date(2026, 12, 11)})


def test_an_issue_is_held_before_any_isin_and_linked_to_one_no_instrument_carries_yet(
    schema: psycopg.Connection,
) -> None:
    issue = add_issue(schema)
    add_fact(schema, "ipo_issue_identifier", issue, kind="bse_ipo_no", value="8138")
    add_fact(schema, "ipo_issue_identifier", issue, kind="cin", value=ATOMBERG_CIN)
    add_fact(schema, "ipo_issue_identifier", issue, kind="isin", value="INE0PF101013")

    assert schema.execute("select count(*) from instrument_master").fetchone() == (0,)
    assert schema.execute("select count(*) from ipo_issue_identifier").fetchone() == (3,)


def test_a_company_filing_twice_has_two_issues_the_later_naming_the_first(
    schema: psycopg.Connection,
) -> None:
    first = add_issue(schema)
    second = add_issue(schema)
    for issue in (first, second):
        add_fact(schema, "ipo_issue_identifier", issue, kind="cin", value=TONBO_CIN)

    schema.execute(
        "update ipo_issue set previous_issue_id = %s where issue_id = %s", (first, second)
    )

    assert schema.execute(
        "select issue_id, previous_issue_id from ipo_issue order by issue_id"
    ).fetchall() == [(first, None), (second, first)]
    with pytest.raises(psycopg.errors.CheckViolation):
        schema.execute(
            "update ipo_issue set previous_issue_id = issue_id where issue_id = %s", (first,)
        )


def test_an_issue_is_on_one_of_two_boards(schema: psycopg.Connection) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        add_issue(schema, board="debt")


def test_a_name_that_changes_back_is_held_each_time_it_was_read(schema: psycopg.Connection) -> None:
    issue = add_issue(schema)
    names = ("Atomberg Technologies Limited", "Atomberg Limited", "Atomberg Technologies Limited")
    for hour, name in enumerate(names):
        read_at = READ_AT.replace(hour=hour)
        add_fact(
            schema, "ipo_issue_identifier", issue, kind="name", value=name, observed_at=read_at
        )

    assert schema.execute("select count(*) from ipo_issue_identifier").fetchone() == (3,)


def test_an_exchange_number_belongs_to_one_issue(schema: psycopg.Connection) -> None:
    add_fact(schema, "ipo_issue_identifier", add_issue(schema), kind="bse_ipo_no", value="8158")

    with pytest.raises(psycopg.errors.UniqueViolation):
        add_fact(schema, "ipo_issue_identifier", add_issue(schema), kind="bse_ipo_no", value="8158")


@pytest.mark.parametrize(
    ("kind", "value"),
    [("isin", "ATOMBERG"), ("cin", "INE0PF101013"), ("name", ""), ("scrip_code", "545070")],
)
def test_an_identifier_that_is_not_of_its_kind_is_refused(
    schema: psycopg.Connection, kind: str, value: str
) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        add_fact(schema, "ipo_issue_identifier", add_issue(schema), kind=kind, value=value)


def test_bidding_extended_after_it_closed_opens_again_on_a_later_day(
    schema: psycopg.Connection,
) -> None:
    issue = add_issue(schema)
    seen = datetime(2026, 12, 24, 6, 0, tzinfo=UTC)
    for state, day in (("bidding_open", 18), ("bidding_closed", 22), ("bidding_open", 23)):
        add_fact(
            schema,
            "ipo_state_transition",
            issue,
            state=state,
            as_of_date=date(2026, 12, day),
            observed_at=seen,
        )

    assert schema.execute("select count(*) from ipo_state_transition").fetchone() == (3,)
    with pytest.raises(psycopg.errors.CheckViolation):
        add_fact(schema, "ipo_state_transition", issue, state="gmp_quoted")


def test_a_state_reached_on_a_day_is_held_once_whenever_it_is_read(
    schema: psycopg.Connection,
) -> None:
    issue = add_issue(schema)
    add_fact(schema, "ipo_state_transition", issue, state="rhp_filed")

    with pytest.raises(psycopg.errors.UniqueViolation):
        later = READ_AT.replace(day=10)
        add_fact(schema, "ipo_state_transition", issue, state="rhp_filed", observed_at=later)


def test_changed_terms_stand_beside_the_terms_first_read(schema: psycopg.Connection) -> None:
    issue = add_issue(schema, board="sme")
    add_fact(schema, "ipo_terms", issue, opens_on=date(2026, 12, 18), closes_on=date(2026, 12, 22))
    add_fact(
        schema,
        "ipo_terms",
        issue,
        opens_on=date(2026, 12, 18),
        closes_on=date(2026, 12, 24),
        observed_at=datetime(2026, 12, 22, 6, 0, tzinfo=UTC),
    )

    closes = schema.execute("select closes_on from ipo_terms order by observed_at").fetchall()
    assert closes == [(date(2026, 12, 22),), (date(2026, 12, 24),)]


@pytest.mark.parametrize(
    "terms",
    [
        {"price_low": 127, "price_high": 120},
        {"price_low": 120},
        {"opens_on": date(2026, 12, 15), "closes_on": date(2026, 12, 11)},
        {"lot_size": 1600, "minimum_shares": 1200},
        {"minimum_shares": 0},
        {"issue_price": 0},
        {"shares_offered": 0},
        {"fresh_amount": -1},
        {"offer_for_sale_amount": -1},
        {"route": "unstated"},
        {"rule_set": ""},
    ],
)
def test_terms_no_issue_can_have_are_refused(
    schema: psycopg.Connection, terms: dict[str, object]
) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        add_fact(schema, "ipo_terms", add_issue(schema), **terms)
