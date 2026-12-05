"use client";

import { Clock } from "lucide-react";

import { cn } from "cn";

import { Skeleton } from "@/components/layout/Skeleton";
import { StatusPill } from "@/components/status/StatusPill";
import { type DataTableColumn, DataTable } from "@/components/tables/DataTable";
import { apiQueries } from "@/lib/api-client";
import { formatCount, formatDayRange } from "@/lib/format";
import {
  aboutDuration,
  estimateNote,
  HISTORY_INTRO,
  type HistoryEstimate,
  OLDER_WAITING,
  windowName,
  windowRequests,
  windowSpan,
} from "@/lib/history-load";

type Row = Readonly<{
  window: HistoryEstimate["windows"][number];
  name: string;
  fixed: string | null;
}>;

const CARD =
  "flex flex-col gap-4 rounded-sm border border-border bg-surface-raised p-6";
const TITLE = "text-[20px] font-semibold tracking-[-0.01em] text-text";
const PROSE = "text-cell leading-normal text-text-muted";

const COLUMNS: readonly DataTableColumn<Row>[] = [
  {
    key: "window",
    header: "Window",
    width: "220px",
    cell: (row) => (
      <div className="flex flex-col gap-px">
        <span className="font-medium">{row.name}</span>
        <span className="text-header font-normal text-text-muted">
          {formatDayRange(row.window.first_day, row.window.last_day)}
        </span>
      </div>
    ),
  },
  {
    key: "days",
    header: "Days",
    width: "72px",
    align: "end",
    cell: (row) => formatCount(row.window.days),
  },
  {
    key: "files",
    header: "Days to request",
    cell: (row) => windowRequests(row.window),
  },
  {
    key: "requests",
    header: "Requests",
    width: "120px",
    align: "end",
    cell: (row) => (
      <span className="whitespace-nowrap">
        {aboutDuration(row.window.duration)}
      </span>
    ),
  },
  {
    key: "fixed",
    header: "Models, tests, features",
    width: "170px",
    align: "end",
    cell: (row) =>
      row.fixed ?? <span className="text-text-subtle">Not yet measured</span>,
  },
];

// The history load's two windows before anything starts: their days, the days each asks the daily
// files for, and how long the requests and the other steps take.
export function HistoryLoad() {
  const estimate = apiQueries.useQuery("get", "/data/bootstrap/estimate");
  const windows = estimate.data?.windows ?? [];
  const fixed = estimate.data?.fixed;
  const rows = windows.map((window, index) => ({
    window,
    name: windowName(index, windows.length),
    fixed: fixed ? aboutDuration(fixed.duration) : null,
  }));
  const older = windows.length > 1 ? windows[1] : null;
  return (
    <div className="flex flex-wrap items-start gap-gutter">
      <section className={cn(CARD, "w-[920px] max-w-full")}>
        <h1 className={TITLE}>Load the history</h1>
        <p className={PROSE}>{HISTORY_INTRO}</p>
        {estimate.data ? (
          <>
            <DataTable
              caption="The history load's windows"
              columns={COLUMNS}
              rows={rows}
              rowKey={(row) => row.name}
              rowHeight={48}
            />
            <p className="text-header leading-normal font-normal text-text-subtle">
              {estimateNote(estimate.data)}
            </p>
          </>
        ) : estimate.isError ? (
          <p className="text-cell text-flag">
            The estimate is unavailable. Try again.
          </p>
        ) : (
          <Skeleton className="h-40 w-full" />
        )}
      </section>
      {older ? (
        <section className={cn(CARD, "w-[448px] max-w-full")}>
          <h2 className={TITLE}>Older years</h2>
          <div className="flex items-center gap-2.5">
            <StatusPill icon={Clock}>Waiting</StatusPill>
            <span className={PROSE}>{windowSpan(older)}</span>
          </div>
          <p className={PROSE}>{OLDER_WAITING}</p>
        </section>
      ) : null}
    </div>
  );
}
