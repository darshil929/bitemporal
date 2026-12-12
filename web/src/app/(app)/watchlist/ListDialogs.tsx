"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useId, useState } from "react";

import { Button } from "@/components/controls/Button";
import { FormField } from "@/components/controls/FormField";
import { TextField } from "@/components/controls/TextField";
import { ConfirmDialog } from "@/components/layout/ConfirmDialog";
import { Dialog, DialogActions } from "@/components/layout/Dialog";
import { apiClient } from "@/lib/api-client";
import {
  LIST_LIMIT_REACHED,
  LIST_NAME_LENGTH,
  LIST_NAME_NEEDED,
  LIST_NOT_DELETED,
  LIST_NOT_SAVED,
  listDeletionChanges,
  listNameTaken,
  type Watchlist,
  watchlistHref,
} from "@/lib/watchlist";

type ListDialogProps = Readonly<{ onClose: () => void }>;

async function saveList(renaming: Watchlist | null, name: string) {
  try {
    const { data, error } = renaming
      ? await apiClient.PATCH("/watchlists/{watchlist_id}", {
          params: { path: { watchlist_id: renaming.id } },
          body: { name },
        })
      : await apiClient.POST("/watchlists", { body: { name } });
    const detail = error?.detail;
    const reason =
      detail && !Array.isArray(detail) && "reason" in detail
        ? detail.reason
        : null;
    return { saved: data ?? null, reason };
  } catch {
    return { saved: null, reason: null };
  }
}

// A new list's name, or a kept list's new one, each refusal said under the field. A new list opens
// once kept; a renamed one is read again in place.
export function ListNameDialog({
  renaming,
  onClose,
}: ListDialogProps & Readonly<{ renaming: Watchlist | null }>) {
  const router = useRouter();
  const formId = useId();
  const [name, setName] = useState(renaming?.name ?? "");
  const [nameError, setNameError] = useState<string>();
  const [isBusy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const chosen = name.trim();
    if (chosen === "") {
      setNameError(LIST_NAME_NEEDED);
      return;
    }
    setNameError(undefined);
    setBusy(true);
    const { saved, reason } = await saveList(renaming, chosen);
    setBusy(false);
    if (saved) {
      onClose();
      return renaming ? router.refresh() : router.push(watchlistHref(saved));
    }
    setNameError(
      reason === "watchlist_name_taken"
        ? listNameTaken(chosen)
        : reason === "watchlist_limit_reached"
          ? LIST_LIMIT_REACHED
          : LIST_NOT_SAVED,
    );
  }

  return (
    <Dialog
      open
      onOpenChange={(open) => (open ? null : onClose())}
      title={renaming ? "Rename list" : "New list"}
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
                {renaming
                  ? isBusy
                    ? "Saving"
                    : "Save"
                  : isBusy
                    ? "Creating"
                    : "Create list"}
              </Button>
            </>
          }
        />
      }
    >
      <form
        id={formId}
        onSubmit={submit}
        noValidate
        className="flex flex-col gap-3.5"
      >
        <FormField label="Name" error={nameError}>
          {(control) => (
            <TextField
              {...control}
              name="name"
              value={name}
              maxLength={LIST_NAME_LENGTH}
              onChange={(event) => setName(event.target.value)}
              className="w-full"
            />
          )}
        </FormField>
      </form>
    </Dialog>
  );
}

// Deleting a list ends its entries and their alerts; the default list opens afterwards.
export function DeleteListDialog({
  list,
  onClose,
}: ListDialogProps & Readonly<{ list: Watchlist }>) {
  const router = useRouter();
  const [isBusy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function remove() {
    setBusy(true);
    setError(null);
    const answer = await apiClient
      .DELETE("/watchlists/{watchlist_id}", {
        params: { path: { watchlist_id: list.id } },
      })
      .catch(() => null);
    setBusy(false);
    if (!answer?.response.ok) {
      setError(LIST_NOT_DELETED);
      return;
    }
    onClose();
    router.push("/watchlist");
    router.refresh();
  }

  return (
    <ConfirmDialog
      open
      onOpenChange={(open) => (open ? null : onClose())}
      title={`Delete the ${list.name} list?`}
      description="The list leaves the List menu. The history of its entries is kept."
      changes={listDeletionChanges(list)}
      confirmLabel="Delete list"
      busyLabel="Deleting"
      isBusy={isBusy}
      error={error}
      onConfirm={remove}
    />
  );
}
