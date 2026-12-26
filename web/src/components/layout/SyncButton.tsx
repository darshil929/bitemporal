"use client";

import { RefreshCw } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/controls/Button";
import { SyncDialog } from "@/components/layout/SyncDialog";
import { Tooltip } from "@/components/layout/Tooltip";
import { readStatusEvery } from "@/components/status/DataStatusPill";
import { apiQueries } from "@/lib/api-client";
import { ADMIN_ONLY, type Running, syncButtonText } from "@/lib/sync-requests";

// `?sync=1` opens the dialog over any signed-in page.
const ADDRESS_KEY = "sync";

// The stage and the time left beside a pulsing dot.
function RunningWords({ running }: Readonly<{ running: Running }>) {
  return (
    <>
      <span
        aria-hidden="true"
        className="size-[7px] shrink-0 rounded-full bg-text-muted motion-safe:animate-pulse"
      />
      <span className="tabular-nums">{syncButtonText(running)}</span>
    </>
  );
}

// Opens the sync dialog; while a sync waits or runs, however it was started, it names the stage and
// the time left. For a member it stays off with the reason.
export function SyncButton({ isAdmin }: Readonly<{ isAdmin: boolean }>) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [isOpen, setIsOpen] = useState(false);
  const { data: status } = apiQueries.useQuery(
    "get",
    "/data/status",
    undefined,
    { refetchInterval: readStatusEvery, refetchOnWindowFocus: "always" },
  );
  const isAddressed = params.get(ADDRESS_KEY) === "1";
  const running = status?.running ?? null;

  function close() {
    setIsOpen(false);
    if (!isAddressed) return;
    const rest = new URLSearchParams(params);
    rest.delete(ADDRESS_KEY);
    const query = rest.toString();
    router.replace(query ? `${pathname}?${query}` : pathname, {
      scroll: false,
    });
  }

  return (
    <>
      {!isAdmin ? (
        <Tooltip text={ADMIN_ONLY}>
          <span tabIndex={0} className="inline-flex rounded-sm outline-none">
            <Button disabled>
              {running ? (
                <RunningWords running={running} />
              ) : (
                <>
                  <RefreshCw aria-hidden="true" />
                  Sync
                </>
              )}
            </Button>
          </span>
        </Tooltip>
      ) : running ? (
        <button
          type="button"
          onClick={() => setIsOpen(true)}
          className="inline-flex h-control items-center gap-2 rounded-sm border border-border-strong bg-surface-raised px-3 text-cell font-medium whitespace-nowrap text-text outline-none focus-visible:border-accent"
        >
          <RunningWords running={running} />
        </button>
      ) : (
        <Button onClick={() => setIsOpen(true)}>
          <RefreshCw aria-hidden="true" />
          Sync
        </Button>
      )}
      <SyncDialog
        open={isOpen || isAddressed}
        onClose={close}
        isAdmin={isAdmin}
        status={status ?? null}
      />
    </>
  );
}
