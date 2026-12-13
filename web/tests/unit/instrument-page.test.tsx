import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import InstrumentLoading from "@/app/(app)/instrument/[isin]/loading";
import InstrumentPage from "@/app/(app)/instrument/[isin]/page";

import type {
  CorporateAction,
  Instrument,
  Listing,
} from "@/lib/instrument-page";

const ISIN = "INE040A01034";

function action(
  ex_date: string,
  action_type: CorporateAction["action_type"],
  extra: Partial<CorporateAction> = {},
): CorporateAction {
  return {
    ex_date,
    action_type,
    qualifier: "ordinary",
    terms: null,
    adjustment_factor: null,
    dividend_amount: null,
    purpose: null,
    reported_by: "both",
    venues_differ: false,
    is_applied: null,
    source_id: "bse_corporate_actions",
    ...extra,
  };
}

// Copied from the API's answers for HDFC Bank on the committed dataset.
const INSTRUMENT: Instrument = {
  isin: ISIN,
  name: "HDFC BANK LTD",
  display_name: "HDFC BANK LTD",
  instrument_type: "equity",
  superseded_by: null,
  primary_venue: "NSE",
  venues: ["BSE", "NSE"],
  is_single_listed: false,
  listings: [
    {
      exchange: "BSE",
      local_symbol: "HDFCBANK",
      scrip_code: "500180",
      listing_date: "2024-01-01",
      delisting_date: null,
      closure_reason: null,
    },
    {
      exchange: "NSE",
      local_symbol: "HDFCBANK",
      scrip_code: null,
      listing_date: "2024-01-01",
      delisting_date: null,
      closure_reason: null,
    },
  ],
};

function dayAt(venue: string) {
  return {
    isin: ISIN,
    venue,
    trade_date: "2025-12-31",
    is_stale: false,
    trading_days_behind: 0,
    is_day_complete: true,
    open: 991.0,
    high: 997.6,
    low: 987.6,
    close: 991.2,
    previous_close: 990.9,
    volume: 10963454,
    turnover: 10882483821.4,
    trade_count: 193549,
    change_1d: 0.3000000000000682,
    return_1d: 0.00030275507114751056,
    delivery_pct_1d: 64.20724709566895,
    venue_spread_bps: 5.5473,
    is_diverging: false,
    sources: [],
  };
}

function pricesAt(venue: string, range: string) {
  return {
    isin: ISIN,
    venue,
    range,
    first_day: "2025-07-01",
    last_day: "2025-12-31",
    venue_spread_median_bps: 1.5213999999999999,
    days: api.priceDays,
  };
}

type Call = Readonly<{ path: string; query?: Record<string, string> }>;

const api = vi.hoisted(() => ({
  calls: [] as Call[],
  found: true,
  actions: [] as CorporateAction[],
  listings: null as Listing[] | null,
  instrument: null as Partial<Instrument> | null,
  day: null as Record<string, unknown> | null,
  priceDays: [] as { trade_date: string }[],
  lastCompleteDay: "2025-12-31" as string | null,
}));

const { push } = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.stubGlobal(
  "ResizeObserver",
  class {
    observe(): void {}
    unobserve(): void {}
    disconnect(): void {}
  },
);
vi.mock("@/lib/page-access", () => ({ requireSession: async () => ({}) }));
vi.mock("@/components/controls/InstrumentSearch", () => ({
  InstrumentSearch: () => <input aria-label="Search instruments" />,
}));
vi.mock("@/components/charts/PriceChart", () => ({
  PriceChart: ({
    history,
    indicators,
    viewSwitch,
  }: {
    history: { venue: string; range: string };
    indicators?: string[];
    viewSwitch?: ReactNode;
  }) => (
    <>
      <div data-testid="price-chart">
        {[history.venue, history.range, ...(indicators ?? [])].join(" ")}
      </div>
      {viewSwitch}
    </>
  ),
}));
vi.mock("@/lib/server-api-client", () => ({
  serverApiClient: async () => ({
    GET: async (
      path: string,
      options?: { params?: { query?: Record<string, string> } },
    ) => {
      const query = options?.params?.query;
      api.calls.push({ path, query });
      if (!api.found) {
        return {
          data: undefined,
          response: new Response(null, { status: 404 }),
        };
      }
      const venue = query?.venue ?? "";
      const data =
        path === "/market/day"
          ? {
              published_day: api.lastCompleteDay,
              published_at: null,
              last_complete_day: api.lastCompleteDay,
              venues: [],
            }
          : path.endsWith("/day")
            ? { ...dayAt(venue), ...api.day }
            : path.endsWith("/prices")
              ? pricesAt(venue, query?.range ?? "")
              : path.endsWith("/actions")
                ? api.actions
                : {
                    ...INSTRUMENT,
                    ...api.instrument,
                    ...(api.listings ? { listings: api.listings } : {}),
                  };
      return { data, response: new Response(null, { status: 200 }) };
    },
  }),
}));

