"""The offer documents of the issues followed, with the values read from each.

They run in a job of their own, since a document is read for some seconds and an issue's books are
read at set times. Nothing here writes to the ingestion log, whose failures count against the flow
running at the time.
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
from pipelines.assets.ipo.issues import ISSUES
from pipelines.offer_document_ingestion import RefusedDocument, read_documents, store_document
from pipelines.offer_document_matching import FollowedIssue, documents_of, followed_issues
from pipelines.offer_document_reading import read_apart
from pipelines.resources import Database, OfferDocuments
from pipelines.sources.bse.offer_documents import (
    BseOfferDocuments,
    OfferDocument,
    parse_documents,
)
from pipelines.sources.errors import SourceError

GROUP = "offer_documents"
DOCUMENTS = AssetKey("offer_documents")
READ_CHECK = "every_offer_document_is_read"


def ingest_documents(
    context: AssetExecutionContext, database: Database, offer_documents: OfferDocuments
) -> MaterializeResult[None]:
    """Store each document not yet read. One that cannot be fetched, read or stored costs itself
    alone, and is tried and named again the next day. A list that cannot be asked is named, and the
    documents of the newest held from a day before are read in its place."""
    adapter = offer_documents.adapter()
    asked_at = india_clock.now()
    with database.connect() as connection:
        issues = followed_issues(connection, asked_at.date())
        read = read_documents(connection)

    faults: list[str] = []
    added = 0
    listed_on = asked_at.date()
    try:
        listed = parse_documents(adapter.fetch_list(asked_at.date())) if issues else ()
    except SourceError as failure:
        held = adapter.held_list(asked_at.date())
        if held is None:
            faults.append(f"list: {failure}")
            listed = ()
        else:
            listed_on, listed = held
            faults.append(f"list: {failure}; read as listed on {listed_on}")
    for issue in issues:
        found = documents_of(issue, listed, asked_at)
        kinds = {document.kind for document, _ in found}
        # An exchange lists it before bidding, under a name or an address this may no longer know.
        if listed and "rhp" not in kinds and listed_on >= issue.opens_on:
            faults.append(f"{issue.name}: no red herring prospectus is found")
        for document, published_at in found:
            if (issue.issue_id, published_at) in read:
                continue
            try:
                is_new, unread = _ingest(database, adapter, issue, document)
            except (SourceError, RefusedDocument) as refusal:
                is_new, unread = False, [str(refusal)]
            except (psycopg.IntegrityError, psycopg.DataError) as refusal:
                is_new, unread = False, [f"breaks {refusal.diag.constraint_name}"]
            added += is_new
            faults += (f"{issue.name}, {document.kind}: {fault}" for fault in unread)

    for fault in faults:
        context.log.warning("offer document not read in full", extra={"detail": fault})
    return MaterializeResult(
        metadata={"issues": len(issues), "added": added},
        check_results=[
            AssetCheckResult(
                check_name=READ_CHECK, passed=not faults, metadata={"faults": faults or ["none"]}
            )
        ],
    )


def _ingest(
    database: Database, adapter: BseOfferDocuments, issue: FollowedIssue, document: OfferDocument
) -> tuple[bool, list[str]]:
    """Whether a document is new, and what of it could not be read."""
    payload = adapter.fetch_file(document)
    try:
        reading = read_apart(payload)
    except SourceError:
        adapter.set_aside(document)
        raise
    # The transaction is given up where the document is refused.
    with database.connect() as connection:
        is_new = store_document(connection, issue, document, payload, reading, india_clock.now())
    return is_new, [fault for fault in (reading.fault, *reading.basis_faults) if fault is not None]


@asset(
    key=DOCUMENTS,
    deps=[ISSUES],
    group_name=GROUP,
    check_specs=[AssetCheckSpec(READ_CHECK, asset=DOCUMENTS)],
    description="The draft, red herring prospectus and prospectus of each issue BSE lists.",
)
def offer_documents(
    context: AssetExecutionContext, database: Database, offer_documents: OfferDocuments
) -> MaterializeResult:  # type: ignore[type-arg]  # Dagster refuses arguments beside a check.
    return ingest_documents(context, database, offer_documents)
