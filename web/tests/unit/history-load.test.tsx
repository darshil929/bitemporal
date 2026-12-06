import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { HistoryLoad } from "@/app/(signed-out)/setup/HistoryLoad";
import { QueryProvider } from "@/components/layout/QueryProvider";
import type { DataStatus } from "@/lib/data-status";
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
