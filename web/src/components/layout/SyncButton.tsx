"use client";

import { RefreshCw } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/controls/Button";
import { SyncDialog } from "@/components/layout/SyncDialog";
import { Tooltip } from "@/components/layout/Tooltip";
import { readStatusEvery } from "@/components/status/DataStatusPill";
import { apiQueries } from "@/lib/api-client";
import { ADMIN_ONLY, syncButtonText } from "@/lib/sync-requests";

// Opens the sync dialog; while a sync waits or runs it names the stage and the time left, and for a
// member it stays off with the reason.
export function SyncButton({ isAdmin }: Readonly<{ isAdmin: boolean }>) {
  const [isOpen, setIsOpen] = useState(false);
  const { data: status } = apiQueries.useQuery(
    "get",
    "/data/status",
    undefined,
    { refetchInterval: readStatusEvery },
  );
  const running = status?.running ?? null;
  if (!isAdmin) {
    return (
      <Tooltip text={ADMIN_ONLY}>
        <span tabIndex={0} className="inline-flex rounded-sm outline-none">
          <Button disabled>
            <RefreshCw aria-hidden="true" />
            Sync
          </Button>
        </span>
      </Tooltip>
    );
  }
  return (
    <>
      {running ? (
        <button
          type="button"
          onClick={() => setIsOpen(true)}
          className="inline-flex h-control items-center gap-2 rounded-sm border border-border-strong bg-surface-raised px-3 text-cell font-medium whitespace-nowrap text-text outline-none focus-visible:border-accent"
        >
          <span
            aria-hidden="true"
            className="size-[7px] shrink-0 rounded-full bg-text-muted motion-safe:animate-pulse"
          />
          <span className="tabular-nums">{syncButtonText(running)}</span>
        </button>
      ) : (
        <Button onClick={() => setIsOpen(true)}>
          <RefreshCw aria-hidden="true" />
          Sync
        </Button>
      )}
      <SyncDialog
        open={isOpen}
        onClose={() => setIsOpen(false)}
        status={status ?? null}
      />
    </>
  );
}