beforeEach(() =>
  Object.assign(api, {
    calls: [],
    found: true,
    actions: [],
    listings: null,
    instrument: null,
    day: null,
    priceDays: [],
    lastCompleteDay: "2025-12-31",
  }),
);
afterEach(cleanup);

async function openPage(search: Record<string, string> = {}) {
  render(
    await InstrumentPage({
      params: Promise.resolve({ isin: ISIN }),
      searchParams: Promise.resolve(search),
    }),
  );
}

function hrefOf(name: string, group: string): string | null {
  return within(screen.getByRole("group", { name: group }))
    .getByRole("link", { name: new RegExp(`^${name}`) })
    .getAttribute("href");
}

test("the header names the instrument, its venues and its close as traded", async () => {
  await openPage();

  const header = screen.getByRole("region", { name: "HDFC BANK LTD" });
  expect(header.textContent).toContain("NSEPrimaryBSE");
  expect(header.textContent).toContain(`${ISIN}HDFCBANKBSE 500180Equity`);
  expect(header.textContent).toContain("991.20");
  expect(header.textContent).toContain("NSE close, 31 Dec 2025");
  expect(header.textContent).toContain("NSE complete");
});

test("the primary venue and six months show by default, each link keeping the other choice", async () => {
  await openPage();

  expect(api.calls.map(({ path, query }) => [path, query])).toEqual(
    expect.arrayContaining([
      ["/instruments/{isin}/day", { venue: "NSE" }],
      ["/instruments/{isin}/prices", { venue: "NSE", range: "6M" }],
    ]),
  );
  expect(screen.getByTestId("price-chart").textContent).toBe("NSE 6M");
  expect(hrefOf("BSE", "Venue")).toBe(`/instrument/${ISIN}?venue=BSE&range=6M`);
  expect(hrefOf("1Y", "Range")).toBe(`/instrument/${ISIN}?venue=NSE&range=1Y`);
  expect(screen.getByRole("button", { name: /^Indicators/ }).textContent).toBe(
    "Indicators None",
  );
  expect(
    screen.getByText(
      "Chart adjusted for splits and bonuses. Close and key figures as traded.",
    ),
  ).toBeTruthy();
});

test("the overlays the address names reach the chart, every link keeps them, and the select changes them", async () => {
  await openPage({ range: "1Y", indicators: "sma_50,rsi_14,sma_20" });

  expect(screen.getByTestId("price-chart").textContent).toBe(
    "NSE 1Y sma_20 sma_50",
  );
  expect(hrefOf("BSE", "Venue")).toBe(
    `/instrument/${ISIN}?venue=BSE&range=1Y&indicators=sma_20,sma_50`,
  );
  const select = screen.getByRole("button", { name: /^Indicators/ });
  expect(select.textContent).toBe("Indicators SMA 20, SMA 50");

  fireEvent.keyDown(select, { key: "Enter" });
  fireEvent.click(
    screen.getByRole("menuitemcheckbox", { name: "Bollinger 20, 2" }),
  );

  expect(push).toHaveBeenCalledWith(
    `/instrument/${ISIN}?venue=NSE&range=1Y&indicators=sma_20,sma_50,bollinger_20`,
    { scroll: false },
  );
});

test("the address can show the chart's values as a table, and every link keeps the choice", async () => {
  await openPage();
  expect(hrefOf("Table", "View")).toBe(
    `/instrument/${ISIN}?venue=NSE&range=6M&view=table`,
  );

  cleanup();
  await openPage({ range: "1Y", view: "table" });

  expect(screen.queryByTestId("price-chart")).toBeNull();
  expect(
    screen.getByRole("table", { name: "NSE prices by day, newest first" }),
  ).toBeDefined();
  expect(hrefOf("Chart", "View")).toBe(
    `/instrument/${ISIN}?venue=NSE&range=1Y`,
  );
  expect(hrefOf("BSE", "Venue")).toBe(
    `/instrument/${ISIN}?venue=BSE&range=1Y&view=table`,
  );
});

