"""ipo issues

Public issues before they list, under a key of their own, with the names and numbers sources give
them. An identifier is written once and never changed.

Revision ID: 0031
Revises: 0030
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ISSUES = "ipo_issue"
IDENTIFIERS = "ipo_issue_identifier"

BOARDS = ("mainboard", "sme")
KINDS = ("name", "cin", "bse_ipo_no", "exchange_symbol", "isin")
ISIN = "^[A-Z]{2}[A-Z0-9]{9}[0-9]$"
CIN = "^[LU][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6}$"
KNOWN_ONCE_READ = "as_of_date <= (observed_at at time zone 'Asia/Kolkata')::date"
ONE_ISSUE_A_NUMBER = f"uq_{IDENTIFIERS}_bse_ipo_no"
TRIGGER = f"{IDENTIFIERS}_is_append_only"


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def upgrade() -> None:
    op.create_table(
        ISSUES,
        sa.Column("issue_id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("board", sa.Text(), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("previous_issue_id", sa.BigInteger(), nullable=True),
        _check(ISSUES, "board", f"board in {BOARDS}"),
        _check(ISSUES, "follows_another", "previous_issue_id <> issue_id"),
        sa.ForeignKeyConstraint(
            ["previous_issue_id"],
            [f"{ISSUES}.issue_id"],
            name=op.f(f"fk_{ISSUES}_previous_issue_id"),
        ),
        sa.PrimaryKeyConstraint("issue_id", name=op.f(f"pk_{ISSUES}")),
    )
    op.create_table(
        IDENTIFIERS,
        sa.Column("issue_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("source_id", sa.Text(), nullable=False),
        _check(IDENTIFIERS, "kind", f"kind in {KINDS}"),
        _check(IDENTIFIERS, "value", "value = btrim(value) and value <> ''"),
        _check(IDENTIFIERS, "isin_format", f"kind <> 'isin' or value ~ '{ISIN}'"),
        _check(IDENTIFIERS, "cin_format", f"kind <> 'cin' or value ~ '{CIN}'"),
        _check(IDENTIFIERS, "known_once_read", KNOWN_ONCE_READ),
        sa.ForeignKeyConstraint(
            ["issue_id"], [f"{ISSUES}.issue_id"], name=op.f(f"fk_{IDENTIFIERS}_issue_id")
        ),
        sa.PrimaryKeyConstraint(
            "issue_id", "kind", "value", "observed_at", name=op.f(f"pk_{IDENTIFIERS}")
        ),
    )
    op.create_index(
        ONE_ISSUE_A_NUMBER,
        IDENTIFIERS,
        ["value"],
        unique=True,
        postgresql_where=sa.text("kind = 'bse_ipo_no'"),
    )
    op.execute(
        f"create trigger {TRIGGER} before update on {IDENTIFIERS}"
        f" for each row execute function reject_fact_update('{IDENTIFIERS}')"
    )


def downgrade() -> None:
    op.execute(f"drop trigger {TRIGGER} on {IDENTIFIERS}")
    op.drop_table(IDENTIFIERS)
    op.drop_table(ISSUES)
