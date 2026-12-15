import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import ScreenerPage from "@/app/(app)/screener/page";
import type { SavedView } from "@/lib/saved-views";
import type { Screen } from "@/lib/screener-page";

const api = vi.hoisted(() => ({
  query: null as Record<string, unknown> | null,
  status: 200,
  screen: {} as Partial<Screen>,
  error: undefined as { detail: { reason: string; part?: string } } | undefined,
  views: [] as SavedView[],
}));

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/lib/page-access", () => ({ requireSession: async () => ({}) }));
vi.mock("@/app/(app)/screener/ScreenerTable", () => ({
  ScreenerTable: ({
    rows,
    footer,
  }: {
    rows?: Screen["rows"];
    footer: React.ReactNode;
  }) => (
    <div data-testid="screener-table">
      {`${rows?.length ?? 0} rows`}
      {footer}
    </div>
  ),
}));
vi.mock("@/lib/server-api-client", () => ({
  serverApiClient: async () => ({
    GET: async (
      path: string,
      options?: { params: { query: Record<string, unknown> } },
    ) => {
      if (path === "/screener/views") {
        return { data: api.views, response: new Response(null) };
      }
      api.query = options?.params.query ?? null;
      const response = new Response(null, { status: api.status });
      if (api.status !== 200) {
        return { data: undefined, error: api.error, response };
      }
      const found: Screen = {
        day: "2025-12-31",
        matched: 12,
        screened: 34,
        page: 1,
        page_size: 50,
        row_cap: 500,
        rows: [],
        strictest: null,
        sources: [
          {
            source_id: "nse_bhavcopy_equity",
            tier: 1,
            sebi_curation_ref: null,
          },
        ],
        ...api.screen,
      };
      return { data: found, response };
    },
  }),
}));

beforeEach(() =>
  Object.assign(api, {
    query: null,
    status: 200,
    screen: {},
    error: undefined,
    views: [],
  }),
);
afterEach(cleanup);

async function openScreener(search: Record<string, string | string[]> = {}) {
  render(await ScreenerPage({ searchParams: Promise.resolve(search) }));
}

function removeHref(name: string): string | null {
  return screen.getByRole("link", { name }).getAttribute("href");
}

test("the default screen reads the gate and companies alone, most traded first", async () => {
  await openScreener();

  expect(api.query).toEqual({
    gate: undefined,
    kind: "companies",
    c: [],
    sort: undefined,
    page: 1,
  });
  expect(screen.getByRole("heading", { name: "Screener" })).toBeDefined();
  expect(screen.getByRole("button", { name: "Copy link" })).toBeDefined();
  expect(
    screen.getByRole("button", { name: "View Default screen" }),
  ).toBeDefined();
  expect(screen.getByText("12 of 34 instruments")).toBeDefined();
  // The day screened, by the count and in the sources at the table's foot.
  expect(screen.getAllByText("31 Dec 2025")).toHaveLength(2);
  expect(
    screen.getByRole("group", {
      name: "Liquidity gate, ADTV 20D at or above ₹25 Cr",
    }),
  ).toBeDefined();
  expect(removeHref("Remove the liquidity gate")).toBe("/screener?gate=none");
  expect(removeHref("Remove Companies")).toBe("/screener?kind=all");
  expect(
    within(screen.getByTestId("screener-table")).getByText(
      "Results stop at 500 rows",
    ),
  ).toBeDefined();
});

test("each criterion the address names is a chip whose removal keeps the rest", async () => {
  await openScreener({
    c: ["return_3m:gt:0", "delivery_pct_20d:gt:50"],
    kind: "all",
    page: "2",
  });

  expect(api.query).toMatchObject({
    kind: "all",
    c: ["return_3m:gt:0", "delivery_pct_20d:gt:50"],
    page: 2,
  });
  expect(screen.queryByRole("link", { name: "Remove Companies" })).toBeNull();
  expect(removeHref("Remove Return 3M above 0.00%")).toBe(
    "/screener?c=delivery_pct_20d%3Agt%3A50&kind=all",
  );
});

test("a flag is a chip of its own, and removing any chip keeps the others in their places", async () => {
  await openScreener({ c: ["is_52w_high:eq:true", "return_3m:gt:0"] });

  expect(
    screen.getByRole("group", { name: "52-week high today" }),
  ).toBeDefined();
  expect(removeHref("Remove 52-week high today")).toBe(
    "/screener?c=return_3m%3Agt%3A0",
  );
  expect(removeHref("Remove Return 3M above 0.00%")).toBe(
    "/screener?c=is_52w_high%3Aeq%3Atrue",
  );
});

test("an empty screen names what excludes it, a removed gate and the row cap say so", async () => {
  api.screen = {
    matched: 0,
    strictest: {
      criterion: "delivery_pct_20d:gt:80",
      is_gate: false,
      passing_the_rest: 21,
      screened: 34,
    },
  };
  await openScreener({ c: ["return_3m:gt:0", "delivery_pct_20d:gt:80"] });

  expect(
    screen.getByText("No instrument matches every criterion"),
  ).toBeDefined();
  expect(
    screen.getByText(
      "21 of 34 pass the gate and Return 3M above 0.00%. Delivery 20D above 80.0% excludes every one of them.",
    ),
  ).toBeDefined();
  expect(screen.queryByText(/^The liquidity gate is off/)).toBeNull();
  cleanup();

  api.screen = { matched: 1284 };
  await openScreener({ gate: "none" });

  expect(screen.getByText("500 of 1,284 instruments")).toBeDefined();
  expect(
    screen.getByText(/^The liquidity gate is off\. Instruments below ₹25 Cr/),
  ).toBeDefined();
  expect(
    screen.getByText(
      "The view matches 1,284 instruments and results stop at 500. Add a criterion to see the rest.",
    ),
  ).toBeDefined();
});

test("a screen that ran too long, or an address the API refuses, shows no result", async () => {
  Object.assign(api, {
    status: 503,
    error: { detail: { reason: "screener_query_timed_out" } },
  });
  await openScreener({ c: "return_3m:gt:0" });

  expect(
    screen.getByText("The screen did not finish within 10 seconds"),
  ).toBeDefined();
  expect(screen.getByRole("button", { name: "Retry" })).toBeDefined();
  expect(screen.queryByText(/ instruments$/)).toBeNull();
  expect(
    screen.getByRole("group", { name: "Return 3M above 0.00%" }),
  ).toBeDefined();
  cleanup();

  Object.assign(api, {
    status: 422,
    error: { detail: { reason: "unknown_figure", part: "rsi_99:gt:1" } },
  });
  await openScreener({ c: "rsi_99:gt:1" });

  expect(
    screen.getByText("The screener cannot read this address"),
  ).toBeDefined();
  expect(
    screen.getByText("rsi_99:gt:1 is not a criterion it knows."),
  ).toBeDefined();
  expect(
    screen
      .getByRole("link", { name: "Open the default screen" })
      .getAttribute("href"),
  ).toBe("/screener");
});

test("a screen the API cannot answer is not drawn", async () => {
  api.status = 503;

  await expect(openScreener()).rejects.toThrow(
    "The screen could not be read: 503",
  );
});
