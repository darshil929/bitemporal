import Link from "next/link";

import { AddInstrumentPopover } from "@/app/(app)/watchlist/AddInstrumentPopover";
import {
  CloseCell,
  InstrumentSummary,
  SinceBelow,
  StatusCell,
} from "@/app/(app)/watchlist/WatchlistTable";
import { EmptyState } from "@/components/layout/EmptyState";
import { Card } from "@/components/tables/Card";
import { DataTable, type DataTableColumn } from "@/components/tables/DataTable";
import { DeltaCell } from "@/components/values/DeltaCell";
import { formatCount, formatDate } from "@/lib/format";
import {
  DEFAULT_LIST_NAME,
  formatAlertRule,
  type Watchlist,
  watchlistHref,
  type WatchlistRow,
  type WatchlistRows,
} from "@/lib/watchlist";

// The rows the card shows before Open watchlist; the caption counts the whole list.
const SHOWN_ROWS = 10;

const COLUMNS: readonly DataTableColumn<WatchlistRow>[] = [
  {
    key: "instrument",
    header: "Instrument",
    cell: (row) => <InstrumentSummary row={row} />,
  },
  {
    key: "venue",
    header: "Venue",
    width: "92px",
    cell: (row) => (
      <span className="font-mono text-header font-normal text-text-muted">
        {row.venue}
      </span>
    ),
  },
  {
    key: "close",
    header: "Close",
    width: "136px",
    align: "end",
    cell: (row) => <CloseCell row={row} />,
  },
  {
    key: "ret1d",
    header: "1D",
    width: "84px",
    align: "end",
    cell: (row) => (
      <SinceBelow row={row}>
        <DeltaCell
          value={row.return_1d}
          kind="return"
          nullReason="No previous session for a 1D return"
        />
      </SinceBelow>
    ),
  },
  {
    key: "rule",
    header: "Alert",
    cell: (row) => (
      <span
        className={
          row.alert
            ? "text-header font-normal text-text-muted"
            : "text-header font-normal text-text-subtle"
        }
      >
        {row.alert ? formatAlertRule(row.alert) : "No alert"}
      </span>
    ),
  },
  {
    key: "status",
    header: "Status",
    width: "112px",
    cell: (row) => <StatusCell row={row} />,
  },
];

function caption(name: string, data: WatchlistRows): string {
  const count = data.rows.length;
  const held = `${name}, ${formatCount(count)} ${count === 1 ? "instrument" : "instruments"}.`;
  return data.previous_day
    ? `${held} Changes against ${formatDate(data.previous_day)}.`
    : held;
}

type WatchlistCardProps = Readonly<{
  /** The person's default list, absent before they keep one. */
  list: Watchlist | null;
  rows: WatchlistRows | null;
}>;

// The default list, compact: its first entries with each one's 1D and alert, the rest a click away.
export function WatchlistCard({ list, rows }: WatchlistCardProps) {
  const name = list?.name ?? DEFAULT_LIST_NAME;
  if (!list || !rows || rows.rows.length === 0) {
    return (
      <Card title="Watchlist" caption={name}>
        <EmptyState
          title="No instruments in the watchlist"
          text="Instruments added here get a daily change against the previous trading day and an optional alert."
          action={
            <AddInstrumentPopover
              watchlistId={list?.id ?? null}
              listedIsins={[]}
            />
          }
        />
      </Card>
    );
  }
  return (
    <Card
      title="Watchlist"
      caption={caption(name, rows)}
      aside={
        <Link
          href={watchlistHref(list)}
          prefetch={false}
          className="text-cell text-accent"
        >
          Open watchlist
        </Link>
      }
    >
      <DataTable
        caption={`${name} entries`}
        columns={COLUMNS}
        rows={rows.rows.slice(0, SHOWN_ROWS)}
        rowKey={(row) => String(row.entry_id)}
      />
    </Card>
  );
}
