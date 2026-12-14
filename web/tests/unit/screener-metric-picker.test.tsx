import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, expect, test, vi } from "vitest";

import { ScreenCriteria } from "@/app/(app)/screener/ScreenCriteria";
import {
  type ScreenerQuery,
  screenSearch,
  screenView,
} from "@/lib/screener-page";

const { push } = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

beforeAll(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe(): void {}
      unobserve(): void {}
      disconnect(): void {}
    },
  );
  Element.prototype.scrollIntoView = () => {};
});
afterEach(() => {
  cleanup();
  push.mockClear();
});

function criteriaOf(query: ScreenerQuery) {
  return (
    <ScreenCriteria
      search={screenSearch(query).toString()}
      view={screenView(query)}
    />
  );
}

function choose(metric: string) {
  fireEvent.click(screen.getByRole("button", { name: "Add metric" }));
  fireEvent.click(
    screen.getByRole("option", { name: new RegExp(`^${metric}`) }),
  );
}

test("the picker groups the metrics and tags the gate's and those in use", () => {
  render(criteriaOf({ c: "return_3m:gt:0" }));
  fireEvent.click(screen.getByRole("button", { name: "Add metric" }));

  expect(screen.getByRole("option", { name: "ADTV 20D Gate" })).toBeDefined();
  expect(
    screen.getByRole("option", { name: "Return 3M In use" }),
  ).toBeDefined();
  expect(
    screen.getByRole("option", { name: "52-week low today" }),
  ).toBeDefined();
  expect(screen.queryByText("Screen")).toBeNull();
  expect(
    screen.getByText(
      "A metric chosen here filters the results and adds a column.",
    ),
  ).toBeDefined();
});

test("a metric not in use joins the screen at its starting criterion, its chip open", () => {
  const { rerender } = render(criteriaOf({ c: "return_3m:gt:0" }));

  choose("RSI 14");
  expect(push).toHaveBeenCalledWith(
    "/screener?c=return_3m%3Agt%3A0&c=rsi_14%3Alt%3A70",
    { scroll: false },
  );
  rerender(criteriaOf({ c: ["return_3m:gt:0", "rsi_14:lt:70"] }));

  expect(screen.getByLabelText("RSI 14 threshold")).toBeDefined();
  expect(screen.queryByLabelText("Return 3M threshold")).toBeNull();
});

test("a metric in use opens its chip, and the gate's opens the gate", () => {
  render(criteriaOf({ c: "return_3m:gt:0" }));

  choose("Return 3M");
  expect(screen.getByLabelText("Return 3M threshold")).toBeDefined();
  choose("ADTV 20D");

  expect(push).not.toHaveBeenCalled();
  expect(screen.getByLabelText("ADTV 20D threshold")).toBeDefined();
});

test("a removed gate and Companies come back from the top of the picker", () => {
  render(criteriaOf({ gate: "none", kind: "all", page: "2" }));

  choose("Companies only");
  expect(push).toHaveBeenLastCalledWith("/screener?gate=none", {
    scroll: false,
  });
  choose("Liquidity gate");
  expect(push).toHaveBeenLastCalledWith("/screener?kind=all", {
    scroll: false,
  });
  choose("52-week high today");
  expect(push).toHaveBeenLastCalledWith(
    "/screener?gate=none&kind=all&c=is_52w_high%3Aeq%3Atrue",
    { scroll: false },
  );
});
