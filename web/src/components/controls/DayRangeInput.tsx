"use client";

import {
  Calendar,
  ChevronLeft,
  ChevronRight,
  TriangleAlert,
} from "lucide-react";
import { useState } from "react";

import { cn } from "cn";

import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { formatDate } from "@/lib/format";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"] as const;
const MONTH_TITLE = new Intl.DateTimeFormat("en-GB", {
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});
const NAV_CLS =
  "inline-flex size-[26px] items-center justify-center rounded-sm border border-border text-text-muted disabled:text-border-strong";
const TRIGGER_CLS =
  "inline-flex h-control w-[152px] items-center gap-2 rounded-sm border bg-surface px-2.5 text-cell text-text tabular-nums outline-none focus-visible:border-accent disabled:bg-surface-sunken disabled:text-text-subtle";
const DAY_CLS =
  "flex h-[30px] items-center justify-center rounded-[3px] text-header font-normal tabular-nums outline-none focus-visible:ring-1 focus-visible:ring-accent";

type Bounds = Readonly<{
  firstDay: string;
  lastDay: string;
  minDay: string;
  maxDay: string;
}>;
const ym = (iso: string): number =>
  Number(iso.slice(0, 4)) * 12 + Number(iso.slice(5, 7)) - 1;

function monthCells(monthIndex: number): (string | null)[] {
  const [year, month] = [Math.floor(monthIndex / 12), (monthIndex % 12) + 1];
  const pad = (new Date(Date.UTC(year, month - 1, 1)).getUTCDay() + 6) % 7;
  const days = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const ymStr = `${year}-${String(month).padStart(2, "0")}`;
  return [
    ...Array<null>(pad).fill(null),
    ...Array.from(
      { length: days },
      (_, i) => `${ymStr}-${String(i + 1).padStart(2, "0")}`,
    ),
  ];
}

function dayTone(iso: string, r: Bounds): string {
  if (iso < r.minDay || iso > r.maxDay) return "text-border-strong";
  if (iso === r.firstDay || iso === r.lastDay)
    return "bg-text font-semibold text-surface";
  const base =
    iso >= r.firstDay && iso <= r.lastDay
      ? "bg-surface-sunken text-text"
      : "text-text hover:bg-surface-sunken";
  return iso === r.maxDay
    ? `${base} shadow-[inset_0_0_0_1px_var(--color-border-strong)]`
    : base;
}

function DayPicker(
  p: Readonly<{
    label: string;
    value: string;
    range: Bounds;
    hasError: boolean;
    disabled: boolean;
    onPick: (iso: string) => void;
  }>,
) {
  const [open, setOpen] = useState(false);
  const [shown, setShown] = useState(() => ym(p.value));
  const title = MONTH_TITLE.format(
    new Date(Date.UTC(Math.floor(shown / 12), shown % 12, 1)),
  );
  const nav = (dir: -1 | 1, label: string, off: boolean) => {
    const Icon = dir === -1 ? ChevronLeft : ChevronRight;
    return (
      <button
        type="button"
        aria-label={label}
        disabled={off}
        onClick={() => setShown((m) => m + dir)}
        className={NAV_CLS}
      >
        <Icon aria-hidden className="size-[13px]" />
      </button>
    );
  };

  return (
    <Popover
      open={open}
      onOpenChange={(next) => (next && setShown(ym(p.value)), setOpen(next))}
    >
      <PopoverTrigger asChild>
        <button
          type="button"
          aria-label={p.label}
          disabled={p.disabled}
          className={cn(
            TRIGGER_CLS,
            p.hasError
              ? "border-flag"
              : open
                ? "border-accent"
                : "border-border",
          )}
        >
          <Calendar
            aria-hidden
            className="size-3.5 shrink-0 text-text-subtle"
          />
          <span>{formatDate(p.value)}</span>
        </button>
      </PopoverTrigger>
      <PopoverContent
        align="start"
        className="flex w-[280px] flex-col gap-2 rounded-sm border-border-strong bg-surface-raised p-3 text-text shadow-none"
      >
        <div className="flex items-center justify-between">
          {nav(-1, "Previous month", shown <= ym(p.range.minDay))}
          <div className="text-cell font-semibold text-text">{title}</div>
          {nav(1, "Next month", shown >= ym(p.range.maxDay))}
        </div>
        <div className="grid grid-cols-7 gap-0.5">
          {WEEKDAYS.map((day) => (
            <div
              key={day}
              className="flex h-6 items-center justify-center text-caption text-text-subtle"
            >
              {day}
            </div>
          ))}
          {monthCells(shown).map((iso, i) =>
            iso ? (
              <button
                key={iso}
                type="button"
                aria-label={formatDate(iso)}
                disabled={iso < p.range.minDay || iso > p.range.maxDay}
                onClick={() => (p.onPick(iso), setOpen(false))}
                className={cn(DAY_CLS, dayTone(iso, p.range))}
              >
                {Number(iso.slice(8, 10))}
              </button>
            ) : (
              <div key={`pad-${i}`} />
            ),
          )}
        </div>
      </PopoverContent>
    </Popover>
  );
}

// Two bounded dates with month-grid calendars; bounds sit beneath, replaced by an error if invalid.
export function DayRangeInput(
  p: Bounds &
    Readonly<{
      bounds?: string;
      error?: string;
      disabled?: boolean;
      onChange: (firstDay: string, lastDay: string) => void;
    }>,
) {
  const shared = {
    range: p,
    hasError: Boolean(p.error),
    disabled: Boolean(p.disabled),
  };
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-center gap-2">
        <DayPicker
          {...shared}
          label="First day"
          value={p.firstDay}
          onPick={(d) => p.onChange(d, d > p.lastDay ? d : p.lastDay)}
        />
        <span className="text-cell text-text-subtle">to</span>
        <DayPicker
          {...shared}
          label="Last day"
          value={p.lastDay}
          onPick={(d) => p.onChange(d < p.firstDay ? d : p.firstDay, d)}
        />
      </div>
      {p.error ? (
        <p
          role="alert"
          className="flex items-start gap-[5px] text-header leading-[1.4] font-normal text-flag"
        >
          <TriangleAlert aria-hidden className="mt-px size-3 shrink-0" />
          {p.error}
        </p>
      ) : p.bounds ? (
        <p className="text-header leading-[1.4] font-normal text-text-subtle">
          {p.bounds}
        </p>
      ) : null}
    </div>
  );
}
