"""Table definitions for instrument identity, the market facts keyed on it, the figures derived
from them, and public issues before they list."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Double,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    literal_column,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column

# Deterministic constraint names, required for a downgrade to drop them by name.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s",
    "pk": "pk_%(table_name)s",
}

# ISO 6166: two-letter country prefix, nine alphanumeric characters, one check digit.
ISIN_PATTERN = "^[A-Z]{2}[A-Z0-9]{9}[0-9]$"
VENUE_PATTERN = "^[A-Z][A-Z0-9]{1,11}$"

INSTRUMENT_TYPES = ("equity", "preference_share", "debt", "etf", "warrant", "right")
CLOSURE_REASONS = ("delisted", "renamed", "merged", "superseded")
ACTION_TYPES = ("split", "bonus", "consolidation", "rights", "dividend", "unhandled")
# An action whose terms the purpose text does not carry, a spin off or a scheme of arrangement.
UNTERMED_TYPES = ("dividend", "unhandled")
INGESTION_OUTCOMES = ("succeeded", "not_published", "failed")
PRIMARY_VENUES = ("BSE", "NSE")
USER_ROLES = ("admin", "member")
SESSION_END_REASONS = ("idle", "limit", "signed_out", "signed_out_elsewhere", "disabled")
THEMES = ("light", "dark")
WATCHLIST_ALERT_RULES = (
    "move_beyond",
    "close_above",
    "close_below",
    "delivery_above",
    "delivery_below",
    "spread_above",
)
ALERT_STATUSES = ("triggered", "watching", "paused")
ALERT_PAUSED_REASONS = ("not_traded", "capital_action")
ADMIN_ACTIONS = (
    "first_admin_created",
    "person_added",
    "role_changed",
    "account_disabled",
    "account_enabled",
    "password_reset",
    "session_limits_changed",
    "sync_started",
    "bootstrap_started",
    "run_cancelled",
)

FLOWS = ("bootstrap", "sync")
FLOW_RUN_STARTERS = ("request", "schedule", "command_line")
FLOW_RUN_OUTCOMES = ("succeeded", "failed", "cancelled")
FLOW_STEP_OUTCOMES = ("succeeded", "failed", "skipped")
FLOW_REQUEST_STATUSES = ("requested", "started", "refused", "finished", "cancelled")
# The report's lists: failed days, ranges and lists; checks warned and failed with their rows;
# failed steps; assets the run planned and did not materialize.
FLOW_RUN_LISTS = ("failures", "warned_checks", "failed_checks", "failed_steps", "unmaterialized")

IPO_BOARDS = ("mainboard", "sme")
IPO_IDENTIFIER_KINDS = ("name", "cin", "bse_ipo_no", "exchange_symbol", "isin")
IPO_STATES = (
    "drhp_filed",
    "sebi_observation",
    "rhp_filed",
    "bidding_open",
    "bidding_closed",
    "allotment",
    "listed",
    "withdrawn",
)
# Told apart by the share of an issue reserved for retail investors: at least 35 percent for a
# company with a record of profits, at most 10 for one without.
IPO_ROUTES = ("profitability", "institutional")
# The consolidated book holds every bid: both venues' for a mainboard issue, and BSE's alone for an
# issue on its SME platform, which no other venue takes bids for.
IPO_BOOKS = ("bse", "consolidated")
# The four kinds of institution are parts of the institutions, and the two sizes of bid parts of the
# non-institutional investors.
IPO_CATEGORIES = (
    "institutions",
    "foreign_institutions",
    "domestic_institutions",
    "mutual_funds",
    "other_institutions",
    "non_institutional",
    "non_institutional_above_10_lakh",
    "non_institutional_up_to_10_lakh",
    "retail",
    "employees",
    "shareholders",
    "policy_holders",
    "total",
)
IPO_CAPTURE_OUTCOMES = ("stored", "unchanged", "failed", "missed")
# A draft and a red herring prospectus come before bidding, the prospectus after it.
OFFER_DOCUMENT_KINDS = ("drhp", "rhp", "prospectus", "basis_of_allotment")
DOCUMENT_READERS = ("rule", "model")
# A company's registration: listed or not, industry, state, year, type and number.
CIN_PATTERN = "^[LU][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6}$"
# A fact is dated no later than the day in India it was read.
KNOWN_ONCE_READ = "as_of_date <= (observed_at at time zone 'Asia/Kolkata')::date"

PRICE = Numeric(18, 4)
RATIO = Numeric(18, 6)
AMOUNT = Numeric(20, 2)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _rendered(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{value}'" for value in values) + ")"


def _in_list(column: str, values: tuple[str, ...]) -> str:
    return f"{column} in {_rendered(values)}"


class InstrumentMaster(Base):
    __tablename__ = "instrument_master"

    isin: Mapped[str] = mapped_column(String(12), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    sector: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str] = mapped_column(String(2))
    instrument_type: Mapped[str] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(f"isin ~ '{ISIN_PATTERN}'", name="isin_format"),
        CheckConstraint("country ~ '^[A-Z]{2}$'", name="country_format"),
        CheckConstraint(_in_list("instrument_type", INSTRUMENT_TYPES), name="instrument_type"),
    )


class Listing(Base):
    """One row per symbol an instrument has traded under at a venue.

    A rename closes the current row and opens a new one, so the symbol in force on a past date
    stays recoverable.
    """

    __tablename__ = "listing"

    listing_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    isin: Mapped[str] = mapped_column(String(12), ForeignKey("instrument_master.isin"))
    exchange: Mapped[str] = mapped_column(String(12))
    local_symbol: Mapped[str] = mapped_column(Text)
    scrip_code: Mapped[str | None] = mapped_column(Text)
    listing_date: Mapped[date] = mapped_column(Date)
    delisting_date: Mapped[date | None] = mapped_column(Date)
    closure_reason: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("isin", "exchange", "local_symbol", "listing_date"),
        CheckConstraint(f"exchange ~ '{VENUE_PATTERN}'", name="exchange_format"),
        CheckConstraint(
            "delisting_date is null or delisting_date >= listing_date",
            name="closes_after_it_opens",
        ),
        # A rename and a delisting produce the same shape without a stated reason.
        CheckConstraint(
            "(delisting_date is null) = (closure_reason is null)",
            name="closure_reason_accompanies_delisting_date",
        ),
        CheckConstraint(
            f"closure_reason is null or {_in_list('closure_reason', CLOSURE_REASONS)}",
            name="closure_reason",
        ),
    )


class ListingSuspension(Base):
    """Periods during which a listing was suspended from trading."""

    __tablename__ = "listing_suspension"

    listing_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("listing.listing_id"), primary_key=True
    )
    suspended_from: Mapped[date] = mapped_column(Date, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    suspended_to: Mapped[date | None] = mapped_column(Date)

    __table_args__ = (
        CheckConstraint(
            "suspended_to is null or suspended_to >= suspended_from",
            name="ends_after_it_starts",
        ),
    )


class InstrumentSuccession(Base):
    """The ISIN that took an instrument over when a face value change issued a new one.

    A split leaves no earlier history under the ISIN that carries it, so a series continuous
    across one is built by following the predecessor recorded here. The venue-local identifier
    runs through the change and is what links the two, so the handover is recorded per venue.
    """

    __tablename__ = "instrument_succession"

    predecessor_isin: Mapped[str] = mapped_column(
        String(12), ForeignKey("instrument_master.isin"), primary_key=True
    )
    exchange: Mapped[str] = mapped_column(String(12), primary_key=True)
    successor_isin: Mapped[str] = mapped_column(String(12), ForeignKey("instrument_master.isin"))
    changed_on: Mapped[date] = mapped_column(Date)

    __table_args__ = (
        CheckConstraint(f"exchange ~ '{VENUE_PATTERN}'", name="exchange_format"),
        CheckConstraint(
            "predecessor_isin <> successor_isin", name="an_isin_does_not_succeed_itself"
        ),
    )


class InstrumentName(Base):
    """A name an exchange's list of securities gives an instrument, as read on a given date.

    A venue's price file names an instrument short, cut off or by its ticker, which
    `instrument_master.name` keeps. A list names the company in full. A name is written when a list
    first gives it or changes it, beside the names read before it.
    """

    __tablename__ = "instrument_name"

    isin: Mapped[str] = mapped_column(
        String(12), ForeignKey("instrument_master.isin"), primary_key=True
    )
    source_id: Mapped[str] = mapped_column(Text, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    name: Mapped[str] = mapped_column(Text)

    __table_args__ = (CheckConstraint("name <> ''", name="name_is_not_empty"),)


class InstrumentFaceValue(Base):
    """The face value an exchange's list of securities gives an instrument, as read on a given date.

    A split or consolidation changes the face value and issues a new ISIN, so the face values the
    lists give the ISINs either side of it state its terms. A face value is written when a list
    first gives it or changes it.
    """

    __tablename__ = "instrument_face_value"

    isin: Mapped[str] = mapped_column(
        String(12), ForeignKey("instrument_master.isin"), primary_key=True
    )
    source_id: Mapped[str] = mapped_column(Text, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    face_value: Mapped[Decimal] = mapped_column(Numeric(12, 4))

    __table_args__ = (CheckConstraint("face_value > 0", name="face_value_is_positive"),)


class PriceDaily(Base):
    """One bar per instrument, venue, trading day and the date that bar became knowable.

    A venue republishing a corrected file inserts a further row rather than replacing the first.
    The close believed to hold on any past date is therefore still recoverable. Reads go through
    the staging model that resolves the latest version at or before the query date.

    Columns hold the figures exactly as published. An adjusted series is derived rather than
    stored, because a corporate action years later changes every earlier adjusted price and this
    table admits no update.
    """

    __tablename__ = "price_daily"

    isin: Mapped[str] = mapped_column(
        String(12), ForeignKey("instrument_master.isin"), primary_key=True
    )
    venue: Mapped[str] = mapped_column(String(12), primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)

    # How the venue named the instrument that day: its ticker, and the scrip code BSE keeps
    # across a rename. Identity derivation reads these, since a rename is only visible in them.
    local_symbol: Mapped[str] = mapped_column(Text)
    scrip_code: Mapped[str | None] = mapped_column(Text)

    open: Mapped[Decimal] = mapped_column(PRICE)
    high: Mapped[Decimal] = mapped_column(PRICE)
    low: Mapped[Decimal] = mapped_column(PRICE)
    close: Mapped[Decimal] = mapped_column(PRICE)
    previous_close: Mapped[Decimal | None] = mapped_column(PRICE)
    volume: Mapped[int] = mapped_column(BigInteger)
    turnover: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    trade_count: Mapped[int | None] = mapped_column(BigInteger)

    __table_args__ = (
        CheckConstraint(f"venue ~ '{VENUE_PATTERN}'", name="venue_format"),
        # The close is not constrained to the traded range: BSE computes it from the last half
        # hour of trading, so on a thin day it falls outside the day's high and low.
        CheckConstraint(
            "high >= low and high >= open and low <= open",
            name="bar_is_internally_consistent",
        ),
        CheckConstraint(
            "open >= 0 and high >= 0 and low >= 0 and close >= 0 and volume >= 0",
            name="quantities_are_not_negative",
        ),
        # The hypertable is created without default indexes, so this one is declared here.
        Index("ix_price_daily_trade_date", "trade_date"),
    )


class DeliveryDaily(Base):
    """Shares that settled rather than closing out intraday, for one instrument, venue and day.

    A venue publishes this in a file of its own, hours after the bhavcopy and sometimes not at
    all, so it is a fact in its own right rather than a column on the bar. Neither file names an
    instrument by ISIN, so a row is resolved through the listing in force on its trade date.
    """

    __tablename__ = "delivery_daily"

    isin: Mapped[str] = mapped_column(
        String(12), ForeignKey("instrument_master.isin"), primary_key=True
    )
    venue: Mapped[str] = mapped_column(String(12), primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    delivery_quantity: Mapped[int] = mapped_column(BigInteger)

    __table_args__ = (
        CheckConstraint(f"venue ~ '{VENUE_PATTERN}'", name="venue_format"),
        CheckConstraint("delivery_quantity >= 0", name="quantity_is_not_negative"),
        Index("ix_delivery_daily_trade_date", "trade_date"),
    )


class CorporateAction(Base):
    """Actions that change the share count or pay out value, as reported on a given date.

    `ratio_from` and `ratio_to` are the share count before and after: a one-for-five split is
    1 to 5, a one-for-two bonus is 2 to 3. Both collapse to the same adjustment factor, so
    adjustment never branches on action type.

    `source_id` forms part of the key, so two venues reporting the same action with different
    terms are stored as separate rows for the cross-check to compare.
    """

    __tablename__ = "corporate_action"

    isin: Mapped[str] = mapped_column(
        String(12), ForeignKey("instrument_master.isin"), primary_key=True
    )
    action_type: Mapped[str] = mapped_column(Text, primary_key=True)
    ex_date: Mapped[date] = mapped_column(Date, primary_key=True)
    source_id: Mapped[str] = mapped_column(Text, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    # An ordinary and a special dividend share an ex-date, so the kind belongs in the key.
    qualifier: Mapped[str] = mapped_column(Text, primary_key=True, server_default="ordinary")

    ratio_from: Mapped[Decimal | None] = mapped_column(RATIO)
    ratio_to: Mapped[Decimal | None] = mapped_column(RATIO)
    dividend_amount: Mapped[Decimal | None] = mapped_column(PRICE)
    # The source text, which is the only record of what an unhandled action did.
    purpose: Mapped[str | None] = mapped_column(Text)
    # A text a later answer replaced with the actions read from it, from this version on.
    is_withdrawn: Mapped[bool] = mapped_column(Boolean, server_default="false")

    __table_args__ = (
        CheckConstraint(_in_list("action_type", ACTION_TYPES), name="action_type"),
        CheckConstraint(
            "(action_type = 'dividend') = (dividend_amount is not null)",
            name="a_dividend_pays_an_amount",
        ),
        CheckConstraint(
            f"(action_type not in {_rendered(UNTERMED_TYPES)}) = (ratio_from is not null)",
            name="terms_match_the_action_type",
        ),
        CheckConstraint(
            "action_type <> 'unhandled' or purpose is not null",
            name="an_unhandled_action_keeps_its_text",
        ),
        CheckConstraint(
            "not is_withdrawn or action_type = 'unhandled'",
            name="a_withdrawal_is_of_an_unhandled_action",
        ),
        CheckConstraint("(ratio_from is null) = (ratio_to is null)", name="ratio_has_both_sides"),
        CheckConstraint(
            "(ratio_from is null or ratio_from > 0) and (ratio_to is null or ratio_to > 0)",
            name="ratio_sides_are_positive",
        ),
    )


class SourceRegistry(Base):
    """Every external source the ingestion layer reads, with the trust tier it carries.

    Tiers 1 and 2 are exchange-published files and official endpoints. Tier 3 wraps them without
    permission and tier 4 is a third party; neither may be the sole provider of a field in a mart.
    """

    __tablename__ = "source_registry"

    source_id: Mapped[str] = mapped_column(Text, primary_key=True)
    tier: Mapped[int] = mapped_column(SmallInteger)
    base_url: Mapped[str] = mapped_column(Text)
    requests_per_second: Mapped[Decimal] = mapped_column(Numeric(6, 3))
    cache_policy: Mapped[str] = mapped_column(Text)
    sebi_curation_ref: Mapped[str | None] = mapped_column(Text)
    owner_notes: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("tier between 1 and 4", name="tier_range"),
        CheckConstraint("requests_per_second > 0", name="rate_is_positive"),
    )


class SourceSchemaVersion(Base):
    """The parser version covering a span of partition dates for one source.

    An open `effective_to` marks the version in force. A partition falling in no span is an error
    rather than a default, so a format change that nobody registered stops ingestion.
    """

    __tablename__ = "source_schema_version"

    source_id: Mapped[str] = mapped_column(
        Text, ForeignKey("source_registry.source_id"), primary_key=True
    )
    effective_from: Mapped[date] = mapped_column(Date, primary_key=True)
    version: Mapped[str] = mapped_column(Text)
    effective_to: Mapped[date | None] = mapped_column(Date)

    __table_args__ = (
        CheckConstraint(
            "effective_to is null or effective_to >= effective_from",
            name="ends_after_it_starts",
        ),
    )


class TradingDay(Base):
    """Whether a venue's day passed validation, and what it failed on if it did not.

    Downstream reads consume complete days only. A day revalidated after a correction appends a
    row rather than replacing one, so the verdict that stood on a past date stays readable.
    """

    __tablename__ = "trading_day"

    venue: Mapped[str] = mapped_column(String(12), primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    is_complete: Mapped[bool] = mapped_column(Boolean)
    bars: Mapped[int] = mapped_column(Integer)
    divergent_instruments: Mapped[int] = mapped_column(Integer)
    detail: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(f"venue ~ '{VENUE_PATTERN}'", name="venue_format"),
        CheckConstraint("bars >= 0", name="bars_is_not_negative"),
        CheckConstraint("(is_complete) = (detail is null)", name="detail_explains_a_failure"),
    )


class IngestionLog(Base):
    """One row per attempt to fetch a slice of a source."""

    __tablename__ = "ingestion_log"

    ingestion_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    source_id: Mapped[str] = mapped_column(Text)
    partition_key: Mapped[str] = mapped_column(Text)
    schema_version: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(Text)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    row_count: Mapped[int | None] = mapped_column(Integer)
    detail: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(_in_list("outcome", INGESTION_OUTCOMES), name="outcome"),
        CheckConstraint(
            "(outcome = 'succeeded') = (row_count is not null)",
            name="a_success_counts_its_rows",
        ),
    )


FEATURE_TABLES = ("daily_features_a", "daily_features_b")
# The view readers query, over one of the feature tables. Created by a migration.
FEATURES_VIEW = "mart_daily_features"
# The view the data status reads the captures of public issues from. Created by a migration too.
CAPTURES_VIEW = "mart_ipo_captures"


class DailyFeatureColumns:
    """The daily features of one instrument on one day, read from its primary venue that day.

    The features live in two tables of these columns, and readers query the view
    `mart_daily_features` over one of them. A day the primary venue did not trade has no row. Each
    figure is computed on that venue's own whole series, and is null while its window is still
    filling.
    """

    __tablename__: str

    isin: Mapped[str] = mapped_column(
        String(12), ForeignKey("instrument_master.isin"), primary_key=True
    )
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    # The latest `as_of_date` among the facts the row was computed from.
    as_of_date: Mapped[date] = mapped_column(Date)
    primary_venue: Mapped[str] = mapped_column(String(12))
    # As traded on the primary venue.
    close: Mapped[Decimal] = mapped_column(PRICE)

    # Returns, momentum, volatility and the distance from the 52-week high are fractions.
    # `change_1d`, the averages and the bands are in the price scale of their own day.
    change_1d: Mapped[float | None] = mapped_column(Double)
    return_1d: Mapped[float | None] = mapped_column(Double)
    return_1w: Mapped[float | None] = mapped_column(Double)
    return_1m: Mapped[float | None] = mapped_column(Double)
    return_3m: Mapped[float | None] = mapped_column(Double)
    return_6m: Mapped[float | None] = mapped_column(Double)
    return_1y: Mapped[float | None] = mapped_column(Double)
    momentum_12_1: Mapped[float | None] = mapped_column(Double)
    volatility_20d: Mapped[float | None] = mapped_column(Double)
    rsi_14: Mapped[float | None] = mapped_column(Double)
    adtv_20d: Mapped[float | None] = mapped_column(Double)
    volume_ratio_20d: Mapped[float | None] = mapped_column(Double)
    delivery_pct_1d: Mapped[float | None] = mapped_column(Double)
    delivery_pct_20d: Mapped[float | None] = mapped_column(Double)
    from_52w_high: Mapped[float | None] = mapped_column(Double)
    is_52w_high: Mapped[bool | None] = mapped_column(Boolean)
    is_52w_low: Mapped[bool | None] = mapped_column(Boolean)
    sma_20: Mapped[float | None] = mapped_column(Double)
    sma_50: Mapped[float | None] = mapped_column(Double)
    sma_200: Mapped[float | None] = mapped_column(Double)
    ema_20: Mapped[float | None] = mapped_column(Double)
    ema_50: Mapped[float | None] = mapped_column(Double)
    bollinger_20_upper: Mapped[float | None] = mapped_column(Double)
    bollinger_20_lower: Mapped[float | None] = mapped_column(Double)

    # Null where the other venue has no close that day.
    venue_spread_bps: Mapped[float | None] = mapped_column(Double)
    is_day_complete: Mapped[bool] = mapped_column(Boolean)
    is_diverging: Mapped[bool] = mapped_column(Boolean)

    @declared_attr.directive
    @classmethod
    def __table_args__(cls) -> tuple[CheckConstraint | Index, ...]:
        return (
            CheckConstraint(_in_list("primary_venue", PRIMARY_VENUES), name="primary_venue"),
            Index(f"ix_{cls.__tablename__}_trade_date", "trade_date"),
        )


class DailyFeaturesA(DailyFeatureColumns, Base):
    __tablename__ = FEATURE_TABLES[0]


class DailyFeaturesB(DailyFeatureColumns, Base):
    __tablename__ = FEATURE_TABLES[1]


class FeatureRelease(Base):
    """A publish of the daily features: the table the view reads from then on. Never updated."""

    __tablename__ = "feature_release"

    release_id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    table_name: Mapped[str] = mapped_column(Text)
    # The newest day the published computation holds.
    trade_date: Mapped[date | None] = mapped_column(Date)
    row_count: Mapped[int] = mapped_column(BigInteger)
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # The Dagster run that published it; absent for the computation the table was created with.
    run_id: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(_in_list("table_name", FEATURE_TABLES), name="table_name"),
        CheckConstraint("row_count >= 0", name="row_count"),
    )


class AppUser(Base):
    """A person's account. Row security shows the API a person's own row, and every row to an admin."""

    __tablename__ = "app_user"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    # Stored in lower case, so a username matches whatever case it is typed in.
    username: Mapped[str] = mapped_column(Text, unique=True)
    display_name: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    # Argon2id; the API's role reads it only through the sign-in lookup.
    password_hash: Mapped[str] = mapped_column(Text)
    must_change_password: Mapped[bool] = mapped_column(Boolean, server_default="false")
    temporary_password_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_sign_ins: Mapped[int] = mapped_column(Integer, server_default="0")
    sign_in_paused_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint(
            "username = lower(username) and length(username) between 3 and 64", name="username"
        ),
        CheckConstraint("length(display_name) between 1 and 80", name="display_name"),
        CheckConstraint(_in_list("role", USER_ROLES), name="role"),
        CheckConstraint("failed_sign_ins >= 0", name="failed_sign_ins"),
    )


class AppSession(Base):
    """A signed-in session, kept once ended. The cookie carries a token; the table, its hash."""

    __tablename__ = "app_session"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    owner_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("app_user.id"), index=True)
    # SHA-256 of the token.
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_reason: Mapped[str | None] = mapped_column(Text)
    user_agent_summary: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("length(token_hash) = 32", name="token_hash"),
        CheckConstraint(_in_list("ended_reason", SESSION_END_REASONS), name="ended_reason"),
        CheckConstraint("(ended_at is null) = (ended_reason is null)", name="ended"),
    )


class AppSetting(Base):
    """The installation's settings, one row, which an admin changes."""

    __tablename__ = "app_setting"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, server_default="1")
    session_idle_minutes: Mapped[int] = mapped_column(Integer, server_default="120")
    session_max_hours: Mapped[int] = mapped_column(Integer, server_default="12")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("id = 1", name="one_row"),
        CheckConstraint("session_idle_minutes between 5 and 1440", name="idle_minutes"),
        CheckConstraint("session_max_hours between 1 and 72", name="max_hours"),
    )


