import { expect, test } from "vitest";

import {
  figureColumns,
  isScreenedOn,
  screenHref,
  screenParameters,
  screenSearch,
  screenView,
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
