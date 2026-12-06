"use client";

import { Clock, CircleMinus } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { cn } from "cn";

import { Banner } from "@/components/layout/Banner";
import { PageHeader } from "@/components/layout/PageHeader";
import { StatusLine } from "@/components/layout/SyncDialog";
import { OUTCOME_GLYPHS } from "@/components/status/data-state-glyphs";
import { ProgressList } from "@/components/status/ProgressList";
import { StatusPill } from "@/components/status/StatusPill";
import { type DataTableColumn, DataTable } from "@/components/tables/DataTable";
import type { components } from "@/lib/api";
import { apiQueries } from "@/lib/api-client";
import { formatCount, formatDayRange } from "@/lib/format";
import {
  BROWSER_CAN_CLOSE,
  canOpen,
  type HistoryEstimate,
  OLDER_NOT_STARTED,
  OLDER_RUNNING,
  OLDER_WAITING,
  RECENT_OPEN,
  recordedStageRows,
  startedLine,
  windowName,
  windowSpan,
} from "@/lib/history-load";
import { OUTCOME_WORDS, runDetail } from "@/lib/run-history";
import { DAILY_FILES, type FlowRequest, stageRows } from "@/lib/sync-requests";

type Window = HistoryEstimate["windows"][number];
type Year = components["schemas"]["YearAnswersResponse"];
type Outcome = FlowRequest["runs"][number]["outcome"];

// A load's progress is read again every five seconds while it runs.
const READ_PROGRESS_EVERY_MS = 5_000;
const CARD =
  "flex flex-col gap-4 rounded-sm border border-border bg-surface-raised p-6";
const TITLE = "text-[20px] font-semibold tracking-[-0.01em] text-text";
const PROSE = "text-cell leading-normal text-text-muted";

function yearCell(year: Year, source: string): ReactNode {
  const answered = formatCount(year.answered[source] ?? 0);
  const failed = year.failed[source] ?? 0;
  return failed > 0 ? (
    <span className="font-semibold text-flag">
      {answered}, {formatCount(failed)} failed
    </span>
  ) : (
    answered
  );
}

const YEAR_COLUMNS: readonly DataTableColumn<Year>[] = [
  { key: "year", header: "Year", cell: (year) => String(year.year) },
  {
    key: "days",
    header: "Days in the window",
    width: "140px",
    align: "end",
    cell: (year) => formatCount(year.days),
  },
  ...DAILY_FILES.map<DataTableColumn<Year>>(([key, header]) => ({
    key,
    header,
    width: "120px",
    align: "end",
    cell: (year) => yearCell(year, key),
  })),
];

function OutcomePill({ outcome }: Readonly<{ outcome: Outcome }>) {
  return (
    <StatusPill
      tone={outcome === "failed" ? "flag" : "neutral"}
      icon={OUTCOME_GLYPHS[outcome]}
    >
      {OUTCOME_WORDS[outcome]}
    </StatusPill>
  );
}

// The history load once started: the recent years, then the older years in a second run, each with
// its stages and the days each daily file answered by year, and the application opening once the
// recent years land.
export function HistoryProgress({
  request,
  windows,
}: Readonly<{ request: FlowRequest; windows: readonly Window[] }>) {
  const isRunning = request.status === "started";
  const progress = apiQueries.useQuery(
    "get",
    "/data/requests/{request_id}/progress",
    { params: { path: { request_id: request.id } } },
    {
      enabled: isRunning,
      refetchInterval: isRunning ? READ_PROGRESS_EVERY_MS : false,
    },
  );
  const history = apiQueries.useQuery("get", "/data/runs", undefined, {
    enabled: request.runs.length > 0,
    staleTime: 0,
  });
  const [recent, older] = request.runs;
  const [recentWindow, olderWindow] = windows;
  const recentRecord = history.data?.runs.find(
    (run) => run.run_id === recent?.run_id,
  );
  const live =
    isRunning && progress.data ? (
      <>
        <ProgressList rows={stageRows(progress.data)} />
        {progress.data.fetches?.years ? (
          <DataTable
            caption="Days each daily file answered, by year"
            columns={YEAR_COLUMNS}
            rows={progress.data.fetches.years}
            rowKey={(year) => String(year.year)}
            rowHeight={32}
          />
        ) : null}
      </>
    ) : null;

  return (
    <>
      <PageHeader title="Load the history" />
      <Banner tone="neutral">{BROWSER_CAN_CLOSE}</Banner>
      <div className="flex flex-wrap items-start gap-gutter">
        <section
          className={cn(CARD, recent ? "w-full" : "w-[920px] max-w-full")}
        >
          <h2 className={TITLE}>{windowName(0, windows.length)}</h2>
          {recent ? (
            <>
              <StatusLine pill={<OutcomePill outcome={recent.outcome} />}>
                {formatDayRange(recent.first_day, recent.last_day)}.{" "}
                {recentRecord &&
                  (canOpen(recentRecord)
                    ? RECENT_OPEN
                    : runDetail(recentRecord))}
              </StatusLine>
              {recentRecord ? (
                <ProgressList rows={recordedStageRows(recentRecord)} />
              ) : null}
              {recentRecord && canOpen(recentRecord) ? (
                <div>
                  <Link
                    href="/"
                    className="inline-flex h-control items-center rounded-sm border border-text bg-text px-3 text-cell font-medium text-surface"
                  >
                    Open Bitemporal
                  </Link>
                </div>
              ) : null}
            </>
          ) : (
            <>
              <StatusLine pill={<StatusPill icon={Clock}>Running</StatusPill>}>
                {recentWindow ? `${windowSpan(recentWindow)}. ` : null}
                {startedLine(request)}
              </StatusLine>
              {live}
            </>
          )}
        </section>
        {olderWindow ? (
          <section
            className={cn(CARD, recent ? "w-full" : "w-[448px]", "max-w-full")}
          >
            <h2 className={TITLE}>Older years</h2>
            {older ? (
              <StatusLine pill={<OutcomePill outcome={older.outcome} />}>
                {windowSpan(olderWindow)}.
              </StatusLine>
            ) : recent && isRunning ? (
              <>
                <StatusLine
                  pill={<StatusPill icon={Clock}>Running</StatusPill>}
                >
                  {windowSpan(olderWindow)}. {OLDER_RUNNING}
                </StatusLine>
                {live}
              </>
            ) : (
              <>
                <div className="flex items-center gap-2.5">
                  <StatusPill icon={recent ? CircleMinus : Clock}>
                    {recent ? "Not started" : "Waiting"}
                  </StatusPill>
                  <span className={PROSE}>{windowSpan(olderWindow)}</span>
                </div>
                <p className={PROSE}>
                  {recent ? OLDER_NOT_STARTED : OLDER_WAITING}
                </p>
              </>
            )}
          </section>
        ) : null}
      </div>
    </>
  );
}
