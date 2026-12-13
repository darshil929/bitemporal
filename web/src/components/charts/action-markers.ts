import type { components } from "@/lib/api";

type PriceDay = components["schemas"]["PriceDayResponse"];
type CorporateAction = components["schemas"]["CorporateActionResponse"];
export type ActionKind = CorporateAction["action_type"];
// A buyback scales no price, so the chart marks none.
export type MarkedKind = Exclude<ActionKind, "buyback">;

export const MARKER_STRIP_HEIGHT = 26;
// A 16 px circular badge with a 2 px outer ring keeps this clearance from the plot's edges, and
// side-by-side badges on the same ex-date step by this width.
export const MARKER_EDGE = 9;
export const MARKER_STEP = 20;

const ACTION_ORDER: readonly MarkedKind[] = [
  "dividend",
  "bonus",
  "split",
  "consolidation",
  "rights",
  "unhandled",
];

export const ACTION_LEGEND_LABELS: Readonly<Record<MarkedKind, string>> = {
  dividend: "Dividend",
  bonus: "Bonus",
  split: "Split",
  consolidation: "Consolidation",
  rights: "Rights",
  unhandled: "Terms not stated",
};

export type ActionMarkerGroup = Readonly<{
  exDate: string;
  barDate: string;
  types: readonly MarkedKind[];
  hasUnhandled: boolean;
}>;

export type PlacedActionMarker = Readonly<{
  exDate: string;
  lineX: number;
  hasUnhandled: boolean;
  badges: readonly Readonly<{ type: MarkedKind; x: number }>[];
}>;

// Actions whose ex-date falls inside the drawn bars, deduplicated by kind per day and anchored to
// the first bar on or after the ex-date.
export function chartActionMarkers(
  days: readonly PriceDay[],
  actions: readonly CorporateAction[],
): ActionMarkerGroup[] {
  if (days.length === 0 || actions.length === 0) {
    return [];
  }
  const first = days[0].trade_date;
  const last = days[days.length - 1].trade_date;
  const byDay = new Map<string, Set<MarkedKind>>();
  for (const action of actions) {
    if (
      action.action_type === "buyback" ||
      action.ex_date < first ||
      action.ex_date > last
    ) {
      continue;
    }
    const kinds = byDay.get(action.ex_date) ?? new Set<MarkedKind>();
    kinds.add(action.action_type);
    byDay.set(action.ex_date, kinds);
  }
  const groups: ActionMarkerGroup[] = [];
  const ordered = [...byDay.entries()].sort(([a], [b]) => a.localeCompare(b));
  for (const [exDate, seen] of ordered) {
    const anchor = days.find((day) => day.trade_date >= exDate);
    if (!anchor) {
      continue;
    }
    const types = ACTION_ORDER.filter((kind) => seen.has(kind));
    groups.push({
      exDate,
      barDate: anchor.trade_date,
      types,
      hasUnhandled: seen.has("unhandled"),
    });
  }
  return groups;
}

// The distinct action kinds present on the chart, in canonical legend order.
export function actionLegendKinds(
  groups: readonly ActionMarkerGroup[],
): MarkedKind[] {
  const present = new Set<MarkedKind>();
  for (const group of groups) {
    for (const kind of group.types) {
      present.add(kind);
    }
  }
  return ACTION_ORDER.filter((kind) => present.has(kind));
}

// Pixel coordinates for each day's vertical guide and side-by-side circular badges, clamped inside
// the plot so edge markers never clip into the price axis or card border.
export function placeActionMarkers(
  groups: readonly ActionMarkerGroup[],
  coordinateFor: (tradeDate: string) => number | null,
  plotWidth: number,
): PlacedActionMarker[] {
  if (plotWidth <= 0) {
    return [];
  }
  const placed: PlacedActionMarker[] = [];
  for (const group of groups) {
    const raw = coordinateFor(group.barDate);
    if (raw === null) {
      continue;
    }
    const lineX = Math.min(Math.max(raw, 0), plotWidth);
    const span = (group.types.length - 1) * MARKER_STEP;
    const maxStart = Math.max(MARKER_EDGE, plotWidth - MARKER_EDGE - span);
    const start = Math.min(Math.max(lineX, MARKER_EDGE), maxStart);
    placed.push({
      exDate: group.exDate,
      lineX,
      hasUnhandled: group.hasUnhandled,
      badges: group.types.map((type, index) => ({
        type,
        x: start + index * MARKER_STEP,
      })),
    });
  }
  return placed;
}
