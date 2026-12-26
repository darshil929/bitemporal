"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Clock, type LucideIcon, TriangleAlert } from "lucide-react";
import { type ReactNode, useState } from "react";

import { cn } from "cn";

import { Button } from "@/components/controls/Button";
import { DayRangeInput } from "@/components/controls/DayRangeInput";
import { Banner } from "@/components/layout/Banner";
import { Dialog, DialogActions } from "@/components/layout/Dialog";
import { Skeleton } from "@/components/layout/Skeleton";
import { SyncCancel } from "@/components/layout/SyncCancel";
import { SyncProgress } from "@/components/layout/SyncProgress";
import {
  OUTCOME_GLYPHS,
  STATE_GLYPHS,
} from "@/components/status/data-state-glyphs";
import { ProgressList } from "@/components/status/ProgressList";
import { RunReport } from "@/components/status/RunReport";
import { StatusPill } from "@/components/status/StatusPill";
import { type DataTableColumn, DataTable } from "@/components/tables/DataTable";
import { apiClient, apiQueries } from "@/lib/api-client";
import { type DataStatus, isFlagged, STATE_WORDS } from "@/lib/data-status";
import {
  formatCount,
  formatDayRange,
  formatSpan,
  formatTimeRange,
} from "@/lib/format";
import { OUTCOME_WORDS } from "@/lib/run-history";
import {
  ADMIN_ONLY,
  END_NOT_RECORDED,
  estimateBasis,
  estimateHeadline,
  estimateRows,
  estimateSplit,
  type FlowRequest,
  HOLDS_OTHERS_BACK,
  INDIA_TIME,
  memberLine,
  NOTHING_STARTED,
  RANGE_REFUSALS,
  rangeBounds,
  refusalFacts,
  refusalSentence,
  requestLine,
  type Running,
  runLine,
  STAGE_LABELS,
  stageRows,
  START_FAILED,
  type SyncEstimate,
} from "@/lib/sync-requests";

type Range = Readonly<{ first_day: string; last_day: string }>;
type EstimateRow = ReturnType<typeof estimateRows>[number];

// A request is read again every five seconds until its run ends or the flows refuse it.
const READ_REQUEST_EVERY_MS = 5_000;
const UNDER_WAY = new Set<FlowRequest["status"]>(["requested", "started"]);
const SUBTITLE =
  "Brings the data up to date over a range of days, the seven ending today by default.";
const ESTIMATE_FAILED = "The estimate is unavailable. Try again.";

// A run's checks run within its models and features steps, so a waiting run lists those steps alone.
const PENDING_STAGES = Object.entries(STAGE_LABELS)
  .filter(([key]) => key !== "checks")
  .map(([key, label]) => ({ key, label, state: "pending" as const }));

const REQUEST_PILLS: Record<FlowRequest["status"], [string, LucideIcon?]> = {
  requested: ["Requested", Clock],
  started: ["Running", Clock],
  refused: ["Refused", TriangleAlert],
  finished: ["Finished"],
  cancelled: ["Cancelled"],
};

const countColumn = (
  key: "days" | "held" | "to_request" | "asked_again",
  header: string,
  width: string,
): DataTableColumn<EstimateRow> => ({
  key,
  header,
  width,
  align: "end",
  cell: (row) => formatCount(row[key]),
});

const ESTIMATE_COLUMNS: readonly DataTableColumn<EstimateRow>[] = [
  { key: "label", header: "Daily file", cell: (row) => row.label },
  countColumn("days", "Days", "80px"),
  countColumn("held", "Held", "80px"),
  countColumn("to_request", "To request", "100px"),
  countColumn("asked_again", "Asked again", "100px"),
];

// Each daily file's days, then the duration: typical, the last runs' range, and its split.
function EstimateFigures({
  estimate,
  isStale,
}: Readonly<{ estimate: SyncEstimate; isStale: boolean }>) {
  const headline = estimateHeadline(estimate);
  return (
    <div className={cn("flex flex-col gap-2.5", isStale && "opacity-50")}>
      <DataTable
        caption="Days each daily file is asked for"
        columns={ESTIMATE_COLUMNS}
        rows={estimateRows(estimate)}
        rowKey={(row) => row.source_id}
        rowHeight={32}
      />
      <p className="text-body leading-normal">
        <span className="font-semibold text-text">{headline.typical}</span>
        {headline.range ? (
          <span className="text-text-muted"> {headline.range}</span>
        ) : null}
      </p>
      <p className="text-cell leading-normal text-text-muted">
        {estimateSplit(estimate)}
      </p>
      <p className="text-header leading-normal font-normal text-text-subtle">
        {estimateBasis(estimate)}
      </p>
    </div>
  );
}

