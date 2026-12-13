import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { ScreenerTable } from "@/app/(app)/screener/ScreenerTable";
import {
  screenSearch,
  screenView,
  type Screen,
  type ScreenedRow,
} from "@/lib/screener-page";

afterEach(cleanup);
vi.stubGlobal(
  "ResizeObserver",
  class {
    observe(): void {}
    unobserve(): void {}
    disconnect(): void {}
  },
);

const ADDRESS = {
  c: ["return_3m:gt:0", "delivery_pct_20d:gt:50", "return_1d:gt:0"],
  sort: "return_3m:desc",
  page: "2",
};

const ROW: ScreenedRow = {
  isin: "INE040A01034",
  display_name: "HDFC BANK LTD",
  symbol: "HDFCBANK",
  primary_venue: "NSE",
  close: 991.2,
  return_1d: 0.0003,
  venue_spread_bps: 5.5,
  is_diverging: false,
  figures: { adtv_20d: 1.2e10, return_3m: 0.0412, delivery_pct_20d: 62.4 },
  is_below_gate: false,
  is_fund: false,
  trend_3m: null,
  unhandled_actions: [],
};

function drawTable(rows: ScreenedRow[], address = ADDRESS) {
  const found: Screen = {
    day: "2025-12-31",
    matched: rows.length,
    screened: 34,
    page: 1,
    page_size: 50,
    row_cap: 500,
    rows,
    strictest: null,
    sources: [],
  };
  render(
    <ScreenerTable
      screen={found}
      view={screenView(address)}
      search={screenSearch(address).toString()}
      footer={<span>Results stop at 500 rows</span>}
    />,
  );
  return screen.getByRole("table", { name: "Instruments passing the screen" });
}

test("each criterion is a marked column, the gate's last, and the sort's column is marked", () => {
  const table = drawTable([ROW]);

  const headers = within(table).getAllByRole("columnheader");
  expect(headers.map((header) => header.textContent)).toEqual([
    "Instrument",
    "Venue",
    "Close",
    "1D (criterion)",
    "3M trend",
    "Return 3M (criterion)",
    "Delivery 20D (criterion)",
    "ADTV 20D (criterion)",
    "Spread",
  ]);
  expect(headers[5].getAttribute("aria-sort")).toBe("descending");
  const [, row] = within(table).getAllByRole("row");
  expect(row.textContent).toContain("+4.12%62.4%₹1,200.00Cr6bps");
  expect(row.getAttribute("data-flagged")).toBeNull();
});

test("a row carries its fund, gate and unhandled action notes, the last flagging it", async () => {
  const table = drawTable([
    {
      ...ROW,
      isin: "INF204KB17I5",
      is_fund: true,
      is_below_gate: true,
      venue_spread_bps: null,
      figures: { ...ROW.figures, adtv_20d: null },
      unhandled_actions: [{ ex_date: "2025-10-14", purpose: "Spin Off" }],
    },
  ]);

  const [, row] = within(table).getAllByRole("row");
  expect(within(row).getByText("Fund")).toBeDefined();
  expect(within(row).getByText("Below gate")).toBeDefined();
  expect(row.getAttribute("data-flagged")).toBe("true");
  expect(within(row).getByLabelText("Not dual-listed")).toBeDefined();
  expect(within(row).getByLabelText(/^No 20-day average yet/)).toBeDefined();
  fireEvent.focus(
    within(row).getByText("Unhandled action in range")
      .parentElement as HTMLElement,
  );
  expect((await screen.findByRole("tooltip")).textContent).toBe(
    "Not adjusted for in the prices: Spin Off, 14 Oct 2025.",
  );
});

test("a figure's header orders the rows by it, highest first, and the sorted one lowest first", () => {
  const table = drawTable([ROW]);
  const sortHref = (name: string) =>
    within(table)
      .getByRole("link", { name: new RegExp(`^${name}`) })
      .getAttribute("href");
  const kept =
    "c=return_3m%3Agt%3A0&c=delivery_pct_20d%3Agt%3A50&c=return_1d%3Agt%3A0";

  expect(sortHref("Return 3M")).toBe(`/screener?${kept}&sort=return_3m%3Aasc`);
  expect(sortHref("Delivery 20D")).toBe(
    `/screener?${kept}&sort=delivery_pct_20d%3Adesc`,
  );
  expect(sortHref("1D")).toBe(`/screener?${kept}&sort=return_1d%3Adesc`);
  expect(within(table).queryByRole("link", { name: /^Close/ })).toBeNull();
  cleanup();

  const ascending = drawTable([ROW], { ...ADDRESS, sort: "return_3m:asc" });
  const header = within(ascending).getAllByRole("columnheader")[5];
  expect(header.getAttribute("aria-sort")).toBe("ascending");
  expect(within(header).getByRole("link").getAttribute("href")).toContain(
    "sort=return_3m%3Adesc",
  );
});
