import type { components } from "@/lib/api";
import { formatDate } from "@/lib/format";

export type MarketDay = components["schemas"]["MarketDayResponse"];
export type MarketSummary = components["schemas"]["MarketSummaryResponse"];

export const NO_FIGURES_YET = "No figures yet.";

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
