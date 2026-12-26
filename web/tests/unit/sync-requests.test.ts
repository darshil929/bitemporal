import { expect, test } from "vitest";

import type { DataStatus } from "@/lib/data-status";
import {
  estimateBasis,
  estimateHeadline,
  estimateRows,
  estimateSplit,
  type FlowRequest,
  memberLine,
  rangeBounds,
  refusalSentence,
  requestLine,
  type SyncEstimate,
  syncButtonText,
} from "@/lib/sync-requests";

type Running = NonNullable<DataStatus["running"]>;

const minutes = (count: number) => ({ minutes: count, seconds: count * 60 });
const days = (source_id: string) => ({
  source_id,
  first_day: "2026-10-05",
  days: 7,
  held: 5,
  missing: 2,
  to_request: 2,
  asked_again: 2,
});

// The seven days ending 11 Oct 2026, timed by the three syncs before it.
const ESTIMATE: SyncEstimate = {
  requests: {
    first_day: "2026-10-05",
    last_day: "2026-10-11",
    days: 7,
    duration: { minutes: 1, seconds: 16 },
    sources: [
      "nse_delivery",
      "bse_bhavcopy_equity",
      "bse_delivery",
      "nse_bhavcopy_equity",
    ].map(days),
  },
  fixed: {
    duration: minutes(33),
    last_runs: [minutes(20), minutes(33), minutes(52)],
    min_run: minutes(20),
    max_run: minutes(52),
    stages: { models: minutes(27), features: minutes(3), other: minutes(3) },
    basis_started_at: [
      "2026-10-10T12:03:00+00:00",
      "2026-10-10T15:29:00+00:00",
      "2026-10-11T17:44:00+00:00",
    ],
  },
  typical: minutes(33),
  history_first_day: "2011-06-22",
  today: "2026-10-11",
};

const RUNNING: Running = {
  request_id: 7,
  run_id: "run-7",
  started_by: "request",
  stages: [],
  flow: "sync",
  first_day: "2026-10-04",
  last_day: "2026-10-10",
  status: "running",
  requested_at: "2026-10-10T15:28:40+00:00",
  started_at: "2026-10-10T15:29:00+00:00",
  current_stage: "models",
  time_left: { minutes: 14, seconds: 820 },
};

const REQUEST: FlowRequest = {
  id: 9,
  flow: "sync",
  first_day: "2026-10-05",
  last_day: "2026-10-11",
  status: "requested",
  is_cancelling: false,
  requested_by: "Darshil Thakkar",
  requested_at: "2026-10-11T18:11:00+00:00",
  started_at: null,
  finished_at: null,
  refusal: null,
  runs: [],
};

test.each<[string, Running | null, string]>([
  ["idle", null, "Sync"],
  [
    "waiting to start",
    { ...RUNNING, status: "requested", started_at: null },
    "Sync requested",
  ],
  [
    "waiting in the queue",
    { ...RUNNING, request_id: null, status: "requested", started_at: null },
    "Sync queued",
  ],
  ["running with the time left", RUNNING, "Syncing, models, about 14 min left"],
  [
    "running before a time is known",
    { ...RUNNING, current_stage: "prices", time_left: null },
    "Syncing, prices",
  ],
  ["cancelling", { ...RUNNING, status: "cancelling" }, "Cancelling sync"],
  [
    "loading the history",
    { ...RUNNING, flow: "bootstrap" },
    "Loading history, models, about 14 min left",
  ],
])("the Sync button %s reads %j", (_, running, words) => {
  expect(syncButtonText(running)).toBe(words);
});

test("the estimate reads as a typical figure, the last runs' range, then its split", () => {
  expect(estimateHeadline(ESTIMATE)).toEqual({
    typical: "About 33 minutes.",
    range: "The last three took 20 to 52.",
  });
  expect(estimateSplit(ESTIMATE)).toBe(
    "Requests under a minute; models and their tests about 27; features about 3; identity and the rest about 3.",
  );
  expect(estimateBasis(ESTIMATE)).toBe(
    "From the syncs started 10 Oct 17:33, 10 Oct 20:59, 11 Oct 23:14. The two most recent days held are asked for again, in case a file was corrected.",
  );
  expect(rangeBounds(ESTIMATE)).toBe(
    "From 22 Jun 2011, the first day held, to 11 Oct 2026, today",
  );
});

