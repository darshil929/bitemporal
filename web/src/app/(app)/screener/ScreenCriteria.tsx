"use client";

import { type ReactNode, useState } from "react";

import {
  CompaniesChip,
  CriterionChip,
  FlagChip,
} from "@/components/controls/CriterionChip";
import {
  FLAGS,
  withCriterion,
  withGate,
  writeCriterion,
} from "@/lib/screener-criteria";
import { type ScreenView, screenHref, withAllKinds } from "@/lib/screener-page";

import { AddMetric, type ChipPlace } from "./AddMetric";
import { useScreenNavigation } from "./ScreenNavigation";

type Opened = Readonly<{
  place: ChipPlace;
  /** The screen's criteria the place refers to; another screen opens nothing. */
  criteria: string;
  times: number;
}>;

// The screen's gate, its kind and each criterion in the address's order, every chip editing or
// removing itself through the address; a metric added or chosen again opens its chip.
export function ScreenCriteria({
  search,
  view,
}: Readonly<{ search: string; view: ScreenView }>) {
  const current = new URLSearchParams(search);
  const expect = useScreenNavigation();
  const [opened, setOpened] = useState<Opened | null>(null);
  const criteria = current.getAll("c").join("&");
  const turnOf = (place: ChipPlace) =>
    opened?.place === place && opened.criteria === criteria ? opened.times : 0;
  const chips: (readonly [number, ReactNode])[] = [
    ...view.criteria.map(({ at, criterion }) => {
      const written = writeCriterion(criterion);
      return [
        at,
        <CriterionChip
          key={`${at}:${written}:${turnOf(at)}`}
          criterion={criterion}
          startsEditing={turnOf(at) > 0}
          removeHref={screenHref(withCriterion(current, at, null))}
          hrefFor={(next) => screenHref(withCriterion(current, at, next))}
          onNavigate={expect}
        />,
      ] as const;
    }),
    ...view.flags.map(
      ({ at, flag }) =>
        [
          at,
          <FlagChip
            key={`${at}:${flag}`}
            label={FLAGS[flag]}
            removeHref={screenHref(withCriterion(current, at, null))}
          />,
        ] as const,
    ),
  ];
  return (
    <div className="flex flex-wrap items-center gap-2">
      {view.gate ? (
        <CriterionChip
          key={`gate:${turnOf("gate")}`}
          criterion={view.gate}
          isGate
          startsEditing={turnOf("gate") > 0}
          removeHref={screenHref(withGate(current, null))}
          hrefFor={(gate) => screenHref(withGate(current, gate))}
          onNavigate={expect}
        />
      ) : null}
      {view.isCompaniesOnly ? (
        <CompaniesChip removeHref={screenHref(withAllKinds(current))} />
      ) : null}
      {chips.sort(([a], [b]) => a - b).map(([, chip]) => chip)}
      <AddMetric
        search={search}
        view={view}
        onOpen={(place, next) =>
          setOpened((last) => ({
            place,
            criteria: next.join("&"),
            times: (last?.times ?? 0) + 1,
          }))
        }
      />
    </div>
  );
}
