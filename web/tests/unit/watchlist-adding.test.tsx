import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import {
  AddInstrumentField,
  AddInstrumentPopover,
} from "@/app/(app)/watchlist/AddInstrumentPopover";
import { QueryProvider } from "@/components/layout/QueryProvider";

// The client takes fetch and Request when created, so both are replaced before it loads; the test
// DOM's Request wants a whole address where a browser reads a path against the page.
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
      observe(): void {}
      unobserve(): void {}
      disconnect(): void {}
    },
  );
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  vi.stubGlobal("fetch", mock);
  return mock;
});

const refresh = vi.hoisted(() => vi.fn());

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), refresh }),
}));

const HDFC_BANK = "INE040A01034";
const HDFC_LIFE = "INE795G01014";

const MATCHES = [
  {
    isin: HDFC_BANK,
    display_name: "HDFC Bank Ltd",
    symbol: "HDFCBANK",
    venues: ["BSE", "NSE"],
  },
  {
    isin: HDFC_LIFE,
    display_name: "HDFC Life Insurance Company Ltd",
    symbol: "HDFCLIFE",
    venues: ["NSE"],
  },
];

const posted: unknown[] = [];

function answer(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function refusal(reason: string, status: number): Response {
  return answer({ detail: { reason } }, status);
}

// Searches answer the two HDFC matches; each addition is recorded and answered in turn, a null as
// an API out of reach.
function serve(...additions: (Response | null)[]) {
  fetchMock.mockImplementation(async (request) => {
    if (request.method !== "POST") {
      return answer(MATCHES);
    }
    posted.push(await request.json());
    return additions.shift() ?? Promise.reject(new TypeError("offline"));
  });
}

beforeEach(() => {
  fetchMock.mockReset();
  refresh.mockReset();
  posted.length = 0;
});

afterEach(cleanup);

// Opens Add instrument over the list given and searches "hdfc".
async function search(watchlistId: number | null, listedIsins: string[] = []) {
  render(
    <QueryProvider>
      <AddInstrumentPopover
        watchlistId={watchlistId}
        listedIsins={listedIsins}
      />
    </QueryProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Add instrument" }));
  const field = screen.getByRole("searchbox", {
    name: "Search instruments to add",
  });
  fireEvent.change(field, { target: { value: "hdfc" } });
  const matches = await screen.findByRole("list", { name: "Matches" });
  return within(matches).findAllByRole("listitem");
}

test("Add instrument opens a search whose matches add to the list shown, a listed one marked", async () => {
  serve(answer({ id: 7 }, 201));
  const [bank, life] = await search(2, [HDFC_BANK]);

  expect(within(bank).getByText("In this list")).toBeDefined();
  expect(within(bank).queryByRole("button")).toBeNull();
  expect(within(life).getByText("HDFCLIFE").classList).toContain("font-mono");
  fireEvent.click(
    within(life).getByRole("button", {
      name: "Add HDFC Life Insurance Company Ltd",
    }),
  );

  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  expect(posted).toEqual([{ isin: HDFC_LIFE, watchlist_id: 2 }]);
  expect(screen.queryByRole("alert")).toBeNull();
});

test("a person keeping no list adds into the list the first addition creates", async () => {
  serve(answer({ id: 1 }, 201));
  const [bank] = await search(null);

  fireEvent.click(within(bank).getByRole("button", { name: /^Add/ }));

  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  expect(posted).toEqual([{ isin: HDFC_BANK, watchlist_id: null }]);
});

test("a refused or failed addition says why, and one listed already reads the page again", async () => {
  serve(
    refusal("entry_limit_reached", 422),
    refusal("instrument_not_listed", 422),
    refusal("market_data_updating", 503),
    null,
    refusal("instrument_already_listed", 409),
  );
  const [bank] = await search(2);
  const add = within(bank).getByRole("button", { name: "Add HDFC Bank Ltd" });

  for (const said of [
    "The list holds 500 instruments, the most it can.",
    "Not listed on any venue now.",
    "The instrument could not be added. Try again.",
    "The instrument could not be added. Try again.",
  ]) {
    fireEvent.click(add);
    await waitFor(() =>
      expect(screen.getByRole("alert").textContent).toBe(said),
    );
  }
  expect(refresh).not.toHaveBeenCalled();

  fireEvent.click(add);
  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  expect(screen.queryByRole("alert")).toBeNull();
  expect(posted).toHaveLength(5);
});

test("the empty list's own field shows its matches under it, each added to the list shown", async () => {
  serve(answer({ id: 3 }, 201));
  render(
    <QueryProvider>
      <AddInstrumentField watchlistId={2} listedIsins={[HDFC_BANK]} />
    </QueryProvider>,
  );
  const field = screen.getByRole("searchbox", { name: "Search instruments" });

  field.focus();
  fireEvent.change(field, { target: { value: "hdfc" } });
  const matches = await screen.findByRole("list", { name: "Matches" });
  expect(within(matches).getByText("In this list")).toBeDefined();
  expect(document.activeElement).toBe(field);
  fireEvent.click(
    within(matches).getByRole("button", {
      name: "Add HDFC Life Insurance Company Ltd",
    }),
  );

  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  expect(posted).toEqual([{ isin: HDFC_LIFE, watchlist_id: 2 }]);
});
