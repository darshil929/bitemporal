import { QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { HistoryLoad } from "@/app/(signed-out)/setup/HistoryLoad";
import { QueryProvider } from "@/components/layout/QueryProvider";
import type { DataStatus } from "@/lib/data-status";
import { BROWSER_CAN_CLOSE } from "@/lib/history-load";
import { createQueryClient } from "@/lib/query";
import type { FlowRequest } from "@/lib/sync-requests";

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
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  vi.stubGlobal("fetch", mock);
  return mock;
});

beforeEach(() => fetchMock.mockReset());
afterEach(cleanup);

const EMPTY: DataStatus = {
  state: "unknown",
  published_day: null,
  venues: [],
  last_run: null,
  stale_since: null,
  days_never_asked: 0,
  running: null,
  issue_captures: null,
};

const ESTIMATE = {
  fixed: null,
  windows: [
    ["2024-12-06", "2026-12-05", 730],
    ["2011-06-22", "2024-12-05", 4916],
  ].map(([first_day, last_day, days]) => ({
    first_day,
    last_day,
    days,
    duration: { minutes: 25, seconds: 1460 },
    sources: [],
  })),
};

const REQUEST: FlowRequest = {
  id: 4,
  flow: "bootstrap",
  first_day: "2011-06-22",
  last_day: "2026-12-05",
  status: "requested",
  is_cancelling: false,
  requested_by: "Meera Rao",
  requested_at: "2026-12-05T18:11:00+00:00",
  started_at: null,
  finished_at: null,
  refusal: null,
  runs: [],
};

type Routes = Record<string, [number, unknown]>;

function answering(routes: Routes): void {
  fetchMock.mockImplementation(async (request) => {
    const url = new URL(request?.url ?? "/", window.location.href);
    const path = url.pathname.replace(/^\/api/, "");
    const [code, body] = routes[`${request?.method} ${path}`] ?? [404, {}];
    return new Response(JSON.stringify(body), {
      status: code,
      headers: { "Content-Type": "application/json" },
    });
  });
}

function showHistoryLoad() {
  render(
    <QueryProvider>
      <HistoryLoad />
    </QueryProvider>,
  );
}

test("Start loading requests the whole history and shows the request waiting", async () => {
  answering({
    "GET /data/status": [200, EMPTY],
    "GET /data/bootstrap/estimate": [200, ESTIMATE],
    "POST /data/bootstrap": [202, REQUEST],
  });
  showHistoryLoad();

  await screen.findByText("Recent years");
  fireEvent.click(screen.getByRole("button", { name: "Start loading" }));

  expect(
    await screen.findByText(
      "Requested 5 Dec 2026, 23:41 by Meera Rao. Starting within about 30 seconds.",
    ),
  ).toBeTruthy();
  expect(
    screen.getByText(
      "The browser can close. The load carries on, and this page shows where it stands when reopened.",
    ),
  ).toBeTruthy();
  expect(screen.getAllByRole("listitem")).toHaveLength(7);
  expect(screen.queryByRole("button", { name: "Start loading" })).toBeNull();
});

test("a history load already running shows where it stands when the page opens", async () => {
  const started = {
    ...REQUEST,
    status: "started",
    started_at: "2026-12-05T18:11:30+00:00",
  };
  answering({
    "GET /data/status": [
      200,
      {
        ...EMPTY,
        state: "updating",
        running: {
          request_id: 4,
          run_id: "run",
          started_by: "request",
          stages: [],
          flow: "bootstrap",
          first_day: "2024-12-06",
          last_day: "2026-12-05",
          status: "running",
          requested_at: REQUEST.requested_at,
          started_at: started.started_at,
          current_stage: "prices",
          time_left: null,
        },
      },
    ],
    "GET /data/requests/4": [200, started],
    "GET /data/requests/4/progress": [
      200,
      {
        status: "running",
        current_stage: "prices",
        time_left: null,
        stages: [
          { stage: "prices", state: "running" },
          { stage: "models", state: "pending" },
        ],
        fetches: null,
      },
    ],
  });
  showHistoryLoad();

  expect(await screen.findByText("Running")).toBeTruthy();
  expect(
    (await screen.findAllByRole("listitem")).map((item) => item.textContent),
  ).toEqual(["Prices", "Models and their tests"]);
  expect(screen.queryByRole("button", { name: "Start loading" })).toBeNull();
});

test("a history load the API does not take says so beside Start", async () => {
  answering({
    "GET /data/status": [200, EMPTY],
    "GET /data/bootstrap/estimate": [200, ESTIMATE],
    "POST /data/bootstrap": [
      503,
      { detail: { reason: "market_data_updating" } },
    ],
  });
  showHistoryLoad();

  await screen.findByText("Recent years");
  fireEvent.click(screen.getByRole("button", { name: "Start loading" }));

  expect(
    await screen.findByText(
      "The history load could not be requested. Try again.",
    ),
  ).toBeTruthy();
});

