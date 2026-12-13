import { Info } from "lucide-react";

import { DateRange } from "@/components/controls/DateRange";
import {
  PrimaryMark,
  SegmentedControl,
} from "@/components/controls/SegmentedControl";
import {
  type Instrument,
  type InstrumentView,
  instrumentAddress,
  isSingleVenue,
  orderedVenues,
} from "@/lib/instrument-page";

import { IndicatorSelect } from "./IndicatorSelect";

// The venue, range and overlays everything below shows, each keeping the other choices; an instrument
// listed at one venue offers no switch.
export function InstrumentToolbar({
  instrument,
  view,
}: Readonly<{ instrument: Instrument; view: InstrumentView }>) {
  const { isin } = instrument;
  return (
    <div className="flex flex-wrap items-center gap-4">
      {isSingleVenue(instrument) ? null : (
        <SegmentedControl
          label="Venue"
          segments={orderedVenues(instrument).map((venue) => ({
            label: venue,
            href: instrumentAddress(isin, { ...view, venue }),
            isSelected: venue === view.venue,
            marker:
              venue === instrument.primary_venue ? <PrimaryMark /> : undefined,
          }))}
        />
      )}
      <DateRange
        selected={view.range}
        hrefFor={(range) => instrumentAddress(isin, { ...view, range })}
      />
      <IndicatorSelect isin={isin} view={view} />
      <p className="ml-auto flex items-center gap-1.5 text-header font-normal text-text-muted">
        <Info aria-hidden="true" className="size-3.5 text-text-subtle" />
        Chart adjusted for splits and bonuses. Close and key figures as traded.
      </p>
    </div>
  );
}

// The price card's choice between its chart and a table of the chart's values, keeping every other
// choice the address carries.
export function PriceViewSwitch({
  isin,
  view,
}: Readonly<{ isin: string; view: InstrumentView }>) {
  return (
    <SegmentedControl
      label="View"
      segments={[false, true].map((showsTable) => ({
        label: showsTable ? "Table" : "Chart",
        href: instrumentAddress(isin, { ...view, showsTable }),
        isSelected: view.showsTable === showsTable,
      }))}
    />
  );
}
