import type { components, paths } from "@/lib/api";
import { formatCount } from "@/lib/format";
import {
  type Criterion,
  describeCriterion,
  type FigureName,
  FLAGS,
  type FlagName,
  readCriterion,
  readFlag,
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
  /** Each criterion with its place among the address's criteria, which its chip edits. */
  criteria: readonly Readonly<{ at: number; criterion: Criterion }>[];
  flags: readonly Readonly<{ at: number; flag: FlagName }>[];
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
    criteria: each(query.c).flatMap((part, at) => {
      const criterion = readCriterion(part);
      return criterion ? [{ at, criterion }] : [];
    }),
    flags: each(query.c).flatMap((part, at) => {
      const flag = readFlag(part);
      return flag ? [{ at, flag }] : [];
    }),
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

function screened(view: ScreenView): Criterion[] {
  return view.criteria.map(({ criterion }) => criterion);
}

/** The figures given a column of their own, criteria in order and the gate's last. */
export function figureColumns(view: ScreenView): FigureName[] {
  const named = [...screened(view), ...(view.gate ? [view.gate] : [])].map(
    ({ figure }) => figure,
  );
  return [...new Set(named)].filter(
    (figure) => !SHOWN_FIGURES.includes(figure),
  );
}

/** Whether a figure is one the screen filters on, which its column marks. */
export function isScreenedOn(view: ScreenView, figure: string): boolean {
  return [...screened(view), ...(view.gate ? [view.gate] : [])].some(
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

/** The screen's address with one more criterion, written as the address writes it. */
export function withAdded(
  search: URLSearchParams,
  part: string,
): URLSearchParams {
  const next = new URLSearchParams(search);
  next.delete("page");
  next.append("c", part);
  return next;
}

/** The screen's address with the liquidity gate a screen starts with. */
export function withDefaultGate(search: URLSearchParams): URLSearchParams {
  const next = new URLSearchParams(search);
  next.delete("page");
  next.delete("gate");
  return next;
}

/** The screen's address with companies alone. */
export function withCompaniesOnly(search: URLSearchParams): URLSearchParams {
  const next = new URLSearchParams(search);
  next.delete("page");
  next.delete("kind");
  return next;
}

export const GATE_OFF_NOTE =
  "The liquidity gate is off. Instruments below ₹25 Cr of 20-day average traded value are included, and a close on a thin day may not be a price that could have been dealt at.";
export const NO_MATCHES = "No instrument matches every criterion";

/** The count over the results: those passing of those screened, or the rows shown of those passing. */
export function screenCount(screen: Screen): string {
  return screen.matched > screen.row_cap
    ? `${formatCount(screen.row_cap)} of ${formatCount(screen.matched)} instruments`
    : `${formatCount(screen.matched)} of ${formatCount(screen.screened)} instruments`;
}

export function rowCapNote(screen: Screen): string {
  return `The view matches ${formatCount(screen.matched)} instruments and results stop at ${formatCount(screen.row_cap)}. Add a criterion to see the rest.`;
}

function listed(parts: readonly string[]): string {
  return parts.length < 2
    ? parts.join("")
    : `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}`;
}

function isSame(a: Criterion, b: Criterion | null): boolean {
  return (
    b !== null &&
    a.figure === b.figure &&
    a.comparison === b.comparison &&
    a.value === b.value
  );
}

/** Why a screen nothing passes is empty: how many pass every criterion but the one excluding them. */
export function noMatchesText(screen: Screen, view: ScreenView): string {
  const strictest = screen.strictest;
  if (strictest === null) {
    return "Removing any one of them still leaves none.";
  }
  const named = readCriterion(strictest.criterion);
  const flagged = readFlag(strictest.criterion);
  const items = [
    ...view.criteria.map(({ at, criterion }) => ({
      at,
      text: describeCriterion(criterion),
      isStrictest: !strictest.is_gate && isSame(criterion, named),
    })),
    ...view.flags.map(({ at, flag }) => ({
      at,
      text: FLAGS[flag],
      isStrictest: !strictest.is_gate && flag === flagged,
    })),
  ].sort((a, b) => a.at - b.at);
  const excluding = strictest.is_gate
    ? "The liquidity gate"
    : (items.find((item) => item.isStrictest)?.text ?? strictest.criterion);
  const rest = [
    ...(view.gate && !strictest.is_gate ? ["the gate"] : []),
    ...items.filter((item) => !item.isStrictest).map((item) => item.text),
  ];
  if (rest.length === 0) {
    return `${excluding} excludes every one of the ${formatCount(strictest.screened)} instruments.`;
  }
  return `${formatCount(strictest.passing_the_rest)} of ${formatCount(strictest.screened)} pass ${listed(rest)}. ${excluding} excludes every one of them.`;
}
