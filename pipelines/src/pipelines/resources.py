"""What an asset needs from outside itself: the database, and the venue adapters."""

from collections.abc import Iterator
from contextlib import contextmanager

import httpx
import psycopg
from dagster import ConfigurableResource

from pipelines.config.settings import DatabaseSettings, SourceSettings
from pipelines.sources.bse.bhavcopy import BseBhavcopy
from pipelines.sources.bse.corporate_actions import BseCorporateActions
from pipelines.sources.bse.delivery import BseDelivery
from pipelines.sources.bse.ipo_subscription import SOURCE_ID as ISSUE_BOOK_SOURCE
from pipelines.sources.bse.ipo_subscription import BseIpoSubscription
from pipelines.sources.bse.offer_documents import SOURCE_ID as OFFER_DOCUMENT_SOURCE
from pipelines.sources.bse.offer_documents import BseOfferDocuments
from pipelines.sources.bse.public_issues import SOURCE_ID as PUBLIC_ISSUE_SOURCE
from pipelines.sources.bse.public_issues import BsePublicIssues
from pipelines.sources.bse.scrip_list import BseScripList
from pipelines.sources.cache import DiskCache
from pipelines.sources.client import Throttle, ThrottledClient
from pipelines.sources.nse.bhavcopy import NseBhavcopy
from pipelines.sources.nse.corporate_actions import NseCorporateActions
from pipelines.sources.nse.delivery import NseDelivery
from pipelines.sources.nse.equity_list import NseEquityList
from pipelines.sources.registry import SourceDefinition, load_definitions

# NSE's archive host drops a request that does not look like a browser, which the source registry
# records as an exception scoped to that venue.
BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
)

BHAVCOPY_SOURCES = {"BSE": "bse_bhavcopy_equity", "NSE": "nse_bhavcopy_equity"}
ACTIONS_SOURCE = "bse_corporate_actions"
NSE_ACTIONS_SOURCE = "nse_corporate_actions"
DELIVERY_SOURCES = {"BSE": "bse_delivery", "NSE": "nse_delivery"}
SCRIP_LIST_SOURCE = "bse_scrip_list"
NSE_LIST_SOURCE = "nse_equity_list"


class Database(ConfigurableResource[None]):
    """Connections to the schema the active data environment names."""

    @contextmanager
    def connect(self) -> Iterator[psycopg.Connection]:
        settings = DatabaseSettings()
        _, _, rest = settings.database_url.partition("://")
        with psycopg.connect(
            f"postgresql://{rest}", options=f"-csearch_path={settings.schema_name},public"
        ) as connection:
            yield connection


class Bhavcopies(ConfigurableResource[None]):
    """The price adapter for each venue, throttled at the rate its registry entry states."""

    def definition(self, venue: str) -> SourceDefinition:
        wanted = BHAVCOPY_SOURCES[venue]
        return next(item for item in load_definitions() if item.source_id == wanted)

    def adapter(self, venue: str) -> BseBhavcopy | NseBhavcopy:
        settings = SourceSettings()
        definition = self.definition(venue)
        cache = DiskCache(settings.source_cache_dir)
        agent = BROWSER_USER_AGENT if venue == "NSE" else settings.source_user_agent
        client = ThrottledClient(
            definition.source_id,
            httpx.Client(headers={"User-Agent": agent}, follow_redirects=True),
            Throttle(1 / definition.requests_per_second),
            paused_hosts=settings.source_paused_hosts,
        )

        if venue == "NSE":
            return NseBhavcopy(client, cache, definition.base_url)
        return BseBhavcopy(client, cache, definition.base_url)


class CorporateActions(ConfigurableResource[None]):
    """The BSE corporate action adapter, throttled at the rate its registry entry states."""

    def definition(self) -> SourceDefinition:
        return next(item for item in load_definitions() if item.source_id == ACTIONS_SOURCE)

    def adapter(self) -> BseCorporateActions:
        settings = SourceSettings()
        definition = self.definition()
        client = ThrottledClient(
            definition.source_id,
            httpx.Client(headers={"User-Agent": settings.source_user_agent}, follow_redirects=True),
            Throttle(1 / definition.requests_per_second),
            paused_hosts=settings.source_paused_hosts,
        )
        return BseCorporateActions(
            client, DiskCache(settings.source_cache_dir), definition.base_url
        )


class ScripLists(ConfigurableResource[None]):
    """BSE's list of scrips, throttled at the rate its registry entry states."""

    def definition(self) -> SourceDefinition:
        return next(item for item in load_definitions() if item.source_id == SCRIP_LIST_SOURCE)

    def adapter(self) -> BseScripList:
        settings = SourceSettings()
        definition = self.definition()
        client = ThrottledClient(
            definition.source_id,
            httpx.Client(headers={"User-Agent": settings.source_user_agent}, follow_redirects=True),
            Throttle(1 / definition.requests_per_second),
            paused_hosts=settings.source_paused_hosts,
        )
        return BseScripList(client, DiskCache(settings.source_cache_dir), definition.base_url)


