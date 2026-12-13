import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import { PriceTable } from "@/components/charts/PriceTable";
import type { components } from "@/lib/api";
import type { Indicator } from "@/lib/indicators";

afterEach(cleanup);

type PriceDay = components["schemas"]["PriceDayResponse"];

// HDFC Bank at NSE, its last two days of 2025.
const DAYS: PriceDay[] = [
  ["2025-12-30", 989.3, 993.5, 985.2, 990.9, null, null],
  ["2025-12-31", 991.0, 997.6, 987.6, 991.2, 7039046, 991.75],
].map(([trade_date, open, high, low, close, delivered, other]) => ({
  trade_date: String(trade_date),
  open: Number(open),
  high: Number(high),
  low: Number(low),
  close: Number(close),
  close_as_traded: Number(close),
  adjustment_factor: 1,
  volume: 10_963_454,
  delivery_quantity: delivered === null ? null : Number(delivered),
  other_venue_close: other === null ? null : Number(other),
  venue_spread_bps: other === null ? null : 5.5,
  is_diverging: other === null ? null : false,
  sma_20: null,
  sma_50: 1002.4,
  sma_200: null,
  ema_20: null,
  ema_50: null,
  bollinger_20_upper: 1010.1,
  bollinger_20_lower: 978.3,
}));

function drawTable(
  spreadMedian: number | null,
  indicators: readonly Indicator[],
) {
  render(
    <PriceTable
      history={{
        isin: "INE040A01034",
        venue: "NSE",
        range: "6M",
        first_day: "2025-12-30",
        last_day: "2025-12-31",
        days: DAYS,
        venue_spread_median_bps: spreadMedian,
      }}
      indicators={indicators}
      viewSwitch={<span>Chart Table</span>}
    />,
  );
  return screen.getByRole("table", { name: "NSE prices by day, newest first" });
}

test("the table carries the chart's values newest first, the other venue's close and spread, and a column per indicator", () => {
  const table = drawTable(5.5, ["sma_50", "bollinger_20"]);

  const [header, newest, older] = within(table).getAllByRole("row");
  expect(
    within(header)
      .getAllByRole("columnheader")
      .map((cell) => cell.textContent),
  ).toEqual([
    "Date",
    "Open",
    "High",
    "Low",
    "Close",
    "Volume",
    "Delivered",
    "BSE close",
    "Spread",
    "SMA 50",
    "BB upper",
    "BB lower",
  ]);
  expect(newest.textContent).toContain("31 Dec 2025991.00997.60987.60991.20");
  expect(within(newest).getByText("991.75")).toBeDefined();
  expect(within(older).getByLabelText("No delivery figure")).toBeDefined();
  expect(within(older).getByLabelText("No trade at BSE")).toBeDefined();
  expect(table.parentElement?.style.maxHeight).toBe("480px");
  expect(
    screen.getByText(
      /the other venue's close and the day's spread, and a column/,
    ),
  ).toBeDefined();
  expect(screen.getByText("2 days")).toBeDefined();
});

test("a single-listed instrument's table has no other venue's close or spread", () => {
  const table = drawTable(null, []);

  const headers = within(within(table).getAllByRole("row")[0])
    .getAllByRole("columnheader")
    .map((cell) => cell.textContent);
  expect(headers).not.toContain("BSE close");
  expect(headers).not.toContain("Spread");
  expect(
    screen.getByText(
      "The values the chart draws, newest first: prices and volumes adjusted for splits and bonuses, and a column for each indicator shown.",
    ),
  ).toBeDefined();
});
