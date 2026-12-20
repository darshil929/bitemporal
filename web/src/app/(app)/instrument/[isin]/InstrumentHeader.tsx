import { Info } from "lucide-react";
import Link from "next/link";
import { useId } from "react";

import { Tooltip } from "@/components/layout/Tooltip";
import { DayCompleteness } from "@/components/status/DayCompleteness";
import { StalePill } from "@/components/status/StalePill";
import { StatusPill } from "@/components/status/StatusPill";
import { VenueBadge } from "@/components/status/VenueBadge";
import { HeroFigure } from "@/components/values/HeroFigure";
import type { components } from "@/lib/api";
import { formatDate, formatSinceDate } from "@/lib/format";
import {
  type Instrument,
  currentListing,
  isSingleVenue,
  orderedVenues,
} from "@/lib/instrument-page";

type Day = components["schemas"]["KeyFiguresResponse"];

const PARTIAL_DAY_NOTE =
  "This session did not pass every check. Downstream figures wait for a complete day.";

function PartialDay({ venue }: Readonly<{ venue: string }>) {
  return (
    <Tooltip text={PARTIAL_DAY_NOTE}>
      <span tabIndex={0} className="inline-flex">
        <DayCompleteness venue={venue} isComplete={false} />
      </span>
    </Tooltip>
  );
}

// The instrument's names and venues beside its close as traded, the day the close is from and that
// day's checks at the venue shown.
export function InstrumentHeader({
  instrument,
  day,
  latestCompleteDay = null,
}: Readonly<{
  instrument: Instrument;
  day: Day;
  latestCompleteDay?: string | null;
}>) {
  const headingId = useId();
  const venues = orderedVenues(instrument);
  const singleVenue = isSingleVenue(instrument);
  const symbol = currentListing(
    instrument.listings,
    (listing) => listing.exchange === day.venue,
  );
  const scripCode = currentListing(
    instrument.listings,
    (listing) => listing.scrip_code !== null,
  )?.scrip_code;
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
          <div className="flex flex-wrap items-center gap-1.5">
            {venues.map((venue) => (
              <VenueBadge
                key={venue}
                venue={venue}
                isPrimary={
                  !singleVenue &&
                  !instrument.superseded_by &&
                  venue === instrument.primary_venue
                }
              />
            ))}
            {instrument.superseded_by ? (
              <StatusPill icon={Info}>Superseded by a new ISIN</StatusPill>
            ) : singleVenue && venues[0] ? (
              <StatusPill icon={Info}>Listed at {venues[0]} only</StatusPill>
            ) : null}
          </div>
        </div>
        <p className="flex flex-wrap items-center gap-4 text-cell text-text-muted">
          <span className="font-mono text-text">{instrument.isin}</span>
          {instrument.superseded_by ? (
            <span>
              Successor{" "}
              <Link
                href={`/instrument/${instrument.superseded_by}`}
                prefetch={false}
                className="font-mono text-accent hover:underline"
              >
                {instrument.superseded_by}
              </Link>
            </span>
          ) : null}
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
          since={
            day.change_since && day.trade_date
              ? formatSinceDate(day.change_since, day.trade_date)
              : undefined
          }
          nullReason={`No trade at ${day.venue}`}
        />
        <div className="flex flex-wrap items-center justify-end gap-2">
          {day.is_stale && day.trade_date ? (
            <>
              <StalePill
                isoDate={day.trade_date}
                tradingDaysBehind={day.trading_days_behind ?? undefined}
              />
              {latestCompleteDay ? (
                <span className="text-caption text-text-subtle">
                  Latest complete day {formatDate(latestCompleteDay)}
                </span>
              ) : null}
              {day.is_day_complete === false ? (
                <PartialDay venue={day.venue} />
              ) : null}
            </>
          ) : (
            <>
              {day.trade_date ? (
                <span className="text-caption text-text-subtle">
                  {day.venue} close, {formatDate(day.trade_date)}
                </span>
              ) : null}
              {day.is_day_complete === false ? (
                <PartialDay venue={day.venue} />
              ) : day.is_day_complete === true ? (
                <DayCompleteness venue={day.venue} isComplete />
              ) : null}
            </>
          )}
        </div>
      </div>
    </section>
  );
}
