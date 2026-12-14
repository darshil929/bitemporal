import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { BreadthCard } from "@/app/(app)/(dashboard)/BreadthCard";
import DashboardPage from "@/app/(app)/(dashboard)/page";
import type { MarketDay, MarketSummary } from "@/lib/dashboard";
import type { DataStatus } from "@/lib/data-status";

const SOURCES = [
  { source_id: "bse_bhavcopy_equity", tier: 1, sebi_curation_ref: null },
  { source_id: "nse_bhavcopy_equity", tier: 1, sebi_curation_ref: null },
];
const NONE: MarketSummary["moved_up"] = {
  rows: [],
  below_gate: [],
  more_below_gate: 0,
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
  moved_up: NONE,
  moved_down: NONE,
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
  days_never_asked: 0,
};

const api = vi.hoisted(() => ({
  market: null as MarketDay | null,
  summary: null as MarketSummary | null,
  status: null as DataStatus | null,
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
  api.summary = { ...SUMMARY, day: null, breadth: null };
  render(await DashboardPage());

  expect(screen.queryByText("As of")).toBeNull();
  expect(screen.getByText("No figures yet.")).toBeDefined();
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
