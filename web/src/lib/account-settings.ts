import type { components } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { PASSWORD_PROBLEMS } from "@/lib/password-rule";

export type OwnAccount = components["schemas"]["OwnAccountResponse"];
type PasswordChangeRefused = components["schemas"]["PasswordChangeRefused"];

export const DISPLAY_NAME_NEEDED = "Enter a display name";
export const DISPLAY_NAME_NOT_SAVED =
  "The display name could not be saved. Try again.";
export const PASSWORD_NOT_SAVED = "The password could not be saved. Try again.";

// A refused password change, said under the field it concerns: a wrong current password or a pause
// under the current one, the rule's refusal under the new one.
export function passwordChangeErrors(
  refusal: PasswordChangeRefused,
): Readonly<{ current?: string; new?: string }> | undefined {
  if (refusal.reason === "wrong_password") {
    return { current: "The current password is not right" };
  }
  if (refusal.reason === "paused") {
    const text = "Too many attempts. Password changes and sign-in are paused";
    const until = refusal.paused_until;
    return {
      current: until ? `${text} until ${formatDateTime(until)}.` : `${text}.`,
    };
  }
  const problem = PASSWORD_PROBLEMS[refusal.reason];
  return problem ? { new: problem } : undefined;
}
