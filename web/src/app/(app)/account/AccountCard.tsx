import { Check } from "lucide-react";
import type { ReactNode } from "react";

// A form card of the account page, its title at the size the form cards are drawn at.
export function AccountCard({
  title,
  children,
}: Readonly<{ title: string; children: ReactNode }>) {
  return (
    <section className="flex flex-col gap-4 rounded-sm border border-border bg-surface-raised p-6">
      <h2 className="text-[20px] font-semibold tracking-[-0.01em] text-text">
        {title}
      </h2>
      {children}
    </section>
  );
}

// Beside the control whose change was kept.
export function SavedMark() {
  return (
    <span className="inline-flex items-center gap-1 text-header font-normal text-text-muted">
      <Check aria-hidden="true" strokeWidth={2.5} className="size-3" />
      Saved
    </span>
  );
}