class AuditEvent(Base):
    """A change an admin made, recorded once and never changed, which admins alone read."""

    __tablename__ = "audit_event"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    actor_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("app_user.id"))
    action: Mapped[str] = mapped_column(Text)
    # The account acted on, where the action has one.
    subject_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("app_user.id"))
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))

    __table_args__ = (CheckConstraint(_in_list("action", ADMIN_ACTIONS), name="action"),)


class UserSetting(Base):
    """A person's own settings, readable by that person alone."""

    __tablename__ = "user_setting"

    owner_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("app_user.id"), primary_key=True)
    theme: Mapped[str] = mapped_column(Text, server_default="light")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (CheckConstraint(_in_list("theme", THEMES), name="theme"),)


class ScreenerView(Base):
    """A screen of the daily features a person keeps under a name, readable by that person alone; a
    view removed is marked so and kept."""

    __tablename__ = "screener_view"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    owner_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("app_user.id"), index=True)
    name: Mapped[str] = mapped_column(Text)
    # The screen's address: its parts in a fixed order, without a page.
    query: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("name = btrim(name) and length(name) between 1 and 80", name="name"),
        CheckConstraint("length(query) <= 2000", name="query"),
        Index(
            "uq_screener_view_kept_name",
            "owner_id",
            func.lower(literal_column("name")),
            unique=True,
            postgresql_where=text("removed_at is null"),
        ),
    )


