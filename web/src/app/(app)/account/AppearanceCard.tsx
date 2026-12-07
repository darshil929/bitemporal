"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { SegmentedControl } from "@/components/controls/SegmentedControl";
import { keepTheme, showTheme, type Theme } from "@/lib/account-theme";

import { AccountCard } from "./AccountCard";

const THEMES: readonly [Theme, string][] = [
  ["light", "Light"],
  ["dark", "Dark"],
];

// Light or dark, kept with the account: the page switches at once, and a choice the account could
// not keep is switched back.
export function AppearanceCard({ theme }: Readonly<{ theme: Theme }>) {
  const router = useRouter();
  const [shown, setShown] = useState(theme);

  async function choose(next: Theme) {
    if (next === shown) {
      return;
    }
    const previous = shown;
    setShown(next);
    showTheme(next);
    if (!(await keepTheme(next))) {
      setShown(previous);
      showTheme(previous);
      return;
    }
    router.refresh();
  }

  return (
    <AccountCard title="Appearance">
      <div className="flex flex-col gap-1.5">
        <span aria-hidden="true" className="text-header text-text-muted">
          Theme
        </span>
        <div>
          <SegmentedControl
            label="Theme"
            segments={THEMES.map(([value, label]) => ({
              label,
              isSelected: value === shown,
              onSelect: () => void choose(value),
            }))}
          />
        </div>
      </div>
      <p className="text-header leading-normal font-normal text-text-subtle">
        Kept with the account, so it follows to another device. Light by
        default.
      </p>
    </AccountCard>
  );
}
