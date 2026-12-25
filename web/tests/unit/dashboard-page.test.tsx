import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { BreadthCard } from "@/app/(app)/(dashboard)/BreadthCard";
import { MoversCard } from "@/app/(app)/(dashboard)/MoversCard";
import DashboardPage from "@/app/(app)/(dashboard)/page";
import type { MarketDay, MarketSummary, MovedMost } from "@/lib/dashboard";
import type { DataStatus } from "@/lib/data-status";

const SOURCES = [
  { source_id: "bse_bhavcopy_equity", tier: 1, sebi_curation_ref: null },
  { source_id: "nse_bhavcopy_equity", tier: 1, sebi_curation_ref: null },
];
const NONE: MovedMost = { rows: [], below_gate: [], more_below_gate: 0 };
const DOWN: MovedMost = {
  rows: [
    {
      isin: "INE205A01025",
      display_name: "Vedanta",
      symbol: "VEDL",
      primary_venue: "NSE",
      close: 160.35,
      return_1d: -0.649,
      volume_ratio_20d: 3.12,
      delivery_pct_1d: 41.6,
      unhandled_actions: [{ purpose: "Spin Off", ex_date: "2026-04-30" }],
    },
  ],
  below_gate: [
    { isin: "INE001X01011", display_name: "Thin Co", return_1d: -0.2 },
  ],
  more_below_gate: 0,
};
const UP: MovedMost = {
  rows: [
    {
      ...DOWN.rows[0],
      isin: "INE310H01021",
      display_name: "Sunteck Realty",
      symbol: "SUNTECK",
      return_1d: 0.0512,
      unhandled_actions: [],
    },
  ],
  below_gate: [
    {
      isin: "INE001X01011",
      display_name: "KP Green Engineering",
      return_1d: 0.1999,
    },
    { isin: "INE425B01027", display_name: "Brightcom Group", return_1d: 0.1 },
  ],
  more_below_gate: 213,
};
const SUMMARY: MarketSummary = {
  day: "2026-10-09",
  breadth: {
    companies: 4919,
    advancing: 2577,
    declining: 2134,
    unchanged: 208,
    new_52w_highs: 67,
    new_52w_lows: 249,
    median_return_1d: 0.0012,
  },
  moved_up: UP,
  moved_down: DOWN,
  breadth_sources: SOURCES,
  mover_sources: SOURCES,
};
const COMPLETE: MarketDay = {
  published_day: "2026-10-09",
  published_at: "2026-10-09T15:00:00Z",
  venues: [
    { venue: "BSE", is_complete: true },
    { venue: "NSE", is_complete: true },
  ],
  last_complete_day: "2026-10-09",
};
const FRESH: DataStatus = {
  state: "fresh",
  published_day: "2026-10-09",
  stale_since: null,
  venues: [],
  last_run: null,
  running: null,
  issue_captures: null,
  days_never_asked: 0,
};

const QUIET = {
  published_day: "2026-10-09",
  alerts: [],
  incomplete_sessions: [],
  divergences: [],
  superseded: [],
  unhandled_actions: [],
};

const api = vi.hoisted(() => ({
  market: null as MarketDay | null,
  summary: null as MarketSummary | null,
  status: null as DataStatus | null,
}));

vi.mock("@/app/(app)/watchlist/AddInstrumentPopover", () => ({
  AddInstrumentPopover: () => null,
}));
vi.mock("@/lib/page-access", () => ({
  requireSession: async () => ({ role: "member" }),
}));
vi.mock("@/lib/server-api-client", () => ({
  serverApiClient: async () => ({
    GET: async (path: string) => {
      const response = new Response(null, { status: 200 });
      if (path === "/market/day") return { data: api.market, response };
      if (path === "/market/summary") return { data: api.summary, response };
      if (path === "/attention") return { data: QUIET, response };
      if (path === "/watchlists") return { data: [], response };
      return { data: api.status, response };
    },
  }),
}));

beforeEach(() =>
  Object.assign(api, { market: COMPLETE, summary: SUMMARY, status: FRESH }),
);
afterEach(cleanup);

