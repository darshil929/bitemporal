import { cleanup, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, test, vi } from "vitest";

import { AttentionCard } from "@/app/(app)/(dashboard)/AttentionCard";
import { WatchlistCard } from "@/app/(app)/(dashboard)/WatchlistCard";
import { CorporateActionsCard } from "@/app/(app)/instrument/[isin]/CorporateActionsCard";
import { InstrumentHeader } from "@/app/(app)/instrument/[isin]/InstrumentHeader";
import { InstrumentSummary } from "@/app/(app)/watchlist/WatchlistTable";
import { SegmentedControl } from "@/components/controls/SegmentedControl";
import { ShellNavigation } from "@/components/layout/ShellNavigation";
import { InstrumentCell } from "@/components/values/InstrumentCell";
import type { components } from "@/lib/api";
import type { Instrument } from "@/lib/instrument-page";
import type { Watchlist, WatchlistRow, WatchlistRows } from "@/lib/watchlist";

vi.mock("next/link", () => ({
  default: ({
    href,
    prefetch,
    scroll: _scroll,
    children,
    ...rest
  }: {
    href: string;
    prefetch?: boolean | "auto" | null;
    scroll?: boolean;
    children?: ReactNode;
  }) => {
    void _scroll;
    return (
      <a href={href} data-prefetch={String(prefetch)} {...rest}>
        {children}
      </a>
    );
  },
}));

vi.mock("next/navigation", () => ({
  usePathname: () => "/",
}));

vi.mock("@/app/(app)/watchlist/AddInstrumentPopover", () => ({
  AddInstrumentPopover: () => null,
}));

afterEach(cleanup);

function expectPrefetchOff() {
  const links = screen.getAllByRole("link");
  expect(links.length).toBeGreaterThan(0);
  for (const link of links) {
    expect(link.getAttribute("data-prefetch")).toBe("false");
  }
}

test("navigation links to routes with a loading boundary do not prefetch", () => {
  render(
    <>
      <ShellNavigation />
      <InstrumentCell
        displayName="HDFC Bank Ltd"
        symbol="HDFCBANK"
        isin="INE040A01034"
      />
      <SegmentedControl
        label="Venue"
        segments={[
          { label: "NSE", href: "/instrument/INE040A01034?venue=NSE" },
          { label: "BSE", href: "/instrument/INE040A01034?venue=BSE" },
        ]}
      />
    </>,
  );

  expectPrefetchOff();
});

test("dashboard, watchlist and instrument links under loading boundaries do not prefetch", () => {
  const attention: components["schemas"]["AttentionResponse"] = {
    published_day: "2026-12-18",
    alerts: [
      {
        entry_id: 1,
        watchlist_id: 2,
        isin: "INE040A01034",
        display_name: "HDFC Bank Ltd",
        venue: "NSE",
        rule: "move_beyond",
        threshold: 0.02,
        trade_date: "2026-12-18",
        figure: 0.03,
      },
    ],
    incomplete_sessions: [],
    divergences: [],
    superseded: [],
    unhandled_actions: [],
  };
  const list = { id: 2, name: "Core", is_default: false } as Watchlist;
  const entry = {
    entry_id: 1,
    isin: "INE721A01013",
    display_name: "Shriram Finance Ltd",
    local_symbol: "SHRIRAMFIN",
    superseded_by: "INE721A01047",
    venue: "NSE",
    venues: ["NSE"],
    close: 600,
    is_stale: false,
    trade_date: "2026-12-18",
    return_1d: 0.01,
    change_since: null,
    alert: null,
    verdict: null,
  } as unknown as WatchlistRow;
  const rows: WatchlistRows = {
    watchlist_id: 2,
    name: "Core",
    is_default: false,
    published_day: "2026-12-18",
    previous_day: "2026-12-17",
    triggered: 0,
    sources: [],
    rows: [entry],
  };
  const instrument = {
    isin: "INE721A01013",
    display_name: "Shriram Finance Ltd",
    instrument_type: "equity",
    primary_venue: "NSE",
    venues: ["NSE"],
    superseded_by: "INE721A01047",
    listings: [],
  } as unknown as Instrument;
  const day = {
    venue: "NSE",
    trade_date: "2026-12-18",
    close: 600,
    change_1d: 6,
    return_1d: 0.01,
    change_since: null,
    is_stale: false,
    trading_days_behind: 0,
    is_day_complete: true,
  } as unknown as components["schemas"]["KeyFiguresResponse"];
  const actions = Array.from({ length: 12 }, (_, at) => ({
    ex_date: `2025-01-${String(at + 1).padStart(2, "0")}`,
    action_type: "dividend",
    qualifier: "interim",
    terms: "₹5.00",
    purpose: null,
    reported_by: "both",
    source_id: null,
    venues_differ: false,
    is_applied: false,
    is_reviewed: false,
    review_reason: null,
  })) as unknown as components["schemas"]["CorporateActionResponse"][];

  render(
    <>
      <AttentionCard attention={attention} isAdmin={false} />
      <WatchlistCard list={list} rows={rows} />
      <InstrumentSummary row={entry} />
      <InstrumentHeader instrument={instrument} day={day} />
      <CorporateActionsCard
        isin="INE721A01013"
        actions={actions}
        through="2026-12-18"
        view={{
          venue: "NSE",
          range: "6M",
          indicators: [],
          showsTable: false,
          showAllActions: false,
        }}
      />
    </>,
  );

  expectPrefetchOff();
});
