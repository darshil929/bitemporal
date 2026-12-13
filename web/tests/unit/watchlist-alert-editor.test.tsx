import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { AlertEditor } from "@/app/(app)/watchlist/AlertEditor";
import {
  alertHelp,
  parseThreshold,
  thresholdText,
  type WatchlistAlert,
  type WatchlistRow,
} from "@/lib/watchlist";

const { refresh, put, remove } = vi.hoisted(() => ({
  refresh: vi.fn(),
  put: vi.fn(),
  remove: vi.fn(),
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));
vi.mock("@/lib/api-client", () => ({
  apiClient: { PUT: put, DELETE: remove },
}));
vi.stubGlobal(
  "ResizeObserver",
  class {
    observe(): void {}
    unobserve(): void {}
    disconnect(): void {}
  },
);

beforeEach(() => vi.clearAllMocks());
afterEach(cleanup);

const alertOf = (
  rule: WatchlistAlert["rule"],
  threshold: number,
): WatchlistAlert => ({ id: 4, rule, threshold, created_at: "2025-12-30" });

// HDFC Bank on NSE, 31 Dec 2025.
const HDFC = {
  entry_id: 7,
  isin: "INE040A01034",
  venue: "NSE",
  display_name: "HDFC BANK LTD",
  is_stale: false,
  close: 991.2,
  return_1d: 0.0003,
  delivery_pct_1d: 64.2,
  venue_spread_bps: 6,
  alert: null,
} as WatchlistRow;

const closed = vi.fn();

function edit(row: WatchlistRow) {
  render(
    <AlertEditor row={row} open onOpenChange={closed}>
      <span>No alert</span>
    </AlertEditor>,
  );
  return screen.getByRole("textbox", { name: "Threshold" }) as HTMLInputElement;
}

const save = () =>
  fireEvent.click(screen.getByRole("button", { name: "Save" }));

test("a new alert starts on Move beyond with today's move, and keeps a percent as a fraction", async () => {
  put.mockResolvedValue({ response: { ok: true } });
  const field = edit(HDFC);

  expect(screen.getByText("Alert for HDFC BANK LTD, NSE")).toBeDefined();
  expect(screen.getByRole("button", { name: "Move beyond" })).toBeDefined();
  expect(field.value).toBe("");
  expect(
    screen.getByText(
      "Evaluated on the NSE close of each session the venue publishes. Today's move is +0.03%.",
    ),
  ).toBeDefined();
  expect(screen.queryByRole("button", { name: "Remove alert" })).toBeNull();

  save();
  expect(screen.getByRole("alert").textContent).toBe("Enter a number above 0");
  fireEvent.change(field, { target: { value: "2" } });
  save();

  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  expect(put).toHaveBeenCalledWith("/watchlists/entries/{entry_id}/alert", {
    params: { path: { entry_id: 7 } },
    body: { rule: "move_beyond", threshold: 0.02 },
  });
  expect(closed).toHaveBeenCalledWith(false);
});

test("an alert set shows its rule and threshold, refuses a delivery of 100%, and is removed", async () => {
  put.mockResolvedValue({ response: { ok: false } });
  remove.mockResolvedValue({ response: { ok: true } });
  const field = edit({ ...HDFC, alert: alertOf("delivery_above", 70) });

  expect(screen.getByRole("button", { name: "Delivery above" })).toBeDefined();
  expect(field.value).toBe("70");
  fireEvent.change(field, { target: { value: "100" } });
  save();
  expect(screen.getByRole("alert").textContent).toBe(
    "A delivery threshold is below 100%",
  );
  fireEvent.change(field, { target: { value: "75" } });
  save();
  expect((await screen.findByRole("alert")).textContent).toBe(
    "The alert could not be saved. Try again.",
  );

  fireEvent.click(screen.getByRole("button", { name: "Remove alert" }));
  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  expect(remove).toHaveBeenCalledWith("/watchlists/entries/{entry_id}/alert", {
    params: { path: { entry_id: 7 } },
  });
});

test("each rule's threshold and today's figure read in its own unit", () => {
  expect(thresholdText(alertOf("move_beyond", 0.02))).toBe("2.00");
  expect(thresholdText(alertOf("close_above", 1560))).toBe("1560.00");
  expect(parseThreshold("close_below", "1,560.5")).toEqual({
    threshold: 1560.5,
  });
  expect(alertHelp("close_above", HDFC)).toMatch(/Today's close is ₹991.20\.$/);
  expect(alertHelp("delivery_below", HDFC)).toMatch(
    /Today's delivery is 64.2%\.$/,
  );
  expect(alertHelp("spread_above", HDFC)).toMatch(/Today's spread is 6 bps\.$/);
  expect(alertHelp("spread_above", { ...HDFC, is_stale: true })).toBe(
    "Evaluated on the NSE close of each session the venue publishes.",
  );
  expect(alertHelp("move_beyond", { ...HDFC, return_1d: null })).toBe(
    "Evaluated on the NSE close of each session the venue publishes.",
  );
});

test("a move measured from a session before the venue's previous one names it", () => {
  const skipped = { ...HDFC, trade_date: "2026-12-04", return_1d: 0.049893 };

  expect(
    alertHelp("move_beyond", { ...skipped, change_since: "2026-12-01" }),
  ).toMatch(/ The move since 1 Dec is \+4\.99%\.$/);
  expect(
    alertHelp("move_beyond", { ...skipped, change_since: "2025-12-30" }),
  ).toMatch(/ The move since 30 Dec 2025 is \+4\.99%\.$/);
  expect(
    alertHelp("close_above", { ...skipped, change_since: "2026-12-01" }),
  ).toMatch(/ Today's close is ₹991\.20\.$/);
});
