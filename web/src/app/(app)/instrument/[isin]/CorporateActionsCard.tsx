import Link from "next/link";
import type { ReactNode } from "react";

import { Card } from "@/components/tables/Card";
import { type DataTableColumn, DataTable } from "@/components/tables/DataTable";
import { Figure } from "@/components/values/Figure";
import { NullValue } from "@/components/values/NullValue";
import {
  formatCount,
  formatDate,
  formatDividend,
  formatFactor,
} from "@/lib/format";
import {
  type CorporateAction,
  DEFAULT_ACTIONS_SHOWN,
  type InstrumentView,
  actionLabel,
  actionsThrough,
  instrumentAddress,
} from "@/lib/instrument-page";

function termsCell(action: CorporateAction): ReactNode {
  if (action.action_type === "unhandled") {
    const text = action.purpose
      ? `${action.purpose}, terms not stated`
      : "Terms not stated";
    return <span className="block py-1.5 leading-snug text-flag">{text}</span>;
  }
  if (action.terms !== null) return action.terms;
  if (action.action_type === "dividend" && action.dividend_amount !== null) {
    return action.dividend_amount === 0 ? (
      "Nil"
    ) : (
      <>
        <Figure formatted={formatDividend(action.dividend_amount)} /> a share
      </>
    );
  }
  return <NullValue reason="Terms not stated" />;
}

function factorCell(action: CorporateAction): ReactNode {
  if (action.adjustment_factor !== null)
    return formatFactor(action.adjustment_factor);
  return (
    <NullValue
      reason={
        action.action_type === "unhandled"
          ? "No adjustment applied; terms not stated"
          : "No price adjustment"
      }
    />
  );
}

const COLUMNS: readonly DataTableColumn<CorporateAction>[] = [
  {
    key: "ex_date",
    header: "Ex-date",
    width: "112px",
    cell: (r) => (
      <span className="whitespace-nowrap">{formatDate(r.ex_date)}</span>
    ),
  },
  {
    key: "action",
    header: "Action",
    width: "168px",
    cell: (r) =>
      r.action_type === "unhandled" ? (
        <span className="text-flag">Unhandled</span>
      ) : (
        actionLabel(r)
      ),
  },
  { key: "terms", header: "Terms", cell: termsCell },
  {
    key: "factor",
    header: "Factor",
    width: "80px",
    align: "end",
    cell: factorCell,
  },
];

type CorporateActionsCardProps = Readonly<{
  isin: string;
  actions: readonly CorporateAction[];
  through: string | null;
  view: InstrumentView;
}>;

// Corporate actions through the venue's as-of day, newest first, expanded through the address.
export function CorporateActionsCard({
  isin,
  actions,
  through,
  view,
}: CorporateActionsCardProps) {
  const recorded = actionsThrough(actions, through);
  const hasMore = recorded.length > DEFAULT_ACTIONS_SHOWN;
  const shown = view.showAllActions
    ? recorded
    : recorded.slice(0, DEFAULT_ACTIONS_SHOWN);
  const throughDay = through ? formatDate(through) : null;
  const caption = throughDay
    ? `Through ${throughDay}. A factor multiplies every price before its ex-date.`
    : "A factor multiplies every price before its ex-date.";
  return (
    <Card title="Corporate actions" caption={caption}>
      {recorded.length === 0 ? (
        <p className="text-cell text-text-muted">
          {throughDay
            ? `No corporate actions recorded through ${throughDay}.`
            : "No corporate actions recorded."}
        </p>
      ) : (
        <>
          <DataTable
            caption="Corporate actions"
            columns={COLUMNS}
            rows={shown}
            rowKey={(r) =>
              `${r.ex_date}:${r.action_type}:${r.qualifier}:${r.terms ?? ""}:${r.purpose ?? ""}:${r.source_id ?? r.reported_by}`
            }
            isFlagged={(r) => r.action_type === "unhandled"}
            rowHeight={32}
          />
          {hasMore ? (
            <Link
              href={instrumentAddress(isin, {
                ...view,
                showAllActions: !view.showAllActions,
              })}
              prefetch={false}
              scroll={false}
              className="self-start text-cell text-accent hover:underline"
            >
              {view.showAllActions
                ? `Show latest ${DEFAULT_ACTIONS_SHOWN}`
                : `All ${formatCount(recorded.length)} actions`}
            </Link>
          ) : null}
        </>
      )}
    </Card>
  );
}
