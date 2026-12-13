"use client";

import { useRouter } from "next/navigation";
import { Fragment } from "react";

import {
  DropdownMenuCheckboxItem,
  DropdownMenuLabel,
  DropdownMenuNote,
} from "@/components/controls/DropdownMenu";
import { Select } from "@/components/controls/Select";
import {
  INDICATOR_GROUPS,
  INDICATORS,
  indicatorsShown,
  toggleIndicator,
} from "@/lib/indicators";
import { type InstrumentView, instrumentAddress } from "@/lib/instrument-page";

// The overlays the chart draws, carried in the address; the menu stays open while several are chosen.
export function IndicatorSelect({
  isin,
  view,
}: Readonly<{ isin: string; view: InstrumentView }>) {
  const router = useRouter();
  return (
    <Select
      prefix="Indicators"
      value={indicatorsShown(view.indicators)}
      menuClassName="w-60"
    >
      {INDICATOR_GROUPS.map((group) => (
        <Fragment key={group}>
          <DropdownMenuLabel>{group}</DropdownMenuLabel>
          {INDICATORS.filter((indicator) => indicator.group === group).map(
            ({ id, label }) => (
              <DropdownMenuCheckboxItem
                key={id}
                checked={view.indicators.includes(id)}
                onSelect={(event) => event.preventDefault()}
                onCheckedChange={() =>
                  router.push(
                    instrumentAddress(isin, {
                      ...view,
                      indicators: toggleIndicator(view.indicators, id),
                    }),
                    { scroll: false },
                  )
                }
              >
                {label}
              </DropdownMenuCheckboxItem>
            ),
          )}
        </Fragment>
      ))}
      <DropdownMenuNote>
        Overlays share the price axis. RSI, MACD and other oscillators have a
        scale of their own and are not offered here.
      </DropdownMenuNote>
    </Select>
  );
}