class Watchlist(Base):
    """A person's named list of instruments, readable by that person alone; a list removed is
    marked so and kept."""

    __tablename__ = "watchlist"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    owner_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("app_user.id"), index=True)
    name: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("name = btrim(name) and length(name) between 1 and 80", name="name"),
        # The target of the entries' key, which holds an entry to a list of the same person.
        UniqueConstraint("id", "owner_id"),
        Index(
            "uq_watchlist_kept_name",
            "owner_id",
            func.lower(literal_column("name")),
            unique=True,
            postgresql_where=text("removed_at is null"),
        ),
    )


class WatchlistEntry(Base):
    """An instrument in a person's list, followed on one venue; an entry is ended, never deleted,
    and a change of venue starts a new one."""

    __tablename__ = "watchlist_entry"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    owner_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("app_user.id"), index=True)
    watchlist_id: Mapped[int] = mapped_column(BigInteger)
    isin: Mapped[str] = mapped_column(String(12), ForeignKey("instrument_master.isin"))
    venue: Mapped[str] = mapped_column(String(12))
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        ForeignKeyConstraint(["watchlist_id", "owner_id"], ["watchlist.id", "watchlist.owner_id"]),
        UniqueConstraint("id", "owner_id"),
        CheckConstraint(f"venue ~ '{VENUE_PATTERN}'", name="venue_format"),
        CheckConstraint("ended_at is null or ended_at >= added_at", name="ends_after"),
        Index(
            "uq_watchlist_entry_kept_isin",
            "owner_id",
            "watchlist_id",
            "isin",
            unique=True,
            postgresql_where=text("ended_at is null"),
        ),
    )


