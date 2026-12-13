"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useId, useState } from "react";

import { Button } from "@/components/controls/Button";
import { FormField } from "@/components/controls/FormField";
import { TextField } from "@/components/controls/TextField";
import { Dialog, DialogActions } from "@/components/layout/Dialog";
import { apiClient } from "@/lib/api-client";
import {
  type SavedView,
  VIEW_NAME_LENGTH,
  VIEW_NAME_NEEDED,
  VIEW_NOT_SAVED,
  viewNameTaken,
  viewQuery,
} from "@/lib/saved-views";

async function keep(name: string, query: string, over: SavedView | null) {
  try {
    const { data, error } = over
      ? await apiClient.PATCH("/screener/views/{view_id}", {
          params: { path: { view_id: over.id } },
          body: { query },
        })
      : await apiClient.POST("/screener/views", { body: { name, query } });
    const detail = error?.detail;
    const reason =
      detail && !Array.isArray(detail) && "reason" in detail
        ? detail.reason
        : null;
    return { isKept: data !== undefined, reason };
  } catch {
    return { isKept: false, reason: null };
  }
}

type SaveViewDialogProps = Readonly<{
  /** The screen's address. */
  search: string;
  /** The view the screen started from, kept again under its own name. */
  origin: SavedView | null;
  onClose: () => void;
}>;

// The screen kept under a name; the name of the view it started from keeps it over that view.
export function SaveViewDialog({
  search,
  origin,
  onClose,
}: SaveViewDialogProps) {
  const router = useRouter();
  const formId = useId();
  const [name, setName] = useState(origin?.name ?? "");
  const [nameError, setNameError] = useState<string>();
  const [isBusy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const chosen = name.trim();
    if (chosen === "") {
      setNameError(VIEW_NAME_NEEDED);
      return;
    }
    setNameError(undefined);
    setBusy(true);
    const over = origin?.name === chosen ? origin : null;
    const { isKept, reason } = await keep(chosen, viewQuery(search), over);
    setBusy(false);
    if (isKept) {
      onClose();
      router.refresh();
      return;
    }
    setNameError(
      reason === "view_name_taken" ? viewNameTaken(chosen) : VIEW_NOT_SAVED,
    );
  }

  return (
    <Dialog
      open
      onOpenChange={(open) => (open ? null : onClose())}
      title="Save view"
      canClose={!isBusy}
      footer={
        <DialogActions
          right={
            <>
              <Button type="button" disabled={isBusy} onClick={onClose}>
                Cancel
              </Button>
              <Button
                type="submit"
                form={formId}
                kind="primary"
                isBusy={isBusy}
              >
                {isBusy ? "Saving" : "Save view"}
              </Button>
            </>
          }
        />
      }
    >
      <form id={formId} onSubmit={submit} noValidate>
        <FormField label="Name" error={nameError}>
          {(control) => (
            <TextField
              {...control}
              name="name"
              value={name}
              maxLength={VIEW_NAME_LENGTH}
              onChange={(event) => setName(event.target.value)}
              className="w-full"
            />
          )}
        </FormField>
      </form>
    </Dialog>
  );
}
