import { ChevronDown } from "lucide-react";

type VenueChipProps = Readonly<{
  venue: string;
  /** Open exchanges for the instrument; more than one enables venue switching. */
  venues: readonly string[];
  primaryVenue: string | null;
}>;

// Dual-listed entries show a bordered chip with a dot on the primary venue; single-listed entries
// read "<venue> only" without a selector, and superseded entries show the venue in plain text.
export function VenueChip({ venue, venues, primaryVenue }: VenueChipProps) {
  if (venues.length === 1) {
    return (
      <span className="inline-flex items-center gap-[5px] text-header font-normal text-text-muted">
        <span className="font-mono">{venue}</span>
        <span className="text-text-subtle">only</span>
      </span>
    );
  }
  if (venues.length === 0) {
    return (
      <span className="font-mono text-header font-normal text-text-muted">
        {venue}
      </span>
    );
  }
  return (
    <span className="inline-flex h-6 items-center gap-[5px] rounded-sm border border-border bg-surface-raised pr-1.5 pl-2 text-header font-normal text-text">
      <span className="font-mono">{venue}</span>
      {venue === primaryVenue ? (
        <span
          aria-label="Primary venue"
          className="size-1.5 rounded-full bg-text"
        />
      ) : null}
      <ChevronDown aria-hidden="true" className="size-3 text-text-subtle" />
    </span>
  );
}
