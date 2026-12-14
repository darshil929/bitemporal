"use client";

import type { ReactNode } from "react";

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

// The screen's gate, its kind and each criterion in the address's order, every chip editing or
// removing itself through the address.
export function ScreenCriteria({
  search,
  view,
}: Readonly<{ search: string; view: ScreenView }>) {
  const current = new URLSearchParams(search);
  const chips: (readonly [number, ReactNode])[] = [
    ...view.criteria.map(
      ({ at, criterion }) =>
        [
          at,
          <CriterionChip
            key={`${at}:${writeCriterion(criterion)}`}
            criterion={criterion}
            removeHref={screenHref(withCriterion(current, at, null))}
            hrefFor={(next) => screenHref(withCriterion(current, at, next))}
          />,
        ] as const,
    ),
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
          criterion={view.gate}
          isGate
          removeHref={screenHref(withGate(current, null))}
          hrefFor={(gate) => screenHref(withGate(current, gate))}
        />
      ) : null}
      {view.isCompaniesOnly ? (
        <CompaniesChip removeHref={screenHref(withAllKinds(current))} />
      ) : null}
      {chips.sort(([a], [b]) => a - b).map(([, chip]) => chip)}
    </div>
  );
}
