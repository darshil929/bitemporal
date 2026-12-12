"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, type ReactNode, useState } from "react";

import { Button } from "@/components/controls/Button";
import {
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
} from "@/components/controls/DropdownMenu";
import { Select } from "@/components/controls/Select";
import { TextField } from "@/components/controls/TextField";
import { FormAlert } from "@/components/layout/FormAlert";
import {
  Popover,
  PopoverAnchor,
  PopoverContent,
} from "@/components/ui/popover";
import { apiClient } from "@/lib/api-client";
import {
  ALERT_NOT_REMOVED,
  ALERT_NOT_SAVED,
  ALERT_RULES,
  type AlertRule,
  alertHelp,
  parseThreshold,
  thresholdText,
  type WatchlistRow,
} from "@/lib/watchlist";

const RULES = Object.keys(ALERT_RULES) as AlertRule[];

type AlertEditorProps = Readonly<{
  row: WatchlistRow;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** What the editor opens under. */
  children: ReactNode;
}>;

// The entry's one alert: its rule and threshold set, replaced or removed, then the page read again.
function AlertForm({
  row,
  onDone,
}: Readonly<{ row: WatchlistRow; onDone: () => void }>) {
  const router = useRouter();
  const [rule, setRule] = useState<AlertRule>(row.alert?.rule ?? "move_beyond");
  const [typed, setTyped] = useState(row.alert ? thresholdText(row.alert) : "");
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState<"saving" | "removing" | null>(null);
  const entry = { params: { path: { entry_id: row.entry_id } } };

  async function send(
    request: Promise<{ response: Response }>,
    action: "saving" | "removing",
    failed: string,
  ) {
    setMessage(null);
    setBusy(action);
    const answer = await request.catch(() => null);
    setBusy(null);
    if (!answer?.response.ok) {
      setMessage(failed);
      return;
    }
    onDone();
    router.refresh();
  }

  function save(event: FormEvent) {
    event.preventDefault();
    const parsed = parseThreshold(rule, typed);
    if ("refusal" in parsed) {
      setMessage(parsed.refusal);
      return;
    }
    const body = { rule, threshold: parsed.threshold };
    const request = apiClient.PUT("/watchlists/entries/{entry_id}/alert", {
      ...entry,
      body,
    });
    void send(request, "saving", ALERT_NOT_SAVED);
  }

  return (
    <form onSubmit={save} noValidate className="flex flex-col gap-3">
      <p className="text-body font-semibold text-text">
        Alert for {row.display_name ?? row.isin}, {row.venue}
      </p>
      <div className="flex items-center gap-2">
        <Select value={ALERT_RULES[rule]} className="w-[180px]">
          <DropdownMenuRadioGroup
            value={rule}
            onValueChange={(chosen) =>
              setRule(RULES.find((each) => each === chosen) ?? rule)
            }
          >
            {RULES.map((each) => (
              <DropdownMenuRadioItem key={each} value={each}>
                {ALERT_RULES[each]}
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
        </Select>
        <TextField
          label="Threshold"
          inputMode="decimal"
          value={typed}
          prefix={rule.startsWith("close") ? "₹" : undefined}
          unit={
            rule === "spread_above"
              ? "bps"
              : rule.startsWith("close")
                ? undefined
                : "%"
          }
          isInvalid={message !== null && busy === null}
          onChange={(event) => setTyped(event.target.value)}
          className="w-[104px]"
        />
      </div>
      <p className="text-header leading-[1.45] font-normal text-text-subtle">
        {alertHelp(rule, row)}
      </p>
      {message ? <FormAlert>{message}</FormAlert> : null}
      <div className="flex items-center gap-2 border-t border-border pt-3">
        {row.alert ? (
          <Button
            type="button"
            kind="ghost"
            isBusy={busy === "removing"}
            onClick={() =>
              void send(
                apiClient.DELETE("/watchlists/entries/{entry_id}/alert", entry),
                "removing",
                ALERT_NOT_REMOVED,
              )
            }
          >
            {busy === "removing" ? "Removing" : "Remove alert"}
          </Button>
        ) : null}
        <span className="grow" />
        <Button type="button" disabled={busy !== null} onClick={onDone}>
          Cancel
        </Button>
        <Button type="submit" kind="primary" isBusy={busy === "saving"}>
          {busy === "saving" ? "Saving" : "Save"}
        </Button>
      </div>
    </form>
  );
}

// The alert editor, opened under what it is anchored to.
export function AlertEditor({
  row,
  open,
  onOpenChange,
  children,
}: AlertEditorProps) {
  return (
    <Popover open={open} onOpenChange={onOpenChange}>
      <PopoverAnchor asChild>{children}</PopoverAnchor>
      <PopoverContent
        align="start"
        className="flex w-[380px] flex-col rounded-sm border-border-strong bg-surface-raised p-3 text-text shadow-none"
      >
        <AlertForm row={row} onDone={() => onOpenChange(false)} />
      </PopoverContent>
    </Popover>
  );
}
