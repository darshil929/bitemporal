"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/controls/Button";
import {
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
} from "@/components/controls/DropdownMenu";
import { Select } from "@/components/controls/Select";
import {
  NO_VIEWS,
  type SavedView,
  shownView,
  viewLabel,
} from "@/lib/saved-views";
import { screenHref } from "@/lib/screener-page";

import { ManageViewsDialog } from "./ManageViewsDialog";
import { SaveViewDialog } from "./SaveViewDialog";

// The person's saved views, each opening its screen, and saving the screen shown under a name.
// The view a screen was opened from is remembered, so changing it can be saved over that view.
export function SavedViews({
  views,
  search,
}: Readonly<{ views: readonly SavedView[]; search: string }>) {
  const router = useRouter();
  const shown = shownView(views, search);
  const [originId, setOriginId] = useState(shown?.id ?? null);
  const [dialog, setDialog] = useState<"save" | "manage" | null>(null);
  if (shown && shown.id !== originId) {
    setOriginId(shown.id);
  }
  const origin = views.find((view) => view.id === originId) ?? null;
  const openSave = () => setDialog("save");

  return (
    <>
      <Select
        prefix="View"
        value={viewLabel(views, search)}
        menuClassName="w-[260px]"
      >
        {views.length === 0 ? (
          <p className="px-2 pt-1 pb-2 text-header leading-[1.45] text-text-subtle">
            {NO_VIEWS}
          </p>
        ) : (
          <DropdownMenuRadioGroup
            value={shown ? String(shown.id) : ""}
            onValueChange={(id) => {
              const chosen = views.find((view) => String(view.id) === id);
              if (chosen) {
                setOriginId(chosen.id);
                router.push(screenHref(new URLSearchParams(chosen.query)));
              }
            }}
          >
            {views.map((view) => (
              <DropdownMenuRadioItem key={view.id} value={String(view.id)}>
                {view.name}
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
        )}
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={openSave}>
          Save current view as
        </DropdownMenuItem>
        {views.length > 0 ? (
          <DropdownMenuItem onSelect={() => setDialog("manage")}>
            Manage views
          </DropdownMenuItem>
        ) : null}
      </Select>
      <Button type="button" onClick={openSave}>
        Save view
      </Button>
      {dialog === "manage" ? (
        <ManageViewsDialog views={views} onClose={() => setDialog(null)} />
      ) : null}
      {dialog === "save" ? (
        <SaveViewDialog
          search={search}
          origin={origin && origin.id !== shown?.id ? origin : null}
          onClose={() => setDialog(null)}
        />
      ) : null}
    </>
  );
}
