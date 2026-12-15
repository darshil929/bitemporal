import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, expect, test, vi } from "vitest";

import { SavedViews } from "@/app/(app)/screener/SavedViews";
import { type SavedView, viewLabel, viewQuery } from "@/lib/saved-views";

const { push } = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

beforeAll(() =>
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe(): void {}
      unobserve(): void {}
      disconnect(): void {}
    },
  ),
);
afterEach(cleanup);

const viewOf = (id: number, name: string, query: string): SavedView => ({
  id,
  name,
  query,
  created_at: "2026-12-13T10:00:00Z",
  updated_at: "2026-12-13T10:00:00Z",
});
const VIEWS = [
  viewOf(
    1,
    "Rising with delivery",
    "c=return_3m%3Agt%3A0&c=delivery_pct_20d%3Agt%3A50",
  ),
  viewOf(2, "Near 52-week high", "c=from_52w_high%3Agt%3A-0.1"),
];

test("the select names the view a screen is, the default screen, or a screen not saved", () => {
  expect(
    viewLabel(VIEWS, "c=delivery_pct_20d%3Agt%3A50&c=return_3m%3Agt%3A0"),
  ).toBe("Unsaved screen");
  expect(viewLabel(VIEWS, `${VIEWS[0].query}&page=2`)).toBe(
    "Rising with delivery",
  );
  expect(viewLabel(VIEWS, "page=3")).toBe("Default screen");
  expect(viewQuery("sort=rsi_14%3Aasc&page=2")).toBe("sort=rsi_14%3Aasc");
});

test("a person with no views is told so, and choosing a view opens its screen", () => {
  render(<SavedViews views={[]} search="" />);
  fireEvent.keyDown(
    screen.getByRole("button", { name: "View Default screen" }),
    {
      key: "Enter",
    },
  );
  expect(
    screen.getByText(
      "No views saved yet. Save the current screen to come back to it.",
    ),
  ).toBeDefined();
  cleanup();

  render(<SavedViews views={VIEWS} search={VIEWS[0].query} />);
  fireEvent.keyDown(
    screen.getByRole("button", { name: "View Rising with delivery" }),
    {
      key: "Enter",
    },
  );
  fireEvent.click(
    screen.getByRole("menuitemradio", { name: "Near 52-week high" }),
  );
  expect(push).toHaveBeenCalledWith(`/screener?${VIEWS[1].query}`);
});
