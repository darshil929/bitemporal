import type { ProgressRow } from "@/components/status/ProgressList";
import type { components } from "@/lib/api";
import {
  formatCount,
  formatDate,
  formatDateTime,
  formatDayRange,
  formatHoursMinutes,
  formatWeekday,
} from "@/lib/format";
import type { RecordedRun } from "@/lib/run-history";
import {
  DAILY_FILES,
  type FlowRequest,
  INDIA_TIME,
  STAGE_LABELS,
} from "@/lib/sync-requests";

export type HistoryEstimate =
  components["schemas"]["BootstrapEstimateResponse"];
type Window = components["schemas"]["RequestsResponse"];
type Duration = components["schemas"]["DurationResponse"];

export const HISTORY_INTRO =
  "The two most recent years load first, and the application opens once they land. The older years follow in a second run.";
export const OLDER_WAITING = "Starts when the recent years finish.";
export const OLDER_RUNNING = "Loading now; the application is open.";
export const OLDER_NOT_STARTED =
  "Starts only once the recent years finish without a failed step.";
export const RECENT_OPEN = "The application is open.";
export const FAILED_LISTED = "The failed days are listed with their reasons.";
export const HISTORY_START_FAILED =
  "The history load could not be requested. Try again.";
export const BROWSER_CAN_CLOSE =
  "The browser can close. The load carries on, and this page shows where it stands when reopened.";
const PACE =
  "One request every two seconds per daily file, both venues' prices side by side, then delivery; corporate actions and the lists of securities add about a minute.";
const UNMEASURED =
  "An empty database has no run to measure the models, their tests and the features by.";

/** The recent years and the older years, or the history where it fits in one window. */
export function windowName(index: number, count: number): string {
  if (count === 1) return "The history";
  return index === 0 ? "Recent years" : "Older years";
}

/** A window's days: `22 Jun 2011 to 11 Oct 2024, 4,891 days`. */
export function windowSpan(window: Window): string {
  return `${formatDayRange(window.first_day, window.last_day)}, ${formatCount(window.days)} days`;
}

/** The days a window asks for: one figure where both venues' prices ask the same, else each. */
export function windowRequests(window: Window): string {
  const find = (id: string) =>
    window.sources.find((source) => source.source_id === id);
  const [nse, bse] = [find("nse_bhavcopy_equity"), find("bse_bhavcopy_equity")];
  if (nse && bse && nse.to_request !== bse.to_request) {
    return `${formatCount(nse.to_request)} at NSE; BSE prices ${formatCount(bse.to_request)}, from ${formatDate(bse.first_day)}`;
  }
  return `${formatCount((nse ?? bse)?.to_request ?? 0)} at each daily file`;
}

export function aboutDuration(duration: Duration): string {
  return duration.seconds < 60
    ? "under a minute"
    : `about ${formatHoursMinutes(duration.minutes)}`;
}

export function estimateNote({ fixed }: HistoryEstimate): string {
  return fixed ? PACE : `${PACE} ${UNMEASURED}`;
}

/** Who started the load and when, in India time. */
export function startedLine({ started_at, requested_by }: FlowRequest): string {
  const by = requested_by ? ` by ${requested_by}` : "";
  return started_at
    ? `Started ${formatDateTime(started_at)}${by}. ${INDIA_TIME}.`
    : `${INDIA_TIME}.`;
}

/** The application opens once the recent years land: their run succeeded, or failed days alone. */
export function canOpen(run: RecordedRun): boolean {
  return (
    run.outcome === "succeeded" ||
    (run.outcome === "failed" && run.failed_steps.length === 0)
  );
}

/** A recorded run's stages: those it failed, the rest done. */
export function recordedStageRows(run: RecordedRun): ProgressRow[] {
  return Object.entries(STAGE_LABELS)
    .filter(([key]) => key !== "checks")
    .map(([key, label]) => ({
      key,
      label,
      state: run.failed_stages.some((stage) => stage === key)
        ? "failed"
        : "done",
    }));
}

type FailedFetch = Readonly<{ source: string; key: string; detail: string }>;
export type FailedRow = Readonly<{
  id: string;
  file: string;
  slice: string;
  reason: string;
  isDaily: boolean;
}>;

// The sources by the ids a run's progress names its fetches by.
const SOURCE_NAMES: Readonly<Record<string, string>> = {
  ...Object.fromEntries(DAILY_FILES),
  bse_corporate_actions: "BSE corporate actions",
  nse_corporate_actions: "NSE corporate actions",
  bse_scrip_list: "BSE list of scrips",
  nse_equity_list: "NSE lists of equities",
};
const DAILY_IDS = new Set(DAILY_FILES.map(([id]) => id));
const DAY = /^\d{4}-\d{2}-\d{2}$/;

/** Each failed fetch with its source, the day or range it asked for, and its reason as stored. */
export function failedRows(
  failures: readonly FailedFetch[],
  name: (source: string) => string = (source) => SOURCE_NAMES[source] ?? source,
  isDaily: (source: string) => boolean = (source) => DAILY_IDS.has(source),
): FailedRow[] {
  return failures.map(({ source, key, detail }) => ({
    id: `${source}:${key}`,
    file: name(source),
    slice: DAY.test(key) ? formatWeekday(key) : key,
    reason: detail,
    isDaily: isDaily(source),
  }));
}

/** The sources other than the daily files that failed a request, each named once. */
export function refusedSentence(rows: readonly FailedRow[]): string | null {
  const sources = [
    ...new Set(rows.filter((row) => !row.isDaily).map((row) => row.file)),
  ];
  return sources.length > 0
    ? `${sources.join(", ")} did not answer every request. The load carries on, and the next sync asks again.`
    : null;
}
