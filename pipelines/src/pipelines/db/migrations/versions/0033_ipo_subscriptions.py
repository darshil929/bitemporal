"""ipo subscriptions

The bids an issue's book held by category each time it was read, and each capture scheduled for an
issue with what came of it, one that never ran included. A row of either table is written once and
never changed.

Revision ID: 0033
Revises: 0032
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ISSUES = "ipo_issue"
SUBSCRIPTIONS = "ipo_subscription"
CAPTURES = "ipo_capture_run"
TABLES = (SUBSCRIPTIONS, CAPTURES)

BOOKS = ("bse", "consolidated")
CATEGORIES = (
    "institutions",
    "foreign_institutions",
    "domestic_institutions",
    "mutual_funds",
    "other_institutions",
    "non_institutional",
    "non_institutional_above_10_lakh",
    "non_institutional_up_to_10_lakh",
    "retail",
    "employees",
    "shareholders",
    "policy_holders",
    "total",
)
OUTCOMES = ("stored", "unchanged", "failed", "missed")


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _issue(table: str) -> tuple[sa.schema.SchemaItem, ...]:
    return (
        sa.Column("issue_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["issue_id"], [f"{ISSUES}.issue_id"], name=op.f(f"fk_{table}_issue_id")
        ),
    )


def upgrade() -> None:
    op.create_table(
        SUBSCRIPTIONS,
        *_issue(SUBSCRIPTIONS),
        sa.Column("source_id", sa.Text(), nullable=False),
        sa.Column("book", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("exchange_as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("shares_offered", sa.BigInteger(), nullable=True),
        sa.Column("shares_bid", sa.BigInteger(), nullable=False),
        sa.Column("applications", sa.BigInteger(), nullable=True),
        _check(SUBSCRIPTIONS, "book", f"book in {BOOKS}"),
        _check(SUBSCRIPTIONS, "category", f"category in {CATEGORIES}"),
        _check(
            SUBSCRIPTIONS,
            "known_once_read",
            "as_of_date <= (observed_at at time zone 'Asia/Kolkata')::date",
        ),
        _check(SUBSCRIPTIONS, "shares_offered", "shares_offered > 0"),
        _check(SUBSCRIPTIONS, "shares_bid", "shares_bid >= 0"),
        _check(SUBSCRIPTIONS, "applications", "applications >= 0"),
        sa.PrimaryKeyConstraint(
            "issue_id",
            "source_id",
            "book",
            "category",
            "observed_at",
            name=op.f(f"pk_{SUBSCRIPTIONS}"),
        ),
    )
    op.create_table(
        CAPTURES,
        *_issue(CAPTURES),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ran_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        _check(CAPTURES, "outcome", f"outcome in {OUTCOMES}"),
        _check(CAPTURES, "missed_never_ran", "(outcome = 'missed') = (ran_at is null)"),
        _check(CAPTURES, "ran_when_due", "ran_at >= scheduled_at"),
        _check(CAPTURES, "failure_has_detail", "outcome <> 'failed' or detail is not null"),
        sa.PrimaryKeyConstraint("issue_id", "scheduled_at", name=op.f(f"pk_{CAPTURES}")),
    )
    for table in TABLES:
        op.execute(
            f"create trigger {table}_is_append_only before update on {table}"
            f" for each row execute function reject_fact_update('{table}')"
        )


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"drop trigger {table}_is_append_only on {table}")
        op.drop_table(table)
