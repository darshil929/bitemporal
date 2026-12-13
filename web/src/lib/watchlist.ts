import type { components } from "@/lib/api";
import {
  asText,
  formatBps,
  formatCount,
  formatDate,
  formatDeliveryShare,
  formatPrice,
  formatReturn,
  formatSinceDate,
} from "@/lib/format";

export type Watchlist = components["schemas"]["WatchlistResponse"];
export type WatchlistRows = components["schemas"]["WatchlistRowsResponse"];
export type WatchlistRow = components["schemas"]["WatchlistRowResponse"];
export type WatchlistAlert = components["schemas"]["AlertResponse"];
export type WatchlistVerdict = components["schemas"]["VerdictResponse"];
export type WatchlistQuery = Readonly<{ list?: string | string[] }>;
export type AlertRule = WatchlistAlert["rule"];

export const DEFAULT_LIST_NAME = "Watchlist";
export const ALERT_EVALUATION_NOTE =
  "Alerts evaluate on the close of each session the venue publishes.";
// A 1M return runs across the instrument's 21 sessions before its day.
const MONTH_RETURN_SESSIONS = 21;

const PAUSED_REASONS: Record<
  NonNullable<WatchlistVerdict["paused_reason"]>,
  string
> = {
  not_traded: "No trade on the newest session",
  capital_action:
    "A capital action changed the price scale after this alert was set",
};

// The refusals of an addition the person can act on; any other reads as a failure.
const ADD_REFUSALS: Readonly<Partial<Record<string, string>>> = {
  entry_limit_reached: "The list holds 500 instruments, the most it can.",
  instrument_not_listed: "Not listed on any venue now.",
};
export const ADD_FAILED = "The instrument could not be added. Try again.";

export function addRefusalText(reason: string | null | undefined): string {
  return ADD_REFUSALS[reason ?? ""] ?? ADD_FAILED;
}

export const LIST_NAME_LENGTH = 80;
export const LIST_NAME_NEEDED = "Enter a name";
export const LIST_LIMIT_REACHED = "20 lists are kept already, the most allowed";
export const LIST_NOT_SAVED = "The list could not be saved. Try again.";
export const LIST_NOT_DELETED = "The list could not be deleted. Try again.";

export function listNameTaken(name: string): string {
  return `A list named “${name}” exists already`;
}

/** What deleting a list ends: its entries, and the alerts any of them carries. */
export function listDeletionChanges(list: Watchlist): string[] {
  const count = list.entries.length;
  if (count === 0) {
    return [];
  }
  const entries = `Ends its ${formatCount(count)} ${count === 1 ? "entry" : "entries"}`;
  return list.entries.some((entry) => entry.alert)
    ? [entries, "Ends the alerts set on them"]
    : [entries];
}

/** The list named in `?list=<id>`, else the default list, else the first kept list. */
export function resolveWatchlist(
  watchlists: readonly Watchlist[],
  query: WatchlistQuery,
): Watchlist | null {
  const raw = Array.isArray(query.list) ? query.list[0] : query.list;
  if (raw && /^\d+$/.test(raw)) {
    const chosen = watchlists.find((list) => list.id === Number(raw));
    if (chosen) {
      return chosen;
    }
  }
  return watchlists.find((list) => list.is_default) ?? watchlists[0] ?? null;
}

/** The address of a list; the default list omits the query parameter. */
export function watchlistHref(watchlist: Pick<Watchlist, "id" | "is_default">) {
  return watchlist.is_default
    ? "/watchlist"
    : `/watchlist?list=${watchlist.id}`;
}

export function emptyListTitle(name: string): string {
  return name.toLowerCase() === "watchlist"
    ? "No instruments in the watchlist"
    : `No instruments in the ${name} list`;
}

/** The rule an alert evaluates, as a short sentence in the unit the rule stores. */
export function formatAlertRule(alert: WatchlistAlert): string {
  switch (alert.rule) {
    case "move_beyond":
      return `Move beyond ±${formatPrice(alert.threshold * 100).text}%`;
    case "close_above":
      return `Close above ${asText(formatPrice(alert.threshold))}`;
    case "close_below":
      return `Close below ${asText(formatPrice(alert.threshold))}`;
    case "delivery_above":
      return `Delivery above ${asText(formatDeliveryShare(alert.threshold))}`;
    case "delivery_below":
      return `Delivery below ${asText(formatDeliveryShare(alert.threshold))}`;
    case "spread_above":
      return `Spread above ${asText(formatBps(alert.threshold))}`;
  }
}

