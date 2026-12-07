"use client";

import { Moon, Sun } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { IconButton } from "@/components/controls/IconButton";
import {
  keepTheme,
  showTheme,
  THEME_SWITCH_LABELS,
  type Theme,
} from "@/lib/account-theme";

// Light or dark for the whole application: the page switches at once, the account keeps the choice,
// and a choice the account could not keep is switched back.
export function ThemeButton({ theme }: Readonly<{ theme: Theme }>) {
  const router = useRouter();
  const [shown, setShown] = useState(theme);
  const [isSaving, setSaving] = useState(false);

  async function switchTheme() {
    if (isSaving) {
      return;
    }
    const next: Theme = shown === "light" ? "dark" : "light";
    setShown(next);
    showTheme(next);
    setSaving(true);
    const kept = await keepTheme(next);
    setSaving(false);
    if (!kept) {
      setShown(shown);
      showTheme(shown);
      return;
    }
    router.refresh();
  }

  return (
    <IconButton
      icon={shown === "light" ? Moon : Sun}
      label={THEME_SWITCH_LABELS[shown]}
      onClick={switchTheme}
    />
  );
}
