import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { WatchlistTable } from "@/app/(app)/watchlist/WatchlistTable";
import type {
  WatchlistAlert,
  WatchlistRow,
  WatchlistRows,
} from "@/lib/watchlist";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));
vi.stubGlobal(
  "ResizeObserver",
  class {
    observe(): void {}
    unobserve(): void {}
    disconnect(): void {}
  },
);

afterEach(cleanup);

const alertOf = (
  rule: WatchlistAlert["rule"],
  threshold: number,
): WatchlistAlert => ({
  id: 1,
  rule,
  threshold,
  created_at: "2025-12-30T10:00:00Z",
});

const verdictOf = (
  status: "watching" | "triggered" | "paused",
  paused_reason: "not_traded" | "capital_action" | null = null,
) => ({ trade_date: "2025-12-31", status, figure: 0.0003, paused_reason });

const BASE: WatchlistRow = {
  entry_id: 1,
  isin: "INE040A01034",
  venue: "NSE",
  venues: ["BSE", "NSE"],
  display_name: "HDFC Bank Ltd",
  local_symbol: "HDFCBANK",
  primary_venue: "NSE",
  superseded_by: null,
  trade_date: "2025-12-31",
  is_stale: false,
  close: 991.2,
  change_1d: 0.3,
  return_1d: 0.0003,
  return_1m: -0.01088,
  change_since: null,
  return_1m_since: null,
  delivery_pct_1d: 64.2,
  venue_spread_bps: 5.55,
  is_diverging: false,
  trend_1m: [995, 991.2],
  alert: alertOf("move_beyond", 0.02),
  verdict: verdictOf("watching"),
};

const rowOf = (extra: Partial<WatchlistRow>): WatchlistRow => ({
  ...BASE,
  ...extra,
});

test("renders dual-listed, non-primary, single-listed, diverging, superseded, and unjudged rows", () => {
  const data: WatchlistRows = {
    watchlist_id: 2,
    name: "Core",
    is_default: false,
    published_day: "2025-12-31",
    previous_day: "2025-12-30",
    triggered: 1,
    sources: [
      { source_id: "nse_bhavcopy_equity", tier: 1, sebi_curation_ref: null },
      { source_id: "bse_delivery", tier: 1, sebi_curation_ref: null },
    ],
    rows: [
      BASE,
      rowOf({
        entry_id: 2,
        isin: "INE002A01018",
        display_name: "Reliance Industries Ltd",
        local_symbol: "RELIANCE",
        venue_spread_bps: 612,
        is_diverging: true,
        alert: alertOf("close_above", 1560),
        verdict: verdictOf("triggered"),
      }),
      rowOf({
        entry_id: 3,
        isin: "INE009A01021",
        venue: "BSE",
        display_name: "Infosys Ltd",
        local_symbol: "INFY",
        verdict: null,
      }),
      rowOf({
        entry_id: 4,
        isin: "INE0QVH01025",
        venue: "BSE",
        venues: ["BSE"],
        primary_venue: "BSE",
        display_name: "KP Green Engineering Ltd",
        local_symbol: "KPGEL",
        venue_spread_bps: null,
        trend_1m: null,
        alert: null,
        verdict: null,
      }),
      rowOf({
        entry_id: 5,
        isin: "INE296A01024",
        venues: [],
        display_name: "Bajaj Finance Ltd",
        local_symbol: "BAJFINANCE",
        superseded_by: "INE296A01032",
        trade_date: "2025-06-13",
        is_stale: true,
        delivery_pct_1d: null,
        verdict: verdictOf("paused", "not_traded"),
      }),
    ],
  };

  render(<WatchlistTable data={data} />);

  const rows = screen.getAllByRole("row").slice(1);
  expect(rows).toHaveLength(5);

  expect(within(rows[0]).getByLabelText("Primary venue")).toBeDefined();
  expect(within(rows[0]).getByText("Move beyond ±2.00%")).toBeDefined();
  expect(within(rows[0]).getByText("Watching")).toBeDefined();

  expect(within(rows[1]).getByText("Triggered")).toBeDefined();
  expect(within(rows[1]).getByText("Diverging:")).toBeDefined();

  expect(within(rows[2]).queryByLabelText("Primary venue")).toBeNull();
  expect(within(rows[2]).getByText("Not yet judged")).toBeDefined();

  expect(within(rows[3]).getByText("only")).toBeDefined();
  expect(within(rows[3]).getByText("No alert")).toBeDefined();

  expect(within(rows[4]).getByText("Superseded")).toBeDefined();
  expect(within(rows[4]).getByText("13 Jun")).toBeDefined();
  expect(within(rows[4]).getByText("Paused")).toBeDefined();
  expect(
    within(rows[4])
      .getByRole("link", { name: "Open successor INE296A01032" })
      .getAttribute("href"),
  ).toBe("/instrument/INE296A01032");

  expect(
    screen.getByText(
      "5 instruments. 1 alert triggered. Alerts evaluate on the close of each session the venue publishes.",
    ),
  ).toBeDefined();
  expect(screen.getByText(/NSE bhavcopy, BSE delivery file/)).toBeDefined();
});

// Taparia Tools on BSE, 4 Dec 2026: no trade on 2 or 3 Dec, and 21 sessions traded since 13 Jul.
const TAPARIA = rowOf({
  entry_id: 6,
  isin: "INE614R01014",
  venue: "BSE",
  venues: ["BSE"],
  primary_venue: "BSE",
  display_name: "Taparia Tools Ltd",
  local_symbol: "TAPARIA",
  trade_date: "2026-12-04",
  close: 14.73,
  change_1d: 0.7,
  return_1d: 0.049893,
  return_1m: -0.582956,
  change_since: "2026-12-01",
  return_1m_since: "2026-07-13",
  venue_spread_bps: null,
});

const tableOf = (rows: WatchlistRow[]): WatchlistRows => ({
  watchlist_id: 2,
  name: "Core",
  is_default: false,
  published_day: "2026-12-04",
  previous_day: "2026-12-03",
  triggered: 0,
  sources: [],
  rows,
});

function triggerOf(row: HTMLElement, figure: string): HTMLElement {
  const trigger = within(row)
    .getByText(figure)
    .closest<HTMLElement>("[tabindex='0']");
  if (!trigger) {
    throw new Error(`no tooltip on ${figure}`);
  }
  return trigger;
}

test("a change measured from an earlier session names it under the figure and in its tooltip", async () => {
  render(<WatchlistTable data={tableOf([BASE, TAPARIA])} />);
  const [, current, skipped] = screen.getAllByRole("row");

  fireEvent.focus(triggerOf(skipped, "+0.70"));

  expect(within(current).queryByText(/^since /)).toBeNull();
  expect(current.querySelector(".border-dotted")).toBeNull();
  expect(within(skipped).getByText("since 1 Dec")).toBeDefined();
  expect(triggerOf(skipped, "+4.99%")).toBeDefined();
  expect((await screen.findByRole("tooltip")).textContent).toBe(
    "Against 1 Dec 2026, its last session before 4 Dec 2026",
  );
});

test("a 1M return starting before the venue's 21st session back is underlined and names its start", async () => {
  render(<WatchlistTable data={tableOf([TAPARIA])} />);
  const [, row] = screen.getAllByRole("row");
  const month = triggerOf(row, "−58.30%");

  fireEvent.focus(month);

  expect(month.className).toContain("border-dotted");
  expect((await screen.findByRole("tooltip")).textContent).toBe(
    "Since 13 Jul 2026, 21 sessions traded",
  );
});