class WatchlistAlert(Base):
    """The rule an entry's alert evaluates; a changed rule ends this one and starts another, so a
    past evaluation keeps the rule it read."""

    __tablename__ = "watchlist_alert"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    owner_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("app_user.id"), index=True)
    entry_id: Mapped[int] = mapped_column(BigInteger)
    rule: Mapped[str] = mapped_column(Text)
    # In the unit the daily figures hold: a move as a fraction, delivery in percent, the spread in
    # basis points, a close in rupees.
    threshold: Mapped[Decimal] = mapped_column(RATIO)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        ForeignKeyConstraint(
            ["entry_id", "owner_id"], ["watchlist_entry.id", "watchlist_entry.owner_id"]
        ),
        # The target of the verdicts' key, which holds a verdict to an alert of the same person.
        UniqueConstraint("id", "owner_id"),
        CheckConstraint(_in_list("rule", WATCHLIST_ALERT_RULES), name="rule"),
        CheckConstraint(
            "threshold > 0 and (rule not like 'delivery%' or threshold < 100)", name="threshold"
        ),
        CheckConstraint("ended_at is null or ended_at >= created_at", name="ends_after"),
        Index(
            "uq_watchlist_alert_open",
            "owner_id",
            "entry_id",
            unique=True,
            postgresql_where=text("ended_at is null"),
        ),
    )


