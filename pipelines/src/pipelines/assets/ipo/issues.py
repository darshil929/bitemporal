"""The initial public offers the exchange lists, with the terms and the bidding state of each.

Nothing here writes to the ingestion log, whose failures count against the flow running at the time.
A list that could not be read whole fails a check that stops nothing, so the issues already known
are still followed.
"""

import psycopg
from dagster import (
    AssetCheckResult,
    AssetCheckSpec,
    AssetExecutionContext,
    AssetKey,
    MaterializeResult,
    asset,
)

from pipelines import india_clock
from pipelines.ipo_bidding_states import close_finished_bidding, open_bidding
from pipelines.ipo_issue_matching import store_issue
from pipelines.resources import Database, PublicIssues
from pipelines.sources.bse.public_issues import (
    IssueTerms,
    PublicIssueList,
    parse_issues,
    parse_terms,
)
from pipelines.sources.errors import SourceError

GROUP = "ipo"
ISSUES = AssetKey("ipo_issues")
LIST_CHECK = "every_listed_issue_is_read"


def ingest_issues(
    context: AssetExecutionContext, database: Database, public_issues: PublicIssues
) -> MaterializeResult[None]:
    """Store what the list adds. One issue that cannot be read or stored costs itself alone."""
    adapter = public_issues.adapter()
    asked_at = india_clock.now()
    faults: list[str] = []

    try:
        listed = parse_issues(adapter.fetch_issues(asked_at))
    except SourceError as failure:
        faults.append(f"list: {failure}")
        listed = PublicIssueList(issues=(), unread=())
    faults += [f"issue {unread}" for unread in listed.unread]

    terms: dict[str, IssueTerms] = {}
    for issue in listed.issues:
        number = issue.issue_number
        try:
            terms[number] = parse_terms(adapter.fetch_terms(number, asked_at.date()), number)
        except SourceError as failure:
            faults.append(f"issue {number}: {failure}")

    added = changed = 0
    # The exchange has answered everything, so no transaction waits on it, and nothing is dated
    # before it was read.
    observed_at = india_clock.now()
    with database.connect() as connection:
        for issue in listed.issues:
            try:
                stored = store_issue(connection, issue, terms.get(issue.issue_number), observed_at)
                open_bidding(connection, stored.issue_id, issue, observed_at)
            except (psycopg.IntegrityError, psycopg.DataError) as refusal:
                connection.rollback()
                reason = refusal.diag.constraint_name or refusal.diag.message_primary
                faults.append(f"issue {issue.issue_number}: breaks {reason}")
            else:
                connection.commit()
                if stored.refused is not None:
                    faults.append(f"issue {issue.issue_number}: terms break {stored.refused}")
                added += stored.is_new
                changed += stored.has_new_terms and not stored.is_new
        closed = close_finished_bidding(connection, observed_at)
        connection.commit()

    for fault in faults:
        context.log.warning("public issue not stored in full", extra={"detail": fault})
    return MaterializeResult(
        metadata={
            "issues": len(listed.issues),
            "added": added,
            "changed": changed,
            "closed": closed,
            "without_terms": len(listed.issues) - len(terms),
            "observed_at": observed_at.isoformat(),
        },
        check_results=[
            AssetCheckResult(
                check_name=LIST_CHECK, passed=not faults, metadata={"faults": faults or ["none"]}
            )
        ],
    )


@asset(
    key=ISSUES,
    group_name=GROUP,
    check_specs=[AssetCheckSpec(LIST_CHECK, asset=ISSUES)],
    description="The initial public offers BSE lists, their terms and the state of their bidding.",
)
def ipo_issues(
    context: AssetExecutionContext, database: Database, public_issues: PublicIssues
) -> MaterializeResult:  # type: ignore[type-arg]  # Dagster refuses arguments beside a check.
    return ingest_issues(context, database, public_issues)
