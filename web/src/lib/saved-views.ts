import type { components } from "@/lib/api";

export type SavedView = components["schemas"]["SavedViewResponse"];

export const VIEW_NAME_LENGTH = 80;
export const VIEW_NAME_NEEDED = "Enter a name";
export const VIEW_NOT_SAVED = "The view could not be saved. Try again.";
export const VIEW_NOT_RENAMED = "The view could not be renamed. Try again.";
export const VIEW_NOT_REMOVED = "The view could not be removed. Try again.";
export const NO_VIEWS =
  "No views saved yet. Save the current screen to come back to it.";

export function viewNameTaken(name: string): string {
  return `A view named “${name}” exists already`;
}

/** The screen an address names, as a view keeps it: its parts in order, the page aside. */
export function viewQuery(search: string): string {
  const parts = new URLSearchParams(search);
  parts.delete("page");
  return parts.toString();
}

// Two addresses name one screen where their parts agree, each name's values in order.
function screenOf(query: string): string {
  return JSON.stringify(
    [...new URLSearchParams(viewQuery(query))].sort(([a], [b]) =>
      a.localeCompare(b),
    ),
  );
}

/** The view whose screen the address names. */
export function shownView(
  views: readonly SavedView[],
  search: string,
): SavedView | undefined {
  return views.find((view) => screenOf(view.query) === screenOf(search));
}

/** What the View select reads: the view shown, the default screen, or a screen not saved. */
export function viewLabel(views: readonly SavedView[], search: string): string {
  const shown = shownView(views, search);
  if (shown) {
    return shown.name;
  }
  return viewQuery(search) === "" ? "Default screen" : "Unsaved screen";
}
