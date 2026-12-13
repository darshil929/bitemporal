import type { components, paths } from "@/lib/api";
import {
  type Criterion,
  type FigureName,
  readCriterion,
} from "@/lib/screener-criteria";

export type ScreenerQuery = Record<string, string | string[] | undefined>;
export type Screen = components["schemas"]["ScreenerResponse"];
export type ScreenedRow = Screen["rows"][number];
type ScreenParameters = NonNullable<
  paths["/screener"]["get"]["parameters"]["query"]
>;

/** The liquidity gate a screen starts with: a twenty-day average traded value of ₹25 Cr or more. */
export const DEFAULT_GATE: Criterion = {
  figure: "adtv_20d",
  comparison: "gte",
  value: 250_000_000,
};
// Most traded first unless the address names another order.
const DEFAULT_SORT = { figure: "adtv_20d", direction: "desc" } as const;
// Figures the table always shows; a criterion on one marks its column rather than adding another.
const SHOWN_FIGURES: readonly FigureName[] = ["return_1d", "venue_spread_bps"];

export type ScreenView = Readonly<{
  gate: Criterion | null;
  isCompaniesOnly: boolean;
  criteria: readonly Criterion[];
  sort: Readonly<{ figure: string; direction: "asc" | "desc" }>;
}>;

function each(value: string | string[] | undefined): string[] {
  return [value ?? []].flat();
}

function firstOf(value: string | string[] | undefined): string | undefined {
  return each(value)[0];
}

/** The screen an address names: its gate, kinds, criteria and order, defaults where it names none. */
export function screenView(query: ScreenerQuery): ScreenView {
  const gate = firstOf(query.gate);
  const [figure, direction] = (firstOf(query.sort) ?? "").split(":");
  return {
    gate: gate === "none" ? null : (readCriterion(gate ?? "") ?? DEFAULT_GATE),
    isCompaniesOnly: firstOf(query.kind) !== "all",
    criteria: each(query.c).flatMap((part) => readCriterion(part) ?? []),
    sort:
      figure && (direction === "asc" || direction === "desc")
        ? { figure, direction }
        : DEFAULT_SORT,
  };
}

/** The screen read from the API, as the address writes it. */
export function screenParameters(query: ScreenerQuery): ScreenParameters {
  const page = Number(firstOf(query.page));
  return {
    gate: firstOf(query.gate),
    kind: firstOf(query.kind) === "all" ? "all" : "companies",
    c: each(query.c),
    sort: firstOf(query.sort),
    page: Number.isInteger(page) && page > 1 ? page : 1,
  };
}

/** The address as a search to change one part of, each criterion in its order. */
export function screenSearch(query: ScreenerQuery): URLSearchParams {
  const search = new URLSearchParams();
  for (const [name, value] of Object.entries(query)) {
    for (const part of each(value)) {
      search.append(name, part);
    }
  }
  return search;
}

export function screenHref(search: URLSearchParams): string {
  const written = search.toString();
  return written ? `/screener?${written}` : "/screener";
}

/** The figures given a column of their own, criteria in order and the gate's last. */
export function figureColumns(view: ScreenView): FigureName[] {
  const named = [...view.criteria, ...(view.gate ? [view.gate] : [])].map(
    ({ figure }) => figure,
  );
  return [...new Set(named)].filter(
    (figure) => !SHOWN_FIGURES.includes(figure),
  );
}

/** Whether a figure is one the screen filters on, which its column marks. */
export function isScreenedOn(view: ScreenView, figure: string): boolean {
  return [...view.criteria, ...(view.gate ? [view.gate] : [])].some(
    (item) => item.figure === figure,
  );
}

/** The screen's address with funds passing as well as companies. */
export function withAllKinds(search: URLSearchParams): URLSearchParams {
  const next = new URLSearchParams(search);
  next.delete("page");
  next.set("kind", "all");
  return next;
}

/** The screen's address ordered by a figure: highest first, or lowest first where it already is. */
export function sortedBy(
  search: URLSearchParams,
  view: ScreenView,
  figure: string,
): URLSearchParams {
  const isHighestFirst =
    view.sort.figure === figure && view.sort.direction === "desc";
  const next = new URLSearchParams(search);
  next.delete("page");
  next.set("sort", `${figure}:${isHighestFirst ? "asc" : "desc"}`);
  return next;
}
