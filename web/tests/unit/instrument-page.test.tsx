import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import InstrumentPage from "@/app/(app)/instrument/[isin]/page";

const ISIN = "INE040A01034";

// Copied from the API's answers for HDFC Bank on the committed dataset.
const INSTRUMENT = {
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
    close: 991.2,
    change_1d: 0.3000000000000682,
    return_1d: 0.00030275507114751056,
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
    days: [],
  };
}

type Call = Readonly<{ path: string; query?: Record<string, string> }>;

const api = vi.hoisted(() => ({
  calls: [] as Call[],
  found: true,
}));

vi.mock("@/lib/page-access", () => ({ requireSession: async () => ({}) }));
vi.mock("next/navigation", () => ({
  notFound: () => {
    throw new Error("not found");
  },
}));
vi.mock("@/components/charts/PriceChart", () => ({
  PriceChart: ({ history }: { history: { venue: string; range: string } }) => (
    <div data-testid="price-chart">{`${history.venue} ${history.range}`}</div>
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
      const data = path.endsWith("/day")
        ? dayAt(venue)
        : path.endsWith("/prices")
          ? pricesAt(venue, query?.range ?? "")
          : path.endsWith("/actions")
            ? []
            : INSTRUMENT;
      return { data, response: new Response(null, { status: 200 }) };
    },
  }),
}));

beforeEach(() => Object.assign(api, { calls: [], found: true }));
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
  expect(
    screen.getByText(
      "Chart adjusted for splits and bonuses. Close and key figures as traded.",
    ),
  ).toBeTruthy();
});

test.each([
  [{ venue: "BSE", range: "1Y" }, "BSE 1Y"],
  [{ venue: "LSE", range: "10Y" }, "NSE 6M"],
])("the address %o chooses what the page shows", async (search, shown) => {
  await openPage(search);

  expect(screen.getByTestId("price-chart").textContent).toBe(shown);
});

test("an ISIN the API does not hold answers not found", async () => {
  api.found = false;

  await expect(openPage()).rejects.toThrow("not found");
});
