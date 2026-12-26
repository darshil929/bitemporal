"""Issues with the figures their real prospectuses print and real closes of 24 December 2026."""

from datetime import date
from typing import Any

import psycopg

from fixtures.public_issues import TRANSLINE, add_offer_document, add_recorded_issue

SHARES = "equity shares"
MILLION = "₹ million"
CLOSED_ON = date(2026, 12, 24)
YEAR = "2026-03-31"

type Printed = dict[str | tuple[str, str], tuple[str, str | None]]

OSWAL: Printed = {
    "fresh_issue_amount": ("3,000.00", MILLION),
    "offer_for_sale_shares": ("12,736,000", SHARES),
    "shares_before_offer": ("189,000,000", SHARES),
    ("basic_eps", YEAR): ("1.53", "₹"),
    ("profit", YEAR): ("289.29", MILLION),
}
CABLES = {
    "Dynamic Cables Limited": ("17.42", "322.60"),
    "Universal Cables Limited": ("47.01", "1004.90"),
    "Diamond Power Infrastructure Limited": ("3.00", "397.90"),
    "Apar Industries Limited": ("242.81", "14960.00"),
    "KEI Industries Limited": ("96.02", "3522.40"),
}
SOLD: Printed = {
    "fresh_issue_shares": ("Not Applicable", None),
    "offer_for_sale_shares": ("16,191,500", SHARES),
    "shares_before_offer": ("89,675,000", SHARES),
    ("basic_eps", YEAR): ("7.84", "₹"),
    ("profit", YEAR): ("702.77", MILLION),
}
NETWORKS = {
    "Nelco Limited": ("1.45", "673.80"),
    "Orient Technologies Ltd": ("1.00", "187.49"),
    "Allied Digital Services Ltd": ("6.25", "96.65"),
}
LENDER: Printed = {
    "fresh_issue_amount": ("13,650.00", MILLION),
    "offer_for_sale_shares": ("Not applicable", None),
    "shares_before_offer": ("803,076,694", SHARES),
    "business": ("lender", None),
    ("basic_eps", YEAR): ("9.17", "₹"),
    ("profit", YEAR): ("6,493.99", MILLION),
    ("net_asset_value", YEAR): ("58.82", "₹"),
}
LENDERS = {
    "CreditAccess Grameen Limited": ("481.79", "986.05"),
    "Muthoot Microfin Limited": ("167.42", "148.01"),
    "Satin Creditcare Network Limited": ("259.20", "253.71"),
}


def add_issue(
    connection: psycopg.Connection,
    printed: Printed,
    peers: dict[str, tuple[str, str]],
    price: str,
    field: str = "peer_diluted_eps",
) -> int:
    """Store an issue at a price with its red herring prospectus, and the closes of its peers."""
    issue = add_recorded_issue(connection, TRANSLINE)
    connection.execute(
        "insert into ipo_terms (issue_id, source_id, observed_at, as_of_date, opens_on, closes_on,"
        " price_low, price_high) select issue_id, source_id, observed_at + interval '1 hour',"
        " as_of_date, opens_on, closes_on, %s, %s from ipo_terms",
        (price, price),
    )
    connection.execute(
        "insert into trading_day (venue, trade_date, as_of_date, is_complete, bars,"
        " divergent_instruments) values ('NSE', %s, %s, true, 1, 0)",
        (CLOSED_ON, CLOSED_ON),
    )
    for at, (name, (_, close)) in enumerate(peers.items()):
        isin = f"INE9Z{at}X01010"
        connection.execute(
            "insert into instrument_master (isin, name, country, instrument_type)"
            " values (%s, %s, 'IN', 'equity')",
            (isin, name.upper()),
        )
        connection.execute(
            "insert into price_daily (isin, venue, trade_date, as_of_date, open, high, low, close,"
            " volume, local_symbol) values (%s, 'NSE', %s, %s, %s, %s, %s, %s, 1, 'X')",
            (isin, CLOSED_ON, CLOSED_ON, *[close] * 4),
        )
    named: Printed = {(field, name): (figure, "₹") for name, (figure, _) in peers.items()}
    add_offer_document(connection, issue, "rhp", printed | named)
    return issue


def read(connection: psycopg.Connection, query: str, issue: int) -> list[tuple[Any, ...]]:
    """Rows as the application's role reads them."""
    connection.execute("set local role bitemporal_api")
    rows = connection.execute(query, (issue,)).fetchall()
    connection.execute("reset role")
    return rows
