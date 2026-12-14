"use client";

import { Command as CommandPrimitive } from "cmdk";
import { Plus, Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/controls/Button";
import { NoteChip } from "@/components/status/NoteChip";
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandItem,
  CommandList,
} from "@/components/ui/command";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import {
  FIGURES,
  type FigureName,
  FLAGS,
  type FlagName,
  startingCriterion,
  writeCriterion,
  writeFlag,
} from "@/lib/screener-criteria";
import {
  type ScreenView,
  screenHref,
  withAdded,
  withCompaniesOnly,
  withDefaultGate,
} from "@/lib/screener-page";

import { useScreenNavigation } from "./ScreenNavigation";

/** A chip the picker opens: a criterion by its place in the address, or the gate. */
export type ChipPlace = number | "gate";

type Metric = FigureName | FlagName;

// The metrics a screen filters on, grouped by what they measure.
const GROUPS: readonly (readonly [string, readonly Metric[]])[] = [
  [
    "Returns",
    [
      "return_1d",
      "return_1w",
      "return_1m",
      "return_3m",
      "return_6m",
      "return_1y",
      "momentum_12_1",
    ],
  ],
  ["Trend and range", ["rsi_14", "from_52w_high", "is_52w_high", "is_52w_low"]],
  ["Volatility", ["volatility_20d"]],
  ["Liquidity", ["adtv_20d", "volume_ratio_20d"]],
  ["Delivery", ["delivery_pct_1d", "delivery_pct_20d"]],
  ["Venues", ["venue_spread_bps"]],
];

const GROUP =
  "p-0 [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:pt-1.5 [&_[cmdk-group-heading]]:pb-0.5 [&_[cmdk-group-heading]]:text-caption [&_[cmdk-group-heading]]:font-semibold [&_[cmdk-group-heading]]:text-text-subtle";
const ROW =
  "justify-between gap-2 rounded-[3px] px-2 py-1.5 text-cell text-text data-[selected=true]:bg-surface-sunken data-[selected=true]:text-text";

function isFlag(metric: Metric): metric is FlagName {
  return Object.hasOwn(FLAGS, metric);
}

function labelOf(metric: Metric): string {
  return isFlag(metric) ? FLAGS[metric] : FIGURES[metric].label;
}

type AddMetricProps = Readonly<{
  /** The screen's address. */
  search: string;
  view: ScreenView;
  /** Opens a chip for editing once the screen's criteria are those given. */
  onOpen: (place: ChipPlace, criteria: readonly string[]) => void;
}>;

// A search over the metrics a screen can filter on. A metric not in use joins the screen at its
// starting criterion, its chip open to type over; one in use opens its chip; a removed gate or
// Companies comes back from the top.
export function AddMetric({ search, view, onOpen }: AddMetricProps) {
  const router = useRouter();
  const expect = useScreenNavigation();
  const [isOpen, setIsOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const current = new URLSearchParams(search);
  const inUse = new Set<Metric>([
    ...view.criteria.map(({ criterion }) => criterion.figure),
    ...view.flags.map(({ flag }) => flag),
  ]);

  function show(next: URLSearchParams) {
    expect(screenHref(next));
    router.push(screenHref(next), { scroll: false });
  }

  function choose(metric: Metric) {
    setIsOpen(false);
    setTyped("");
    if (isFlag(metric)) {
      if (!inUse.has(metric)) {
        show(withAdded(current, writeFlag(metric)));
      }
      return;
    }
    if (metric === view.gate?.figure) {
      onOpen("gate", current.getAll("c"));
      return;
    }
    const kept = view.criteria.find(
      ({ criterion }) => criterion.figure === metric,
    );
    if (kept) {
      onOpen(kept.at, current.getAll("c"));
      return;
    }
    const next = withAdded(current, writeCriterion(startingCriterion(metric)));
    onOpen(current.getAll("c").length, next.getAll("c"));
    show(next);
  }

  const restorable = [
    ...(view.gate
      ? []
      : [["Liquidity gate", withDefaultGate(current)] as const]),
    ...(view.isCompaniesOnly
      ? []
      : [["Companies only", withCompaniesOnly(current)] as const]),
  ];

  return (
    <Popover open={isOpen} onOpenChange={setIsOpen}>
      <PopoverTrigger asChild>
        <Button kind="ghost" type="button" className="h-7 px-2">
          <Plus aria-hidden="true" />
          Add metric
        </Button>
      </PopoverTrigger>
      <PopoverContent
        align="start"
        className="flex w-[360px] flex-col gap-2.5 rounded-sm border-border-strong bg-surface-raised p-3 text-text shadow-none"
      >
        <Command
          loop
          label="Add metric"
          className="flex flex-col gap-2.5 bg-transparent"
        >
          <span className="flex h-control items-center gap-2 rounded-sm border border-border bg-surface px-2.5 focus-within:border-accent">
            <Search
              aria-hidden="true"
              className="size-3.5 shrink-0 text-text-subtle"
            />
            <CommandPrimitive.Input
              value={typed}
              onValueChange={setTyped}
              placeholder="Search metrics"
              className="min-w-0 grow bg-transparent text-cell text-text outline-none placeholder:text-text-subtle"
            />
          </span>
          <CommandList className="max-h-[420px]">
            <CommandEmpty className="px-2 py-1.5 text-cell text-text-muted">
              {`No metric matches “${typed}”`}
            </CommandEmpty>
            {restorable.length > 0 ? (
              <CommandGroup heading="Screen" className={GROUP}>
                {restorable.map(([label, next]) => (
                  <CommandItem
                    key={label}
                    value={label}
                    onSelect={() => {
                      setIsOpen(false);
                      show(next);
                    }}
                    className={ROW}
                  >
                    {label}
                  </CommandItem>
                ))}
              </CommandGroup>
            ) : null}
            {GROUPS.map(([heading, metrics]) => (
              <CommandGroup key={heading} heading={heading} className={GROUP}>
                {metrics.map((metric) => (
                  <CommandItem
                    key={metric}
                    value={labelOf(metric)}
                    onSelect={() => choose(metric)}
                    className={ROW}
                  >
                    <span>{labelOf(metric)}</span>{" "}
                    {metric === view.gate?.figure ? (
                      <NoteChip>Gate</NoteChip>
                    ) : inUse.has(metric) ? (
                      <NoteChip>In use</NoteChip>
                    ) : null}
                  </CommandItem>
                ))}
              </CommandGroup>
            ))}
          </CommandList>
          <p className="border-t border-border px-2 pt-2.5 text-caption leading-[1.45] text-text-subtle">
            A metric chosen here filters the results and adds a column.
          </p>
        </Command>
      </PopoverContent>
    </Popover>
  );
}
