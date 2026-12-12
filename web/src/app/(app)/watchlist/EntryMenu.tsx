"use client";

import { MoreHorizontal } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState, useTransition } from "react";

import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/controls/DropdownMenu";
import { IconButton } from "@/components/controls/IconButton";
import { FormAlert } from "@/components/layout/FormAlert";
import { apiClient } from "@/lib/api-client";

import { type RowControl, useOpenRowControl } from "./RowControls";

const REMOVE_FAILED = "The entry could not be removed. Try again.";

type EntryMenuProps = Readonly<{
  entryId: number;
  isin: string;
  displayName: string;
  /** The entry's instrument is listed on more than one venue now. */
  canChangeVenue: boolean;
}>;

// A row's actions. Removal ends the entry at once, its history kept; Edit alert and Change venue open
// the row's alert editor or venue menu once this one has closed and given up focus.
export function EntryMenu({
  entryId,
  isin,
  displayName,
  canChangeVenue,
}: EntryMenuProps) {
  const router = useRouter();
  const openRowControl = useOpenRowControl();
  const opening = useRef<RowControl | null>(null);
  const [isOpen, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isRemoving, startRemoving] = useTransition();

  function remove() {
    setError(null);
    startRemoving(async () => {
      const answer = await apiClient
        .DELETE("/watchlists/entries/{entry_id}", {
          params: { path: { entry_id: entryId } },
        })
        .catch(() => null);
      startRemoving(() => {
        if (answer?.response.ok) {
          setOpen(false);
          router.refresh();
        } else {
          setError(REMOVE_FAILED);
        }
      });
    });
  }

  return (
    <DropdownMenu
      open={isOpen}
      onOpenChange={(open) => {
        setOpen(open);
        setError(null);
      }}
    >
      <DropdownMenuTrigger asChild>
        <IconButton
          kind="plain"
          icon={MoreHorizontal}
          label={`Actions for ${displayName}`}
          className="ml-auto flex"
        />
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="end"
        aria-busy={isRemoving}
        className="w-[200px] min-w-[200px]"
        onCloseAutoFocus={(event) => {
          const control = opening.current;
          if (control) {
            opening.current = null;
            event.preventDefault();
            openRowControl(entryId, control);
          }
        }}
      >
        <DropdownMenuItem onSelect={() => router.push(`/instrument/${isin}`)}>
          Open instrument
        </DropdownMenuItem>
        <DropdownMenuItem
          onSelect={() => {
            opening.current = "alert";
          }}
        >
          Edit alert
        </DropdownMenuItem>
        {canChangeVenue ? (
          <DropdownMenuItem
            onSelect={() => {
              opening.current = "venue";
            }}
          >
            Change venue
          </DropdownMenuItem>
        ) : null}
        <DropdownMenuSeparator />
        <DropdownMenuItem
          disabled={isRemoving}
          onSelect={(event) => {
            event.preventDefault();
            remove();
          }}
        >
          Remove from list
        </DropdownMenuItem>
        {error ? <FormAlert className="px-2 pt-1">{error}</FormAlert> : null}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
