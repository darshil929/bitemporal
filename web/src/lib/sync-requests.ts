import type { ProgressRow } from "@/components/status/ProgressList";
import type { components } from "@/lib/api";
import {
  type DataStatus,
  headline,
  STAGE_WORDS,
  STARTER_WORDS,
} from "@/lib/data-status";
import {
  formatDate,
  formatDateTime,
  formatDayRange,
  formatShortDateTime,
} from "@/lib/format";

export type Running = components["schemas"]["RunningSyncResponse"];
type Stage = NonNullable<Running["current_stage"]>;
type Duration = components["schemas"]["DurationResponse"];
export type SyncEstimate = components["schemas"]["SyncEstimateResponse"];
export type FlowRequest = components["schemas"]["FlowRequestResponse"];
export type RunProgress = components["schemas"]["ProgressResponse"];

// The daily files by the source ids the estimates and run progress name them by; a run's report
// names them by the assets that read them.
export const DAILY_FILES: readonly [string, string][] = [
  ["bse_bhavcopy_equity", "BSE prices"],
  ["nse_bhavcopy_equity", "NSE prices"],
  ["bse_delivery", "BSE delivery"],
  ["nse_delivery", "NSE delivery"],
];

export const ADMIN_ONLY = "Only an admin starts a sync";
export const INDIA_TIME = "Times in India time";
export const START_FAILED = "The sync could not be requested. Try again.";
export const CANCEL_FAILED = "The sync could not be cancelled. Try again.";
export const HOLDS_OTHERS_BACK =
  "No other sync starts until this one ends. It was not started here, so it cannot be cancelled here.";
export const END_NOT_RECORDED =
  "This sync is no longer seen running, and its result is not recorded yet.";
export const NOTHING_STARTED =
  "Nothing was started and nothing changed. The request is kept with its reason.";

export const STAGE_LABELS: Record<Stage, string> = {
  prices: "Prices",
  identity: "Identity and trading days",
  delivery: "Delivery",
  actions: "Corporate actions",
  names: "Names",
  models: "Models and their tests",
  features: "Features and their checks",
  checks: "Checks",
};

export const RANGE_REFUSALS: Readonly<Record<string, string>> = {
  range_reversed: "The first day comes after the last",
  before_history: "The range starts before the first day held",
  after_today: "The range ends after today in India",
};

const FIXED_STAGES: readonly [string, string][] = [
  ["models", "models and their tests"],
  ["features", "features"],
  ["other", "identity and the rest"],
];
const RUN_COUNTS = ["", "one", "two", "three"];
const ASKED_AGAIN =
  "The two most recent days held are asked for again, in case a file was corrected.";

/** The Sync button's words: idle, waiting to start, or the stage under way and the time left. */
export function syncButtonText(running: Running | null): string {
  if (running === null) return "Sync";
  const isHistory = running.flow === "bootstrap";
  if (running.status === "cancelling") {
    return isHistory ? "Cancelling history load" : "Cancelling sync";
  }
  if (running.status === "requested") {
    const state = running.request_id === null ? "queued" : "requested";
    return `${isHistory ? "History load" : "Sync"} ${state}`;
  }
  const stage = running.current_stage && STAGE_WORDS[running.current_stage];
  const left =
    running.time_left && `about ${running.time_left.minutes} min left`;
  return [isHistory ? "Loading history" : "Syncing", stage, left]
    .filter(Boolean)
    .join(", ");
}

const about = (duration: Duration): string =>
  duration.seconds < 60 ? "under a minute" : `about ${duration.minutes}`;

/** The typical duration in whole minutes, and the range of the runs it is the median of. */
export function estimateHeadline({ typical, fixed }: SyncEstimate): {
  typical: string;
  range: string | null;
} {
  if (typical === null || fixed === null) {
    return { typical: "Not yet measured.", range: null };
  }
  const minutes = typical.minutes;
  const runs = fixed.last_runs.length;
  const { min_run: low, max_run: high } = fixed;
  return {
    typical:
      typical.seconds < 60
        ? "Under a minute."
        : `About ${minutes} minute${minutes === 1 ? "" : "s"}.`,
    range:
      `The last ${RUN_COUNTS[runs] ?? runs} took ${low.minutes}` +
      (high.minutes === low.minutes ? "." : ` to ${high.minutes}.`),
  };
}

/** The duration's split: the requests, then each step's median. */
export function estimateSplit({ requests, fixed }: SyncEstimate): string {
  const steps = FIXED_STAGES.flatMap(([stage, words]) => {
    const duration = fixed?.stages[stage];
    return duration ? [`${words} ${about(duration)}`] : [];
  });
  return `${[`Requests ${about(requests.duration)}`, ...steps].join("; ")}.`;
}

export function estimateBasis({ fixed }: SyncEstimate): string {
  if (fixed === null) return ASKED_AGAIN;
  const started = fixed.basis_started_at
    .map((moment) => formatShortDateTime(moment, " "))
    .join(", ");
  return `From the syncs started ${started}. ${ASKED_AGAIN}`;
}

/** Each daily file's days, in the order the reports list them. */
export function estimateRows({ requests }: SyncEstimate) {
  return DAILY_FILES.flatMap(([key, label]) => {
    const days = requests.sources.find((source) => source.source_id === key);
    return days ? [{ ...days, label }] : [];
  });
}

