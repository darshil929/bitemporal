import {
  DEFAULT_PRICE_RANGE,
  PRICE_RANGES,
  type PriceRange,
} from "@/components/controls/DateRange";
import type { components } from "@/lib/api";
import { formatDate } from "@/lib/format";

export type Instrument = components["schemas"]["InstrumentResponse"];
export type Listing = Instrument["listings"][number];
export type Venue = Instrument["venues"][number];
export type InstrumentView = Readonly<{ venue: Venue; range: PriceRange }>;
export type AddressQuery = Record<string, string | string[] | undefined>;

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

// The venue and range the address names, or the primary venue and six months where it names none
// the instrument offers.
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
  };
}

export function instrumentAddress(isin: string, view: InstrumentView): string {
  return `/instrument/${isin}?venue=${view.venue}&range=${view.range}`;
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