test.each([
  [{ venue: "BSE", range: "1Y" }, "BSE 1Y"],
  [{ venue: "LSE", range: "10Y" }, "NSE 6M"],
])("the address %o chooses what the page shows", async (search, shown) => {
  await openPage(search);

  expect(screen.getByTestId("price-chart").textContent).toBe(shown);
});

test("the key figures show the venue's day with the sources it was read from", async () => {
  await openPage();

  const figures = screen
    .getByRole("heading", { name: "Key figures" })
    .closest("section") as HTMLElement;
  expect(
    within(figures)
      .getAllByRole("term")
      .map((term) => term.textContent),
  ).toEqual([
    "Open",
    "Day range",
    "Previous close",
    "Volume",
    "Turnover",
    "Trades",
    "Delivery",
    "Venue spread",
  ]);
  expect(figures.textContent).toContain("NSE, 31 Dec 2025");
  expect(figures.textContent).toContain("987.60 – 997.60");
  expect(figures.textContent).toContain("64.2%");
  expect(figures.textContent).toContain(
    "Prices from the NSE bhavcopy. Delivery from the NSE delivery file. Spread against the BSE close.",
  );
});

test("the footer credits the chart library in plain text, linking nowhere outside", async () => {
  await openPage();

  expect(
    screen.getByText("Charts by TradingView Lightweight Charts"),
  ).toBeTruthy();
  expect(
    screen
      .queryAllByRole("link")
      .filter((link) => link.getAttribute("href")?.startsWith("http")),
  ).toEqual([]);
});

test("an unknown ISIN names the address and offers instrument search", async () => {
  api.found = false;
  await openPage();

  expect(
    screen.getByRole("heading", { name: `No instrument with ISIN ${ISIN}` }),
  ).toBeTruthy();
  expect(
    screen.getByText(/A split or consolidation issues a new ISIN/),
  ).toBeTruthy();
  expect(
    screen.getByRole("textbox", { name: "Search instruments" }),
  ).toBeTruthy();
});

test("the loading view renders a status skeleton shaped like the page", () => {
  render(<InstrumentLoading />);

  expect(screen.getByRole("status").textContent).toContain(
    "Loading instrument",
  );
});

test("a single-listed instrument marks its sole venue and hides the venue switch", async () => {
  api.instrument = {
    display_name: "SPICEJET LTD.",
    primary_venue: "BSE",
    venues: ["BSE"],
    is_single_listed: true,
    listings: [INSTRUMENT.listings[0]],
  };
  await openPage();

  const header = screen.getByRole("region", { name: "SPICEJET LTD." });
  expect(header.textContent).toContain("BSEListed at BSE only");
  expect(header.textContent).not.toContain("Primary");
  expect(screen.queryByRole("group", { name: "Venue" })).toBeNull();
  expect(screen.getByText("Not dual-listed")).toBeTruthy();
});

test("a stale day shows how many trading days it is behind the latest complete day", async () => {
  api.day = {
    trade_date: "2025-12-30",
    is_stale: true,
    trading_days_behind: 1,
    is_day_complete: true,
  };
  await openPage();

  const header = screen.getByRole("region", { name: "HDFC BANK LTD" });
  expect(header.textContent).toContain("30 Dec 2025, one trading day behind");
  expect(header.textContent).toContain("Latest complete day 31 Dec 2025");
  expect(header.textContent).not.toContain("NSE complete");
});

test("a change measured from an earlier session names it beside the return", async () => {
  await openPage();
  expect(
    screen.getByRole("region", { name: "HDFC BANK LTD" }).textContent,
  ).not.toContain("since");

  cleanup();
  api.day = { change_since: "2025-12-26" };
  await openPage();

  const header = screen.getByRole("region", { name: "HDFC BANK LTD" });
  expect(header.textContent).toContain("+0.30+0.03%since 26 Dec");
});

test("a partial session flags both the header and the key figures caption", async () => {
  api.day = { is_day_complete: false };
  await openPage();

  const header = screen.getByRole("region", { name: "HDFC BANK LTD" });
  expect(within(header).getByText("NSE partial")).toBeTruthy();
  const figures = screen
    .getByRole("heading", { name: "Key figures" })
    .closest("section") as HTMLElement;
  expect(within(figures).getByText("Partial")).toBeTruthy();
});