class WatchlistAlertEvaluation(Base):
    """An alert's verdict on a session its entry's venue published, with the figure its rule
    compared; appended, never changed, and judged again under a later as-of date when the figure is
    corrected."""

    __tablename__ = "watchlist_alert_evaluation"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    owner_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("app_user.id"), index=True)
    alert_id: Mapped[int] = mapped_column(BigInteger)
    trade_date: Mapped[date] = mapped_column(Date)
    as_of_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text)
    # Empty where the session holds no such figure: no delivery, or one venue for a spread.
    figure: Mapped[float | None] = mapped_column(Double)
    paused_reason: Mapped[str | None] = mapped_column(Text)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["alert_id", "owner_id"], ["watchlist_alert.id", "watchlist_alert.owner_id"]
        ),
        UniqueConstraint("owner_id", "alert_id", "trade_date", "as_of_date"),
        CheckConstraint(_in_list("status", ALERT_STATUSES), name="status"),
        CheckConstraint(
            f"paused_reason is null or {_in_list('paused_reason', ALERT_PAUSED_REASONS)}",
            name="paused_reason",
        ),
        CheckConstraint(
            "(status = 'paused') = (paused_reason is not null)", name="paused_with_reason"
        ),
        CheckConstraint("as_of_date >= trade_date", name="known_after"),
    )


