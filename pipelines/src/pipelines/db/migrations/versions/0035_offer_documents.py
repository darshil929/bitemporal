"""offer documents

The offer documents of public issues, each file once, and the values read from them with the page
and the words each was read from. A row of either table is written once and never changed.

Revision ID: 0035
Revises: 0034
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "ipo_document"
FACTS = "ipo_document_fact"
TABLES = (DOCUMENTS, FACTS)
KINDS = ("drhp", "rhp", "prospectus", "basis_of_allotment")
READERS = ("rule", "model")


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def upgrade() -> None:
    op.create_table(
        DOCUMENTS,
        sa.Column("document_id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("issue_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("document_date", sa.Date(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("source_id", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("pages", sa.Integer(), nullable=False),
        sa.Column("is_readable", sa.Boolean(), nullable=False),
        _check(DOCUMENTS, "kind", f"kind in {KINDS}"),
        _check(DOCUMENTS, "sha256", "sha256 ~ '^[0-9a-f]{64}$'"),
        _check(DOCUMENTS, "pages", "pages > 0"),
        _check(
            DOCUMENTS,
            "known_once_read",
            "as_of_date <= (observed_at at time zone 'Asia/Kolkata')::date",
        ),
        _check(DOCUMENTS, "read_once_published", "published_at <= observed_at"),
        sa.ForeignKeyConstraint(
            ["issue_id"], ["ipo_issue.issue_id"], name=op.f(f"fk_{DOCUMENTS}_issue_id")
        ),
        sa.PrimaryKeyConstraint("document_id", name=op.f(f"pk_{DOCUMENTS}")),
        sa.UniqueConstraint("sha256", name=op.f(f"uq_{DOCUMENTS}_sha256")),
    )
    op.create_index(op.f(f"ix_{DOCUMENTS}_issue_id"), DOCUMENTS, ["issue_id"])
    op.create_table(
        FACTS,
        sa.Column("document_id", sa.BigInteger(), nullable=False),
        sa.Column("field", sa.Text(), nullable=False),
        sa.Column("item", sa.Text(), server_default="", nullable=False),
        sa.Column("reader_version", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("unit", sa.Text(), nullable=True),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("read_by", sa.Text(), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column(
            "read_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        _check(FACTS, "field", "field <> '' and reader_version <> ''"),
        _check(FACTS, "value", "value <> '' and unit <> ''"),
        _check(FACTS, "page", "page > 0"),
        _check(FACTS, "quote", "btrim(quote) <> ''"),
        _check(FACTS, "read_by", f"read_by in {READERS}"),
        _check(
            FACTS,
            "known_once_read",
            "as_of_date <= (read_at at time zone 'Asia/Kolkata')::date",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"], [f"{DOCUMENTS}.document_id"], name=op.f(f"fk_{FACTS}_document_id")
        ),
        sa.PrimaryKeyConstraint(
            "document_id", "field", "item", "reader_version", name=op.f(f"pk_{FACTS}")
        ),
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
