import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { AccountSettings } from "@/app/(app)/account/AccountSettings";
import AccountPage from "@/app/(app)/account/page";
import { PasswordCard } from "@/app/(app)/account/PasswordCard";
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

const SESSIONS = [
  {
    id: 31,
    device: "Safari on macOS",
    signed_in_at: "2026-12-07T03:32:00Z",
    last_used_at: "2026-12-07T05:10:00Z",
    is_current: true,
  },
  {
    id: 28,
    device: "Chrome on Windows",
    signed_in_at: "2026-12-06T12:40:00Z",
    last_used_at: "2026-12-06T17:25:00Z",
    is_current: false,
  },
  {
    id: 25,
    device: "Chrome on Windows",
    signed_in_at: "2026-12-06T09:00:00Z",
    last_used_at: "2026-12-06T16:35:00Z",
    is_current: false,
  },
];

const refresh = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));
vi.mock("@/lib/page-access", () => ({
  requireSession: async () => ({ id: 7, ...ACCOUNT }),
}));
vi.mock("@/lib/server-api-client", () => ({
  serverApiClient: async () => ({
    GET: async (path: string) => ({
      data: path === "/account/sessions" ? SESSIONS : ACCOUNT,
    }),
  }),
}));

beforeEach(() => (fetchMock.mockReset(), refresh.mockReset()));
afterEach(cleanup);

function field(label: string): HTMLInputElement {
  return screen.getByLabelText(label);
}

function typePasswords(current: string, next: string, again = next) {
  fireEvent.change(field("Current password"), { target: { value: current } });
  fireEvent.change(field("New password"), { target: { value: next } });
  fireEvent.change(field("New password again"), { target: { value: again } });
  fireEvent.click(screen.getByRole("button", { name: "Change password" }));
}

