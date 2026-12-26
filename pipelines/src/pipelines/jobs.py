"""The jobs a deployment runs: two flows, a history bootstrap and a daily sync, and beside them the
capture of public issues and the reading of their offer documents.

Both flows run the market's assets over a range of days, given by Dagster's partition range tags, and
carry the flow's name in a tag, by which a run of either is found and one flow is held to at a time.
An asset of any other group belongs to neither. The two jobs of public issues carry no flow tag, so
they never wait for a flow.
"""

from datetime import date, timedelta

from dagster import AssetSelection, define_asset_job

FLOW_TAG = "bitemporal/flow"
BOOTSTRAP = "bootstrap"
SYNC = "sync"

RANGE_START = "dagster/asset_partition_range_start"
RANGE_END = "dagster/asset_partition_range_end"

# A file published late, or not yet, is asked for again by the syncs of the following week.
SYNC_DAYS = 7

# The step that builds the models of public issues, and the group of them.
ISSUE_MODELS = "ipo_models"

# The groups the flows run: the exchanges' files, the tables they fill, the dbt models, which
# Dagster places in the group named default, those of public issues, the daily features and the
# watchlist alerts.
MARKET_ASSETS = AssetSelection.groups(
    "ingestion", "market", "default", ISSUE_MODELS, "features", "watchlist"
)

history_bootstrap = define_asset_job(
    "history_bootstrap",
    selection=MARKET_ASSETS,
    tags={FLOW_TAG: BOOTSTRAP},
    description="Loads the history of a new installation, a range of days at a time.",
)

daily_sync = define_asset_job(
    "daily_sync",
    selection=MARKET_ASSETS,
    tags={FLOW_TAG: SYNC},
    description="Brings an installation up to date over the days ending on a given day.",
)

# The time a capture was due, which a run started late still carries.
CAPTURE_TIME_TAG = "bitemporal/capture-time"

ipo_capture = define_asset_job(
    "ipo_capture",
    selection=AssetSelection.groups("ipo"),
    description="Reads the public issues BSE lists and the books of those taking bids.",
)

offer_document_reading = define_asset_job(
    "offer_document_reading",
    selection=AssetSelection.groups("offer_documents"),
    description="Reads the offer documents of the public issues followed.",
)


def sync_window(day: date) -> tuple[date, date]:
    return day - timedelta(days=SYNC_DAYS - 1), day
