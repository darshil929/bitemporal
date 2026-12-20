import Link from "next/link";
import type { ReactElement } from "react";

import { Tooltip } from "@/components/layout/Tooltip";
import { AlertStatus } from "@/components/status/AlertStatus";
import { NoteChip } from "@/components/status/NoteChip";
import { ProvenanceChip } from "@/components/status/ProvenanceChip";
import { DataTable, type DataTableColumn } from "@/components/tables/DataTable";
import { Sparkline } from "@/components/tables/Sparkline";
import { BpsCell } from "@/components/values/BpsCell";
import { DeltaCell } from "@/components/values/DeltaCell";
import { InstrumentCell } from "@/components/values/InstrumentCell";
import { NullValue } from "@/components/values/NullValue";
import { PriceCell } from "@/components/values/PriceCell";
import { StaleValue } from "@/components/values/StaleValue";
import { formatDeliveryShare, formatShortDate } from "@/lib/format";
import {
  changeSinceNote,
  monthSinceNote,
  pausedReasonText,
  watchlistFooterSummary,
  type WatchlistRow,
  type WatchlistRows,
} from "@/lib/watchlist";

import { AlertCell } from "./AlertCell";
import { EntryMenu } from "./EntryMenu";
import { VenueChip } from "./VenueChip";

import { cn } from "cn";

export function InstrumentSummary({ row }: Readonly<{ row: WatchlistRow }>) {
  return (
    <div className="flex min-w-0 items-center gap-2">
      <InstrumentCell
        displayName={row.display_name ?? row.isin}
        symbol={row.local_symbol ?? row.isin}
        isin={row.isin}
        showIsin={Boolean(row.superseded_by && row.local_symbol)}
      />
      {row.superseded_by ? (
        <>
          <NoteChip>Superseded</NoteChip>
          <Link
            href={`/instrument/${row.superseded_by}`}
            prefetch={false}
            aria-label={`Open successor ${row.superseded_by}`}
            className="shrink-0 text-caption whitespace-nowrap text-accent hover:underline"
          >
            Successor
          </Link>
        </>
      ) : null}
    </div>
  );
}

export function CloseCell({ row }: Readonly<{ row: WatchlistRow }>) {
  if (row.close !== null && row.is_stale && row.trade_date) {
    return <StaleValue value={row.close} isoDate={row.trade_date} />;
  }
  return (
    <PriceCell value={row.close} nullReason={`No close on ${row.venue}`} />
  );
}

// A figure measured from a session the header does not name, that session in its tooltip.
export function Measured({
  note,
  isUnderlined = false,
  children,
}: Readonly<{
  note: string | null;
  isUnderlined?: boolean;
  children: ReactElement;
}>) {
  if (!note) {
    return children;
  }
  return (
    <Tooltip text={note}>
      <span
        tabIndex={0}
        className={cn(
          "inline-flex",
          isUnderlined && "border-b border-dotted border-text-subtle pb-px",
        )}
      >
        {children}
      </span>
    </Tooltip>
  );
}

export function changeNote(row: WatchlistRow): string | null {
  return row.change_since && row.trade_date
    ? changeSinceNote(row.change_since, row.trade_date)
    : null;
}

// A figure with the session it is measured from under it, where that is not the venue's previous
// session.
export function SinceBelow({
  row,
  children,
}: Readonly<{ row: WatchlistRow; children: ReactElement }>) {
  if (!row.change_since) {
    return children;
  }
  return (
    <Measured note={changeNote(row)}>
      <span className="inline-flex flex-col items-end gap-px leading-[1.2]">
        {children}
        <span className="text-caption whitespace-nowrap text-text-muted">
          since {formatShortDate(row.change_since)}
        </span>
      </span>
    </Measured>
  );
}

function ChangeCell({ row }: Readonly<{ row: WatchlistRow }>) {
  return (
    <SinceBelow row={row}>
      <DeltaCell
        value={row.change_1d}
        kind="change"
        nullReason="No previous session to measure a change against"
      />
    </SinceBelow>
  );
}