class NseLists(ConfigurableResource[None]):
    """NSE's lists of equities, throttled at the rate its registry entry states."""

    def definition(self) -> SourceDefinition:
        return next(item for item in load_definitions() if item.source_id == NSE_LIST_SOURCE)

    def adapter(self) -> NseEquityList:
        settings = SourceSettings()
        definition = self.definition()
        client = ThrottledClient(
            definition.source_id,
            httpx.Client(headers={"User-Agent": BROWSER_USER_AGENT}, follow_redirects=True),
            Throttle(1 / definition.requests_per_second),
            paused_hosts=settings.source_paused_hosts,
        )
        return NseEquityList(client, DiskCache(settings.source_cache_dir), definition.base_url)


class NseActions(ConfigurableResource[None]):
    """The NSE corporate action adapter, throttled at the rate its registry entry states."""

    def definition(self) -> SourceDefinition:
        return next(item for item in load_definitions() if item.source_id == NSE_ACTIONS_SOURCE)

    def adapter(self) -> NseCorporateActions:
        settings = SourceSettings()
        definition = self.definition()
        client = ThrottledClient(
            definition.source_id,
            httpx.Client(headers={"User-Agent": BROWSER_USER_AGENT}, follow_redirects=True),
            Throttle(1 / definition.requests_per_second),
            paused_hosts=settings.source_paused_hosts,
        )
        return NseCorporateActions(
            client, DiskCache(settings.source_cache_dir), definition.base_url
        )


class Deliveries(ConfigurableResource[None]):
    """The delivery adapter for each venue, throttled at the rate its registry entry states."""

    def definition(self, venue: str) -> SourceDefinition:
        wanted = DELIVERY_SOURCES[venue]
        return next(item for item in load_definitions() if item.source_id == wanted)

    def adapter(self, venue: str) -> BseDelivery | NseDelivery:
        settings = SourceSettings()
        definition = self.definition(venue)
        cache = DiskCache(settings.source_cache_dir)
        agent = BROWSER_USER_AGENT if venue == "NSE" else settings.source_user_agent
        client = ThrottledClient(
            definition.source_id,
            httpx.Client(headers={"User-Agent": agent}, follow_redirects=True),
            Throttle(1 / definition.requests_per_second),
            paused_hosts=settings.source_paused_hosts,
        )

        if venue == "NSE":
            return NseDelivery(client, cache, definition.base_url)
        return BseDelivery(client, cache, definition.base_url)


class PublicIssues(ConfigurableResource[None]):
    """BSE's list of public issues, throttled at the rate its registry entry states."""

    def definition(self) -> SourceDefinition:
        return next(item for item in load_definitions() if item.source_id == PUBLIC_ISSUE_SOURCE)

    def adapter(self) -> BsePublicIssues:
        settings = SourceSettings()
        definition = self.definition()
        client = ThrottledClient(
            definition.source_id,
            httpx.Client(headers={"User-Agent": settings.source_user_agent}, follow_redirects=True),
            Throttle(1 / definition.requests_per_second),
            paused_hosts=settings.source_paused_hosts,
        )
        return BsePublicIssues(client, DiskCache(settings.source_cache_dir), definition.base_url)


class IssueBooks(ConfigurableResource[None]):
    """BSE's books of a public issue, throttled at the rate their registry entry states.

    A capture asks the same host for the list and its terms just before, so the first book waits its
    turn as the others do.
    """

    def definition(self) -> SourceDefinition:
        return next(item for item in load_definitions() if item.source_id == ISSUE_BOOK_SOURCE)

    def adapter(self) -> BseIpoSubscription:
        settings = SourceSettings()
        definition = self.definition()
        throttle = Throttle(1 / definition.requests_per_second)
        throttle.wait()
        client = ThrottledClient(
            definition.source_id,
            httpx.Client(headers={"User-Agent": settings.source_user_agent}, follow_redirects=True),
            throttle,
            paused_hosts=settings.source_paused_hosts,
        )
        return BseIpoSubscription(client, DiskCache(settings.source_cache_dir), definition.base_url)


class OfferDocuments(ConfigurableResource[None]):
    """BSE's offer documents, throttled at the rate their registry entry states."""

    def definition(self) -> SourceDefinition:
        return next(item for item in load_definitions() if item.source_id == OFFER_DOCUMENT_SOURCE)

    def adapter(self) -> BseOfferDocuments:
        settings = SourceSettings()
        definition = self.definition()
        client = ThrottledClient(
            definition.source_id,
            httpx.Client(follow_redirects=True),
            Throttle(1 / definition.requests_per_second),
            paused_hosts=settings.source_paused_hosts,
        )
        cache = DiskCache(settings.source_cache_dir)
        return BseOfferDocuments(client, cache, definition.base_url)
