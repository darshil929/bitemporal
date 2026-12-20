import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, expect, test, vi } from "vitest";

import { SavedViews } from "@/app/(app)/screener/SavedViews";
import { type SavedView, viewLabel, viewQuery } from "@/lib/saved-views";

const { push, refresh, post, patch, remove } = vi.hoisted(() => ({
  push: vi.fn(),
  refresh: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  remove: vi.fn(),
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, refresh }) }));
vi.mock("@/lib/api-client", () => ({
  apiClient: { POST: post, PATCH: patch, DELETE: remove },
}));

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
beforeEach(() => {
  vi.clearAllMocks();
  post.mockResolvedValue({ data: { id: 3 } });
  patch.mockResolvedValue({ data: { id: 1 } });
  remove.mockResolvedValue({ response: new Response(null, { status: 204 }) });
});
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

function saveAs(name: string) {
  fireEvent.click(screen.getByRole("button", { name: "Save view" }));
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: name } });
  fireEvent.submit(
    screen.getByLabelText("Name").closest("form") as HTMLFormElement,
  );
}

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

test("the screen is saved under a new name, its page aside, and a taken or empty name is said", async () => {
  render(<SavedViews views={VIEWS} search="c=rsi_14%3Alt%3A70&page=2" />);

  saveAs(" ");
  expect(screen.getByText("Enter a name")).toBeDefined();
  post.mockResolvedValueOnce({
    error: { detail: { reason: "view_name_taken" } },
  });
  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Near 52-week high" },
  });
  fireEvent.submit(
    screen.getByLabelText("Name").closest("form") as HTMLFormElement,
  );
  expect(
    await screen.findByText("A view named “Near 52-week high” exists already"),
  ).toBeDefined();
  expect(post).toHaveBeenLastCalledWith("/screener/views", {
    body: { name: "Near 52-week high", query: "c=rsi_14%3Alt%3A70" },
  });

  fireEvent.change(screen.getByLabelText("Name"), {
    target: { value: "Oversold" },
  });
  fireEvent.submit(
    screen.getByLabelText("Name").closest("form") as HTMLFormElement,
  );
  await waitFor(() => expect(refresh).toHaveBeenCalled());
});

test("a view's screen changed since it was opened is saved over it under its own name", async () => {
  const { rerender } = render(
    <SavedViews views={VIEWS} search={VIEWS[0].query} />,
  );
  rerender(
    <SavedViews views={VIEWS} search={`${VIEWS[0].query}&sort=rsi_14%3Aasc`} />,
  );

  saveAs("Rising with delivery");

  await waitFor(() =>
    expect(patch).toHaveBeenCalledWith("/screener/views/{view_id}", {
      params: { path: { view_id: 1 } },
      body: { query: `${VIEWS[0].query}&sort=rsi_14%3Aasc` },
    }),
  );
  expect(post).not.toHaveBeenCalled();
});

test("each view is renamed in place or removed at once from Manage views", async () => {
  render(<SavedViews views={VIEWS} search="" />);
  fireEvent.keyDown(
    screen.getByRole("button", { name: "View Default screen" }),
    {
      key: "Enter",
    },
  );
  fireEvent.click(screen.getByRole("menuitem", { name: "Manage views" }));

  fireEvent.click(
    screen.getByRole("button", { name: "Rename Near 52-week high" }),
  );
  const field = screen.getByLabelText("New name for Near 52-week high");
  patch.mockResolvedValueOnce({
    error: { detail: { reason: "view_name_taken" } },
  });
  fireEvent.change(field, { target: { value: "Rising with delivery" } });
  fireEvent.submit(field.closest("form") as HTMLFormElement);
  expect(
    await screen.findByText(
      "A view named “Rising with delivery” exists already",
    ),
  ).toBeDefined();
  fireEvent.change(field, { target: { value: "Close to the high" } });
  fireEvent.submit(field.closest("form") as HTMLFormElement);
  await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
  expect(patch).toHaveBeenLastCalledWith("/screener/views/{view_id}", {
    params: { path: { view_id: 2 } },
    body: { name: "Close to the high" },
  });

  remove.mockResolvedValueOnce({
    response: new Response(null, { status: 500 }),
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Remove Rising with delivery" }),
  );
  expect(
    await screen.findByText("The view could not be removed. Try again."),
  ).toBeDefined();
  fireEvent.click(
    screen.getByRole("button", { name: "Remove Rising with delivery" }),
  );
  await waitFor(() => expect(refresh).toHaveBeenCalledTimes(2));
  expect(remove).toHaveBeenLastCalledWith("/screener/views/{view_id}", {
    params: { path: { view_id: 1 } },
  });
});