test("the listings card shows each stretch and explains closed ones", async () => {
  api.listings = [
    ...INSTRUMENT.listings,
    {
      exchange: "BSE",
      local_symbol: "OLDNAME",
      scrip_code: "500180",
      listing_date: "2020-01-01",
      delisting_date: "2023-12-31",
      closure_reason: "superseded",
    },
    {
      exchange: "NSE",
      local_symbol: "PAUSED",
      scrip_code: null,
      listing_date: "2021-01-01",
      delisting_date: "2025-07-16",
      closure_reason: "delisted",
    },
    {
      exchange: "NSE",
      local_symbol: "FORMER",
      scrip_code: null,
      listing_date: "2019-01-01",
      delisting_date: "2020-12-31",
      closure_reason: "renamed",
    },
    {
      exchange: "BSE",
      local_symbol: "MERGED",
      scrip_code: "500181",
      listing_date: "2018-01-01",
      delisting_date: "2019-12-31",
      closure_reason: "merged",
    },
  ];
  await openPage();

  const card = screen
    .getByRole("heading", { name: "Listings" })
    .closest("section") as HTMLElement;
  expect(card.textContent).toContain(
    "From is the first day in the recorded window, not the day the instrument listed.",
  );
  const rows = within(card)
    .getAllByRole("row")
    .slice(1)
    .map((row) => row.textContent);
  expect(rows).toEqual([
    "BSEHDFCBANK5001801 Jan 2024——",
    "NSEHDFCBANK—1 Jan 2024——",
    "BSEOLDNAME5001801 Jan 202031 Dec 2023Superseded by a new ISIN",
    "NSEPAUSED—1 Jan 202116 Jul 2025No trade at NSE since 16 Jul 2025",
    "NSEFORMER—1 Jan 201931 Dec 2020Renamed",
    "BSEMERGED5001811 Jan 201831 Dec 2019Merged",
  ]);
});

test("the corporate actions card states when none are recorded through the venue day", async () => {
  await openPage();
  const card = screen
    .getByRole("heading", { name: "Corporate actions" })
    .closest("section") as HTMLElement;
  expect(card.textContent).toContain(
    "Through 31 Dec 2025. A factor multiplies every price before its ex-date.",
  );
  expect(card.textContent).toContain(
    "No corporate actions recorded through 31 Dec 2025.",
  );
});

test("the corporate actions card formats terms, flags unhandled rows and expands through the address", async () => {
  api.actions = [
    action("2026-01-05", "dividend", { dividend_amount: 1 }),
    action("2025-10-14", "unhandled", { purpose: "Spin Off" }),
    action("2025-08-26", "bonus", { terms: "1 for 1", adjustment_factor: 0.5 }),
    action("2025-07-25", "dividend", {
      qualifier: "special",
      dividend_amount: 5,
    }),
    action("2025-06-27", "dividend", { dividend_amount: 22 }),
    action("2024-09-10", "dividend", { qualifier: "interim", terms: "Nil" }),
    action("2024-05-10", "split", {
      terms: "1 into 5",
      adjustment_factor: 0.2,
    }),
    action("2024-02-01", "dividend", { qualifier: "final" }),
  ];
  await openPage();
  const card = screen
    .getByRole("heading", { name: "Corporate actions" })
    .closest("section") as HTMLElement;
  const rows = within(card).getAllByRole("row").slice(1);
  expect(rows).toHaveLength(5);
  expect(rows[0].dataset.flagged).toBe("true");
  expect(rows.map((r) => r.textContent)).toEqual([
    "14 Oct 2025UnhandledSpin Off, terms not stated—",
    "26 Aug 2025Bonus1 for 10.5",
    "25 Jul 2025Dividend, special₹5.00 a share—",
    "27 Jun 2025Dividend₹22.00 a share—",
    "10 Sep 2024Dividend, interimNil—",
  ]);
  expect(
    within(card)
      .getByRole("link", { name: "All 7 actions" })
      .getAttribute("href"),
  ).toBe(`/instrument/${ISIN}?venue=NSE&range=6M&actions=all`);

  cleanup();
  await openPage({ actions: "all" });
  const expanded = screen
    .getByRole("heading", { name: "Corporate actions" })
    .closest("section") as HTMLElement;
  const allRows = within(expanded).getAllByRole("row").slice(1);
  expect(allRows).toHaveLength(7);
  expect(allRows[5].textContent).toBe("10 May 2024Split1 into 50.2");
  expect(allRows[6].textContent).toBe("1 Feb 2024Dividend, final——");
  expect(
    within(expanded)
      .getByRole("link", { name: "Show latest 5" })
      .getAttribute("href"),
  ).toBe(`/instrument/${ISIN}?venue=NSE&range=6M`);
  expect(hrefOf("BSE", "Venue")).toBe(
    `/instrument/${ISIN}?venue=BSE&range=6M&actions=all`,
  );
});