export function StatusLine({
  pill,
  children,
}: Readonly<{ pill: ReactNode; children: ReactNode }>) {
  return (
    <div className="flex items-center gap-2.5">
      {pill}
      <p className="text-cell leading-[1.45] text-text-muted tabular-nums">
        {children}
      </p>
    </div>
  );
}

// A request as it stands: who asked and when, why the flows refused it, or the stages it waits on.
export function RequestBody({
  request,
  context,
}: Readonly<{
  request?: FlowRequest;
  context: Parameters<typeof requestLine>[1];
}>) {
  if (!request) return <Skeleton className="h-24 w-full" />;
  const [word, icon] =
    request.is_cancelling && UNDER_WAY.has(request.status)
      ? ["Cancelling", Clock]
      : REQUEST_PILLS[request.status];
  const isRefused = request.status === "refused";
  const line = (
    <StatusLine
      pill={
        <StatusPill tone={isRefused ? "flag" : "neutral"} icon={icon}>
          {word}
        </StatusPill>
      }
    >
      {requestLine(request, context)}
    </StatusLine>
  );
  if (request.status === "finished") {
    return <RunResult runId={request.runs.at(-1)?.run_id} fallback={line} />;
  }
  return (
    <>
      {line}
      {isRefused && request.refusal ? (
        <>
          <Banner>{refusalSentence(request.refusal)}</Banner>
          <p className="text-cell leading-normal text-text-muted">
            {NOTHING_STARTED}
          </p>
        </>
      ) : null}
      {request.status === "requested" ? (
        <ProgressList rows={PENDING_STAGES} />
      ) : null}
      {request.status === "started" || request.status === "cancelled" ? (
        <SyncProgress request={request} />
      ) : null}
    </>
  );
}

// A run started outside the application: how it stands while it goes, then its report as recorded.
export function RunBody({
  run,
  isUnderWay,
}: Readonly<{ run: Running; isUnderWay: boolean }>) {
  if (!isUnderWay) {
    return (
      <RunResult
        runId={run.run_id}
        fallback={
          <p className="text-cell leading-normal text-text-muted">
            {END_NOT_RECORDED}
          </p>
        }
      />
    );
  }
  return (
    <>
      <StatusLine
        pill={
          <StatusPill icon={Clock}>
            {run.started_at === null ? "Queued" : "Running"}
          </StatusPill>
        }
      >
        {runLine(run)}
      </StatusLine>
      <ProgressList rows={stageRows(run)} />
      <p className="text-cell leading-normal text-text-muted">
        {HOLDS_OTHERS_BACK}
      </p>
    </>
  );
}

// A finished run as recorded: its outcome and times, then its report.
function RunResult({
  runId,
  fallback,
}: Readonly<{ runId?: string | null; fallback: ReactNode }>) {
  const history = apiQueries.useQuery("get", "/data/runs", undefined, {
    staleTime: 0,
  });
  if (!history.data) return <Skeleton className="h-48 w-full" />;
  const run = history.data.runs.find((recorded) => recorded.run_id === runId);
  if (!run) return fallback;
  return (
    <>
      <StatusLine
        pill={
          <StatusPill
            tone={run.outcome === "failed" ? "flag" : "neutral"}
            icon={OUTCOME_GLYPHS[run.outcome]}
          >
            {OUTCOME_WORDS[run.outcome]}
          </StatusPill>
        }
      >
        {`${formatTimeRange(run.started_at, run.ended_at)}, ${formatSpan(run.duration_seconds)}.`}
      </StatusLine>
      <RunReport run={run} runName="this sync" />
    </>
  );
}

// In place of the range, a member reads why there is no Start and how current the figures are.
function MemberBody({ status }: Readonly<{ status: DataStatus | null }>) {
  return (
    <>
      <p className="text-cell leading-normal text-text-muted">{ADMIN_ONLY}.</p>
      {status ? (
        <StatusLine
          pill={
            <StatusPill
              tone={isFlagged(status.state) ? "flag" : "neutral"}
              icon={STATE_GLYPHS[status.state]}
            >
              {STATE_WORDS[status.state]}
            </StatusPill>
          }
        >
          {memberLine(status)}
        </StatusLine>
      ) : null}
    </>
  );
}

