import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { ListSelect } from "@/app/(app)/watchlist/ListSelect";
import { VenueChip } from "@/app/(app)/watchlist/VenueChip";
import {
  emptyListTitle,
  formatAlertRule,
  pausedReasonText,
  resolveWatchlist,
  watchlistFooterSummary,
  watchlistHref,
  type Watchlist,
  type WatchlistAlert,
} from "@/lib/watchlist";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.stubGlobal(
  "ResizeObserver",
  class {
    observe(): void {}
    unobserve(): void {}
    disconnect(): void {}
  },
);

beforeEach(() => push.mockReset());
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

const LISTS: Watchlist[] = [
  {
    id: 1,
    name: "Watchlist",
    is_default: true,
    created_at: "2025-12-01T00:00:00Z",
    updated_at: "2025-12-01T00:00:00Z",
    entries: [],
  },
  {
    id: 2,
    name: "Core",
    is_default: false,
    created_at: "2025-12-02T00:00:00Z",
    updated_at: "2025-12-02T00:00:00Z",
    entries: [],
  },
];

test("formats all alert rules, paused reasons, and footer summary", () => {
  const cases: readonly [WatchlistAlert["rule"], number, string][] = [
    ["move_beyond", 0.02, "Move beyond ±2.00%"],
    ["close_above", 1560, "Close above ₹1,560.00"],
    ["close_below", 350, "Close below ₹350.00"],
    ["delivery_above", 70, "Delivery above 70.0%"],
    ["delivery_below", 50, "Delivery below 50.0%"],
    ["spread_above", 50, "Spread above 50 bps"],
  ];
  for (const [rule, threshold, expected] of cases) {
    expect(formatAlertRule(alertOf(rule, threshold))).toBe(expected);
  }
  expect(pausedReasonText("not_traded")).toBe("No trade on the newest session");
  expect(pausedReasonText("capital_action")).toBe(
    "A capital action changed the price scale after this alert was set",
  );
  expect(pausedReasonText(null)).toBe("Alert paused");
  expect(watchlistFooterSummary(1, 1)).toBe(
    "1 instrument. 1 alert triggered. Alerts evaluate on the close of each session the venue publishes.",
  );
  expect(watchlistFooterSummary(6, 0)).toBe(
    "6 instruments. 0 alerts triggered. Alerts evaluate on the close of each session the venue publishes.",
  );
});

test("resolves the selected watchlist from query and builds addresses and empty titles", () => {
  expect(resolveWatchlist(LISTS, {})?.id).toBe(1);
  expect(resolveWatchlist(LISTS, { list: "2" })?.id).toBe(2);
  expect(resolveWatchlist(LISTS, { list: "999" })?.id).toBe(1);
  expect(resolveWatchlist([], {})).toBeNull();
  expect(watchlistHref(LISTS[0])).toBe("/watchlist");
  expect(watchlistHref(LISTS[1])).toBe("/watchlist?list=2");
  expect(emptyListTitle("Watchlist")).toBe("No instruments in the watchlist");
  expect(emptyListTitle("Core")).toBe("No instruments in the Core list");
});

test("renders dual-listed primary, dual-listed secondary, single-listed, and closed venues", () => {
  const { rerender } = render(
    <VenueChip venue="NSE" venues={["BSE", "NSE"]} primaryVenue="NSE" />,
  );
  expect(screen.getByText("NSE")).toBeDefined();
  expect(screen.getByLabelText("Primary venue")).toBeDefined();
  expect(screen.queryByText("only")).toBeNull();

  rerender(
    <VenueChip venue="BSE" venues={["BSE", "NSE"]} primaryVenue="NSE" />,
  );
  expect(screen.getByText("BSE")).toBeDefined();
  expect(screen.queryByLabelText("Primary venue")).toBeNull();

  rerender(<VenueChip venue="BSE" venues={["BSE"]} primaryVenue="BSE" />);
  expect(screen.getByText("only")).toBeDefined();
  expect(screen.queryByLabelText("Primary venue")).toBeNull();

  rerender(<VenueChip venue="NSE" venues={[]} primaryVenue="NSE" />);
  expect(screen.getByText("NSE")).toBeDefined();
  expect(screen.queryByText("only")).toBeNull();
  expect(screen.queryByLabelText("Primary venue")).toBeNull();
});

test("switches lists through the URL when a person chooses another watchlist", () => {
  render(<ListSelect watchlists={LISTS} selected={LISTS[0]} />);

  fireEvent.keyDown(screen.getByRole("button", { name: "List Watchlist" }), {
    key: "Enter",
  });
  fireEvent.click(screen.getByRole("menuitemradio", { name: "Core" }));

  expect(push).toHaveBeenCalledWith("/watchlist?list=2");
});
