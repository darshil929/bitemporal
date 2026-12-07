"use client";

import { Check } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/controls/Button";
import { Banner } from "@/components/layout/Banner";
import { ConfirmDialog } from "@/components/layout/ConfirmDialog";
import { NoteChip } from "@/components/status/NoteChip";
import { DataTable, type DataTableColumn } from "@/components/tables/DataTable";
import {
  type OwnSession,
  SIGN_OUT_UNAVAILABLE,
  sessionsEndedNotice,
} from "@/lib/account-settings";
import { apiClient } from "@/lib/api-client";
import { formatDateTime } from "@/lib/format";

import { AccountCard } from "./AccountCard";

const COLUMNS: readonly DataTableColumn<OwnSession>[] = [
  {
    key: "device",
    header: "Device",
    cell: (session) => (
      <span className="inline-flex items-center gap-2">
        {session.device}
        {session.is_current ? <NoteChip>This device</NoteChip> : null}
      </span>
    ),
  },
  {
    key: "signed_in",
    header: "Signed in",
    width: "160px",
    cell: (session) => formatDateTime(session.signed_in_at),
  },
  {
    key: "last_used",
    header: "Last used",
    width: "160px",
    cell: (session) => formatDateTime(session.last_used_at),
  },
];

type SessionsCardProps = Readonly<{
  sessions: readonly OwnSession[];
  /** How many other sessions the last sign-out or password change ended, once one has. */
  ended: number | null;
  onEnded: (count: number) => void;
}>;

// Where the person is signed in, and signing out everywhere but here, asked first.
export function SessionsCard({ sessions, ended, onEnded }: SessionsCardProps) {
  const router = useRouter();
  const [isAsking, setAsking] = useState(false);
  const [state, setState] = useState<"idle" | "busy" | "failed">("idle");
  const others = sessions.filter((session) => !session.is_current);
  // Sessions on the same kind of device read as one line.
  const devices = [...new Set(others.map((session) => session.device))];

  async function endOthers() {
    setState("busy");
    const answer = await apiClient
      .POST("/account/sessions/end-others")
      .catch(() => undefined);
    if (!answer?.data) {
      setState("failed");
      return;
    }
    setState("idle");
    setAsking(false);
    onEnded(answer.data.other_sessions_ended);
    router.refresh();
  }

  return (
    <AccountCard title="Sessions">
      {ended ? (
        <Banner tone="neutral" icon={Check}>
          {sessionsEndedNotice(ended)}
        </Banner>
      ) : null}
      <DataTable
        caption="Sessions signed in to this account"
        columns={COLUMNS}
        rows={sessions}
        rowKey={(session) => String(session.id)}
      />
      <div className="flex flex-wrap items-center gap-4">
        <Button
          type="button"
          kind="secondary"
          disabled={others.length === 0}
          onClick={() => {
            setState("idle");
            setAsking(true);
          }}
        >
          Sign out other sessions
        </Button>
        <p className="text-header font-normal text-text-subtle">
          Times in India time.
        </p>
      </div>
      <ConfirmDialog
        open={isAsking}
        onOpenChange={setAsking}
        title="Sign out other sessions"
        description="Every session but this one ends now."
        changes={[
          ...devices.map((device) => `${device} is signed out`),
          "This device stays signed in",
        ]}
        confirmLabel="Sign out other sessions"
        busyLabel="Signing out"
        isBusy={state === "busy"}
        error={state === "failed" ? SIGN_OUT_UNAVAILABLE : null}
        onConfirm={endOthers}
      />
    </AccountCard>
  );
}
