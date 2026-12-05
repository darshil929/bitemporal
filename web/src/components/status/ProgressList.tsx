import { Check, Circle, CircleMinus, TriangleAlert } from "lucide-react";

import { cn } from "cn";

export type ProgressState =
  "done" | "running" | "pending" | "failed" | "skipped" | "warned";

export type ProgressRow = Readonly<{
  key: string;
  label: string;
  state: ProgressState;
  detail?: string;
  value?: string;
}>;

const MARKS = {
  done: { icon: Check, color: "text-text-muted", stroke: 2.4 },
  failed: { icon: TriangleAlert, color: "text-flag", stroke: 2 },
  warned: { icon: TriangleAlert, color: "text-text-muted", stroke: 2 },
  skipped: { icon: CircleMinus, color: "text-text-subtle", stroke: 2 },
  pending: { icon: Circle, color: "text-border-strong", stroke: 2 },
} as const;

// Ordered list of flow stages or tasks with state marks, optional detail, and trailing value.
export function ProgressList({
  rows,
  className,
}: Readonly<{ rows: readonly ProgressRow[]; className?: string }>) {
  return (
    <ol
      className={cn(
        "overflow-hidden rounded-sm border border-border bg-surface-raised",
        className,
      )}
    >
      {rows.map((row, index) => {
        const muted = row.state === "pending" || row.state === "skipped";
        const failed = row.state === "failed";
        const mark = row.state === "running" ? null : MARKS[row.state];
        return (
          <li
            key={row.key}
            data-state={row.state}
            className={cn(
              "flex min-h-10 items-center gap-3 px-3 py-1.5",
              index > 0 && "border-t border-border",
              failed && "bg-flag-surface",
            )}
          >
            <span className="inline-flex w-4 shrink-0 justify-center">
              {mark ? (
                <mark.icon
                  aria-hidden
                  strokeWidth={mark.stroke}
                  className={cn("size-[15px]", mark.color)}
                />
              ) : (
                <span className="inline-flex size-[15px] items-center justify-center">
                  <span
                    aria-hidden
                    className="size-2 rounded-full bg-text motion-safe:animate-pulse"
                  />
                </span>
              )}
            </span>
            <div className="flex min-w-0 grow flex-col gap-px">
              <div
                className={cn(
                  "text-cell font-medium",
                  muted ? "text-text-muted" : "text-text",
                )}
              >
                {row.label}
              </div>
              {row.detail ? (
                <div
                  className={cn(
                    "text-header leading-[1.4] font-normal",
                    failed ? "text-flag" : "text-text-muted",
                  )}
                >
                  {row.detail}
                </div>
              ) : null}
            </div>
            {row.value ? (
              <div className="text-right text-header font-normal whitespace-nowrap text-text-muted tabular-nums">
                {row.value}
              </div>
            ) : null}
          </li>
        );
      })}
    </ol>
  );
}
