"use client";

import { formatAlertRule, type WatchlistRow } from "@/lib/watchlist";

import { AlertEditor } from "./AlertEditor";
import { useRowControl } from "./RowControls";

// The entry's alert rule, or "No alert"; its row menu's Edit alert opens the editor under it.
export function AlertCell({ row }: Readonly<{ row: WatchlistRow }>) {
  const [isOpen, setOpen] = useRowControl(row.entry_id, "alert");
  return (
    <AlertEditor row={row} open={isOpen} onOpenChange={setOpen}>
      <span
        className={
          row.alert
            ? "text-header font-normal text-text-muted"
            : "text-header font-normal text-text-subtle"
        }
      >
        {row.alert ? formatAlertRule(row.alert) : "No alert"}
      </span>
    </AlertEditor>
  );
}
