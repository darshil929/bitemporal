"""The issues that have listed, linked to their instruments.

The listings are those the last sync derived, so an issue is linked by the first capture run after
the sync that read its first day and every weekday since it closed. An issue whose link is not certain, or that has not listed two
weeks after it closed, fails a check that stops nothing.
"""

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
from pipelines.ipo_listing_linkage import link_listings
from pipelines.resources import Database

LINKAGE = AssetKey("ipo_listing_linkage")
LINK_CHECK = "every_closed_issue_is_linked"


@asset(
    key=LINKAGE,
    deps=[ISSUES],
    group_name=GROUP,
    check_specs=[AssetCheckSpec(LINK_CHECK, asset=LINKAGE)],
    description="The ISIN and first trading day of each public issue that has listed.",
)
def ipo_listing_linkage(context: AssetExecutionContext, database: Database) -> MaterializeResult:  # type: ignore[type-arg]  # Dagster refuses arguments beside a check.
    with database.connect() as connection:
        linkage = link_listings(connection, india_clock.now())
        connection.commit()

    for reason in linkage.unlinked:
        context.log.warning("issue not linked to a listing", extra={"detail": reason})
    return MaterializeResult(
        metadata={"linked": len(linkage.linked), "unlinked": len(linkage.unlinked)},
        check_results=[
            AssetCheckResult(
                check_name=LINK_CHECK,
                passed=not linkage.unlinked,
                metadata={"faults": list(linkage.unlinked) or ["none"]},
            )
        ],
    )