export function rangeBounds(estimate: SyncEstimate): string {
  const today = `${formatDate(estimate.today)}, today`;
  return estimate.history_first_day
    ? `From ${formatDate(estimate.history_first_day)}, the first day held, to ${today}`
    : `To ${today}`;
}

/** What an API refusal carries beside its status: the reason in a word and its facts. */
export function refusalFacts(error: unknown): Record<string, unknown> {
  const detail = (error as { detail?: unknown } | null | undefined)?.detail;
  return typeof detail === "object" && detail !== null
    ? (detail as Record<string, unknown>)
    : {};
}

/** Why a request was refused, by the API or later by the flows, as a sentence carrying the facts they stored. */
export function refusalSentence(refusal: Record<string, unknown>): string {
  const fact = (key: string): string | null =>
    typeof refusal[key] === "string" ? refusal[key] : null;
  const [first, last, started] = ["first_day", "last_day", "started_at"].map(
    fact,
  );
  const starter = STARTER_WORDS[fact("started_by") ?? ""] ?? "";
  switch (refusal.reason) {
    case "flow_running":
      return (
        (fact("flow") === "bootstrap" ? "The history load" : "Another sync") +
        (refusal.started_at === null ? " is waiting to start" : " is running") +
        (first && last ? `: ${formatDayRange(first, last)}` : "") +
        (started
          ? `, started${starter} ${formatShortDateTime(started)}`
          : starter && `, queued${starter}`) +
        "."
      );
    case "migration_behind":
      return (
        (fact("found")
          ? `The database is at migration ${fact("found")}`
          : "The database has no migration applied") +
        `; this version expects ${fact("expected")}. An administrator runs the migrations first.`
      );
    case "dbt_building":
      return `The models are still being built in ${fact("target")}. A sync starts once that build ends.`;
    default:
      return "The flows refused the request.";
  }
}

/** Who asked and when, and what follows: the start within 30 seconds, or the start itself. */
export function requestLine(
  request: FlowRequest,
  {
    stage,
    publishedDay,
  }: { stage?: Stage | null; publishedDay?: string | null } = {},
): string {
  const kept = publishedDay
    ? ` The pages keep showing ${formatDate(publishedDay)}.`
    : "";
  if (request.status === "cancelled") {
    return `Days already stored stay stored.${kept}`;
  }
  if (request.is_cancelling) {
    const step = stage ? `: ${STAGE_LABELS[stage].toLowerCase()}` : "";
    return `Stops after the step under way${step}.`;
  }
  const by = request.requested_by ? ` by ${request.requested_by}` : "";
  const asked = `Requested ${formatDateTime(request.requested_at)}${by}.`;
  if (request.status === "requested") {
    return `${asked} Starting within about 30 seconds.`;
  }
  if (request.started_at === null) return asked;
  const days = formatDayRange(request.first_day, request.last_day);
  return `${days}. Started ${formatDateTime(request.started_at)}, requested${by}.`;
}

/** A run started outside the application: its days, when it started or was queued, and by what. */
export function runLine(running: Running): string {
  const [state, moment] =
    running.started_at === null
      ? ["Queued", running.requested_at]
      : ["Started", running.started_at];
  const starter = STARTER_WORDS[running.started_by] ?? "";
  return `${state}${starter} ${formatDateTime(moment)}.`;
}

/** What a member reads in place of the range: the day the pages show, and any sync running. */
export function memberLine(status: DataStatus): string {
  const running = status.running;
  return `${headline(status)}. ${
    running
      ? `A sync is running for ${formatDayRange(running.first_day, running.last_day)}.`
      : "No sync running."
  }`;
}

/** Each stage of a run as it stands, the one running with the time left by the last runs' medians. */
export function stageRows({
  stages,
  time_left,
}: Pick<RunProgress, "stages" | "time_left">): ProgressRow[] {
  return stages.map(({ stage, state }) => ({
    key: stage,
    label: STAGE_LABELS[stage],
    state,
    detail:
      state === "running" && time_left
        ? `About ${time_left.minutes} min left, from the median of the three syncs before this one`
        : undefined,
  }));
}

/** What cancelling a run changes, stated before it is asked for. */
export function cancelChanges(publishedDay: string | null): string[] {
  return [
    "Days already stored stay stored",
    ...(publishedDay
      ? [`The pages keep showing ${formatDate(publishedDay)}`]
      : []),
    "The models and features of this run are not built",
  ];
}

/** A cancelled run's stages: the one under way stopped where the run ended, those after it not run. */
export function cancelledRows(
  progress: RunProgress,
  finishedAt: string | null,
): ProgressRow[] {
  const rows = stageRows(progress);
  const stopped = rows.findIndex((row) => row.state !== "done");
  const at = finishedAt
    ? ` at ${formatDateTime(finishedAt).split(", ")[1]}`
    : "";
  return rows.map((row, index) =>
    index < stopped || stopped === -1
      ? row
      : index === stopped
        ? {
            ...row,
            state: "skipped",
            value: "Cancelled",
            detail: `Stopped${at}; nothing it wrote was published`,
          }
        : { ...row, state: "skipped", value: "Not run" },
  );
}
