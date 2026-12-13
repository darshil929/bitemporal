"use client";

import {
  CompaniesChip,
  CriterionChip,
} from "@/components/controls/CriterionChip";
import {
  withCriterion,
  withGate,
  writeCriterion,
} from "@/lib/screener-criteria";
import { type ScreenView, screenHref, withAllKinds } from "@/lib/screener-page";

// The screen's gate, its kind and each criterion, every chip editing or removing itself through
// the address.
export function ScreenCriteria({
  search,
  view,
}: Readonly<{ search: string; view: ScreenView }>) {
  const current = new URLSearchParams(search);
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
      {view.criteria.map((criterion, index) => (
        <CriterionChip
          key={`${index}:${writeCriterion(criterion)}`}
          criterion={criterion}
          removeHref={screenHref(withCriterion(current, index, null))}
          hrefFor={(next) => screenHref(withCriterion(current, index, next))}
        />
      ))}
    </div>
  );
}
