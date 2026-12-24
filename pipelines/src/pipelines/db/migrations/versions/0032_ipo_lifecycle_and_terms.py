"""ipo lifecycle and terms

The states a public issue reaches and its terms as each source states them. A row of either table is
written once and never changed.

Revision ID: 0032
Revises: 0031
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ISSUES = "ipo_issue"
TRANSITIONS = "ipo_state_transition"
TERMS = "ipo_terms"
FACTS = (TRANSITIONS, TERMS)

STATES = (
    "drhp_filed",
    "sebi_observation",
    "rhp_filed",
    "bidding_open",
    "bidding_closed",
    "allotment",
    "listed",
    "withdrawn",
)
ROUTES = ("profitability", "institutional")
KNOWN_ONCE_READ = "as_of_date <= (observed_at at time zone 'Asia/Kolkata')::date"


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _read(table: str) -> tuple[sa.schema.SchemaItem, ...]:
    """The issue a fact belongs to, when and where it was read, and the day it was known."""
    return (
        sa.Column("issue_id", sa.BigInteger(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("source_id", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["issue_id"], [f"{ISSUES}.issue_id"], name=op.f(f"fk_{table}_issue_id")
        ),
        _check(table, "known_once_read", KNOWN_ONCE_READ),
    )


def upgrade() -> None:
    op.create_table(
        TRANSITIONS,
        *_read(TRANSITIONS),
        sa.Column("state", sa.Text(), nullable=False),
        _check(TRANSITIONS, "state", f"state in {STATES}"),
        sa.PrimaryKeyConstraint("issue_id", "state", "as_of_date", name=op.f(f"pk_{TRANSITIONS}")),
    )
    op.create_table(
        TERMS,
        *_read(TERMS),
        sa.Column("opens_on", sa.Date(), nullable=True),
        sa.Column("closes_on", sa.Date(), nullable=True),
        sa.Column("price_low", sa.Numeric(18, 4), nullable=True),
        sa.Column("price_high", sa.Numeric(18, 4), nullable=True),
        sa.Column("issue_price", sa.Numeric(18, 4), nullable=True),
        sa.Column("lot_size", sa.Integer(), nullable=True),
        sa.Column("minimum_shares", sa.Integer(), nullable=True),
        sa.Column("shares_offered", sa.BigInteger(), nullable=True),
        sa.Column("fresh_amount", sa.Numeric(20, 2), nullable=True),
        sa.Column("offer_for_sale_amount", sa.Numeric(20, 2), nullable=True),
        sa.Column("route", sa.Text(), nullable=True),
        sa.Column("rule_set", sa.Text(), nullable=True),
        _check(TERMS, "closes_after_it_opens", "closes_on >= opens_on"),
        _check(
            TERMS,
            "price_band",
            "(price_low is null) = (price_high is null) and price_low > 0"
            " and price_high >= price_low",
        ),
        _check(TERMS, "issue_price", "issue_price > 0"),
        _check(
            TERMS,
            "smallest_application",
            "lot_size > 0 and minimum_shares > 0 and minimum_shares >= lot_size",
        ),
        _check(TERMS, "shares_offered", "shares_offered > 0"),
        _check(TERMS, "amounts", "fresh_amount >= 0 and offer_for_sale_amount >= 0"),
        _check(TERMS, "route", f"route in {ROUTES}"),
        _check(TERMS, "rule_set", "rule_set <> ''"),
        sa.PrimaryKeyConstraint("issue_id", "source_id", "observed_at", name=op.f(f"pk_{TERMS}")),
    )
    for table in FACTS:
        op.execute(
            f"create trigger {table}_is_append_only before update on {table}"
            f" for each row execute function reject_fact_update('{table}')"
        )


def downgrade() -> None:
    for table in reversed(FACTS):
        op.execute(f"drop trigger {table}_is_append_only on {table}")
        op.drop_table(table)
