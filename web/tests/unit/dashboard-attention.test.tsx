import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import { AttentionCard } from "@/app/(app)/(dashboard)/AttentionCard";
import type { components } from "@/lib/api";

type Attention = components["schemas"]["AttentionResponse"];
type Alert = Attention["alerts"][number];

const QUIET: Attention = {
  published_day: "2026-11-20",
  alerts: [],
  incomplete_sessions: [],
  divergences: [],
  superseded: [],
  unhandled_actions: [],
};
const ALERT: Alert = {
  entry_id: 7,
  watchlist_id: 3,
  isin: "INE002A01018",
  display_name: "Reliance Industries Ltd",
  venue: "NSE",
  rule: "move_beyond",
  threshold: 0.02,
  trade_date: "2026-11-20",
  figure: 0.0294,
};
const EVERY_KIND: Attention = {
  ...QUIET,
  alerts: [ALERT],
  incomplete_sessions: [
    {
      venue: "NSE",
      trade_date: "2026-11-20",
      divergent_instruments: 1,
      detail: null,
    },
  ],
  divergences: [
    { isin: "INE117A01022", display_name: null, venue_spread_bps: 551.2 },
  ],
  superseded: [
    {
      entry_id: 9,
      watchlist_id: 3,
      isin: "INE296A01024",
      display_name: "Bajaj Finance Ltd",
      superseded_by: "INE296A01032",
    },
  ],
  unhandled_actions: [
    {
      isin: "INE155A01022",
      display_name: "Tata Motors Ltd",
      ex_date: "2026-10-14",
      purpose: "Demerger",
    },
  ],
};

afterEach(cleanup);

function items() {
  return screen.getAllByRole("listitem").map((item) => ({
    text: item.querySelector("p")?.textContent,
    open:
      within(item)
        .queryByRole("link", { name: "Open" })
        ?.getAttribute("href") ?? null,
  }));
}

test("every kind the feed sends shows in its order, each opening where it is resolved", () => {
  render(<AttentionCard attention={EVERY_KIND} isAdmin />);

  expect(screen.getByText("5")).toBeDefined();
  expect(items()).toEqual([
    {
      text: "Reliance Industries Ltd moved +2.94% on NSE, beyond the ±2.00% set on the watchlist.",
      open: "/watchlist?list=3",
    },
    {
      text: "NSE's session of 20 Nov 2026 failed its checks: the closes of 1 instrument diverge from BSE's.",
      open: "/data",
    },
    {
      text: "INE117A01022's closes on BSE and NSE were 551 bps apart, past the 500 bps the checks allow.",
      open: "/instrument/INE117A01022",
    },
    {
      text: "Bajaj Finance Ltd INE296A01024 was replaced by INE296A01032 at a change of face value. The list follows the old ISIN.",
      open: "/watchlist?list=3",
    },
    {
      text: "Tata Motors Ltd: Demerger, ex-date 14 Oct 2026. No factor adjusts its prices, so a return across it reads the move as traded.",
      open: "/instrument/INE155A01022",
    },
  ]);
  expect(screen.getByText("INE117A01022").className).toContain("font-mono");
});

test("a triggered alert's sentence names its rule's figure, threshold and venue", () => {
  const alerts: Alert[] = [
    { ...ALERT, entry_id: 1, rule: "close_above", threshold: 840, figure: 846 },
    {
      ...ALERT,
      entry_id: 2,
      rule: "delivery_below",
      venue: "BSE",
      threshold: 30,
      figure: 21.43,
    },
    {
      ...ALERT,
      entry_id: 3,
      rule: "spread_above",
      threshold: 100,
      figure: 551,
    },
  ];
  render(<AttentionCard attention={{ ...QUIET, alerts }} isAdmin={false} />);

  expect(items().map((item) => item.text)).toEqual([
    "Reliance Industries Ltd closed at ₹846.00 on NSE, above the ₹840.00 set on the watchlist.",
    "Reliance Industries Ltd's delivery on BSE was 21.4% of the volume, below the 30.0% set on the watchlist.",
    "Reliance Industries Ltd's closes on BSE and NSE were 551 bps apart, above the 100 bps set on the watchlist.",
  ]);
});

test("a member's incomplete session opens nothing, and a short day reads its checks' reason", () => {
  const session = {
    venue: "BSE",
    trade_date: "2026-11-20",
    divergent_instruments: 0,
  };
  render(
    <AttentionCard
      attention={{
        ...QUIET,
        incomplete_sessions: [
          {
            ...session,
            detail: "only 2100 bars, below the 4165 a full file carries",
          },
        ],
      }}
      isAdmin={false}
    />,
  );

  expect(items()).toEqual([
    {
      text: "BSE's session of 20 Nov 2026 failed its checks: only 2100 bars, below the 4165 a full file carries.",
      open: null,
    },
  ]);
  expect(screen.getByText("BSE partial")).toBeDefined();
});

test("nothing to show reads as one line for the day, or no figures before the first publish", () => {
  render(<AttentionCard attention={QUIET} isAdmin />);
  expect(
    screen.getByText(
      "No alert triggered, no incomplete day and no data flagged on 20 Nov 2026.",
    ),
  ).toBeDefined();
  expect(screen.queryByRole("list")).toBeNull();

  cleanup();
  render(
    <AttentionCard attention={{ ...QUIET, published_day: null }} isAdmin />,
  );
  expect(screen.getByText("No figures yet.")).toBeDefined();
});
