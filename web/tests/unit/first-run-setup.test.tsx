import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { FirstAdminForm } from "@/app/(signed-out)/setup/FirstAdminForm";
import SetupPage from "@/app/(signed-out)/setup/page";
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
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  vi.stubGlobal("fetch", mock);
  return mock;
});

const navigation = vi.hoisted(() => ({
  replace: vi.fn(),
  refresh: vi.fn(),
  redirect: vi.fn((to: string) => {
    throw new Error(`redirected to ${to}`);
  }),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    replace: navigation.replace,
    refresh: navigation.refresh,
  }),
  redirect: navigation.redirect,
}));

// What the server reads answer: whether an admin exists, the session, and the data status.
const setup = vi.hoisted(() => ({
  adminExists: false,
  role: "admin" as string | null,
  publishedDay: null as string | null,
}));

vi.mock("@/lib/server-api-client", () => ({
  serverApiClient: async () => ({
    GET: async (path: string) => ({
      data:
        path === "/setup"
          ? { admin_exists: setup.adminExists }
          : path === "/session"
            ? setup.role && { role: setup.role, must_change_password: false }
            : { published_day: setup.publishedDay, running: null },
    }),
  }),
}));

const PASSWORD = "lantern-orchard-basalt";

beforeEach(() => {
  fetchMock.mockReset();
  navigation.replace.mockReset();
});

afterEach(cleanup);

function answer(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function isInvalid(label: string): boolean {
  return screen.getByLabelText(label).getAttribute("aria-invalid") === "true";
}

function fill(again = PASSWORD) {
  render(<FirstAdminForm />);
  const typed: Record<string, string> = {
    "Display name": "Meera Rao",
    Username: "meera",
    Password: PASSWORD,
    "Password again": again,
  };
  for (const [label, value] of Object.entries(typed)) {
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  }
  fireEvent.click(
    screen.getByRole("button", { name: "Create admin and continue" }),
  );
}

test("the first admin is created with what was typed, and the setup moves on", async () => {
  fetchMock.mockResolvedValue(answer({ username: "meera" }, 201));

  fill();

  await waitFor(() =>
    expect(navigation.replace).toHaveBeenCalledWith("/setup"),
  );
  const [request] = fetchMock.mock.lastCall ?? [];
  expect(request?.method).toBe("POST");
  expect(request?.url).toBe("http://localhost:3000/api/setup/admin");
  expect(await request?.json()).toEqual({
    display_name: "Meera Rao",
    username: "meera",
    password: PASSWORD,
  });
});

test("two passwords that differ say so, and nothing is sent", () => {
  fill(`${PASSWORD}-again`);

  expect(isInvalid("Password again")).toBe(true);
  expect(screen.getByText("The two passwords differ")).toBeDefined();
  expect(fetchMock).not.toHaveBeenCalled();
});

test.each([
  ["too_short", "At least 15 characters"],
  [
    "contains_a_name",
    "The password may not contain the username, the display name or Bitemporal",
  ],
])("the rule's refusal %s reads under the password", async (reason, words) => {
  fetchMock.mockResolvedValue(answer({ detail: reason }, 422));

  fill();

  await waitFor(() => expect(isInvalid("Password")).toBe(true));
  expect(screen.getAllByText(words).at(-1)?.classList).toContain("text-flag");
  expect(navigation.replace).not.toHaveBeenCalled();
});

test("setup offers the first admin while none exists, and opens the application once one does", async () => {
  setup.adminExists = false;
  render(await SetupPage());
  expect(
    screen.getByRole("heading", { name: "Create the first admin" }),
  ).toBeDefined();
  expect(screen.getByRole("heading", { name: "Disclaimer" })).toBeDefined();
  expect(screen.getByText("Setting up")).toBeDefined();

  setup.adminExists = true;
  setup.publishedDay = "2026-11-20";
  await expect(SetupPage()).rejects.toThrow(/^redirected to \/$/);
});

test.each([
  ["no session", null, "/sign-in?next=%2Fsetup"],
  ["a member", "member", "/"],
])("with an admin, %s is sent elsewhere", async (_, role, address) => {
  Object.assign(setup, { adminExists: true, role, publishedDay: null });
  await expect(SetupPage()).rejects.toThrow(`redirected to ${address}`);
});

test("the admin of an empty installation reads the history load's estimate", async () => {
  Object.assign(setup, {
    adminExists: true,
    role: "admin",
    publishedDay: null,
  });
  const minutes = (count: number) => ({ minutes: count, seconds: count * 60 });
  const files = (days: number, bseDays: number, bseFirst: string) =>
    [
      ["nse_bhavcopy_equity", days, "2011-06-22"],
      ["bse_bhavcopy_equity", bseDays, bseFirst],
    ].map(([source_id, count, first_day]) => ({
      source_id,
      first_day,
      days: count,
      held: 0,
      missing: count,
      asked_again: 0,
      to_request: count,
    }));
  fetchMock.mockImplementation(async (request) =>
    answer(
      request.url.endsWith("/data/status")
        ? { published_day: null, running: null }
        : {
            fixed: null,
            windows: [
              {
                first_day: "2024-10-12",
                last_day: "2026-10-11",
                days: 730,
                duration: minutes(25),
                sources: files(730, 730, "2024-10-12"),
              },
              {
                first_day: "2011-06-22",
                last_day: "2024-10-11",
                days: 4861,
                duration: minutes(162),
                sources: files(4861, 2861, "2016-12-12"),
              },
            ],
          },
      200,
    ),
  );

  render(<QueryProvider>{await SetupPage()}</QueryProvider>);

  const rows = (await screen.findAllByRole("row")).map(
    (row) => row.textContent,
  );
  expect(rows.slice(1)).toEqual([
    "Recent years12 Oct 2024 to 11 Oct 2026730730 at each daily fileabout 25 minNot yet measured",
    "Older years22 Jun 2011 to 11 Oct 20244,8614,861 at NSE; BSE prices 2,861, from 12 Dec 2016about 2 h 42 minNot yet measured",
  ]);
  expect(
    screen.getByText("22 Jun 2011 to 11 Oct 2024, 4,861 days"),
  ).toBeDefined();
  expect(screen.getByText("Waiting")).toBeDefined();
  expect(screen.getByRole("listitem", { current: "step" }).textContent).toBe(
    "2Load the history",
  );
});