test("the header states the published day and each venue's verdict on it", async () => {
  render(await DashboardPage());

  expect(
    screen.getByRole("heading", { level: 1, name: "Market" }),
  ).toBeDefined();
  expect(screen.getByText("BSE complete")).toBeDefined();
  expect(screen.getByText("NSE complete")).toBeDefined();
  expect(screen.queryByText(/did not pass validation/)).toBeNull();
  expect(screen.getByRole("heading", { name: "Moved most, up" })).toBeDefined();
  expect(
    screen.getByRole("heading", { name: "Moved most, down" }),
  ).toBeDefined();
});

test("an incomplete day says which day breadth and movers show instead, under a failed sync", async () => {
  api.status = { ...FRESH, state: "stale", stale_since: "2026-10-13" };
  api.market = {
    ...COMPLETE,
    published_day: "2026-10-12",
    venues: [
      { venue: "BSE", is_complete: true },
      { venue: "NSE", is_complete: false },
    ],
  };
  render(await DashboardPage());

  expect(screen.getByText("NSE partial")).toBeDefined();
  expect(
    screen
      .getAllByText(/^Figures are for|did not pass validation/)
      .map((banner) => banner.textContent),
  ).toEqual([
    "Figures are for 9 Oct 2026. Tue 13 Oct 2026 has no figures, and its morning sync time has passed.",
    "NSE 12 Oct 2026 did not pass validation. Breadth and movers show 9 Oct 2026, the last day complete at both venues.",
  ]);
  expect(
    screen.getByText(
      "4,919 instruments trading on 9 Oct 2026, each on its primary venue.",
    ),
  ).toBeDefined();
});

test("before the first publish the header has no day and the cards have no figures", async () => {
  api.market = {
    published_day: null,
    published_at: null,
    venues: [],
    last_complete_day: null,
  };
  api.summary = {
    ...SUMMARY,
    day: null,
    breadth: null,
    moved_up: NONE,
    moved_down: NONE,
  };
  render(await DashboardPage());

  expect(screen.queryByText("As of")).toBeNull();
  expect(screen.getAllByText("No figures yet.")).toHaveLength(3);
});

test("breadth counts the day's companies and colours the median by its sign", () => {
  render(<BreadthCard summary={SUMMARY} />);

  for (const [label, figure] of [
    ["Advancing", "2,577"],
    ["Declining", "2,134"],
    ["Unchanged", "208"],
    ["New 52-week highs", "67"],
    ["New 52-week lows", "249"],
  ]) {
    expect(screen.getByText(label).nextElementSibling?.textContent).toBe(
      figure,
    );
  }
  expect(screen.getByText("+0.12%").className).toBe("text-up");
});

test("movers name the gate and the moves below it, and flag a row an unhandled action runs through", () => {
  render(
    <MoversCard
      direction="down"
      moved={DOWN}
      day="2026-04-30"
      sources={SOURCES}
    />,
  );

  expect(
    screen.getByText(
      "30 Apr 2026. 20-day average traded value of ₹25 Cr or more. Below the gate and otherwise ranked here: Thin Co −20.00%.",
    ),
  ).toBeDefined();
  const row = screen.getByRole("row", { name: /Vedanta/ });
  expect(row.dataset.flagged).toBe("true");
  expect(within(row).getByText("Unhandled action in range")).toBeDefined();
  expect(within(row).getByText("−64.90%")).toBeDefined();
  expect(within(row).getByText("3.12")).toBeDefined();
  expect(within(row).getByText("41.6%")).toBeDefined();

  cleanup();
  render(
    <MoversCard direction="up" moved={UP} day="2022-02-24" sources={SOURCES} />,
  );
  expect(
    screen.getByText(
      /ranked here: KP Green Engineering \+19\.99%, Brightcom Group \+10\.00%, and 213 more\.$/,
    ),
  ).toBeDefined();
  expect(
    screen.getByRole("row", { name: /Sunteck Realty/ }).dataset.flagged,
  ).toBeUndefined();
});

test("a side no company past the gate moved says so in the table's place", () => {
  render(
    <MoversCard
      direction="up"
      moved={NONE}
      day="2026-03-23"
      sources={SOURCES}
    />,
  );

  expect(
    screen.getByText("No company past the gate rose on 23 Mar 2026."),
  ).toBeDefined();
  expect(screen.queryByRole("table")).toBeNull();
});
