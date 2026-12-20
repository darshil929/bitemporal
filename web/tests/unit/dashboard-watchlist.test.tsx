import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { WatchlistCard } from "@/app/(app)/(dashboard)/WatchlistCard";
import type { Watchlist, WatchlistRow, WatchlistRows } from "@/lib/watchlist";

vi.mock("@/app/(app)/watchlist/AddInstrumentPopover", () => ({
  AddInstrumentPopover: ({ watchlistId }: { watchlistId: number | null }) => (
    <div data-testid="add-popover">{String(watchlistId)}</div>
  ),
}));

const CORE = {
  id: 2,
  name: "Core",
  is_default: false,
} as Watchlist;

function row(entry_id: number, display_name: string): WatchlistRow {
  return {
    entry_id,
    isin: `INE00000${entry_id}`,
    display_name,
    local_symbol: display_name.toUpperCase(),
    superseded_by: null,
    venue: "BSE",
    venues: ["BSE", "NSE"],
    close: 862.1,
    is_stale: false,
    trade_date: "2026-12-04",
    return_1d: 0.0116,
    change_since: null,
    alert: null,
    verdict: null,
  } as unknown as WatchlistRow;
}

const ROWS: WatchlistRows = {
  watchlist_id: 2,
  name: "Core",
  is_default: false,
  published_day: "2026-12-04",
  previous_day: "2026-12-03",
  triggered: 0,
  sources: [],
  rows: Array.from({ length: 12 }, (_, at) => row(at + 1, `Company ${at + 1}`)),
};

afterEach(cleanup);

test("the card shows the list's first ten entries, counts them all and opens the list", () => {
  const rows = [...ROWS.rows];
  rows[0] = {
    ...rows[0],
    change_since: "2026-12-01",
    alert: { rule: "move_beyond", threshold: 0.02 },
  } as WatchlistRow;
  render(<WatchlistCard list={CORE} rows={{ ...ROWS, rows }} />);

  expect(
    screen.getByText("Core, 12 instruments. Changes against 3 Dec 2026."),
  ).toBeDefined();
  expect(screen.getAllByRole("row")).toHaveLength(11);
  expect(screen.queryByText("Company 11")).toBeNull();
  expect(
    screen.getByRole("link", { name: "Open watchlist" }).getAttribute("href"),
  ).toBe("/watchlist?list=2");
  const rowOf = (name: string) =>
    screen.getByRole("link", { name }).closest("tr") as HTMLElement;
  const first = rowOf("Company 1");
  expect(within(first).getByText("+1.16%")).toBeDefined();
  expect(within(first).getByText("since 1 Dec")).toBeDefined();
  expect(within(first).getByText("Move beyond ±2.00%")).toBeDefined();
  expect(within(rowOf("Company 2")).getByText("No alert")).toBeDefined();
});

test("an empty list, or none kept yet, offers to add an instrument", () => {
  render(<WatchlistCard list={CORE} rows={{ ...ROWS, rows: [] }} />);
  expect(screen.getByText("No instruments in the watchlist")).toBeDefined();
  expect(
    screen.getByText(
      "Instruments added here get a daily change against the previous trading day and an optional alert.",
    ),
  ).toBeDefined();
  expect(screen.getByText("Core")).toBeDefined();
  expect(screen.getByTestId("add-popover").textContent).toBe("2");

  cleanup();
  render(<WatchlistCard list={null} rows={null} />);
  expect(screen.getByText("Watchlist", { selector: "p" })).toBeDefined();
  expect(screen.getByTestId("add-popover").textContent).toBe("null");
});
