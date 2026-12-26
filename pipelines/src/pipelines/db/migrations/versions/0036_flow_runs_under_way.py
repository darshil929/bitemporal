"""flow runs under way

Each run of the history bootstrap or the daily sync that waits or runs now, however it was started:
its days, who started it, when it was queued and started, and when it was last seen unfinished. A
row is the run's present state, changed while the run goes and removed once it ends. The API's role
reads it.

Revision ID: 0036
Revises: 0035
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLE = "bitemporal_api"
TABLE = "flow_run_under_way"
FLOWS = ("bootstrap", "sync")
STARTERS = ("request", "schedule", "command_line")


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("run_id", sa.Text(), nullable=False),
        sa.Column("flow", sa.Text(), nullable=False),
        sa.Column("first_day", sa.Date(), nullable=False),
        sa.Column("last_day", sa.Date(), nullable=False),
        sa.Column("started_by", sa.Text(), nullable=False),
        sa.Column("queued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "seen_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(f"flow in {FLOWS}", name=op.f(f"ck_{TABLE}_flow")),
        sa.CheckConstraint(f"started_by in {STARTERS}", name=op.f(f"ck_{TABLE}_started_by")),
        sa.CheckConstraint("last_day >= first_day", name=op.f(f"ck_{TABLE}_days")),
        sa.PrimaryKeyConstraint("run_id", name=op.f(f"pk_{TABLE}")),
    )
    op.execute(f"grant select on {TABLE} to {ROLE}")


def downgrade() -> None:
    op.drop_table(TABLE)
