import {
  DEFAULT_PRICE_RANGE,
  PRICE_RANGES,
  type PriceRange,
} from "@/components/controls/DateRange";
import type { components } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { addressIndicators, type Indicator } from "@/lib/indicators";

export type Instrument = components["schemas"]["InstrumentResponse"];
export type Listing = Instrument["listings"][number];
export type CorporateAction = components["schemas"]["CorporateActionResponse"];
export type PriceDay = components["schemas"]["PriceDayResponse"];
export type Venue = Instrument["venues"][number];
export type InstrumentView = Readonly<{
  venue: Venue;
  range: PriceRange;
  indicators: readonly Indicator[];
  /** The price card shows its values as a table rather than a chart. */
  showsTable: boolean;
  showAllActions: boolean;
}>;
export type AddressQuery = Record<string, string | string[] | undefined>;

export const DEFAULT_ACTIONS_SHOWN = 5;

const CLOSURE_WORDS = {
  superseded: "Superseded by a new ISIN",
  renamed: "Renamed",
  merged: "Merged",
} as const;

// The venues in the order the page offers them, the primary first; where every listing is closed
// (superseded or delisted), fall back to the venues the instrument traded at, NSE before BSE.
export function orderedVenues(instrument: Instrument): Venue[] {
  const list =
    instrument.venues.length > 0
      ? [...instrument.venues]
      : [...new Set(instrument.listings.map((listing) => listing.exchange))];
  return list.sort((a, b) => {
    if (instrument.primary_venue) {
      const byPrimary =
        Number(b === instrument.primary_venue) -
        Number(a === instrument.primary_venue);
      if (byPrimary !== 0) return byPrimary;
    }
    return Number(b === "NSE") - Number(a === "NSE");
  });
}

export function isSingleVenue(instrument: Instrument): boolean {
  return instrument.is_single_listed || orderedVenues(instrument).length === 1;
}

// The open listing for a venue (or scrip code), falling back to the newest closed stretch when
// every stretch is closed.
export function currentListing(
  listings: readonly Listing[],
  predicate: (listing: Listing) => boolean,
): Listing | undefined {
  const matching = listings.filter(predicate);
  const open = matching.find((listing) => listing.delisting_date === null);
  if (open) return open;
  return [...matching].sort((a, b) =>
    (b.delisting_date ?? b.listing_date).localeCompare(
      a.delisting_date ?? a.listing_date,
    ),
  )[0];
}

// The venue, range, overlays, chart or table and action list choice the address names, falling back
// to defaults.
export function instrumentView(
  instrument: Instrument,
  query: AddressQuery,
): InstrumentView {
  const venues = orderedVenues(instrument);
  return {
    venue: venues.find((venue) => venue === query.venue) ?? venues[0],
    range:
      PRICE_RANGES.find((range) => range === query.range) ??
      DEFAULT_PRICE_RANGE,
    indicators: addressIndicators(query.indicators),
    showsTable: query.view === "table",
    showAllActions: query.actions === "all",
  };
}

export function instrumentAddress(isin: string, view: InstrumentView): string {
  const base = `/instrument/${isin}?venue=${view.venue}&range=${view.range}`;
  const overlays =
    view.indicators.length > 0
      ? `&indicators=${view.indicators.join(",")}`
      : "";
  const table = view.showsTable ? "&view=table" : "";
  return `${base}${overlays}${table}${view.showAllActions ? "&actions=all" : ""}`;
}

// The files the key figures were read from, named as the venues publish them.
export function figureSources(venue: Venue, isSingleListed: boolean): string {
  const read = `Prices from the ${venue} bhavcopy. Delivery from the ${venue} delivery file.`;
  if (isSingleListed) {
    return read;
  }
  return `${read} Spread against the ${venue === "NSE" ? "BSE" : "NSE"} close.`;
}

// `delisted` marks 90 days without a trade at that venue rather than its legal status.
export function listingClosureReason(listing: Listing): string | null {
  if (!listing.closure_reason) return null;
  if (listing.closure_reason === "delisted") {
    return listing.delisting_date
      ? `No trade at ${listing.exchange} since ${formatDate(listing.delisting_date)}`
      : `No trade at ${listing.exchange}`;
  }
  return CLOSURE_WORDS[listing.closure_reason];
}

export function actionLabel(action: CorporateAction): string {
  if (action.action_type === "dividend") {
    return action.qualifier && action.qualifier !== "ordinary"
      ? `Dividend, ${action.qualifier}`
      : "Dividend";
  }
  const kind = action.action_type;
  return kind.charAt(0).toUpperCase() + kind.slice(1);
}

// Actions up to the venue's as-of day, newest first.
export function actionsThrough(
  actions: readonly CorporateAction[],
  through: string | null,
): CorporateAction[] {
  const shown = through
    ? actions.filter((action) => action.ex_date <= through)
    : [...actions];
  return shown.sort(
    (a, b) =>
      b.ex_date.localeCompare(a.ex_date) ||
      a.action_type.localeCompare(b.action_type) ||
      a.qualifier.localeCompare(b.qualifier),
  );
}

// Banner wording when one or more unhandled corporate actions fall inside the drawn chart range.
export function unhandledActionNotice(
  days: readonly PriceDay[],
  actions: readonly CorporateAction[],
): string | null {
  if (days.length === 0) return null;
  const first = days[0].trade_date;
  const last = days[days.length - 1].trade_date;
  const unhandled = actions
    .filter(
      (action) =>
        action.action_type === "unhandled" &&
        action.ex_date >= first &&
        action.ex_date <= last,
    )
    .sort((a, b) => b.ex_date.localeCompare(a.ex_date));
  if (unhandled.length === 0) return null;
  const newest = unhandled[0];
  const day = formatDate(newest.ex_date);
  if (unhandled.length === 1) {
    const reads = newest.purpose ? ` reads "${newest.purpose}" and` : "";
    return `The action of ${day}${reads} carries no terms, so no price is adjusted for it and the move it caused is flagged rather than left unexplained.`;
  }
  const latest = newest.purpose ? `${day}, "${newest.purpose}"` : day;
  return `${unhandled.length} actions in this range carry no terms (latest: ${latest}), so no price is adjusted for them and the moves they caused are flagged rather than left unexplained.`;
}