class FlowRun(Base):
    """What a finished run of a flow did, recorded once and never changed.

    The outcome is the launcher's verdict on the run's report: a run with a failed day, check or
    step failed, though Dagster counts it a success.
    """

    __tablename__ = "flow_run"

    # The Dagster run id.
    run_id: Mapped[str] = mapped_column(Text, primary_key=True)
    flow: Mapped[str] = mapped_column(Text)
    first_day: Mapped[date] = mapped_column(Date)
    last_day: Mapped[date] = mapped_column(Date)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ended_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str] = mapped_column(Text)
    # Each source's counts as the run reported them, by source.
    counts: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    checks_passed: Mapped[int] = mapped_column(Integer)
    failures: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    warned_checks: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    failed_checks: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    failed_steps: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    unmaterialized: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # The request the run was started for; absent for a run started any other way.
    request_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("flow_request.id"))

    __table_args__ = (
        CheckConstraint(_in_list("flow", FLOWS), name="flow"),
        CheckConstraint(_in_list("outcome", FLOW_RUN_OUTCOMES), name="outcome"),
        CheckConstraint("last_day >= first_day", name="days"),
        CheckConstraint("ended_at >= started_at", name="ended_after"),
        CheckConstraint("checks_passed >= 0", name="checks_passed"),
        CheckConstraint(
            "jsonb_typeof(counts) = 'object' and "
            + " and ".join(f"jsonb_typeof({name}) = 'array'" for name in FLOW_RUN_LISTS),
            name="shapes",
        ),
        CheckConstraint(
            "outcome <> 'succeeded' or "
            + " and ".join(
                f"{name} = '[]'::jsonb" for name in FLOW_RUN_LISTS if name != "warned_checks"
            ),
            name="success_failed_nothing",
        ),
    )


class FlowRunStep(Base):
    """A finished step of a flow run, recorded once and never changed. Keyed by the run's Dagster
    id with no key to `flow_run`, so a step is recorded while its run still goes."""

    __tablename__ = "flow_run_step"

    run_id: Mapped[str] = mapped_column(Text, primary_key=True)
    # The Dagster step key.
    step: Mapped[str] = mapped_column(Text, primary_key=True)
    # Absent for a step skipped after an earlier one failed.
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(_in_list("outcome", FLOW_STEP_OUTCOMES), name="outcome"),
        CheckConstraint("(outcome = 'skipped') = (started_at is null)", name="started"),
        CheckConstraint("ended_at >= started_at", name="ended_after"),
    )


