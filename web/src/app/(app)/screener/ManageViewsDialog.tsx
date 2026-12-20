"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { Button } from "@/components/controls/Button";
import { TextField } from "@/components/controls/TextField";
import { Dialog, DialogActions } from "@/components/layout/Dialog";
import { FormAlert } from "@/components/layout/FormAlert";
import { apiClient } from "@/lib/api-client";
import {
  NO_VIEWS,
  type SavedView,
  VIEW_NAME_LENGTH,
  VIEW_NAME_NEEDED,
  VIEW_NOT_REMOVED,
  VIEW_NOT_RENAMED,
  viewNameTaken,
} from "@/lib/saved-views";

async function renamed(view: SavedView, name: string): Promise<string | null> {
  try {
    const { data, error } = await apiClient.PATCH("/screener/views/{view_id}", {
      params: { path: { view_id: view.id } },
      body: { name },
    });
    const detail = error?.detail;
    const isTaken =
      detail && !Array.isArray(detail) && detail.reason === "view_name_taken";
    return data ? null : isTaken ? viewNameTaken(name) : VIEW_NOT_RENAMED;
  } catch {
    return VIEW_NOT_RENAMED;
  }
}

async function isRemoved(view: SavedView): Promise<boolean> {
  try {
    const { response } = await apiClient.DELETE("/screener/views/{view_id}", {
      params: { path: { view_id: view.id } },
    });
    return response.ok;
  } catch {
    return false;
  }
}

function Renaming({
  view,
  onDone,
}: Readonly<{ view: SavedView; onDone: () => void }>) {
  const router = useRouter();
  const [name, setName] = useState(view.name);
  const [refusal, setRefusal] = useState<string>();
  const [isBusy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const chosen = name.trim();
    if (chosen === "") {
      setRefusal(VIEW_NAME_NEEDED);
      return;
    }
    setBusy(true);
    const refused = chosen === view.name ? null : await renamed(view, chosen);
    setBusy(false);
    setRefusal(refused ?? undefined);
    if (refused === null) {
      onDone();
      router.refresh();
    }
  }

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-1.5 py-2">
      <div className="flex items-center gap-2">
        <TextField
          label={`New name for ${view.name}`}
          isInvalid={refusal !== undefined}
          value={name}
          maxLength={VIEW_NAME_LENGTH}
          onChange={(event) => setName(event.target.value)}
          autoFocus
          className="w-[300px]"
        />
        <span className="grow" />
        <Button type="button" kind="ghost" onClick={onDone} disabled={isBusy}>
          Cancel
        </Button>
        <Button type="submit" isBusy={isBusy}>
          {isBusy ? "Saving" : "Save"}
        </Button>
      </div>
      {refusal ? <FormAlert>{refusal}</FormAlert> : null}
    </form>
  );
}

// Each saved view renamed in place or removed at once; the history of a removed view is kept.
export function ManageViewsDialog({
  views,
  onClose,
}: Readonly<{ views: readonly SavedView[]; onClose: () => void }>) {
  const router = useRouter();
  const [renamingId, setRenamingId] = useState<number | null>(null);
  const [failure, setFailure] = useState<string>();

  async function remove(view: SavedView) {
    setFailure(undefined);
    if (await isRemoved(view)) {
      router.refresh();
    } else {
      setFailure(VIEW_NOT_REMOVED);
    }
  }

  return (
    <Dialog
      open
      onOpenChange={(open) => (open ? null : onClose())}
      title="Manage views"
      footer={
        <DialogActions
          right={
            <Button type="button" kind="primary" onClick={onClose}>
              Done
            </Button>
          }
        />
      }
    >
      {failure ? <FormAlert className="mb-2">{failure}</FormAlert> : null}
      {views.length === 0 ? (
        <p className="text-cell text-text-muted">{NO_VIEWS}</p>
      ) : (
        <ul>
          {views.map((view) => (
            <li key={view.id} className="border-t border-border">
              {view.id === renamingId ? (
                <Renaming view={view} onDone={() => setRenamingId(null)} />
              ) : (
                <div className="flex h-12 items-center gap-2">
                  <span className="grow text-cell text-text">{view.name}</span>
                  <Button
                    type="button"
                    kind="ghost"
                    aria-label={`Rename ${view.name}`}
                    onClick={() => setRenamingId(view.id)}
                  >
                    Rename
                  </Button>
                  <Button
                    type="button"
                    kind="ghost"
                    aria-label={`Remove ${view.name}`}
                    onClick={() => remove(view)}
                  >
                    Remove
                  </Button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </Dialog>
  );
}
