"""ipo capture view

What came of each capture of an issue's books, under the company's name as last read. A capture made
after the last bidding day asks again for a closing book, and one that read every book 15 minutes or
more after bidding ended holds it. The API's role reads the view and not the tables it rests on.

Revision ID: 0034
Revises: 0033
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLE = "bitemporal_api"
VIEW = "mart_ipo_captures"

CREATE = f"""
create view {VIEW} as
select
    run.issue_id,
    named.value as company_name,
    run.scheduled_at,
    run.ran_at,
    run.recorded_at,
    run.outcome,
    terms.closes_on,
    coalesce((run.scheduled_at at time zone 'Asia/Kolkata')::date > terms.closes_on, false)
        as is_asked_again,
    coalesce(
        run.outcome in ('stored', 'unchanged')
        and run.ran_at >= (terms.closes_on + time '19:15') at time zone 'Asia/Kolkata',
        false
    ) as holds_closing_book
from ipo_capture_run as run
left join lateral (
    select closes_on from ipo_terms
    where issue_id = run.issue_id and source_id = 'bse_public_issues'
    order by observed_at desc
    limit 1
) as terms on true
left join lateral (
    select value from ipo_issue_identifier
    where issue_id = run.issue_id and kind = 'name'
    order by observed_at desc
    limit 1
) as named on true
"""


def upgrade() -> None:
    op.execute(CREATE)
    op.execute(f"grant select on {VIEW} to {ROLE}")


def downgrade() -> None:
    op.execute(f"drop view {VIEW}")
