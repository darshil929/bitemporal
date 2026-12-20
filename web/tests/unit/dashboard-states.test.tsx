import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import DashboardLoading from "@/app/(app)/(dashboard)/loading";
import DashboardPage from "@/app/(app)/(dashboard)/page";

const NO_MOVERS = { rows: [], below_gate: [], more_below_gate: 0 };
const ANSWERS: Record<string, unknown> = {
  "/market/day": {
    published_day: "2026-12-04",
    published_at: "2026-12-05T13:16:29Z",
    venues: [{ venue: "BSE", is_complete: true }],
    last_complete_day: "2026-12-04",
  },
  "/market/summary": {
    day: "2026-12-04",
    breadth: null,
    moved_up: NO_MOVERS,
    moved_down: NO_MOVERS,
    breadth_sources: [],
    mover_sources: [],
  },
  "/attention": {
    published_day: "2026-12-04",
    alerts: [],
    incomplete_sessions: [],
    divergences: [],
    superseded: [],
    unhandled_actions: [],
  },
  "/watchlists": [],
  "/data/status": null,
};
const SUMMARY_FAILED = "Breadth and movers could not be loaded";

const api = vi.hoisted(() => ({
  failing: [] as string[],
  refresh: () => {},
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh: api.refresh }),
}));
vi.mock("@/app/(app)/watchlist/AddInstrumentPopover", () => ({
  AddInstrumentPopover: () => null,
}));
vi.mock("@/lib/page-access", () => ({
  requireSession: async () => ({ role: "member" }),
}));
vi.mock("@/lib/server-api-client", () => ({
  serverApiClient: async () => ({
    GET: async (path: string) =>
      api.failing.includes(path)
        ? { error: {}, response: new Response(null, { status: 503 }) }
        : {
            data: ANSWERS[path],
            response: new Response(null, { status: 200 }),
          },
  }),
}));

beforeEach(() => Object.assign(api, { failing: [], refresh: vi.fn() }));
afterEach(cleanup);

test("a failed summary read leaves breadth and both movers cards with a retry, the rest in place", async () => {
  api.failing = ["/market/summary"];
  render(await DashboardPage());

  expect(screen.getAllByText(SUMMARY_FAILED)).toHaveLength(3);
  for (const card of ["Breadth", "Moved most, up", "Moved most, down"]) {
    expect(screen.getByRole("heading", { name: card })).toBeDefined();
  }
  expect(
    screen.getByText(
      "No alert triggered, no incomplete day and no data flagged on 4 Dec 2026.",
    ),
  ).toBeDefined();
  expect(screen.getByText("No instruments in the watchlist")).toBeDefined();

  fireEvent.click(screen.getAllByRole("button", { name: "Retry" })[0]);
  expect(api.refresh).toHaveBeenCalledOnce();
});

test("the feed, the watchlist and the day each fail on their own", async () => {
  api.failing = ["/attention", "/watchlists", "/market/day"];
  render(await DashboardPage());

  expect(screen.getByText("Needs attention could not be loaded")).toBeDefined();
  expect(screen.getByText("The watchlist could not be loaded")).toBeDefined();
  expect(
    screen.getAllByText(
      "The request to the API failed. Figures shown elsewhere on the page are unaffected.",
    ),
  ).toHaveLength(2);
  expect(screen.queryByText("BSE complete")).toBeNull();
  expect(screen.getByRole("heading", { name: "Breadth" })).toBeDefined();
  expect(screen.queryByText(SUMMARY_FAILED)).toBeNull();
});

test("while the reads are in flight the page holds the header and two cards' shape", () => {
  render(<DashboardLoading />);

  expect(screen.getByRole("status").textContent).toBe("Loading the dashboard");
});
