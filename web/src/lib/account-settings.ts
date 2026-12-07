import type { components } from "@/lib/api";

export type OwnAccount = components["schemas"]["OwnAccountResponse"];

export const DISPLAY_NAME_NEEDED = "Enter a display name";
export const DISPLAY_NAME_NOT_SAVED =
  "The display name could not be saved. Try again.";