// A range of days and what a sync over it asks each daily file for and takes, then the request
// Start writes; a member reads why there is no Start.
export function SyncDialog({
  open,
  onClose,
  isAdmin,
  status,
}: Readonly<{
  open: boolean;
  onClose: () => void;
  isAdmin: boolean;
  status: DataStatus | null;
}>) {
  const queryClient = useQueryClient();
  const [requestId, setRequestId] = useState<number | null>(null);
  const [run, setRun] = useState<Running | null>(null);
  const [range, setRange] = useState<Range | null>(null);
  const [rangeError, setRangeError] = useState<string>();
  const [isStarting, setIsStarting] = useState(false);
  const [startRefusal, setStartRefusal] = useState<string | null>(null);
  const running = status?.running ?? null;
  // A sync waiting or running when the dialog opens stays shown once it ends: by its request, or
  // as last read where it was started outside the application.
  if (open && isAdmin && requestId === null && running !== null) {
    if (running.request_id !== null) setRequestId(running.request_id);
    else if (running !== run) setRun(running);
  }
  // The address can say open for a moment after Close, so what it held is let go once closed.
  if (!open && (requestId !== null || run !== null)) {
    setRequestId(null);
    setRun(null);
  }
  const isEstimate = isAdmin && requestId === null && run === null;
  const estimate = apiQueries.useQuery(
    "get",
    "/data/sync/estimate",
    { params: { query: range ?? {} } },
    {
      enabled: open && isEstimate,
      placeholderData: (previous) => previous,
      staleTime: 0,
    },
  );
  const request = apiQueries.useQuery(
    "get",
    "/data/requests/{request_id}",
    { params: { path: { request_id: requestId ?? 0 } } },
    {
      enabled: open && requestId !== null,
      refetchInterval: (query) =>
        query.state.data && UNDER_WAY.has(query.state.data.status)
          ? READ_REQUEST_EVERY_MS
          : false,
    },
  );
  const data = estimate.data;
  const shown = range ?? data?.requests;

  function close() {
    setRequestId(null);
    setRun(null);
    setRange(null);
    setRangeError(undefined);
    setStartRefusal(null);
    onClose();
  }

  async function start({ first_day, last_day }: Range) {
    setIsStarting(true);
    setStartRefusal(null);
    const answer = await apiClient
      .POST("/data/sync", { body: { first_day, last_day } })
      .catch(() => null);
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
    const detail = refusalFacts(answer?.error);
    if (typeof detail.request_id === "number") {
      return setRequestId(detail.request_id);
    }
    const refused = RANGE_REFUSALS[String(detail.reason)];
    if (refused) return setRangeError(refused);
    setStartRefusal(
      detail.reason === "flow_running" ? refusalSentence(detail) : START_FAILED,
    );
  }

  const shownRequest = request.data;
  const publishedDay = status?.published_day ?? null;
  const runningStage =
    running && running.request_id === requestId ? running.current_stage : null;
  const shownDays = requestId === null ? run : shownRequest;
  const subtitle = isEstimate
    ? SUBTITLE
    : shownDays
      ? formatDayRange(shownDays.first_day, shownDays.last_day)
      : undefined;

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) close();
      }}
      title="Sync"
      subtitle={subtitle}
      width="large"
      footer={
        <DialogActions
          left={
            <span className="text-header font-normal text-text-subtle">
              {INDIA_TIME}
            </span>
          }
          right={
            isEstimate ? (
              <>
                <Button onClick={close}>Cancel</Button>
                <Button
                  kind="primary"
                  isBusy={isStarting}
                  disabled={!shown || estimate.isPlaceholderData}
                  onClick={() => shown && void start(shown)}
                >
                  Start
                </Button>
              </>
            ) : (
              <>
                {shownRequest &&
                UNDER_WAY.has(shownRequest.status) &&
                !shownRequest.is_cancelling ? (
                  <SyncCancel
                    request={shownRequest}
                    publishedDay={publishedDay}
                  />
                ) : null}
                <Button kind="primary" onClick={close}>
                  Close
                </Button>
              </>
            )
          }
        />
      }
    >
      {!isAdmin ? (
        <MemberBody status={status} />
      ) : requestId !== null ? (
        <RequestBody
          request={shownRequest}
          context={{ stage: runningStage, publishedDay }}
        />
      ) : run !== null ? (
        <RunBody run={run} isUnderWay={running?.run_id === run.run_id} />
      ) : data && shown ? (
        <>
          <fieldset className="flex flex-col gap-1.5">
            <legend className="mb-1.5 text-header text-text-muted">Days</legend>
            <DayRangeInput
              firstDay={shown.first_day}
              lastDay={shown.last_day}
              minDay={data.history_first_day ?? data.requests.first_day}
              maxDay={data.today}
              bounds={rangeBounds(data)}
              error={rangeError}
              disabled={isStarting}
              onChange={(first_day, last_day) => {
                setRange({ first_day, last_day });
                setRangeError(undefined);
              }}
            />
          </fieldset>
          <EstimateFigures
            estimate={data}
            isStale={estimate.isPlaceholderData}
          />
          {startRefusal ? (
            <p role="alert" className="text-cell leading-normal text-flag">
              {startRefusal}
            </p>
          ) : null}
        </>
      ) : estimate.isError ? (
        <p className="text-cell leading-normal text-flag">{ESTIMATE_FAILED}</p>
      ) : (
        <Skeleton className="h-48 w-full" />
      )}
    </Dialog>
  );
}
