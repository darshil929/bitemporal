import type { ReactNode } from "react";

import { DataTable, type DataTableColumn } from "@/components/tables/DataTable";
import { BpsCell } from "@/components/values/BpsCell";
import { CompactValue } from "@/components/values/CompactValue";
import { NullValue } from "@/components/values/NullValue";
import type { components } from "@/lib/api";
import { formatCount, formatDate, formatPrice } from "@/lib/format";
import type { Indicator } from "@/lib/indicators";

import { overlayLines } from "./overlay-lines";

type PriceDay = components["schemas"]["PriceDayResponse"];
type PriceHistory = components["schemas"]["PriceHistoryResponse"];

const ROW_HEIGHT = 32;
// The rows shown before the table scrolls beneath its header.
const ROWS_IN_VIEW = 14;
const PRICES = [
  ["open", "Open"],
  ["high", "High"],
  ["low", "Low"],
  ["close", "Close"],
] as const;

function price(value: number | null, nullReason: string): ReactNode {
  return value === null ? (
    <NullValue reason={nullReason} />
  ) : (
    formatPrice(value).text
  );
}

function columnsOf(
  history: PriceHistory,
  indicators: readonly Indicator[],
): DataTableColumn<PriceDay>[] {
  const other = history.venue === "NSE" ? "BSE" : "NSE";
  const venues: DataTableColumn<PriceDay>[] = [
    {
      key: "other_close",
      header: `${other} close`,
      align: "end",
      cell: (day) => price(day.other_venue_close, `No trade at ${other}`),
    },
    {
      key: "spread",
      header: "Spread",
      width: "88px",
      align: "end",
      cell: (day) => (
        <BpsCell
          value={day.venue_spread_bps}
          isDiverging={day.is_diverging === true}
          nullReason="No spread for this day"
        />
      ),
    },
  ];
  return [
    {
      key: "date",
      header: "Date",
      width: "112px",
      cell: (day) => formatDate(day.trade_date),
    },
    ...PRICES.map(([field, header]): DataTableColumn<PriceDay> => ({
      key: field,
      header,
      align: "end",
      cell: (day) => price(day[field], "No price for this day"),
    })),
    {
      key: "volume",
      header: "Volume",
      align: "end",
      cell: (day) => (
        <CompactValue
          value={day.volume}
          kind="volume"
          nullReason="No shares traded"
        />
      ),
    },
    {
      key: "delivered",
      header: "Delivered",
      align: "end",
      cell: (day) => (
        <CompactValue
          value={day.delivery_quantity}
          kind="volume"
          nullReason="No delivery figure"
        />
      ),
    },
    ...(history.venue_spread_median_bps === null ? [] : venues),
    ...overlayLines(indicators).map((line): DataTableColumn<PriceDay> => ({
      key: line.field,
      header: line.label,
      align: "end",
      cell: (day) => price(day[line.field], "No figure for this day"),
    })),
  ];
}

type PriceTableProps = Readonly<{
  history: PriceHistory;
  indicators: readonly Indicator[];
  /** The choice between the chart and this table. */
  viewSwitch: ReactNode;
}>;

// The values the price chart draws, a row a day, newest first.
export function PriceTable({
  history,
  indicators,
  viewSwitch,
}: PriceTableProps) {
  const isDualListed = history.venue_spread_median_bps !== null;
  const venues = isDualListed
    ? " the other venue's close and the day's spread, and"
    : " and";
  return (
    <section className="flex flex-col gap-3 rounded-sm border border-border bg-surface-raised p-card">
      <div className="flex flex-wrap items-center gap-4">
        <h2 className="text-heading text-text">Price</h2>
        <div className="ml-auto">{viewSwitch}</div>
      </div>
      <p className="text-header font-normal text-text-subtle">
        {`The values the chart draws, newest first: prices and volumes adjusted for splits and bonuses,${venues} a column for each indicator shown.`}
      </p>
      <DataTable
        caption={`${history.venue} prices by day, newest first`}
        columns={columnsOf(history, indicators)}
        rows={[...history.days].reverse()}
        rowKey={(day) => day.trade_date}
        rowHeight={ROW_HEIGHT}
        maxHeight={ROW_HEIGHT * (ROWS_IN_VIEW + 1)}
      />
      <p className="text-header font-normal text-text-subtle">
        {formatCount(history.days.length)} days
      </p>
    </section>
  );
}
