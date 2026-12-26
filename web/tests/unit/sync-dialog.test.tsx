import { QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { QueryProvider } from "@/components/layout/QueryProvider";
import { SyncButton } from "@/components/layout/SyncButton";
import type { DataStatus } from "@/lib/data-status";
import { createQueryClient } from "@/lib/query";
import type { RecordedRun } from "@/lib/run-history";
import type { FlowRequest, SyncEstimate } from "@/lib/sync-requests";

// The client takes fetch and Request when created, so both are replaced before it loads.
const fetchMock = vi.hoisted(() => {
  class PageRequest extends Request {
    constructor(input: RequestInfo | URL, init?: RequestInit) {
      super(
        typeof input === "string"
          ? new URL(input, window.location.href)
          : input,
        init,
      );
    }
  }
  vi.stubGlobal("Request", PageRequest);
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  vi.stubGlobal("fetch", mock);
  return mock;
});

// The address the shell is at, and where closing the dialog sends it.
const address = vi.hoisted(() => ({ search: "", replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/screener",
  useRouter: () => ({ replace: address.replace }),
  useSearchParams: () => new URLSearchParams(address.search),
}));

beforeEach(() => {
  fetchMock.mockReset();
  address.search = "";
  address.replace.mockReset();
});
afterEach(cleanup);

const minutes = (count: number) => ({ minutes: count, seconds: count * 60 });
const days = (source_id: string, held: number) => ({
  source_id,
  first_day: "2026-10-05",
  days: 7,
  held,
  missing: 7 - held,
  to_request: 7 - held,
  asked_again: 2,
});

// The seven days ending 11 Oct 2026, timed by the three syncs before it.
function estimateOf(first_day: string, held: number): SyncEstimate {
  return {
    requests: {
      first_day,
      last_day: "2026-10-11",
      days: 7,
      duration: { minutes: 1, seconds: 16 },
      sources: [
        "bse_bhavcopy_equity",
        "nse_bhavcopy_equity",
        "bse_delivery",
        "nse_delivery",
      ].map((source) => days(source, held)),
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
}

const IDLE: DataStatus = {
  state: "fresh",
  published_day: "2026-10-09",
  venues: [],
  last_run: null,
  stale_since: null,
  days_never_asked: 0,
  running: null,
  issue_captures: null,
};

const RUNNING: DataStatus = {
  ...IDLE,
  state: "updating",
  running: {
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
  },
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

type Routes = Record<string, [number, unknown]>;

function answering(status: DataStatus, routes: Routes = {}): void {
  fetchMock.mockImplementation(async (request) => {
    const url = new URL(request?.url ?? "/", window.location.href);
    const path = url.pathname.replace(/^\/api/, "");
    const [code, body] = routes[`${request?.method} ${path}`] ?? [
      200,
      path === "/data/sync/estimate"
        ? url.searchParams.get("first_day") === "2026-10-07"
          ? estimateOf("2026-10-07", 3)
          : estimateOf("2026-10-05", 5)
        : status,
    ];
    return new Response(JSON.stringify(body), {
      status: code,
      headers: { "Content-Type": "application/json" },
    });
  });
}

function showButton(isAdmin: boolean) {
  render(
    <QueryProvider>
      <SyncButton isAdmin={isAdmin} />
    </QueryProvider>,
  );
}

const button = (name: string) => screen.getByRole("button", { name });

test("an admin's Sync button opens the estimate for the seven days ending today", async () => {
  answering(IDLE);
  showButton(true);

  fireEvent.click(await screen.findByRole("button", { name: "Sync" }));

  const dialog = await screen.findByRole("dialog", { name: "Sync" });
  expect(await within(dialog).findByText("About 33 minutes.")).toBeTruthy();
  expect([
    button("First day").textContent,
    button("Last day").textContent,
  ]).toEqual(["5 Oct 2026", "11 Oct 2026"]);
  const rows = within(within(dialog).getByRole("table")).getAllByRole("row");
  expect(rows.map((row) => row.textContent)).toEqual([
    "Daily fileDaysHeldTo requestAsked again",
    "BSE prices7522",
    "NSE prices7522",
    "BSE delivery7522",
    "NSE delivery7522",
  ]);
  expect(within(dialog).getByText("Times in India time")).toBeTruthy();
});

test("choosing another first day reads the estimate for that range", async () => {
  answering(IDLE);
  showButton(true);
  fireEvent.click(await screen.findByRole("button", { name: "Sync" }));
  await screen.findByText("About 33 minutes.");

  fireEvent.click(button("First day"));
  fireEvent.click(button("7 Oct 2026"));

  await waitFor(() =>
    expect(screen.getAllByRole("row").map((row) => row.textContent)).toContain(
      "BSE prices7342",
    ),
  );
});

test("a member's Sync button is off and reads no estimate", async () => {
  answering(IDLE);
  showButton(false);

  expect(button("Sync").hasAttribute("disabled")).toBe(true);
  expect(
    fetchMock.mock.calls.some(([request]) =>
      request?.url.includes("/data/sync/estimate"),
    ),
  ).toBe(false);
});

async function startFrom(routes: Routes) {
  answering(IDLE, routes);
  showButton(true);
  fireEvent.click(await screen.findByRole("button", { name: "Sync" }));
  const dialog = await screen.findByRole("dialog", { name: "Sync" });
  await within(dialog).findByText("About 33 minutes.");
  fireEvent.click(button("Start"));
  return dialog;
}

test("Start writes the request over the range and shows it waiting on every stage", async () => {
  const dialog = await startFrom({ "POST /data/sync": [202, REQUEST] });

  expect(
    await within(dialog).findByText(
      "Requested 11 Oct 2026, 23:41 by Darshil Thakkar. Starting within about 30 seconds.",
    ),
  ).toBeTruthy();
  expect(
    within(dialog)
      .getAllByRole("listitem")
      .map((item) => item.textContent),
  ).toEqual([
    "Prices",
    "Identity and trading days",
    "Delivery",
    "Corporate actions",
    "Names",
    "Models and their tests",
    "Features and their checks",
  ]);
  const posted = fetchMock.mock.calls.find(([r]) => r?.method === "POST");
  expect(await posted?.[0].json()).toEqual({
    first_day: "2026-10-05",
    last_day: "2026-10-11",
  });
});

test("a request already waiting opens in place of a second, its refusal as a sentence", async () => {
  const refused: FlowRequest = {
    ...REQUEST,
    status: "refused",
    refusal: {
      reason: "flow_running",
      flow: "sync",
      first_day: "2026-10-04",
      last_day: "2026-10-10",
      started_at: "2026-10-10T15:29:00+00:00",
    },
  };
  const dialog = await startFrom({
    "POST /data/sync": [
      409,
      { detail: { reason: "request_pending", request_id: 9 } },
    ],
    "GET /data/requests/9": [200, refused],
  });

  expect(
    await within(dialog).findByText(
      "Another sync is running: 4 to 10 Oct 2026, started 10 Oct, 20:59.",
    ),
  ).toBeTruthy();
  expect(within(dialog).getByText("Refused")).toBeTruthy();
  expect(
    within(dialog).getByText(
      "Nothing was started and nothing changed. The request is kept with its reason.",
    ),
  ).toBeTruthy();
  expect(within(dialog).queryByRole("button", { name: "Start" })).toBeNull();
});

test("a sync started elsewhere holds Start back and is named", async () => {
  const dialog = await startFrom({
    "POST /data/sync": [
      409,
      {
        detail: {
          reason: "flow_running",
          run_id: "terminal",
          flow: "sync",
          first_day: "2026-10-04",
          last_day: "2026-10-10",
          started_by: "command_line",
          started_at: "2026-10-10T15:29:00+00:00",
        },
      },
    ],
  });

  expect((await within(dialog).findByRole("alert")).textContent).toBe(
    "Another sync is running: 4 to 10 Oct 2026, started from the command line 10 Oct, 20:59.",
  );
});

test("a range the API refuses is said beside the days", async () => {
  const dialog = await startFrom({
    "POST /data/sync": [422, { detail: { reason: "after_today" } }],
  });

  expect((await within(dialog).findByRole("alert")).textContent).toBe(
    "The range ends after today in India",
  );
});

// The sync of 4 to 10 Oct as it ran at 21:15: five stages done, the models running.
const PROGRESS = {
  status: "running",
  current_stage: "models",
  time_left: { minutes: 11, seconds: 640 },
  stages: [
    ...["prices", "identity", "delivery", "actions", "names"].map((stage) => ({
      stage,
      state: "done",
    })),
    { stage: "models", state: "running" },
    { stage: "features", state: "pending" },
    { stage: "checks", state: "pending" },
  ],
  fetches: {
    first_day: "2026-10-04",
    last_day: "2026-10-10",
    years: null,
    failures: [],
    days: [
      {
        day: "2026-10-09",
        outcomes: {
          bse_bhavcopy_equity: "succeeded",
          nse_bhavcopy_equity: "succeeded",
          bse_delivery: "succeeded",
        },
        rows: {
          bse_bhavcopy_equity: 4683,
          nse_bhavcopy_equity: 2347,
          bse_delivery: 4651,
        },
      },
      {
        day: "2026-10-10",
        outcomes: {
          bse_bhavcopy_equity: "not_published",
          nse_bhavcopy_equity: "not_published",
          bse_delivery: "not_published",
          nse_delivery: "failed",
        },
        rows: {},
      },
    ],
  },
};

const STARTED: FlowRequest = {
  ...REQUEST,
  id: 7,
  first_day: "2026-10-04",
  last_day: "2026-10-10",
  status: "started",
  started_at: "2026-10-10T15:29:00+00:00",
};

test("while a sync runs the button names its stage and time left, and opens the run", async () => {
  answering(RUNNING, {
    "GET /data/requests/7": [200, STARTED],
    "GET /data/requests/7/progress": [200, PROGRESS],
  });
  showButton(true);

  fireEvent.click(
    await screen.findByRole("button", {
      name: "Syncing, models, about 14 min left",
    }),
  );

  const dialog = await screen.findByRole("dialog", { name: "Sync" });
  expect(
    await within(dialog).findByText(
      "4 to 10 Oct 2026. Started 10 Oct 2026, 20:59, requested by Darshil Thakkar.",
    ),
  ).toBeTruthy();
  expect(within(dialog).getByText("Running")).toBeTruthy();
  expect(
    (await within(dialog).findAllByRole("listitem")).map((item) => [
      item.getAttribute("data-state"),
      item.textContent,
    ]),
  ).toEqual([
    ["done", "Prices"],
    ["done", "Identity and trading days"],
    ["done", "Delivery"],
    ["done", "Corporate actions"],
    ["done", "Names"],
    [
      "running",
      "Models and their testsAbout 11 min left, from the median of the three syncs before this one",
    ],
    ["pending", "Features and their checks"],
    ["pending", "Checks"],
  ]);
  expect(
    within(within(dialog).getByRole("table"))
      .getAllByRole("row")
      .map((row) => row.textContent),
  ).toEqual([
    "DayBSE pricesNSE pricesBSE deliveryNSE delivery",
    "Fri 9 Oct 20264,6832,3474,651Pending",
    "Sat 10 Oct 2026Not publishedNot publishedNot publishedFailed",
  ]);
});

// The same sync started from the command line, which has no request.
const TERMINAL: DataStatus = {
  ...RUNNING,
  running: {
    ...(RUNNING.running as NonNullable<DataStatus["running"]>),
    request_id: null,
    run_id: "terminal",
    started_by: "command_line",
    stages: [
      { stage: "prices", state: "done" },
      { stage: "models", state: "running" },
    ],
  },
};

test("a sync started from the command line opens as it goes, with no Start or Cancel", async () => {
  answering(TERMINAL);
  showButton(true);
  fireEvent.click(
    await screen.findByRole("button", {
      name: "Syncing, models, about 14 min left",
    }),
  );

  const dialog = await screen.findByRole("dialog", { name: "Sync" });
  expect(
    within(dialog).getByText(
      "Started from the command line 10 Oct 2026, 20:59.",
    ),
  ).toBeTruthy();
  expect(within(dialog).getByText("4 to 10 Oct 2026")).toBeTruthy();
  expect(
    within(dialog)
      .getAllByRole("listitem")
      .map((item) => item.getAttribute("data-state")),
  ).toEqual(["done", "running"]);
  expect(within(dialog).queryByRole("button", { name: "Start" })).toBeNull();
  expect(
    within(dialog).queryByRole("button", { name: "Cancel sync" }),
  ).toBeNull();
});

test("a sync started elsewhere stays shown once it ends, until its report is recorded", async () => {
  answering(TERMINAL);
  const client = createQueryClient();
  render(
    <QueryClientProvider client={client}>
      <SyncButton isAdmin />
    </QueryClientProvider>,
  );
  fireEvent.click(await screen.findByRole("button", { name: /^Syncing/ }));
  const dialog = await screen.findByRole("dialog", { name: "Sync" });

  answering(IDLE, {
    "GET /data/runs": [
      200,
      { runs: [], days_never_asked: [], published_instruments: 0 },
    ],
  });
  await client.invalidateQueries();

  expect(
    await within(dialog).findByText(
      "This sync is no longer seen running, and its result is not recorded yet.",
    ),
  ).toBeTruthy();
  expect(within(dialog).queryByRole("button", { name: "Start" })).toBeNull();
});

test("a dialog opened by its address forgets a sync that ended once it is closed", async () => {
  address.search = "sync=1";
  answering(TERMINAL);
  const client = createQueryClient();
  const button = (
    <QueryClientProvider client={client}>
      <SyncButton isAdmin />
    </QueryClientProvider>
  );
  const { rerender } = render(button);
  const dialog = await screen.findByRole("dialog", { name: "Sync" });
  await within(dialog).findByText(/^Started from the command line/);

  fireEvent.click(within(dialog).getAllByRole("button", { name: "Close" })[1]);
  address.search = "";
  rerender(
    <QueryClientProvider client={client}>
      <SyncButton isAdmin />
    </QueryClientProvider>,
  );
  answering(IDLE);
  await client.invalidateQueries();
  fireEvent.click(await screen.findByRole("button", { name: "Sync" }));

  expect(await screen.findByRole("button", { name: "Start" })).toBeTruthy();
});

test("a member sees a sync running on a button that stays off", async () => {
  answering(TERMINAL);
  showButton(false);

  expect(
    (
      await screen.findByRole("button", {
        name: "Syncing, models, about 14 min left",
      })
    ).hasAttribute("disabled"),
  ).toBe(true);
});

test("returning to the page reads the status again at once", async () => {
  answering(IDLE);
  showButton(true);
  await screen.findByRole("button", { name: "Sync" });
  await waitFor(() => expect(fetchMock.mock.calls.length).toBeGreaterThan(0));

  answering(TERMINAL);
  window.dispatchEvent(new Event("visibilitychange"));

  expect(await screen.findByRole("button", { name: /^Syncing/ })).toBeTruthy();
});

test("a member opening the dialog by its address reads why there is no Start", async () => {
  address.search = "view=3&sync=1";
  answering(IDLE);
  showButton(false);

  const dialog = await screen.findByRole("dialog", { name: "Sync" });
  expect(within(dialog).getByText("Only an admin starts a sync.")).toBeTruthy();
  expect(
    await within(dialog).findByText("Figures for 9 Oct 2026. No sync running."),
  ).toBeTruthy();
  expect(within(dialog).getByText("Fresh")).toBeTruthy();
  expect(within(dialog).queryByRole("button", { name: "Start" })).toBeNull();

  fireEvent.click(within(dialog).getAllByRole("button", { name: "Close" })[1]);
  expect(address.replace).toHaveBeenCalledWith("/screener?view=3", {
    scroll: false,
  });
  expect(
    fetchMock.mock.calls.some(([request]) =>
      request?.url.includes("/data/sync/estimate"),
    ),
  ).toBe(false);
});

test("an admin opening the dialog by its address reads the estimate", async () => {
  address.search = "sync=1";
  answering(IDLE);
  showButton(true);

  const dialog = await screen.findByRole("dialog", { name: "Sync" });
  expect(await within(dialog).findByText("About 33 minutes.")).toBeTruthy();
});

test("Cancel sync asks first, then the run stops after the step under way", async () => {
  answering(RUNNING, {
    "GET /data/requests/7": [200, STARTED],
    "GET /data/requests/7/progress": [200, PROGRESS],
    "POST /data/requests/7/cancel": [202, { ...STARTED, is_cancelling: true }],
  });
  showButton(true);
  fireEvent.click(
    await screen.findByRole("button", {
      name: "Syncing, models, about 14 min left",
    }),
  );
  const dialog = await screen.findByRole("dialog", { name: "Sync" });
  fireEvent.click(
    await within(dialog).findByRole("button", { name: "Cancel sync" }),
  );

  const confirm = await screen.findByRole("dialog", {
    name: "Cancel the sync",
  });
  expect(
    within(confirm)
      .getAllByRole("listitem")
      .map((item) => item.textContent),
  ).toEqual([
    "Days already stored stay stored",
    "The pages keep showing 9 Oct 2026",
    "The models and features of this run are not built",
  ]);
  fireEvent.click(within(confirm).getByRole("button", { name: "Cancel sync" }));

  expect(
    await within(dialog).findByText(
      "Stops after the step under way: models and their tests.",
    ),
  ).toBeTruthy();
  expect(within(dialog).getByText("Cancelling")).toBeTruthy();
  expect(
    within(dialog).queryByRole("button", { name: "Cancel sync" }),
  ).toBeNull();
});

test("a cancelled run keeps its stored days and marks where it stopped", async () => {
  const cancelled: FlowRequest = {
    ...REQUEST,
    status: "cancelled",
    is_cancelling: true,
    started_at: "2026-10-11T18:11:30+00:00",
    finished_at: "2026-10-11T18:16:00+00:00",
  };
  const stopped = {
    ...PROGRESS,
    status: "cancelled",
    time_left: null,
    stages: PROGRESS.stages.map((row) =>
      row.state === "running" ? { ...row, state: "pending" } : row,
    ),
  };
  const dialog = await startFrom({
    "POST /data/sync": [
      409,
      { detail: { reason: "request_pending", request_id: 9 } },
    ],
    "GET /data/requests/9": [200, cancelled],
    "GET /data/requests/9/progress": [200, stopped],
  });

  expect(
    await within(dialog).findByText(
      "Days already stored stay stored. The pages keep showing 9 Oct 2026.",
    ),
  ).toBeTruthy();
  expect(
    (await within(dialog).findAllByRole("listitem"))
      .slice(5)
      .map((item) => [item.getAttribute("data-state"), item.textContent]),
  ).toEqual([
    [
      "skipped",
      "Models and their testsStopped at 23:46; nothing it wrote was publishedCancelled",
    ],
    ["skipped", "Features and their checksNot run"],
    ["skipped", "ChecksNot run"],
  ]);
});

test("a finished sync shows its run's report as recorded", async () => {
  const daily = { published: 5, unpublished: 2, failed: 0, rechecked: 2 };
  const run: RecordedRun = {
    run_id: "run-9",
    flow: "sync",
    first_day: "2026-10-05",
    last_day: "2026-10-11",
    started_at: "2026-10-11T18:11:30+00:00",
    ended_at: "2026-10-11T18:29:32+00:00",
    duration_seconds: 1082,
    outcome: "succeeded",
    counts: {
      bse_bhavcopy: daily,
      nse_bhavcopy: daily,
      bse_delivery: daily,
      nse_delivery: daily,
    },
    checks_passed: 131,
    failures: [],
    warned_checks: [{ name: "assert_delivery_never_exceeds_volume", rows: 16 }],
    failed_checks: [],
    failed_steps: [],
    failed_stages: [],
    unmaterialized: [],
    requested_by: "Darshil Thakkar",
  };
  const finished: FlowRequest = {
    ...REQUEST,
    status: "finished",
    started_at: run.started_at,
    finished_at: run.ended_at,
    runs: [
      {
        run_id: "run-9",
        first_day: "2026-10-05",
        last_day: "2026-10-11",
        outcome: "succeeded",
      },
    ],
  };
  const dialog = await startFrom({
    "POST /data/sync": [
      409,
      { detail: { reason: "request_pending", request_id: 9 } },
    ],
    "GET /data/requests/9": [200, finished],
    "GET /data/runs": [
      200,
      { runs: [run], days_never_asked: [], published_instruments: 0 },
    ],
  });

  expect(
    await within(dialog).findByText("11 Oct 2026, 23:41 to 23:59, 18 min 2 s."),
  ).toBeTruthy();
  expect(within(dialog).getByText("Succeeded")).toBeTruthy();
  expect(
    within(
      within(dialog).getByRole("table", {
        name: "Daily file counts from this sync",
      }),
    ).getAllByRole("row")[1].textContent,
  ).toBe("Published5555");
  expect(
    within(dialog).getByText("131 passed, 1 warned, 0 failed"),
  ).toBeTruthy();
  expect(
    within(dialog).getByText("assert_delivery_never_exceeds_volume"),
  ).toBeTruthy();
});
