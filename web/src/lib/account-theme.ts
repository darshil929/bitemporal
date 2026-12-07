import type { components } from "@/lib/api";
import { apiClient } from "@/lib/api-client";

export type Theme = components["schemas"]["SessionResponse"]["theme"];

// Read out in place of the shell button's glyph: what pressing it does.
export const THEME_SWITCH_LABELS: Record<Theme, string> = {
  light: "Switch to dark theme",
  dark: "Switch to light theme",
};

// Shows the page in a theme at once, before the account has kept it.
export function showTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
}

// Keeps a theme with the account, so it follows the person to another device; whether it was kept.
export async function keepTheme(theme: Theme): Promise<boolean> {
  return apiClient
    .PATCH("/account", { body: { theme } })
    .then(({ response }) => response.ok)
    .catch(() => false);
}
