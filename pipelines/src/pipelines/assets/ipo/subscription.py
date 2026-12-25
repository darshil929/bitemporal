"""The books of the issues taking bids, read four times each day of their bidding.

The capture runs in a job of its own beside the flows and writes nothing to the ingestion log. A
book that cannot be read fails a check and the row of its capture, and the other issues' books are
stored.
"""

from collections import Counter
from datetime import datetime

from dagster import (
    AssetCheckResult,
    AssetCheckSpec,
    AssetExecutionContext,
    AssetKey,
    MaterializeResult,
    asset,
)

from pipelines import india_clock
from pipelines.assets.ipo.issues import GROUP, ISSUES
from pipelines.ipo_subscription_capture import capture
from pipelines.jobs import CAPTURE_TIME_TAG
from pipelines.resources import Database, IssueBooks

SUBSCRIPTION = AssetKey("ipo_subscription")
BOOKS_CHECK = "every_due_book_is_read"


def capture_due_books(
    context: AssetExecutionContext, database: Database, issue_books: IssueBooks, due: datetime
) -> MaterializeResult[None]:
    captured = capture(database.connect, issue_books.adapter(), due, india_clock.now)
    outcomes = Counter(issue.outcome for issue in captured)
    faults = [
        f"issue {issue.issue_number}: {issue.detail}"
        for issue in captured
        if issue.outcome == "failed"
    ]
    for fault in faults:
        context.log.warning("issue book could not be captured", extra={"detail": fault})
    return MaterializeResult(
        metadata={
            "scheduled_at": due.isoformat(),
            "issues": len(captured),
            **{outcome: outcomes[outcome] for outcome in ("stored", "unchanged", "failed")},
        },
        check_results=[
            AssetCheckResult(
                check_name=BOOKS_CHECK, passed=not faults, metadata={"faults": faults or ["none"]}
            )
        ],
    )


@asset(
    key=SUBSCRIPTION,
    deps=[ISSUES],
    group_name=GROUP,
    check_specs=[AssetCheckSpec(BOOKS_CHECK, asset=SUBSCRIPTION)],
    description="The shares each category had bid for in the books of the issues taking bids.",
)
def ipo_subscription(
    context: AssetExecutionContext, database: Database, issue_books: IssueBooks
) -> MaterializeResult:  # type: ignore[type-arg]  # Dagster refuses arguments beside a check.
    """A run started by hand captures for the moment it starts."""
    stated = context.run.tags.get(CAPTURE_TIME_TAG)
    due = datetime.fromisoformat(stated) if stated else india_clock.now()
    return capture_due_books(context, database, issue_books, due)
