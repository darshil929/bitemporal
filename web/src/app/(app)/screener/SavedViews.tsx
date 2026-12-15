"use client";

import { useRouter } from "next/navigation";

import {
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
} from "@/components/controls/DropdownMenu";
import { Select } from "@/components/controls/Select";
import {
  NO_VIEWS,
  type SavedView,
  shownView,
  viewLabel,
} from "@/lib/saved-views";
import { screenHref } from "@/lib/screener-page";

// The person's saved views, each opening its screen.
export function SavedViews({
  views,
  search,
}: Readonly<{ views: readonly SavedView[]; search: string }>) {
  const router = useRouter();
  const shown = shownView(views, search);
  return (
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
    </Select>
  );
}
