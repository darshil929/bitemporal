import { expect, test } from "vitest";

import { figureText, startingCriterion } from "@/lib/screener-criteria";
import {
  figureColumns,
  isScreenedOn,
  noMatchesText,
  type Screen,
  screenHref,
  screenParameters,
  screenSearch,
  screenView,
  withAdded,
  withCompaniesOnly,
  withDefaultGate,
} from "@/lib/screener-page";

const ADDRESS = {
  c: ["return_3m:gt:0", "delivery_pct_20d:gt:50", "return_1d:gt:0"],
  sort: "return_3m:desc",
  page: "2",
};

test("an address names its screen, defaults filling what it leaves out", () => {
  expect(screenView({})).toEqual({
    gate: { figure: "adtv_20d", comparison: "gte", value: 250_000_000 },
    isCompaniesOnly: true,
    criteria: [],
    flags: [],
    sort: { figure: "adtv_20d", direction: "desc" },
  });
  expect(screenView({ gate: "none", kind: "all" })).toMatchObject({
    gate: null,
    isCompaniesOnly: false,
  });
  expect(screenParameters(ADDRESS)).toEqual({
    gate: undefined,
    kind: "companies",
    c: ADDRESS.c,
    sort: "return_3m:desc",
    page: 2,
  });
  expect(screenHref(screenSearch(ADDRESS))).toBe(
    "/screener?c=return_3m%3Agt%3A0&c=delivery_pct_20d%3Agt%3A50&c=return_1d%3Agt%3A0&sort=return_3m%3Adesc&page=2",
  );
  expect(screenHref(screenSearch({}))).toBe("/screener");
  expect(figureColumns(screenView(ADDRESS))).toEqual([
    "return_3m",
    "delivery_pct_20d",
    "adtv_20d",
  ]);
});

test("a criterion on a figure the table always shows marks that column rather than adding one", () => {
  const view = screenView(ADDRESS);

  expect(isScreenedOn(view, "return_1d")).toBe(true);
  expect(isScreenedOn(view, "venue_spread_bps")).toBe(false);
  expect(
    figureColumns(screenView({ gate: "none", c: "venue_spread_bps:lt:50" })),
  ).toEqual([]);
});

test("a flag in the address is a criterion of its own, each criterion keeping its place", () => {
  const view = screenView({
    c: ["is_52w_high:eq:true", "return_3m:gt:0"],
  });

  expect(view.flags).toEqual([{ at: 0, flag: "is_52w_high" }]);
  expect(view.criteria).toEqual([
    { at: 1, criterion: { figure: "return_3m", comparison: "gt", value: 0 } },
  ]);
  expect(figureColumns(view)).toEqual(["return_3m", "adtv_20d"]);
});

test("a metric added starts at its criterion, and a removed gate or Companies comes back", () => {
  const search = screenSearch({ gate: "none", kind: "all", page: "3" });

  expect(
    [
      "rsi_14",
      "from_52w_high",
      "return_3m",
      "delivery_pct_20d",
      "venue_spread_bps",
    ].map((figure) =>
      startingCriterion(figure as Parameters<typeof startingCriterion>[0]),
    ),
  ).toEqual([
    { figure: "rsi_14", comparison: "lt", value: 70 },
    { figure: "from_52w_high", comparison: "gt", value: -0.1 },
    { figure: "return_3m", comparison: "gt", value: 0 },
    { figure: "delivery_pct_20d", comparison: "gt", value: 50 },
    { figure: "venue_spread_bps", comparison: "lt", value: 50 },
  ]);
  expect(screenHref(withAdded(search, "rsi_14:lt:70"))).toBe(
    "/screener?gate=none&kind=all&c=rsi_14%3Alt%3A70",
  );
  expect(screenHref(withDefaultGate(search))).toBe("/screener?kind=all");
  expect(screenHref(withCompaniesOnly(search))).toBe("/screener?gate=none");
  expect(figureText("rsi_14", 68.4234)).toBe("68.4");
});

const EMPTY: Screen = {
  day: "2025-12-31",
  matched: 0,
  screened: 34,
  page: 1,
  page_size: 50,
  row_cap: 500,
  rows: [],
  strictest: null,
  sources: [],
};

test("an empty screen names the criterion excluding the rest, the gate, or neither", () => {
  const gateNamed = screenView({
    c: ["return_1d:gt:0.03", "delivery_pct_20d:gt:60"],
  });
  const strictest = { is_gate: true, passing_the_rest: 2, screened: 34 };

  expect(
    noMatchesText(
      {
        ...EMPTY,
        strictest: { ...strictest, criterion: "adtv_20d:gte:250000000" },
      },
      gateNamed,
    ),
  ).toBe(
    "2 of 34 pass Return 1D above 3.00% and Delivery 20D above 60.0%. The liquidity gate excludes every one of them.",
  );
  expect(noMatchesText(EMPTY, gateNamed)).toBe(
    "Removing any one of them still leaves none.",
  );
  expect(
    noMatchesText(
      {
        ...EMPTY,
        strictest: {
          ...strictest,
          is_gate: false,
          criterion: "is_52w_low:eq:true",
        },
      },
      screenView({ gate: "none", c: "is_52w_low:eq:true" }),
    ),
  ).toBe("52-week low today excludes every one of the 34 instruments.");
});
