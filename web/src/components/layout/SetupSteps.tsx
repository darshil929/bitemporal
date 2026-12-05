import { Check } from "lucide-react";

import { cn } from "cn";

const STEPS = ["Create the admin", "Load the history"] as const;

// Where the setup stands: the admin created, then the history loaded, the current step marked.
export function SetupSteps({ current = 1 }: Readonly<{ current?: 1 | 2 }>) {
  return (
    <div className="flex items-center gap-6">
      <span className="text-cell text-text-muted">Setting up</span>
      <ol className="flex items-center gap-6">
        {STEPS.map((label, index) => {
          const step = index + 1;
          const isDone = step < current;
          const isCurrent = step === current;
          return (
            <li
              key={label}
              aria-current={isCurrent ? "step" : undefined}
              className={cn(
                "flex items-center gap-6 text-cell font-medium",
                isCurrent ? "text-text" : "text-text-muted",
              )}
            >
              {index > 0 ? (
                <span
                  aria-hidden="true"
                  className="h-px w-8 bg-border-strong"
                />
              ) : null}
              <span className="inline-flex items-center gap-2">
                <span
                  aria-hidden="true"
                  className={cn(
                    "inline-flex size-5 items-center justify-center rounded-full text-caption",
                    isCurrent
                      ? "bg-text font-semibold text-surface"
                      : "border border-border-strong text-text-muted",
                  )}
                >
                  {isDone ? (
                    <Check strokeWidth={2.6} className="size-[11px]" />
                  ) : (
                    step
                  )}
                </span>
                {label}
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