test("each daily file's days are listed in the reports' order", () => {
  expect(
    estimateRows(ESTIMATE).map((row) => [row.label, row.to_request]),
  ).toEqual([
    ["BSE prices", 2],
    ["NSE prices", 2],
    ["BSE delivery", 2],
    ["NSE delivery", 2],
  ]);
});

test("before any sync ran the estimate says it is not yet measured", () => {
  const unmeasured = { ...ESTIMATE, fixed: null, typical: null };
  expect(estimateHeadline(unmeasured)).toEqual({
    typical: "Not yet measured.",
    range: null,
  });
  expect(estimateSplit(unmeasured)).toBe("Requests under a minute.");
  expect(estimateBasis(unmeasured)).toBe(
    "The two most recent days held are asked for again, in case a file was corrected.",
  );
});

test.each<[string, Record<string, unknown>, string]>([
  [
    "another sync running",
    {
      reason: "flow_running",
      flow: "sync",
      first_day: "2026-10-04",
      last_day: "2026-10-10",
      started_at: "2026-10-10T15:29:00+00:00",
    },
    "Another sync is running: 4 to 10 Oct 2026, started 10 Oct, 20:59.",
  ],
  [
    "a sync started from the command line",
    {
      reason: "flow_running",
      run_id: "terminal",
      flow: "sync",
      first_day: "2026-10-04",
      last_day: "2026-10-10",
      started_by: "command_line",
      started_at: "2026-10-10T15:29:00+00:00",
    },
    "Another sync is running: 4 to 10 Oct 2026, started from the command line 10 Oct, 20:59.",
  ],
  [
    "a history load the schedule started, waiting to run",
    {
      reason: "flow_running",
      flow: "bootstrap",
      first_day: "2011-06-22",
      last_day: "2026-10-10",
      started_by: "schedule",
      started_at: null,
    },
    "The history load is waiting to start: 22 Jun 2011 to 10 Oct 2026, queued by the schedule.",
  ],
  [
    "the database behind its migrations",
    { reason: "migration_behind", found: "0016", expected: "0017" },
    "The database is at migration 0016; this version expects 0017. An administrator runs the migrations first.",
  ],
  [
    "the models still building",
    { reason: "dbt_building", target: "full", sessions: [4182] },
    "The models are still being built in full. A sync starts once that build ends.",
  ],
])(
  "a refusal for %s is a sentence carrying its facts",
  (_, refusal, sentence) => {
    expect(refusalSentence(refusal)).toBe(sentence);
  },
);

test("a request names who asked and when, then the start that follows", () => {
  expect(requestLine(REQUEST)).toBe(
    "Requested 11 Oct 2026, 23:41 by Darshil Thakkar. Starting within about 30 seconds.",
  );
  expect(
    requestLine({
      ...REQUEST,
      status: "refused",
      refusal: { reason: "dbt_building" },
    }),
  ).toBe("Requested 11 Oct 2026, 23:41 by Darshil Thakkar.");
  expect(
    requestLine({
      ...REQUEST,
      status: "started",
      started_at: "2026-10-11T18:11:30+00:00",
    }),
  ).toBe(
    "5 to 11 Oct 2026. Started 11 Oct 2026, 23:41, requested by Darshil Thakkar.",
  );
});

test("a member reads the day the pages show and whether a sync runs", () => {
  const status: DataStatus = {
    state: "fresh",
    published_day: "2026-11-20",
    venues: [],
    last_run: null,
    stale_since: null,
    days_never_asked: 0,
    running: null,
    issue_captures: null,
  };
  expect(memberLine(status)).toBe("Figures for 20 Nov 2026. No sync running.");
  expect(memberLine({ ...status, state: "updating", running: RUNNING })).toBe(
    "Figures for 20 Nov 2026. A sync is running for 4 to 10 Oct 2026.",
  );
});
