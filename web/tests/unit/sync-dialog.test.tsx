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
import type { SyncEstimate } from "@/lib/sync-requests";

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

beforeEach(() => fetchMock.mockReset());
afterEach(cleanup);

const minutes = (count: number) => ({ minutes: count, seconds: count * 60 });
const days = (source_id: string, held: number) => ({
  source_id,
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
      duration: { minutes: 1, seconds: 16 },
      sources: [
        "bse_bhavcopy",
        "nse_bhavcopy",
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
};

function answering(status: DataStatus): void {
  fetchMock.mockImplementation(async (request) => {
    const url = new URL(request?.url ?? "/", window.location.href);
    const body = url.pathname.endsWith("/data/sync/estimate")
      ? url.searchParams.get("first_day") === "2026-10-07"
        ? estimateOf("2026-10-07", 3)
        : estimateOf("2026-10-05", 5)
      : status;
    return new Response(JSON.stringify(body), {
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