class FlowRunUnderWay(Base):
    """A flow run waiting or running now, however it was started: its present state, changed while
    it goes and removed once it ends."""

    __tablename__ = "flow_run_under_way"

    run_id: Mapped[str] = mapped_column(Text, primary_key=True)
    flow: Mapped[str] = mapped_column(Text)
    first_day: Mapped[date] = mapped_column(Date)
    last_day: Mapped[date] = mapped_column(Date)
    started_by: Mapped[str] = mapped_column(Text)
    queued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Absent while the run waits in the queue.
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When the run was last found unfinished; a row left behind by a stopped daemon grows old.
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint(_in_list("flow", FLOWS), name="flow"),
        CheckConstraint(_in_list("started_by", FLOW_RUN_STARTERS), name="started_by"),
        CheckConstraint("last_day >= first_day", name="days"),
    )


class FlowRequest(Base):
    """An admin's request for a run of a flow over a range of days, which the flows refuse or start
    and then finish. Anyone signed in reads requests; an admin adds only their own."""

    __tablename__ = "flow_request"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    flow: Mapped[str] = mapped_column(Text)
    first_day: Mapped[date] = mapped_column(Date)
    last_day: Mapped[date] = mapped_column(Date)
    requested_by: Mapped[int] = mapped_column(BigInteger, ForeignKey("app_user.id"))
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    status: Mapped[str] = mapped_column(Text, server_default="requested", index=True)
    # Why the flows refused the request, and the facts behind it.
    refusal: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The Dagster run carrying the request now, or the last that did.
    run_id: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(_in_list("flow", FLOWS), name="flow"),
        CheckConstraint(_in_list("status", FLOW_REQUEST_STATUSES), name="status"),
        CheckConstraint("last_day >= first_day", name="days"),
        CheckConstraint("(status = 'refused') = (refusal is not null)", name="refused_why"),
        CheckConstraint(
            "(status in ('started', 'finished')) = (started_at is not null)", name="started"
        ),
        CheckConstraint("(status = 'finished') = (finished_at is not null)", name="finished"),
    )


class IpoIssue(Base):
    """A public issue under a key of its own, since a prospectus may print no ISIN and one company
    can file for an issue more than once.

    What is known of an issue is held in the tables keyed on it. The row itself is identity rather
    than a fact: the issue a company filed before is linked once a document shows it.
    """

    __tablename__ = "ipo_issue"

    issue_id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    board: Mapped[str] = mapped_column(Text)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    previous_issue_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("ipo_issue.issue_id")
    )

    __table_args__ = (
        CheckConstraint(_in_list("board", IPO_BOARDS), name="board"),
        CheckConstraint("previous_issue_id <> issue_id", name="follows_another"),
    )


class IpoIssueIdentifier(Base):
    """A name or number a source gave an issue, with the time it was read.

    An ISIN is linked at listing and reaches `instrument_master` with its first bar, so no foreign
    key holds it there.
    """

    __tablename__ = "ipo_issue_identifier"

    issue_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ipo_issue.issue_id"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text, primary_key=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date)
    source_id: Mapped[str] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(_in_list("kind", IPO_IDENTIFIER_KINDS), name="kind"),
        CheckConstraint("value = btrim(value) and value <> ''", name="value"),
        CheckConstraint(f"kind <> 'isin' or value ~ '{ISIN_PATTERN}'", name="isin_format"),
        CheckConstraint(f"kind <> 'cin' or value ~ '{CIN_PATTERN}'", name="cin_format"),
        CheckConstraint(KNOWN_ONCE_READ, name="known_once_read"),
        # The exchange numbers each issue once.
        Index(
            "uq_ipo_issue_identifier_bse_ipo_no",
            "value",
            unique=True,
            postgresql_where=text("kind = 'bse_ipo_no'"),
        ),
    )


class IpoStateTransition(Base):
    """A state an issue reached, dated the day that became known. Bidding extended after it closed
    opens again on a later day."""

    __tablename__ = "ipo_state_transition"

    issue_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ipo_issue.issue_id"), primary_key=True
    )
    state: Mapped[str] = mapped_column(Text, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source_id: Mapped[str] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(_in_list("state", IPO_STATES), name="state"),
        CheckConstraint(KNOWN_ONCE_READ, name="known_once_read"),
    )


class IpoTerms(Base):
    """What a source states of an issue's terms, a row when first read and another when changed.

    A term the source does not state is empty. The terms belong to the issue rather than its board,
    since two issues of one board can follow different rules.
    """

    __tablename__ = "ipo_terms"

    issue_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ipo_issue.issue_id"), primary_key=True
    )
    source_id: Mapped[str] = mapped_column(Text, primary_key=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date)
    opens_on: Mapped[date | None] = mapped_column(Date)
    closes_on: Mapped[date | None] = mapped_column(Date)
    # Equal where the issue is offered at one price.
    price_low: Mapped[Decimal | None] = mapped_column(PRICE)
    price_high: Mapped[Decimal | None] = mapped_column(PRICE)
    issue_price: Mapped[Decimal | None] = mapped_column(PRICE)
    lot_size: Mapped[int | None] = mapped_column(Integer)
    minimum_shares: Mapped[int | None] = mapped_column(Integer)
    # As the source states it: with the anchor investors' shares until they are allotted, before
    # bidding opens, and without them after.
    shares_offered: Mapped[int | None] = mapped_column(BigInteger)
    fresh_amount: Mapped[Decimal | None] = mapped_column(AMOUNT)
    offer_for_sale_amount: Mapped[Decimal | None] = mapped_column(AMOUNT)
    route: Mapped[str | None] = mapped_column(Text)
    # The rules for the smallest application, where the issuer states which it follows.
    rule_set: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(KNOWN_ONCE_READ, name="known_once_read"),
        CheckConstraint("closes_on >= opens_on", name="closes_after_it_opens"),
        CheckConstraint(
            "(price_low is null) = (price_high is null) and price_low > 0"
            " and price_high >= price_low",
            name="price_band",
        ),
        CheckConstraint("issue_price > 0", name="issue_price"),
        CheckConstraint(
            "lot_size > 0 and minimum_shares > 0 and minimum_shares >= lot_size",
            name="smallest_application",
        ),
        CheckConstraint("shares_offered > 0", name="shares_offered"),
        CheckConstraint("fresh_amount >= 0 and offer_for_sale_amount >= 0", name="amounts"),
        CheckConstraint(_in_list("route", IPO_ROUTES), name="route"),
        CheckConstraint("rule_set <> ''", name="rule_set"),
    )


