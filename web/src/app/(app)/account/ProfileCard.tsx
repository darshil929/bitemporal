"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { Button } from "@/components/controls/Button";
import { FormField } from "@/components/controls/FormField";
import { TextField } from "@/components/controls/TextField";
import { FormAlert } from "@/components/layout/FormAlert";
import {
  DISPLAY_NAME_NEEDED,
  DISPLAY_NAME_NOT_SAVED,
  type OwnAccount,
} from "@/lib/account-settings";
import { apiClient } from "@/lib/api-client";
import { ROLE_LABELS } from "@/lib/user-management";

import { AccountCard, SavedMark } from "./AccountCard";

const NAME_LENGTH = 80;
const CHANGED_BY_ADMIN = "Changed by an admin";

type SaveState = "idle" | "busy" | "saved" | "failed";

// The person's display name, which they change, beside the username and role an admin changes.
export function ProfileCard({ account }: Readonly<{ account: OwnAccount }>) {
  const router = useRouter();
  const [name, setName] = useState(account.display_name);
  const [error, setError] = useState<string>();
  const [status, setStatus] = useState<SaveState>("idle");

  async function save(event: FormEvent) {
    event.preventDefault();
    if (name.trim() === "") {
      setError(DISPLAY_NAME_NEEDED);
      return;
    }
    setError(undefined);
    setStatus("busy");
    const saved = await apiClient
      .PATCH("/account", { body: { display_name: name } })
      .then(({ response }) => response.ok)
      .catch(() => false);
    if (!saved) {
      setStatus("failed");
      return;
    }
    setStatus("saved");
    router.refresh();
  }

  return (
    <AccountCard title="Profile">
      <form onSubmit={save} noValidate className="flex flex-col gap-2.5">
        <FormField
          label="Display name"
          help="Shown in the account menu and the audit log"
          error={error}
        >
          {(control) => (
            <div className="flex flex-wrap items-center gap-2.5">
              <TextField
                {...control}
                name="display_name"
                autoComplete="name"
                maxLength={NAME_LENGTH}
                value={name}
                onChange={(event) => {
                  setName(event.target.value);
                  setStatus("idle");
                }}
                className="w-[400px] max-w-full"
              />
              <Button type="submit" kind="secondary" isBusy={status === "busy"}>
                {status === "busy" ? "Saving" : "Save"}
              </Button>
              {status === "saved" ? <SavedMark /> : null}
            </div>
          )}
        </FormField>
        {status === "failed" ? (
          <FormAlert>{DISPLAY_NAME_NOT_SAVED}</FormAlert>
        ) : null}
      </form>
      <div className="flex w-[400px] max-w-full flex-col gap-4">
        <FormField label="Username" aside={CHANGED_BY_ADMIN}>
          {(control) => (
            <TextField
              {...control}
              value={account.username}
              readOnly
              className="w-full font-mono"
            />
          )}
        </FormField>
        <FormField label="Role" aside={CHANGED_BY_ADMIN}>
          {(control) => (
            <TextField
              {...control}
              value={ROLE_LABELS[account.role]}
              readOnly
              className="w-full"
            />
          )}
        </FormField>
      </div>
    </AccountCard>
  );
}
