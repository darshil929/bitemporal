import { Check } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { AlertStatus } from "@/components/status/AlertStatus";
import { DayCompleteness } from "@/components/status/DayCompleteness";
import { NoteChip } from "@/components/status/NoteChip";
import { Card } from "@/components/tables/Card";
import type { components } from "@/lib/api";
import { NO_FIGURES_YET } from "@/lib/dashboard";
import {
  asText,
  formatBps,
  formatCount,
  formatDate,
  formatDeliveryShare,
  formatPrice,
  formatReturn,
  type Formatted,
} from "@/lib/format";

type Attention = components["schemas"]["AttentionResponse"];
type TriggeredAlert = Attention["alerts"][number];
type Item = Readonly<{
  key: string;
  pill: ReactNode;
  text: ReactNode;
  href: string | null;
}>;

const ALERT_TAIL = "set on the watchlist.";
// The spread past which the day's checks call two venues' closes divergent.
const DIVERGENCE_BPS = 500;

function Name({ name, isin }: Readonly<{ name: string | null; isin: string }>) {
  return name ?? <span className="font-mono text-header">{isin}</span>;
}

function figure(
  value: number | null,
  format: (value: number) => Formatted,
): string {
  return value === null ? "—" : asText(format(value));
}

// A triggered alert's sentence after the name: the rule's figure on the venue judged, and its
// threshold.
function alertSentence(alert: TriggeredAlert): string {
  const side = alert.rule.endsWith("_below") ? "below" : "above";
  switch (alert.rule) {
    case "move_beyond":
      return ` moved ${figure(alert.figure, formatReturn)} on ${alert.venue}, beyond the ±${formatPrice(alert.threshold * 100).text}% ${ALERT_TAIL}`;
    case "close_above":
    case "close_below":
      return ` closed at ${figure(alert.figure, formatPrice)} on ${alert.venue}, ${side} the ${figure(alert.threshold, formatPrice)} ${ALERT_TAIL}`;
    case "delivery_above":
    case "delivery_below":
      return `'s delivery on ${alert.venue} was ${figure(alert.figure, formatDeliveryShare)} of the volume, ${side} the ${figure(alert.threshold, formatDeliveryShare)} ${ALERT_TAIL}`;
    default:
      return `'s closes on BSE and NSE were ${figure(alert.figure, formatBps)} apart, above the ${figure(alert.threshold, formatBps)} ${ALERT_TAIL}`;
  }
}

// Every kind the feed sends, in its order: alerts, incomplete sessions, divergences, replaced ISINs
// and unhandled actions. An incomplete session opens the data status, an admin's page alone.
function itemsOf(attention: Attention, isAdmin: boolean): Item[] {
  return [
    ...attention.alerts.map((alert) => ({
      key: `alert-${alert.entry_id}`,
      pill: <AlertStatus status="triggered" />,
      text: (
        <>
          <Name name={alert.display_name} isin={alert.isin} />
          {alertSentence(alert)}
        </>
      ),
      href: `/watchlist?list=${alert.watchlist_id}`,
    })),
    ...attention.incomplete_sessions.map((session) => {
      const other = session.venue === "BSE" ? "NSE" : "BSE";
      const count = session.divergent_instruments;
      const reason =
        count > 0
          ? `the closes of ${formatCount(count)} ${count === 1 ? "instrument" : "instruments"} diverge from ${other}'s`
          : session.detail;
      return {
        key: `session-${session.venue}`,
        pill: <DayCompleteness venue={session.venue} isComplete={false} />,
        text: `${session.venue}'s session of ${formatDate(session.trade_date)} failed its checks${reason ? `: ${reason}` : ""}.`,
        href: isAdmin ? "/data" : null,
      };
    }),
    ...attention.divergences.map((divergence) => ({
      key: `divergence-${divergence.isin}`,
      pill: <NoteChip tone="flag">Diverging</NoteChip>,
      text: (
        <>
          <Name name={divergence.display_name} isin={divergence.isin} />
          {`'s closes on BSE and NSE were ${figure(divergence.venue_spread_bps, formatBps)} apart, past the ${DIVERGENCE_BPS} bps the checks allow.`}
        </>
      ),
      href: `/instrument/${divergence.isin}`,
    })),
    ...attention.superseded.map((entry) => ({
      key: `superseded-${entry.entry_id}`,
      pill: <NoteChip>Superseded</NoteChip>,
      text: (
        <>
          {entry.display_name ? `${entry.display_name} ` : null}
          <span className="font-mono text-header">{entry.isin}</span> was
          replaced by{" "}
          <span className="font-mono text-header">{entry.superseded_by}</span>{" "}
          at a change of face value. The list follows the old ISIN.
        </>
      ),
      href: `/watchlist?list=${entry.watchlist_id}`,
    })),
    ...attention.unhandled_actions.map((action) => ({
      key: `action-${action.isin}-${action.ex_date}-${action.purpose}`,
      pill: <NoteChip tone="flag">Unhandled action</NoteChip>,
      text: (
        <>
          <Name name={action.display_name} isin={action.isin} />
          {`: ${action.purpose ?? "a corporate action"}, ex-date ${formatDate(action.ex_date)}. No factor adjusts its prices, so a return across it reads the move as traded.`}
        </>
      ),
      href: `/instrument/${action.isin}`,
    })),
  ];
}

function Quiet({ day }: Readonly<{ day: string | null }>) {
  return (
    <div className="flex items-center gap-2.5 py-3">
      <Check aria-hidden="true" strokeWidth={2.5} className="size-4 text-up" />
      <p className="text-cell text-text-muted">
        {day
          ? `No alert triggered, no incomplete day and no data flagged on ${formatDate(day)}.`
          : NO_FIGURES_YET}
      </p>
    </div>
  );
}

type AttentionCardProps = Readonly<{
  attention: Attention;
  isAdmin: boolean;
}>;

// The one place the dashboard asks for action: each item a pill, a sentence and where to open it,
// the list scrolling within the card past about six.
export function AttentionCard({ attention, isAdmin }: AttentionCardProps) {
  const items = itemsOf(attention, isAdmin);
  return (
    <Card
      title="Needs attention"
      caption="Watchlist alerts and data that qualifies a figure."
      aside={
        items.length > 0 ? (
          <span className="text-cell text-text-muted tabular-nums">
            {formatCount(items.length)}
          </span>
        ) : null
      }
      className="gap-1"
    >
      {items.length === 0 ? (
        <Quiet day={attention.published_day} />
      ) : (
        <ul className="max-h-[360px] overflow-y-auto">
          {items.map((item) => (
            <li
              key={item.key}
              className="flex items-center gap-3 border-t border-border py-2.5"
            >
              <div className="w-[104px] shrink-0">{item.pill}</div>
              <p className="grow text-cell leading-[1.45] text-text">
                {item.text}
              </p>
              <div className="w-9 shrink-0 text-right">
                {item.href ? (
                  <Link
                    href={item.href}
                    prefetch={false}
                    className="text-cell text-accent"
                  >
                    Open
                  </Link>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
