import type { components } from "@/lib/api";
import { asText, formatCount, formatDate, formatReturn } from "@/lib/format";
import { thresholdText } from "@/lib/screener-criteria";
import { DEFAULT_GATE } from "@/lib/screener-page";

export type MarketDay = components["schemas"]["MarketDayResponse"];
export type MarketSummary = components["schemas"]["MarketSummaryResponse"];
export type MovedMost = components["schemas"]["MovedMostResponse"];
export type Mover = components["schemas"]["MoverResponse"];
export type MoveDirection = "up" | "down";

export const NO_FIGURES_YET = "No figures yet.";

const GATE_TEXT = `20-day average traded value of ${thresholdText(DEFAULT_GATE)} or more.`;
const MOVED = { up: "rose", down: "fell" } as const;

/** Why breadth and movers show an earlier day than the one published, or nothing where every
 * venue in session passed its checks. */
export function incompleteDayNotice(market: MarketDay): string | null {
  const failed = market.venues
    .filter((venue) => !venue.is_complete)
    .map((venue) => venue.venue);
  if (!market.published_day || failed.length === 0) {
    return null;
  }
  const verdict = `${failed.join(" and ")} ${formatDate(market.published_day)} did not pass validation.`;
  return market.last_complete_day
    ? `${verdict} Breadth and movers show ${formatDate(market.last_complete_day)}, the last day complete at both venues.`
    : verdict;
}

/** The movers' day and gate, then the largest moves the gate kept out and how many more. */
export function moversCaption(moved: MovedMost, day: string): string {
  const lead = `${formatDate(day)}. ${GATE_TEXT}`;
  if (moved.below_gate.length === 0) {
    return lead;
  }
  const named = moved.below_gate
    .map(
      (move) => `${move.display_name} ${asText(formatReturn(move.return_1d))}`,
    )
    .join(", ");
  const more =
    moved.more_below_gate > 0
      ? `, and ${formatCount(moved.more_below_gate)} more`
      : "";
  return `${lead} Below the gate and otherwise ranked here: ${named}${more}.`;
}

/** In the table's place on a day no company past the gate moved that way. */
export function noMoversText(direction: MoveDirection, day: string): string {
  return `No company past the gate ${MOVED[direction]} on ${formatDate(day)}.`;
}