test("a superseded ISIN opens on its historical venues and links to its successor", async () => {
  api.instrument = {
    isin: "INE296A01024",
    display_name: "BAJAJ FINANCE LIMITED",
    superseded_by: "INE296A01032",
    primary_venue: null,
    venues: [],
    is_single_listed: false,
    listings: [
      {
        exchange: "BSE",
        local_symbol: "BAJFINANCE",
        scrip_code: "500034",
        listing_date: "2024-01-01",
        delisting_date: "2025-06-13",
        closure_reason: "superseded",
      },
      {
        exchange: "NSE",
        local_symbol: "BAJFINANCE",
        scrip_code: null,
        listing_date: "2024-01-01",
        delisting_date: "2025-06-13",
        closure_reason: "superseded",
      },
    ],
  };
  await openPage();

  expect(api.calls).toContainEqual({
    path: "/instruments/{isin}/day",
    query: { venue: "NSE" },
  });
  const header = screen.getByRole("region", { name: "BAJAJ FINANCE LIMITED" });
  expect(header.textContent).toContain("Superseded by a new ISIN");
  expect(header.textContent).toContain("BAJFINANCE");
  expect(header.textContent).toContain("BSE 500034");
  expect(
    within(header)
      .getByRole("link", { name: "INE296A01032" })
      .getAttribute("href"),
  ).toBe("/instrument/INE296A01032");
  expect(hrefOf("BSE", "Venue")).toBe(
    `/instrument/INE296A01024?venue=BSE&range=6M`,
  );
});

test("a fully delisted single-venue instrument falls back to that venue without a switch", async () => {
  api.instrument = {
    display_name: "DELISTED CO",
    primary_venue: null,
    venues: [],
    is_single_listed: false,
    listings: [
      {
        exchange: "BSE",
        local_symbol: "OLDCO",
        scrip_code: "500999",
        listing_date: "2024-01-01",
        delisting_date: "2025-03-01",
        closure_reason: "delisted",
      },
    ],
  };
  await openPage();

  expect(screen.getByTestId("price-chart").textContent).toBe("BSE 6M");
  expect(screen.queryByRole("group", { name: "Venue" })).toBeNull();
  expect(screen.getByText("Listed at BSE only")).toBeTruthy();
  expect(screen.getByText("Not dual-listed")).toBeTruthy();
});

test("an unhandled action inside the drawn range shows a flag banner above the chart", async () => {
  api.priceDays = [{ trade_date: "2025-09-01" }, { trade_date: "2025-11-28" }];
  api.actions = [
    action("2025-10-14", "unhandled", { purpose: "Spin Off" }),
    action("2024-02-01", "unhandled", { purpose: "Buy Back" }),
  ];
  await openPage();

  expect(
    screen.getByText(
      'The action of 14 Oct 2025 reads "Spin Off" and carries no terms, so no price is adjusted for it and the move it caused is flagged rather than left unexplained.',
    ),
  ).toBeTruthy();

  cleanup();
  api.actions = [action("2024-02-01", "unhandled", { purpose: "Buy Back" })];
  await openPage();
  expect(screen.queryByText(/carries no terms/)).toBeNull();

  cleanup();
  api.actions = [
    action("2025-10-14", "unhandled", { purpose: "Spin Off" }),
    action("2025-09-15", "unhandled", { purpose: "Buy Back" }),
  ];
  await openPage();
  expect(
    screen.getByText(
      '2 actions in this range carry no terms (latest: 14 Oct 2025, "Spin Off"), so no price is adjusted for them and the moves they caused are flagged rather than left unexplained.',
    ),
  ).toBeTruthy();
});
