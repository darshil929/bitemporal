import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import WatchlistError from "@/app/(app)/watchlist/error";
import WatchlistLoading from "@/app/(app)/watchlist/loading";
import WatchlistPage from "@/app/(app)/watchlist/page";
import type { DataStatus } from "@/lib/data-status";
import type { Watchlist, WatchlistRows } from "@/lib/watchlist";

const FRESH: DataStatus = {
  state: "fresh",
  published_day: "2025-12-31",
  stale_since: null,
  venues: [],
  last_run: null,
  running: null,
  days_never_asked: 0,
  issue_captures: null,
};

const listOf = (id: number, name: string, is_default: boolean): Watchlist => ({
  id,
  name,
  is_default,
  created_at: "2025-12-01T00:00:00Z",
  updated_at: "2025-12-01T00:00:00Z",
  entries: [],
});

const CORE = {
  ...listOf(2, "Core", false),
  entries: [{ isin: "INE040A01034" } as Watchlist["entries"][number]],
};
const LISTS = [listOf(1, "Watchlist", true), CORE];

const ROWS: WatchlistRows = {
  watchlist_id: 2,
  name: "Core",
  is_default: false,
  published_day: "2025-12-31",
  previous_day: "2025-12-30",
  triggered: 0,
  sources: [],
  rows: [{ entry_id: 1 } as WatchlistRows["rows"][number]],
};

const api = vi.hoisted(() => ({
  role: "member" as "admin" | "member",
  lists: [] as Watchlist[],
  rows: null as WatchlistRows | null,
  status: null as DataStatus | null,
  requestedId: null as number | null,
}));

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/lib/page-access", () => ({
  requireSession: async () => ({ role: api.role }),
}));
vi.mock("@/app/(app)/watchlist/AddInstrumentPopover", () => {
  type Adding = { watchlistId: number | null; listedIsins: string[] };
  const shown = ({ watchlistId, listedIsins }: Adding) =>
    `${watchlistId}: ${listedIsins.join(" ")}`;
  return {
    AddInstrumentPopover: (props: Adding) => (
      <div data-testid="add-popover">{shown(props)}</div>
    ),
    AddInstrumentField: (props: Adding) => (
      <div data-testid="add-field">{shown(props)}</div>
    ),
  };
});
vi.mock("@/app/(app)/watchlist/WatchlistTable", () => ({
  WatchlistTable: ({ data }: { data: WatchlistRows }) => (
    <div data-testid="watchlist-table">
      {`${data.name}: ${data.rows.length}`}
    </div>
  ),
}));
vi.mock("@/lib/server-api-client", () => ({
  serverApiClient: async () => ({
    GET: async (
      path: string,
      options?: { params?: { path?: { watchlist_id: number } } },
    ) => {
      const response = new Response(null, { status: 200 });
      if (path === "/watchlists") return { data: api.lists, response };
      if (path === "/data/status") return { data: api.status, response };
      api.requestedId = options?.params?.path?.watchlist_id ?? null;
      return { data: api.rows, response };
    },
  }),
}));

beforeEach(() =>
  Object.assign(api, {
    role: "member",
    lists: LISTS,
    rows: ROWS,
    status: FRESH,
    requestedId: null,
  }),
);
afterEach(cleanup);

test("renders the selected list, previous-day note, and rows table", async () => {
  render(await WatchlistPage({ searchParams: Promise.resolve({ list: "2" }) }));

  expect(api.requestedId).toBe(2);
  expect(screen.getByRole("heading", { name: "Watchlist" })).toBeDefined();
  expect(screen.getByText("31 Dec 2025")).toBeDefined();
  expect(
    screen.getByText("Changes against 30 Dec 2025, the previous trading day"),
  ).toBeDefined();
  expect(screen.getByTestId("watchlist-table").textContent).toBe("Core: 1");
  expect(screen.getByTestId("add-popover").textContent).toBe("2: INE040A01034");
  expect(screen.queryByRole("link", { name: "Open the run" })).toBeNull();
});

test("renders empty state for an empty list and for a person with no lists yet", async () => {
  api.rows = { ...ROWS, rows: [] };
  render(await WatchlistPage({ searchParams: Promise.resolve({ list: "2" }) }));
  expect(screen.getByText("No instruments in the Core list")).toBeDefined();
  expect(
    screen.getByText(
      "Add an instrument to follow its daily change against the previous trading day, on either venue it trades at, with an optional alert.",
    ),
  ).toBeDefined();
  expect(screen.getByTestId("add-field").textContent).toBe("2: INE040A01034");

  cleanup();
  api.lists = [];
  render(await WatchlistPage({ searchParams: Promise.resolve({}) }));
  expect(screen.getByText("No instruments in the watchlist")).toBeDefined();
  expect(
    screen.getAllByTestId("add-popover").map((add) => add.textContent),
  ).toEqual(["null: ", "null: "]);
  expect(screen.getByText("31 Dec 2025")).toBeDefined();
});

test("renders failed and stale sync banners, linking admins to data status", async () => {
  api.role = "admin";
  api.status = {
    ...FRESH,
    state: "failed",
    published_day: "2026-10-09",
    last_run: {
      flow: "sync",
      first_day: "2026-10-10",
      last_day: "2026-10-12",
      started_at: "2026-10-12T15:20:00Z",
      ended_at: "2026-10-12T15:50:00Z",
      outcome: "failed",
      checks_passed: 0,
      warned_checks: 0,
      failed_checks: 0,
      failed_fetches: 0,
      failed_steps: ["dbt_models"],
      failed_stages: ["models"],
    },
  };
  render(await WatchlistPage({ searchParams: Promise.resolve({}) }));
  expect(
    screen.getByText(
      "Figures are for 9 Oct 2026. The sync of 12 Oct failed: the models step failed.",
    ),
  ).toBeDefined();
  expect(
    screen.getByRole("link", { name: "Open the run" }).getAttribute("href"),
  ).toBe("/data");

  cleanup();
  api.role = "member";
  api.status = {
    ...FRESH,
    state: "stale",
    published_day: "2026-10-09",
    stale_since: "2026-10-12",
  };
  render(await WatchlistPage({ searchParams: Promise.resolve({}) }));
  expect(
    screen.getByText(
      "Figures are for 9 Oct 2026. Mon 12 Oct 2026 has no figures, and its morning sync time has passed.",
    ),
  ).toBeDefined();
  expect(screen.queryByRole("link", { name: "Open data status" })).toBeNull();
});

test("renders a five-row loading skeleton", () => {
  render(<WatchlistLoading />);
  expect(screen.getByRole("status").textContent).toContain("Loading watchlist");
});

test("a failed read says so and retries the page's reads", () => {
  const retry = vi.fn();
  render(<WatchlistError error={new Error("503")} unstable_retry={retry} />);

  expect(screen.getByText("The watchlist could not be loaded")).toBeDefined();
  expect(
    screen.getByText(
      "The request to the API failed. Figures shown elsewhere on the page are unaffected.",
    ),
  ).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(retry).toHaveBeenCalledOnce();
});