export const ALERT_RULES: Readonly<Record<AlertRule, string>> = {
  move_beyond: "Move beyond",
  close_above: "Close above",
  close_below: "Close below",
  delivery_above: "Delivery above",
  delivery_below: "Delivery below",
  spread_above: "Spread above",
};
export const ALERT_NOT_SAVED = "The alert could not be saved. Try again.";
export const ALERT_NOT_REMOVED = "The alert could not be removed. Try again.";

/** A stored threshold as the editor's field shows it: a move in percent, the rest in their unit. */
export function thresholdText({ rule, threshold }: WatchlistAlert): string {
  if (rule === "move_beyond") {
    return (threshold * 100).toFixed(2);
  }
  return rule.startsWith("close") ? threshold.toFixed(2) : String(threshold);
}

/** The threshold the API stores for what was typed, a move's percent given as a fraction. */
export function parseThreshold(
  rule: AlertRule,
  typed: string,
): { threshold: number } | { refusal: string } {
  const value = Number(typed.trim().replaceAll(",", ""));
  if (typed.trim() === "" || !Number.isFinite(value) || value <= 0) {
    return { refusal: "Enter a number above 0" };
  }
  if (rule.startsWith("delivery") && value >= 100) {
    return { refusal: "A delivery threshold is below 100%" };
  }
  return { threshold: rule === "move_beyond" ? value / 100 : value };
}

/** A change and 1D measured from a session before the venue's previous one. */
export function changeSinceNote(since: string, day: string): string {
  return `Against ${formatDate(since)}, its last session before ${formatDate(day)}`;
}

/** A 1M return starting before the venue's 21st session back. */
export function monthSinceNote(since: string): string {
  return `Since ${formatDate(since)}, ${MONTH_RETURN_SESSIONS} sessions traded`;
}

function moveSentence(row: WatchlistRow, move: string): string {
  return row.change_since && row.trade_date
    ? `The move since ${formatSinceDate(row.change_since, row.trade_date)} is ${move}`
    : `Today's move is ${move}`;
}

// The figure a rule judges on the row's own session, named and formatted.
function judgedFigure(rule: AlertRule, row: WatchlistRow): string | null {
  switch (rule) {
    case "move_beyond":
      return row.return_1d === null
        ? null
        : moveSentence(row, asText(formatReturn(row.return_1d)));
    case "close_above":
    case "close_below":
      return row.close === null
        ? null
        : `Today's close is ${asText(formatPrice(row.close))}`;
    case "delivery_above":
    case "delivery_below":
      return row.delivery_pct_1d === null
        ? null
        : `Today's delivery is ${asText(formatDeliveryShare(row.delivery_pct_1d))}`;
    case "spread_above":
      return row.venue_spread_bps === null
        ? null
        : `Today's spread is ${asText(formatBps(row.venue_spread_bps))}`;
  }
}

/** Where a rule is judged, then its figure on the row's session while the row's figures are current. */
export function alertHelp(rule: AlertRule, row: WatchlistRow): string {
  const judged = `Evaluated on the ${row.venue} close of each session the venue publishes.`;
  const figure = row.is_stale ? null : judgedFigure(rule, row);
  return figure ? `${judged} ${figure}.` : judged;
}

export function pausedReasonText(
  reason: WatchlistVerdict["paused_reason"],
): string {
  return reason ? PAUSED_REASONS[reason] : "Alert paused";
}

export function watchlistFooterSummary(
  instrumentCount: number,
  triggeredCount: number,
): string {
  const instruments = `${formatCount(instrumentCount)} ${instrumentCount === 1 ? "instrument" : "instruments"}`;
  const alerts = `${formatCount(triggeredCount)} ${triggeredCount === 1 ? "alert" : "alerts"} triggered`;
  return `${instruments}. ${alerts}. ${ALERT_EVALUATION_NOTE}`;
}
