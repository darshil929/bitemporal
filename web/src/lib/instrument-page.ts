import {
  DEFAULT_PRICE_RANGE,
  PRICE_RANGES,
  type PriceRange,
} from "@/components/controls/DateRange";
import type { components } from "@/lib/api";
import { formatDate } from "@/lib/format";

export type Instrument = components["schemas"]["InstrumentResponse"];
export type Listing = Instrument["listings"][number];
export type CorporateAction = components["schemas"]["CorporateActionResponse"];
export type Venue = Instrument["venues"][number];
export type InstrumentView = Readonly<{
  venue: Venue;
  range: PriceRange;
  showAllActions: boolean;
}>;
export type AddressQuery = Record<string, string | string[] | undefined>;

export const DEFAULT_ACTIONS_SHOWN = 5;

const CLOSURE_WORDS = {
  superseded: "Superseded by a new ISIN",
  renamed: "Renamed",
  merged: "Merged",
} as const;

// The venues in the order the page offers them, the primary first.
export function orderedVenues(instrument: Instrument): Venue[] {
  return [...instrument.venues].sort(
    (a, b) =>
      Number(b === instrument.primary_venue) -
      Number(a === instrument.primary_venue),
  );
}

// The venue, range and action list choice the address names, falling back to defaults.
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
    showAllActions: query.actions === "all",
  };
}

export function instrumentAddress(isin: string, view: InstrumentView): string {
  const base = `/instrument/${isin}?venue=${view.venue}&range=${view.range}`;
  return view.showAllActions ? `${base}&actions=all` : base;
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
