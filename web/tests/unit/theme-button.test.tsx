import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { ThemeButton } from "@/components/layout/ThemeButton";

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

const refresh = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

beforeEach(() => {
  fetchMock.mockReset();
  refresh.mockReset();
  document.documentElement.dataset.theme = "light";
});
afterEach(cleanup);

test("the button switches the page to dark at once and keeps the choice with the account", async () => {
  fetchMock.mockResolvedValueOnce(Response.json({ theme: "dark" }));
  render(<ThemeButton theme="light" />);

  fireEvent.click(screen.getByRole("button", { name: "Switch to dark theme" }));

  expect(document.documentElement.dataset.theme).toBe("dark");
  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  const request = fetchMock.mock.lastCall?.[0];
  expect([request?.method, new URL(request?.url ?? "").pathname]).toEqual([
    "PATCH",
    "/api/account",
  ]);
  expect(await request?.json()).toEqual({ theme: "dark" });
  expect(
    screen.getByRole("button", { name: "Switch to light theme" }),
  ).toBeTruthy();
});

test("a theme the API cannot keep is switched back", async () => {
  fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
  document.documentElement.dataset.theme = "dark";
  render(<ThemeButton theme="dark" />);

  fireEvent.click(
    screen.getByRole("button", { name: "Switch to light theme" }),
  );

  expect(document.documentElement.dataset.theme).toBe("light");
  await waitFor(() =>
    expect(document.documentElement.dataset.theme).toBe("dark"),
  );
  expect(
    screen.getByRole("button", { name: "Switch to light theme" }),
  ).toBeTruthy();
  expect(refresh).not.toHaveBeenCalled();
});