class IpoSubscription(Base):
    """The shares one category had bid for in one book of an issue, as one reading found them.

    A book carries two times: its own, which the exchange states, and the time it was read. A book
    the exchange states no time for is a missing book and is not stored, so no row here stands for
    one. How many times a category is covered is computed from the shares.
    """

    __tablename__ = "ipo_subscription"

    issue_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ipo_issue.issue_id"), primary_key=True
    )
    source_id: Mapped[str] = mapped_column(Text, primary_key=True)
    book: Mapped[str] = mapped_column(Text, primary_key=True)
    category: Mapped[str] = mapped_column(Text, primary_key=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date)
    exchange_as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Absent where the exchange states none: a kind of institution, or a category the issue reserves
    # nothing for.
    shares_offered: Mapped[int | None] = mapped_column(BigInteger)
    shares_bid: Mapped[int] = mapped_column(BigInteger)
    # Counted by the exchange for SME issues alone.
    applications: Mapped[int | None] = mapped_column(BigInteger)

    __table_args__ = (
        CheckConstraint(_in_list("book", IPO_BOOKS), name="book"),
        CheckConstraint(_in_list("category", IPO_CATEGORIES), name="category"),
        CheckConstraint(KNOWN_ONCE_READ, name="known_once_read"),
        CheckConstraint("shares_offered > 0", name="shares_offered"),
        CheckConstraint("shares_bid >= 0", name="shares_bid"),
        CheckConstraint("applications >= 0", name="applications"),
    )


class IpoCaptureRun(Base):
    """A time an issue's books were due to be read, and what came of it.

    A capture that never ran has a row of its own, so a gap in an issue's books names the time that
    left it. The captures are recorded apart from `ingestion_log`, whose failures count against the
    flow running at the time.
    """

    __tablename__ = "ipo_capture_run"

    issue_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ipo_issue.issue_id"), primary_key=True
    )
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    ran_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str] = mapped_column(Text)
    detail: Mapped[str | None] = mapped_column(Text)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(_in_list("outcome", IPO_CAPTURE_OUTCOMES), name="outcome"),
        CheckConstraint("(outcome = 'missed') = (ran_at is null)", name="missed_never_ran"),
        CheckConstraint("ran_at >= scheduled_at", name="ran_when_due"),
        CheckConstraint("outcome <> 'failed' or detail is not null", name="failure_has_detail"),
    )


class IpoDocument(Base):
    """An offer document of an issue, held once whichever rows of a source list it.

    It is known from the day it was published, where the source states that, and otherwise from the
    day it was read.
    """

    __tablename__ = "ipo_document"

    document_id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    issue_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("ipo_issue.issue_id"), index=True)
    kind: Mapped[str] = mapped_column(Text)
    # The date printed on the document.
    document_date: Mapped[date | None] = mapped_column(Date)
    # When the source published the file, which older files do not state.
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    as_of_date: Mapped[date] = mapped_column(Date)
    source_id: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    pages: Mapped[int] = mapped_column(Integer)
    # Whether its pages carry text. A scanned document's do not.
    is_readable: Mapped[bool] = mapped_column(Boolean)

    __table_args__ = (
        CheckConstraint(_in_list("kind", OFFER_DOCUMENT_KINDS), name="kind"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256"),
        CheckConstraint("pages > 0", name="pages"),
        CheckConstraint(KNOWN_ONCE_READ, name="known_once_read"),
        CheckConstraint("published_at <= observed_at", name="read_once_published"),
    )


class IpoDocumentFact(Base):
    """A value read from an offer document, as printed there, with its page and the words it was
    read from. It is known from the day its document is. A later version of a reader writes its own
    values beside the first."""

    __tablename__ = "ipo_document_fact"

    document_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ipo_document.document_id"), primary_key=True
    )
    field: Mapped[str] = mapped_column(Text, primary_key=True)
    # Which of several the value is, such as a year or one of the issue's objects.
    item: Mapped[str] = mapped_column(Text, primary_key=True, server_default="")
    reader_version: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(Text)
    page: Mapped[int] = mapped_column(Integer)
    quote: Mapped[str] = mapped_column(Text)
    read_by: Mapped[str] = mapped_column(Text)
    as_of_date: Mapped[date] = mapped_column(Date)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("field <> '' and reader_version <> ''", name="field"),
        CheckConstraint("value <> '' and unit <> ''", name="value"),
        CheckConstraint("page > 0", name="page"),
        CheckConstraint("btrim(quote) <> ''", name="quote"),
        CheckConstraint(_in_list("read_by", DOCUMENT_READERS), name="read_by"),
        CheckConstraint(
            "as_of_date <= (read_at at time zone 'Asia/Kolkata')::date", name="known_once_read"
        ),
    )