test("a sync started elsewhere holds the history load back and is named", async () => {
  answering({
    "GET /data/status": [200, EMPTY],
    "GET /data/bootstrap/estimate": [200, ESTIMATE],
    "POST /data/bootstrap": [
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
  showHistoryLoad();

  await screen.findByText("Recent years");
  fireEvent.click(screen.getByRole("button", { name: "Start loading" }));

  expect((await screen.findByRole("alert")).textContent).toBe(
    "Another sync is running: 4 to 10 Oct 2026, started from the command line 10 Oct, 20:59.",
  );
});

const RUNNING_STATUS = (request_id: number | null): DataStatus => ({
  ...EMPTY,
  state: "updating",
  running: {
    request_id,
    run_id: "loading",
    started_by: request_id === null ? "command_line" : "request",
    stages: [{ stage: "prices", state: "running" }],
    flow: "bootstrap",
    first_day: "2024-12-06",
    last_day: "2026-12-05",
    status: "running",
    requested_at: REQUEST.requested_at,
    started_at: "2026-12-05T18:11:30+00:00",
    current_stage: "prices",
    time_left: null,
  },
});

test("a history load started elsewhere shows as it goes, with no Start", async () => {
  answering({
    "GET /data/status": [200, RUNNING_STATUS(null)],
    "GET /data/bootstrap/estimate": [200, ESTIMATE],
  });
  showHistoryLoad();

  expect(
    await screen.findByText("Started from the command line 5 Dec 2026, 23:41."),
  ).toBeTruthy();
  expect(screen.getByRole("listitem").textContent).toBe("Prices");
  expect(screen.queryByRole("button", { name: "Start loading" })).toBeNull();
  expect(
    fetchMock.mock.calls.some(([request]) =>
      request?.url.includes("/data/requests/"),
    ),
  ).toBe(false);
});

test.each([
  [null, "button", "Back to the estimate"],
  ["2026-12-04", "link", "Open Bitemporal"],
])(
  "a history load started elsewhere that ended with figures for %s leads on",
  async (published_day, role, name) => {
    const load = (running: DataStatus["running"]): void =>
      answering({
        "GET /data/status": [200, { ...EMPTY, published_day, running }],
        "GET /data/bootstrap/estimate": [200, ESTIMATE],
        "GET /data/runs": [
          200,
          { runs: [], days_never_asked: [], published_instruments: 0 },
        ],
      });
    load(RUNNING_STATUS(null).running);
    const client = createQueryClient();
    render(
      <QueryClientProvider client={client}>
        <HistoryLoad />
      </QueryClientProvider>,
    );
    await screen.findByText(BROWSER_CAN_CLOSE);

    load(null);
    await client.invalidateQueries();

    const next = await screen.findByRole(role, { name });
    expect(screen.queryByText(BROWSER_CAN_CLOSE)).toBeNull();
    if (role === "button") {
      fireEvent.click(next);
      expect(
        await screen.findByRole("button", { name: "Start loading" }),
      ).toBeTruthy();
    }
  },
);

test("going back to the estimate reads it again and drops the refusal", async () => {
  const refused = {
    reason: "flow_running",
    flow: "bootstrap",
    started_at: "2026-12-05T18:11:30+00:00",
  };
  const answers = (running: DataStatus["running"]): Routes => ({
    "GET /data/status": [200, { ...EMPTY, running }],
    "GET /data/bootstrap/estimate": [200, ESTIMATE],
    "GET /data/runs": [
      200,
      { runs: [], days_never_asked: [], published_instruments: 0 },
    ],
    "POST /data/bootstrap": [409, { detail: refused }],
  });
  answering(answers(null));
  const client = createQueryClient();
  render(
    <QueryClientProvider client={client}>
      <HistoryLoad />
    </QueryClientProvider>,
  );
  await screen.findByText("Recent years");
  answering(answers(RUNNING_STATUS(null).running));
  fireEvent.click(screen.getByRole("button", { name: "Start loading" }));
  await screen.findByText(BROWSER_CAN_CLOSE);
  answering(answers(null));
  const status = { queryKey: ["get", "/data/status"] };
  await client.invalidateQueries(status);
  const back = await screen.findByRole("button", {
    name: "Back to the estimate",
  });
  fetchMock.mockClear();

  fireEvent.click(back);

  await screen.findByRole("button", { name: "Start loading" });
  expect(screen.queryByRole("alert")).toBeNull();
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(([request]) =>
        request?.url.endsWith("/data/bootstrap/estimate"),
      ),
    ).toBe(true),
  );
});

const YEARS = {
  first_day: "2024-12-06",
  last_day: "2026-12-05",
  days: null,
  failures: [],
  years: [
    {
      year: 2025,
      days: 365,
      answered: { bse_bhavcopy_equity: 365, nse_bhavcopy_equity: 365 },
      failed: { bse_bhavcopy_equity: 2 },
    },
  ],
};

function loading(runs: FlowRequest["runs"], extra: Routes = {}): void {
  const started = {
    ...REQUEST,
    status: "started",
    started_at: "2026-12-05T18:11:30+00:00",
    runs,
  };
  answering({
    "GET /data/status": [200, RUNNING_STATUS(4)],
    "GET /data/bootstrap/estimate": [200, ESTIMATE],
    "GET /data/requests/4": [200, started],
    "GET /data/requests/4/progress": [
      200,
      {
        status: "running",
        current_stage: "prices",
        time_left: null,
        stages: [{ stage: "prices", state: "running" }],
        fetches: YEARS,
      },
    ],
    ...extra,
  });
  showHistoryLoad();
}

test("the recent years load with each file's days by year, the older years waiting", async () => {
  loading([]);

  expect(
    await screen.findByText(
      "6 Dec 2024 to 5 Dec 2026, 730 days. Started 5 Dec 2026, 23:41 by Meera Rao. Times in India time.",
    ),
  ).toBeTruthy();
  const rows = (await screen.findAllByRole("row")).map(
    (row) => row.textContent,
  );
  expect(rows[1]).toBe("2025365365, 2 failed36500");
  expect(screen.getByText("Waiting")).toBeTruthy();
  expect(screen.getByText("Starts when the recent years finish.")).toBeTruthy();
});

test("once the recent years land the application opens while the older years load", async () => {
  loading(
    [
      {
        run_id: "recent",
        first_day: "2024-12-06",
        last_day: "2026-12-05",
        outcome: "succeeded",
      },
    ],
    {
      "GET /data/runs": [
        200,
        {
          days_never_asked: [],
          published_instruments: 0,
          runs: [
            {
              run_id: "recent",
              outcome: "succeeded",
              failed_steps: [],
              failed_stages: [],
              failures: [],
              failed_checks: [],
              warned_checks: [],
            },
          ],
        },
      ],
    },
  );

  expect(
    await screen.findByRole("link", { name: "Open Bitemporal" }),
  ).toHaveProperty("href", "http://localhost:3000/");
  expect(
    screen.getByText("6 Dec 2024 to 5 Dec 2026. The application is open."),
  ).toBeTruthy();
  expect(
    screen.getByText(
      "22 Jun 2011 to 5 Dec 2024, 4,916 days. Loading now; the application is open.",
    ),
  ).toBeTruthy();
});

test("a source that refused is named above the windows, each failed fetch listed as stored", async () => {
  loading([], {
    "GET /data/requests/4/progress": [
      200,
      {
        status: "running",
        current_stage: "actions",
        time_left: null,
        stages: [{ stage: "actions", state: "running" }],
        fetches: {
          ...YEARS,
          failures: [
            {
              source: "bse_bhavcopy_equity",
              key: "2016-12-08",
              detail: "file carried the prices of 2016-11-28",
            },
            {
              source: "bse_corporate_actions",
              key: "20240101-20241231",
              detail: "bse_corporate_actions did not serve",
            },
          ],
        },
      },
    ],
  });

  expect(
    await screen.findByText(
      "BSE corporate actions did not answer every request. The load carries on, and the next sync asks again.",
    ),
  ).toBeTruthy();
  const table = screen.getByRole("table", {
    name: "Fetches that failed, with their reasons as stored",
  });
  expect(
    Array.from(table.querySelectorAll("tbody tr")).map(
      (row) => row.textContent,
    ),
  ).toEqual([
    "BSE pricesThu 8 Dec 2016file carried the prices of 2016-11-28",
    "BSE corporate actions20240101-20241231bse_corporate_actions did not serve",
  ]);
});

test("a finished load reads the recent years' checks and lists the older years' failed days", async () => {
  const record = (run_id: string, outcome: string, failures: unknown[]) => ({
    run_id,
    outcome,
    checks_passed: 131,
    warned_checks: [
      { name: "assert_capital_actions_reported_by_both_venues", rows: 15 },
    ],
    failed_checks: [],
    failed_steps: [],
    failed_stages: [],
    failures,
  });
  const runs: FlowRequest["runs"] = [
    {
      run_id: "recent",
      first_day: "2024-12-06",
      last_day: "2026-12-05",
      outcome: "succeeded",
    },
    {
      run_id: "older",
      first_day: "2011-06-22",
      last_day: "2024-12-05",
      outcome: "failed",
    },
  ];
  loading(runs, {
    "GET /data/requests/4": [
      200,
      {
        ...REQUEST,
        status: "finished",
        started_at: REQUEST.requested_at,
        runs,
      },
    ],
    "GET /data/runs": [
      200,
      {
        days_never_asked: [],
        published_instruments: 0,
        runs: [
          record("recent", "succeeded", []),
          record("older", "failed", [
            {
              source: "bse_bhavcopy",
              key: "2016-12-09",
              detail: "file carried the prices of 2016-11-28",
            },
          ]),
        ],
      },
    ],
  });

  expect(
    await screen.findByText(
      "6 Dec 2024 to 5 Dec 2026. Checks 131 passed, 1 warned, 0 failed.",
    ),
  ).toBeTruthy();
  expect(
    screen.getByText(
      "22 Jun 2011 to 5 Dec 2024, 4,916 days. The failed days are listed with their reasons.",
    ),
  ).toBeTruthy();
  expect(screen.getByText("Fri 9 Dec 2016")).toBeTruthy();
});
