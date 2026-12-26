"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Clock } from "lucide-react";
import { useState } from "react";

import { cn } from "cn";

import { Button } from "@/components/controls/Button";
import { Banner } from "@/components/layout/Banner";
import { Skeleton } from "@/components/layout/Skeleton";
import { RequestBody, RunBody } from "@/components/layout/SyncDialog";
import { readStatusEvery } from "@/components/status/DataStatusPill";
import { StatusPill } from "@/components/status/StatusPill";
import { type DataTableColumn, DataTable } from "@/components/tables/DataTable";
import { apiClient, apiQueries } from "@/lib/api-client";
import { formatCount, formatDayRange } from "@/lib/format";
import {
  aboutDuration,
  BROWSER_CAN_CLOSE,
  estimateNote,
  HISTORY_INTRO,
  HISTORY_START_FAILED,
  type HistoryEstimate,
  OLDER_WAITING,
  windowName,
  windowRequests,
  windowSpan,
} from "@/lib/history-load";
import {
  INDIA_TIME,
  refusalFacts,
  refusalSentence,
  type Running,
} from "@/lib/sync-requests";

import { HistoryProgress, OpenApplication } from "./HistoryProgress";

type Row = Readonly<{
  window: HistoryEstimate["windows"][number];
  name: string;
  fixed: string | null;
}>;

// A request is read again every five seconds until its run ends or the flows refuse it.
const READ_REQUEST_EVERY_MS = 5_000;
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

// The history load's estimate and Start, then the request as it stands, read from the database so a
// reopened page shows where it is.
export function HistoryLoad() {
  const queryClient = useQueryClient();
  const [requestId, setRequestId] = useState<number | null>(null);
  const [run, setRun] = useState<Running | null>(null);
  const [isStarting, setIsStarting] = useState(false);
  const [startRefusal, setStartRefusal] = useState<string | null>(null);
  const status = apiQueries.useQuery("get", "/data/status", undefined, {
    refetchInterval: readStatusEvery,
  });
  const running = status.data?.running;
  // A history load waiting or running stays shown once it ends: by its request, or as last read
  // where it was started outside the application.
  if (requestId === null && running?.flow === "bootstrap") {
    if (running.request_id !== null) setRequestId(running.request_id);
    else if (running !== run) setRun(running);
  }
  const estimate = apiQueries.useQuery("get", "/data/bootstrap/estimate");
  const request = apiQueries.useQuery(
    "get",
    "/data/requests/{request_id}",
    { params: { path: { request_id: requestId ?? 0 } } },
    {
      enabled: requestId !== null,
      refetchInterval: (query) =>
        query.state.data &&
        (query.state.data.status === "requested" ||
          query.state.data.status === "started")
          ? READ_REQUEST_EVERY_MS
          : false,
    },
  );

  async function start() {
    setIsStarting(true);
    setStartRefusal(null);
    const answer = await apiClient.POST("/data/bootstrap").catch(() => null);
    setIsStarting(false);
    void queryClient.invalidateQueries({ queryKey: ["get", "/data/status"] });
    if (answer?.data) {
      const path = { request_id: answer.data.id };
      const { queryKey } = apiQueries.queryOptions(
        "get",
        "/data/requests/{request_id}",
        { params: { path } },
      );
      queryClient.setQueryData(queryKey, answer.data);
      return setRequestId(answer.data.id);
    }
    const facts = refusalFacts(answer?.error);
    if (typeof facts.request_id === "number") {
      return setRequestId(facts.request_id);
    }
    setStartRefusal(
      facts.reason === "flow_running"
        ? refusalSentence(facts)
        : HISTORY_START_FAILED,
    );
  }

  // What a run that ended stored changes what is left to load.
  function backToEstimate() {
    setRun(null);
    setStartRefusal(null);
    void queryClient.invalidateQueries({
      queryKey: ["get", "/data/bootstrap/estimate"],
    });
  }

  const shown = request.data;
  if (shown?.status === "started" || shown?.status === "finished") {
    return (
      <HistoryProgress request={shown} windows={estimate.data?.windows ?? []} />
    );
  }
  const publishedDay = status.data?.published_day ?? null;
  const isUnderWay = run !== null && running?.run_id === run.run_id;
  if (requestId === null && run !== null && !isUnderWay) {
    return (
      <section className={cn(CARD, "max-w-[920px]")}>
        <h1 className={TITLE}>Load the history</h1>
        <RunBody run={run} isUnderWay={false} />
        <p className="text-header font-normal text-text-subtle">{INDIA_TIME}</p>
        {publishedDay ? (
          <OpenApplication />
        ) : (
          <div>
            <Button onClick={backToEstimate}>Back to the estimate</Button>
          </div>
        )}
      </section>
    );
  }
  if (requestId !== null || run !== null) {
    return (
      <section className={cn(CARD, "max-w-[920px]")}>
        <h1 className={TITLE}>Load the history</h1>
        <Banner tone="neutral">{BROWSER_CAN_CLOSE}</Banner>
        {requestId === null && run !== null ? (
          <RunBody run={run} isUnderWay={isUnderWay} />
        ) : (
          <RequestBody request={request.data} context={{ publishedDay }} />
        )}
        <p className="text-header font-normal text-text-subtle">{INDIA_TIME}</p>
      </section>
    );
  }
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
        {startRefusal ? (
          <p role="alert" className="text-cell text-flag">
            {startRefusal}
          </p>
        ) : null}
        <div>
          <Button
            kind="primary"
            isBusy={isStarting}
            disabled={!estimate.data}
            onClick={() => void start()}
          >
            Start loading
          </Button>
        </div>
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
