import { useId } from "react";

import { DayCompleteness } from "@/components/status/DayCompleteness";
import { VenueBadge } from "@/components/status/VenueBadge";
import { HeroFigure } from "@/components/values/HeroFigure";
import type { components } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { type Instrument, orderedVenues } from "@/lib/instrument-page";

type Day = components["schemas"]["KeyFiguresResponse"];

// The instrument's names and venues beside its close as traded, the day the close is from and that
// day's checks at the venue shown.
export function InstrumentHeader({
  instrument,
  day,
}: Readonly<{ instrument: Instrument; day: Day }>) {
  const headingId = useId();
  const open = instrument.listings.filter(
    (listing) => listing.delisting_date === null,
  );
  const symbol = open.find((listing) => listing.exchange === day.venue);
  const scripCode = open.find((listing) => listing.scrip_code)?.scrip_code;
  const type = instrument.instrument_type;
  return (
    <section
      aria-labelledby={headingId}
      className="flex flex-wrap items-end justify-between gap-6"
    >
      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-3">
          <h1 id={headingId} className="text-title text-text">
            {instrument.display_name}
          </h1>
          <div className="flex items-center gap-1.5">
            {orderedVenues(instrument).map((venue) => (
              <VenueBadge
                key={venue}
                venue={venue}
                isPrimary={venue === instrument.primary_venue}
              />
            ))}
          </div>
        </div>
        <p className="flex flex-wrap items-center gap-4 text-cell text-text-muted">
          <span className="font-mono text-text">{instrument.isin}</span>
          {symbol ? (
            <span className="font-mono text-text">{symbol.local_symbol}</span>
          ) : null}
          {scripCode ? (
            <span>
              BSE <span className="font-mono text-text">{scripCode}</span>
            </span>
          ) : null}
          <span>{type.charAt(0).toUpperCase() + type.slice(1)}</span>
        </p>
      </div>
      <div className="flex flex-col items-end gap-1.5">
        <HeroFigure
          close={day.close}
          change={day.change_1d}
          returnFraction={day.return_1d}
          nullReason={`No trade at ${day.venue}`}
        />
        <div className="flex items-center gap-2">
          {day.trade_date ? (
            <span className="text-caption text-text-subtle">
              {day.venue} close, {formatDate(day.trade_date)}
            </span>
          ) : null}
          {day.is_day_complete === null ? null : (
            <DayCompleteness
              venue={day.venue}
              isComplete={day.is_day_complete}
            />
          )}
        </div>
      </div>
    </section>
  );
}
