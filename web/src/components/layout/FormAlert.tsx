import { TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "cn";

// Why an action just taken failed, said under the control that took it.
export function FormAlert({
  className,
  children,
}: Readonly<{ className?: string; children: ReactNode }>) {
  return (
    <p
      role="alert"
      className={cn(
        "flex items-start gap-1.5 text-header leading-[1.4] font-normal text-flag",
        className,
      )}
    >
      <TriangleAlert aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
      {children}
    </p>
  );
}
