import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { ListSelect } from "@/app/(app)/watchlist/ListSelect";
import type { Watchlist } from "@/lib/watchlist";

const { push, refresh, post, patch } = vi.hoisted(() => ({
  push: vi.fn(),
  refresh: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, refresh }) }));
vi.mock("@/lib/api-client", () => ({
  apiClient: { POST: post, PATCH: patch },
}));
vi.stubGlobal(
  "ResizeObserver",
  class {
    observe(): void {}
    unobserve(): void {}
    disconnect(): void {}
  },
);

beforeEach(() => vi.clearAllMocks());
afterEach(cleanup);

const listOf = (id: number, name: string): Watchlist => ({
  id,
  name,
  is_default: id === 1,
  created_at: "2025-12-01T00:00:00Z",
  updated_at: "2025-12-01T00:00:00Z",
  entries: [],
});
const LISTS = [listOf(1, "Watchlist"), listOf(2, "Core")];

const kept = (list: Watchlist) => ({ data: list, response: { ok: true } });
const refused = (reason: string) => ({
  error: { detail: { reason } },
  response: { ok: false },
});

function chooseFromListMenu(item: string, selected: Watchlist | null) {
  render(<ListSelect watchlists={selected ? LISTS : []} selected={selected} />);
  fireEvent.keyDown(screen.getByRole("button", { name: /^List / }), {
    key: "Enter",
  });
  const menu = screen.getByRole("menu");
  const items = within(menu)
    .getAllByRole("menuitem")
    .map((choice) => choice.textContent);
  fireEvent.click(within(menu).getByRole("menuitem", { name: item }));
  return items;
}

function submitName(dialog: HTMLElement, name: string, action: string) {
  fireEvent.change(within(dialog).getByRole("textbox", { name: "Name" }), {
    target: { value: name },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: action }));
}

test("the List menu's foot creates a list, and renames the one shown", () => {
  expect(chooseFromListMenu("New list…", null)).toEqual(["New list…"]);
  cleanup();
  expect(chooseFromListMenu("New list…", LISTS[1])).toEqual([
    "New list…",
    "Rename list…",
  ]);
});

test("New list keeps a named list and opens it, saying why one is refused", async () => {
  post
    .mockResolvedValueOnce(refused("watchlist_limit_reached"))
    .mockResolvedValueOnce(kept(listOf(3, "Momentum")));
  chooseFromListMenu("New list…", LISTS[1]);
  const dialog = screen.getByRole("dialog", { name: "New list" });

  submitName(dialog, "  ", "Create list");
  expect(within(dialog).getByText("Enter a name")).toBeDefined();
  expect(post).not.toHaveBeenCalled();

  submitName(dialog, " Momentum ", "Create list");
  expect(
    await within(dialog).findByText(
      "20 lists are kept already, the most allowed",
    ),
  ).toBeDefined();

  fireEvent.click(within(dialog).getByRole("button", { name: "Create list" }));
  await waitFor(() => expect(push).toHaveBeenCalledWith("/watchlist?list=3"));
  expect(post).toHaveBeenLastCalledWith("/watchlists", {
    body: { name: "Momentum" },
  });
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("Rename list saves the shown list's new name, a taken name or a failure said under the field", async () => {
  patch
    .mockResolvedValueOnce(refused("watchlist_name_taken"))
    .mockRejectedValueOnce(new TypeError("offline"))
    .mockResolvedValueOnce(kept(listOf(2, "Core holdings")));
  chooseFromListMenu("Rename list…", LISTS[1]);
  const dialog = screen.getByRole("dialog", { name: "Rename list" });
  expect(
    (within(dialog).getByRole("textbox", { name: "Name" }) as HTMLInputElement)
      .value,
  ).toBe("Core");

  submitName(dialog, "Watchlist", "Save");
  expect(
    await within(dialog).findByText("A list named “Watchlist” exists already"),
  ).toBeDefined();
  submitName(dialog, "Core holdings", "Save");
  expect(
    await within(dialog).findByText("The list could not be saved. Try again."),
  ).toBeDefined();

  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  expect(patch).toHaveBeenLastCalledWith("/watchlists/{watchlist_id}", {
    params: { path: { watchlist_id: 2 } },
    body: { name: "Core holdings" },
  });
  expect(screen.queryByRole("dialog")).toBeNull();
});
