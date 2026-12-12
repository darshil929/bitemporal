"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { Button } from "@/components/controls/Button";
import { FormField } from "@/components/controls/FormField";
import { PasswordField } from "@/components/controls/PasswordField";
import { FormAlert } from "@/components/layout/FormAlert";
import {
  PASSWORD_NOT_SAVED,
  passwordChangeErrors,
} from "@/lib/account-settings";
import { apiClient } from "@/lib/api-client";
import { PASSWORDS_DIFFER } from "@/lib/password-rule";

import { AccountCard, SavedMark } from "./AccountCard";

type Errors = Readonly<{ current?: string; new?: string; again?: string }>;
type ChangeState = "idle" | "busy" | "saved" | "failed";

const FIELDS = [
  ["current", "Current password", "current-password", undefined],
  ["new", "New password", "new-password", "At least 15 characters"],
  ["again", "New password again", "new-password", undefined],
] as const;

type PasswordCardProps = Readonly<{
  /** Told how many other sessions the change ended. */
  onChanged?: (otherSessionsEnded: number) => void;
}>;

// The person's password, replaced once the current one is given; the API ends their other sessions.
export function PasswordCard({ onChanged }: PasswordCardProps) {
  const router = useRouter();
  const [errors, setErrors] = useState<Errors>({});
  const [status, setStatus] = useState<ChangeState>("idle");

  async function change(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const newPassword = String(form.get("new"));
    if (newPassword !== String(form.get("again"))) {
      setErrors({ again: PASSWORDS_DIFFER });
      setStatus("idle");
      return;
    }
    setErrors({});
    setStatus("busy");
    const body = {
      current_password: String(form.get("current")),
      new_password: newPassword,
    };
    const answer = await apiClient
      .POST("/account/password", { body })
      .catch(() => undefined);
    if (answer?.data) {
      formElement.reset();
      setStatus("saved");
      onChanged?.(answer.data.other_sessions_ended);
      router.refresh();
      return;
    }
    const detail = answer?.error?.detail;
    const shown =
      detail && "paused_until" in detail
        ? passwordChangeErrors(detail)
        : undefined;
    setErrors(shown ?? {});
    setStatus(shown ? "idle" : "failed");
  }

  return (
    <AccountCard title="Password">
      <form
        onSubmit={change}
        onChange={() => setStatus((now) => (now === "saved" ? "idle" : now))}
        noValidate
        className="flex flex-col gap-4"
      >
        {FIELDS.map(([name, label, autoComplete, help]) => (
          <div key={name} className="w-[400px] max-w-full">
            <FormField label={label} help={help} error={errors[name]}>
              {({ isInvalid, ...control }) => (
                <PasswordField
                  name={name}
                  required
                  autoComplete={autoComplete}
                  isInvalid={isInvalid}
                  className="w-full"
                  {...control}
                />
              )}
            </FormField>
          </div>
        ))}
        <div className="flex items-center gap-2.5">
          <Button type="submit" kind="primary" isBusy={status === "busy"}>
            {status === "busy" ? "Saving" : "Change password"}
          </Button>
          {status === "saved" ? <SavedMark /> : null}
        </div>
        {status === "failed" ? (
          <FormAlert>{PASSWORD_NOT_SAVED}</FormAlert>
        ) : null}
      </form>
      <p className="text-header leading-normal font-normal text-text-subtle">
        Changing the password signs out every other session and keeps this one.
      </p>
    </AccountCard>
  );
}
