import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { AlertCell } from "@/app/(app)/watchlist/AlertCell";
import { EntryMenu } from "@/app/(app)/watchlist/EntryMenu";
import { RowControls } from "@/app/(app)/watchlist/RowControls";
import { VenueChip } from "@/app/(app)/watchlist/VenueChip";
import type { WatchlistRow } from "@/lib/watchlist";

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

const INFOSYS = {
  entry_id: 7,
  isin: "INE009A01021",
  venue: "NSE",
  display_name: "INFOSYS LIMITED",
  return_1d: -0.0038,
  alert: null,
} as WatchlistRow;

// A row's venue chip, alert cell and menu for Infosys on NSE, the menu opened.
function openMenu(venues: string[] = ["BSE", "NSE"]) {
  render(
    <RowControls>
      <VenueChip entryId={7} venue="NSE" venues={venues} primaryVenue="NSE" />
      <AlertCell row={INFOSYS} />
      <EntryMenu
        entryId={7}
        isin="INE009A01021"
        displayName="INFOSYS LIMITED"
        canChangeVenue={venues.length > 1}
      />
    </RowControls>,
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
    "Edit alert",
    "Remove from list",
  ]);
  cleanup();
  const menu = openMenu();
  expect(itemsOf(menu)).toEqual([
    "Open instrument",
    "Edit alert",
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

test("Edit alert opens the row's alert editor", async () => {
  fireEvent.click(
    within(openMenu()).getByRole("menuitem", { name: "Edit alert" }),
  );

  expect(
    await screen.findByText("Alert for INFOSYS LIMITED, NSE"),
  ).toBeDefined();
  expect(screen.getByRole("button", { name: "Move beyond" })).toBeDefined();
  expect(screen.queryByRole("menu")).toBeNull();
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
