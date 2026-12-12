import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { EntryMenu } from "@/app/(app)/watchlist/EntryMenu";
import { VenueChip, VenueMenus } from "@/app/(app)/watchlist/VenueChip";

const { push, refresh, remove } = vi.hoisted(() => ({
  push: vi.fn(),
  refresh: vi.fn(),
  remove: vi.fn(),
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, refresh }) }));
vi.mock("@/lib/api-client", () => ({ apiClient: { DELETE: remove } }));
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

// A row's venue chip and menu for Infosys on NSE, the menu opened.
function openMenu(venues: string[] = ["BSE", "NSE"]) {
  render(
    <VenueMenus>
      <VenueChip entryId={7} venue="NSE" venues={venues} primaryVenue="NSE" />
      <EntryMenu
        entryId={7}
        isin="INE009A01021"
        displayName="INFOSYS LIMITED"
        canChangeVenue={venues.length > 1}
      />
    </VenueMenus>,
  );
  fireEvent.keyDown(
    screen.getByRole("button", { name: "Actions for INFOSYS LIMITED" }),
    { key: "Enter" },
  );
  return screen.getByRole("menu");
}

function itemsOf(menu: HTMLElement) {
  return within(menu)
    .getAllByRole("menuitem")
    .map((item) => item.textContent);
}

test("the row menu opens the instrument and offers Change venue only with another venue", () => {
  expect(itemsOf(openMenu(["NSE"]))).toEqual([
    "Open instrument",
    "Remove from list",
  ]);
  cleanup();
  const menu = openMenu();
  expect(itemsOf(menu)).toEqual([
    "Open instrument",
    "Change venue",
    "Remove from list",
  ]);

  fireEvent.click(
    within(menu).getByRole("menuitem", { name: "Open instrument" }),
  );
  expect(push).toHaveBeenCalledWith("/instrument/INE009A01021");
});

test("Change venue opens the row's venue menu", async () => {
  fireEvent.click(
    within(openMenu()).getByRole("menuitem", { name: "Change venue" }),
  );

  expect(
    await screen.findByText(
      "Close, change and the alert read from the selected venue.",
    ),
  ).toBeDefined();
  expect(
    screen.getAllByRole("menuitemradio").map((choice) => choice.textContent),
  ).toEqual(["NSEPrimary, larger turnover", "BSE"]);
});

test("Remove from list ends the entry and reads the page again; a failure says so", async () => {
  remove
    .mockResolvedValueOnce({ response: { ok: false } })
    .mockResolvedValueOnce({ response: { ok: true } });
  const menu = openMenu();
  const removal = within(menu).getByRole("menuitem", {
    name: "Remove from list",
  });

  fireEvent.click(removal);
  expect((await within(menu).findByRole("alert")).textContent).toBe(
    "The entry could not be removed. Try again.",
  );
  expect(refresh).not.toHaveBeenCalled();

  fireEvent.click(removal);
  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  expect(remove).toHaveBeenLastCalledWith("/watchlists/entries/{entry_id}", {
    params: { path: { entry_id: 7 } },
  });
  await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());
});
