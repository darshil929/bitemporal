"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import {
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
} from "@/components/controls/DropdownMenu";
import { Select } from "@/components/controls/Select";
import {
  DEFAULT_LIST_NAME,
  type Watchlist,
  watchlistHref,
} from "@/lib/watchlist";

import { DeleteListDialog, ListNameDialog } from "./ListDialogs";

type ListSelectProps = Readonly<{
  watchlists: readonly Watchlist[];
  selected: Watchlist | null;
}>;

// Switches between the person's watchlists through the URL query parameter; its foot creates a list
// and renames or deletes the one shown.
export function ListSelect({ watchlists, selected }: ListSelectProps) {
  const router = useRouter();
  const [dialog, setDialog] = useState<"new" | "rename" | "delete" | null>(
    null,
  );
  const label = selected?.name ?? DEFAULT_LIST_NAME;
  const close = () => setDialog(null);
  return (
    <>
      <Select prefix="List" value={label}>
        <DropdownMenuRadioGroup
          value={selected ? String(selected.id) : ""}
          onValueChange={(id) => {
            const next = watchlists.find((list) => String(list.id) === id);
            if (next) {
              router.push(watchlistHref(next));
            }
          }}
        >
          {watchlists.length > 0 ? (
            watchlists.map((list) => (
              <DropdownMenuRadioItem key={list.id} value={String(list.id)}>
                {list.name}
              </DropdownMenuRadioItem>
            ))
          ) : (
            <DropdownMenuRadioItem value="">
              {DEFAULT_LIST_NAME}
            </DropdownMenuRadioItem>
          )}
        </DropdownMenuRadioGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => setDialog("new")}>
          New list…
        </DropdownMenuItem>
        {selected ? (
          <>
            <DropdownMenuItem onSelect={() => setDialog("rename")}>
              Rename list…
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => setDialog("delete")}>
              Delete list
            </DropdownMenuItem>
          </>
        ) : null}
      </Select>
      {dialog === "new" || (dialog === "rename" && selected) ? (
        <ListNameDialog
          renaming={dialog === "rename" ? selected : null}
          onClose={close}
        />
      ) : null}
      {dialog === "delete" && selected ? (
        <DeleteListDialog list={selected} onClose={close} />
      ) : null}
    </>
  );
}
