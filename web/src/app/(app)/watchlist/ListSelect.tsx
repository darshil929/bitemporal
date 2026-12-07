"use client";

import { useRouter } from "next/navigation";

import {
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
} from "@/components/controls/DropdownMenu";
import { Select } from "@/components/controls/Select";
import {
  DEFAULT_LIST_NAME,
  type Watchlist,
  watchlistHref,
} from "@/lib/watchlist";

type ListSelectProps = Readonly<{
  watchlists: readonly Watchlist[];
  selected: Watchlist | null;
}>;

// Switches between the person's watchlists through the URL query parameter.
export function ListSelect({ watchlists, selected }: ListSelectProps) {
  const router = useRouter();
  const label = selected?.name ?? DEFAULT_LIST_NAME;
  return (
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
    </Select>
  );
}
