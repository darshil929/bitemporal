import { type ReactNode, Suspense } from "react";

import { InstrumentSearch } from "@/components/controls/InstrumentSearch";
import { AccountMenu } from "@/components/layout/AccountMenu";
import { ShellNavigation } from "@/components/layout/ShellNavigation";
import { SyncButton } from "@/components/layout/SyncButton";
import { ThemeButton } from "@/components/layout/ThemeButton";
import { DataStatusPill } from "@/components/status/DataStatusPill";
import type { SignedInPerson } from "@/lib/page-access";

export function AppShell({
  person,
  children,
}: Readonly<{ person: SignedInPerson; children: ReactNode }>) {
  return (
    <>
      <header className="flex h-14 items-center gap-8 border-b border-border bg-surface px-gutter">
        <span className="text-heading tracking-[-0.01em] text-text">
          Bitemporal
        </span>
        <ShellNavigation />
        <div className="ml-auto flex min-w-0 items-center gap-2.5">
          <InstrumentSearch shortcutKey="/" className="w-70 min-w-0" />
          <DataStatusPill isAdmin={person.role === "admin"} />
          <Suspense>
            <SyncButton isAdmin={person.role === "admin"} />
          </Suspense>
          <ThemeButton key={person.theme} theme={person.theme} />
          <AccountMenu person={person} />
        </div>
      </header>
      <main className="flex flex-col gap-section p-gutter">{children}</main>
    </>
  );
}