test("the page shows the person's name beside the username and role an admin changes, and the password form", async () => {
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
  expect(field("Current password").type).toBe("password");
  expect(
    screen.getByText(
      "Changing the password signs out every other session and keeps this one.",
    ),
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

test("new passwords that differ are refused without a request", () => {
  render(<PasswordCard />);

  typePasswords(
    "the current one, long enough",
    "a new passphrase here",
    "a new passphrase hers",
  );

  expect(screen.getByText("The two passwords differ")).toBeTruthy();
  expect(field("New password again").getAttribute("aria-invalid")).toBe("true");
  expect(fetchMock).not.toHaveBeenCalled();
});

test.each([
  [
    "wrong_password",
    null,
    "Current password",
    "The current password is not right",
  ],
  [
    "paused",
    "2026-12-07T05:01:00Z",
    "Current password",
    "Too many attempts. Password changes and sign-in are paused until 7 Dec 2026, 10:31.",
  ],
  ["too_short", null, "New password", "At least 15 characters"],
  [
    "contains_a_name",
    null,
    "New password",
    "The password may not contain the username, the display name or Bitemporal",
  ],
])(
  "a refusal for %s is said under the field it concerns",
  async (reason, pausedUntil, label, words) => {
    fetchMock.mockResolvedValueOnce(
      Response.json(
        { detail: { reason, paused_until: pausedUntil } },
        { status: 422 },
      ),
    );
    render(<PasswordCard />);

    typePasswords("the current one, long enough", "a new passphrase here");

    await waitFor(() =>
      expect(field(label).getAttribute("aria-invalid")).toBe("true"),
    );
    const message = field(label).getAttribute("aria-describedby") ?? "";
    expect(document.getElementById(message)?.textContent).toBe(words);
    expect(refresh).not.toHaveBeenCalled();
  },
);

test("a changed password empties the form, is marked Saved, and the page refreshed", async () => {
  fetchMock.mockResolvedValueOnce(Response.json({ other_sessions_ended: 2 }));
  render(<PasswordCard />);

  typePasswords("the current one, long enough", "a new passphrase here");

  await waitFor(() => expect(screen.getByText("Saved")).toBeTruthy());
  const request = fetchMock.mock.lastCall?.[0];
  expect(new URL(request?.url ?? "").pathname).toBe("/api/account/password");
  expect(await request?.json()).toEqual({
    current_password: "the current one, long enough",
    new_password: "a new passphrase here",
  });
  expect(
    ["Current password", "New password", "New password again"].map(
      (label) => field(label).value,
    ),
  ).toEqual(["", "", ""]);
  expect(refresh).toHaveBeenCalledOnce();
});

test("a password change the API cannot answer says so", async () => {
  fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
  render(<PasswordCard />);

  typePasswords("the current one, long enough", "a new passphrase here");

  expect((await screen.findByRole("alert")).textContent).toBe(
    "The password could not be saved. Try again.",
  );
});

test("the sessions card lists each running session in India time, this device marked", async () => {
  render(await AccountPage());

  const rows = within(screen.getByRole("table")).getAllByRole("row");
  expect(rows.map((row) => row.textContent)).toEqual([
    "DeviceSigned inLast used",
    "Safari on macOSThis device7 Dec 2026, 09:027 Dec 2026, 10:40",
    "Chrome on Windows6 Dec 2026, 18:106 Dec 2026, 22:55",
    "Chrome on Windows6 Dec 2026, 14:306 Dec 2026, 22:05",
  ]);
  expect(screen.getByText("Times in India time.")).toBeTruthy();
});

test("with this device alone, signing out other sessions is not offered", () => {
  render(<AccountSettings account={ACCOUNT} sessions={SESSIONS.slice(0, 1)} />);

  const button = screen.getByRole("button", {
    name: "Sign out other sessions",
  });
  expect(button.hasAttribute("disabled")).toBe(true);
});

test("signing out the other sessions asks first, naming each device, then says how many ended", async () => {
  fetchMock.mockResolvedValueOnce(Response.json({ other_sessions_ended: 2 }));
  render(<AccountSettings account={ACCOUNT} sessions={SESSIONS} />);

  fireEvent.click(
    screen.getByRole("button", { name: "Sign out other sessions" }),
  );
  const dialog = screen.getByRole("dialog");
  expect(
    within(dialog)
      .getAllByRole("listitem")
      .map((item) => item.textContent),
  ).toEqual(["Chrome on Windows is signed out", "This device stays signed in"]);
  expect(fetchMock).not.toHaveBeenCalled();
  fireEvent.click(
    within(dialog).getByRole("button", { name: "Sign out other sessions" }),
  );

  expect(
    await screen.findByText(
      "2 other sessions signed out. This device stays signed in.",
    ),
  ).toBeTruthy();
  const request = fetchMock.mock.lastCall?.[0];
  expect([request?.method, new URL(request?.url ?? "").pathname]).toEqual([
    "POST",
    "/api/account/sessions/end-others",
  ]);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(refresh).toHaveBeenCalledOnce();
});

test("a sign-out the API cannot answer keeps the dialog open, saying so", async () => {
  fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
  render(<AccountSettings account={ACCOUNT} sessions={SESSIONS} />);

  fireEvent.click(
    screen.getByRole("button", { name: "Sign out other sessions" }),
  );
  const dialog = screen.getByRole("dialog");
  fireEvent.click(
    within(dialog).getByRole("button", { name: "Sign out other sessions" }),
  );

  expect((await within(dialog).findByRole("alert")).textContent).toBe(
    "Sign-out is unavailable. Try again.",
  );
  expect(refresh).not.toHaveBeenCalled();
});

test("a changed password says in the sessions card how many other sessions it ended", async () => {
  fetchMock.mockResolvedValueOnce(Response.json({ other_sessions_ended: 1 }));
  render(<AccountSettings account={ACCOUNT} sessions={SESSIONS} />);

  typePasswords("the current one, long enough", "a new passphrase here");

  expect(
    await screen.findByText(
      "1 other session signed out. This device stays signed in.",
    ),
  ).toBeTruthy();
});

test("the appearance card chooses the theme with the page switching at once", async () => {
  document.documentElement.dataset.theme = "light";
  fetchMock.mockResolvedValueOnce(Response.json({ ...ACCOUNT, theme: "dark" }));
  render(await AccountPage());

  const theme = within(screen.getByRole("group", { name: "Theme" }));
  expect(
    theme.getByRole("button", { name: "Light" }).getAttribute("aria-pressed"),
  ).toBe("true");
  expect(
    screen.getByText(
      "Kept with the account, so it follows to another device. Light by default.",
    ),
  ).toBeTruthy();
  fireEvent.click(theme.getByRole("button", { name: "Dark" }));

  expect(document.documentElement.dataset.theme).toBe("dark");
  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  const request = fetchMock.mock.lastCall?.[0];
  expect([request?.method, new URL(request?.url ?? "").pathname]).toEqual([
    "PATCH",
    "/api/account",
  ]);
  expect(await request?.json()).toEqual({ theme: "dark" });
});

test("a theme the account cannot keep is switched back on the card and the page", async () => {
  document.documentElement.dataset.theme = "light";
  fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
  render(<AccountSettings account={ACCOUNT} sessions={SESSIONS} />);

  const theme = within(screen.getByRole("group", { name: "Theme" }));
  fireEvent.click(theme.getByRole("button", { name: "Dark" }));

  await waitFor(() =>
    expect(document.documentElement.dataset.theme).toBe("light"),
  );
  expect(
    theme.getByRole("button", { name: "Light" }).getAttribute("aria-pressed"),
  ).toBe("true");
  expect(refresh).not.toHaveBeenCalled();
});