export function StatusCell({ row }: Readonly<{ row: WatchlistRow }>) {
  if (!row.alert) {
    return null;
  }
  if (!row.verdict) {
    return (
      <span className="text-caption text-text-subtle">Not yet judged</span>
    );
  }
  if (row.verdict.status === "paused") {
    return (
      <Tooltip text={pausedReasonText(row.verdict.paused_reason)}>
        <span tabIndex={0} className="inline-flex">
          <AlertStatus status="paused" />
        </span>
      </Tooltip>
    );
  }
  return <AlertStatus status={row.verdict.status} />;
}

const COLUMNS: readonly DataTableColumn<WatchlistRow>[] = [
  {
    key: "instrument",
    header: "Instrument",
    width: "21%",
    cell: (row) => <InstrumentSummary row={row} />,
  },
  {
    key: "venue",
    header: "Venue",
    width: "92px",
    cell: (row) => (
      <VenueChip
        entryId={row.entry_id}
        venue={row.venue}
        venues={row.venues}
        primaryVenue={row.primary_venue}
      />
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
    key: "change",
    header: "Change",
    width: "84px",
    align: "end",
    cell: (row) => <ChangeCell row={row} />,
  },
  {
    key: "ret1d",
    header: "1D",
    width: "80px",
    align: "end",
    cell: (row) => (
      <Measured note={changeNote(row)}>
        <DeltaCell
          value={row.return_1d}
          kind="return"
          nullReason="No previous session for a 1D return"
        />
      </Measured>
    ),
  },
  {
    key: "ret1m",
    header: "1M",
    width: "80px",
    align: "end",
    cell: (row) => (
      <Measured
        note={row.return_1m_since ? monthSinceNote(row.return_1m_since) : null}
        isUnderlined
      >
        <DeltaCell
          value={row.return_1m}
          kind="return"
          nullReason="Fewer than 22 sessions for a 1M return"
        />
      </Measured>
    ),
  },
  {
    key: "trend",
    header: "1M trend",
    width: "120px",
    cell: (row) => (row.trend_1m ? <Sparkline closes={row.trend_1m} /> : null),
  },
  {
    key: "delivery",
    header: "Delivery",
    width: "84px",
    align: "end",
    cell: (row) =>
      row.delivery_pct_1d === null ? (
        <NullValue reason={`No delivery figure on ${row.venue}`} />
      ) : (
        formatDeliveryShare(row.delivery_pct_1d).text
      ),
  },
  {
    key: "spread",
    header: "Spread",
    width: "80px",
    align: "end",
    cell: (row) => (
      <BpsCell
        value={row.venue_spread_bps}
        isDiverging={Boolean(row.is_diverging)}
        nullReason={
          row.venues.length <= 1
            ? "Listed on one venue only"
            : "Not traded on both venues on this session"
        }
      />
    ),
  },
  {
    key: "rule",
    header: "Alert",
    cell: (row) => <AlertCell row={row} />,
  },
  {
    key: "status",
    header: "Status",
    width: "112px",
    cell: (row) => <StatusCell row={row} />,
  },
  {
    key: "menu",
    header: "",
    width: "40px",
    align: "end",
    cell: (row) => (
      <EntryMenu
        entryId={row.entry_id}
        isin={row.isin}
        displayName={row.display_name ?? row.isin}
        canChangeVenue={row.venues.length > 1}
      />
    ),
  },
];

// The twelve-column watchlist table with entry figures, sparkline, alert verdict, and sources.
export function WatchlistTable({ data }: Readonly<{ data: WatchlistRows }>) {
  return (
    <DataTable
      caption="Watchlist entries"
      columns={COLUMNS}
      rows={data.rows}
      rowKey={(row) => String(row.entry_id)}
      rowHeight={48}
      footer={
        <>
          <span>
            {watchlistFooterSummary(data.rows.length, data.triggered)}
          </span>
          {data.published_day ? (
            <ProvenanceChip
              sources={data.sources}
              isoDate={data.published_day}
            />
          ) : null}
        </>
      }
    />
  );
}
