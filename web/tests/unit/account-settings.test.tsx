import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import AccountPage from "@/app/(app)/account/page";
import { ProfileCard } from "@/app/(app)/account/ProfileCard";

// The client takes fetch and Request when created, so both are replaced before it loads; the test
// DOM's Request wants a whole address where a browser reads a path against the page.
const fetchMock = vi.hoisted(() => {
  vi.stubGlobal(
    "Request",
    class extends Request {
      constructor(input: RequestInfo | URL, init?: RequestInit) {
        super(
          typeof input === "string"
            ? new URL(input, window.location.href)
            : input,
          init,
        );
      }
    },
  );
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  vi.stubGlobal("fetch", mock);
  return mock;
});

const ACCOUNT = {
  username: "ananya",
  display_name: "Ananya Rao",
  role: "member",
  theme: "light",
} as const;

const refresh = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));
vi.mock("@/lib/page-access", () => ({
  requireSession: async () => ({ id: 7, ...ACCOUNT }),
}));
vi.mock("@/lib/server-api-client", () => ({
  serverApiClient: async () => ({ GET: async () => ({ data: ACCOUNT }) }),
}));

beforeEach(() => (fetchMock.mockReset(), refresh.mockReset()));
afterEach(cleanup);

function field(label: string): HTMLInputElement {
  return screen.getByLabelText(label);
}

test("the page shows the person's name beside the username and role an admin changes", async () => {
  render(await AccountPage());

  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Account");
  expect(field("Display name").value).toBe("Ananya Rao");
  expect([field("Username").value, field("Username").readOnly]).toEqual([
    "ananya",
    true,
  ]);
  expect([field("Role").value, field("Role").readOnly]).toEqual([
    "Member",
    true,
  ]);
  expect(screen.getAllByText("Changed by an admin")).toHaveLength(2);
  expect(
    screen.getByText("Shown in the account menu and the audit log"),
  ).toBeTruthy();
});

test("a display name is saved with PATCH /account, marked Saved, and the shell refreshed", async () => {
  fetchMock.mockResolvedValueOnce(
    Response.json({ ...ACCOUNT, display_name: "Ananya R" }),
  );
  render(<ProfileCard account={ACCOUNT} />);

  fireEvent.change(field("Display name"), { target: { value: "Ananya R" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));

  await waitFor(() => expect(screen.getByText("Saved")).toBeTruthy());
  const request = fetchMock.mock.lastCall?.[0];
  expect([request?.method, new URL(request?.url ?? "").pathname]).toEqual([
    "PATCH",
    "/api/account",
  ]);
  expect(await request?.json()).toEqual({ display_name: "Ananya R" });
  expect(refresh).toHaveBeenCalledOnce();
});

test("an empty display name is refused under the field without a request", () => {
  render(<ProfileCard account={ACCOUNT} />);

  fireEvent.change(field("Display name"), { target: { value: "  " } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));

  expect(screen.getByText("Enter a display name")).toBeTruthy();
  expect(field("Display name").getAttribute("aria-invalid")).toBe("true");
  expect(fetchMock).not.toHaveBeenCalled();
});

test("a display name the API cannot save says so", async () => {
  fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
  render(<ProfileCard account={ACCOUNT} />);

  fireEvent.click(screen.getByRole("button", { name: "Save" }));

  expect((await screen.findByRole("alert")).textContent).toBe(
    "The display name could not be saved. Try again.",
  );
  expect(refresh).not.toHaveBeenCalled();
});
