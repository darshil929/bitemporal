import { TriangleAlert } from "lucide-react";

import { StatusPill } from "@/components/status/StatusPill";
import { KeyFigureList } from "@/components/tables/KeyFigureList";
import { BpsCell } from "@/components/values/BpsCell";
import { CompactValue } from "@/components/values/CompactValue";
import { NullValue } from "@/components/values/NullValue";
import { PriceCell } from "@/components/values/PriceCell";
import type { components } from "@/lib/api";
import { formatCount, formatDate, formatPrice } from "@/lib/format";
import { figureSources } from "@/lib/instrument-page";

type Day = components["schemas"]["KeyFiguresResponse"];

// The venue's newest day as traded, every figure computed by the API.
export function KeyFiguresCard({
  day,
  isSingleListed,
}: Readonly<{ day: Day; isSingleListed: boolean }>) {
  const noTrade = `No trade at ${day.venue}`;
  const figures = [
    {
      label: "Open",
      value: <PriceCell value={day.open} nullReason={noTrade} />,
    },
    {
      label: "Day range",
      value:
        day.low === null || day.high === null ? (
          <NullValue reason={noTrade} />
        ) : (
          <>
            <PriceCell value={day.low} nullReason={noTrade} />
            <span className="text-text-subtle"> – </span>
            {formatPrice(day.high).text}
          </>
        ),
    },
    {
      label: "Previous close",
      value: <PriceCell value={day.previous_close} nullReason={noTrade} />,
    },
    {
      label: "Volume",
      value: (
        <CompactValue value={day.volume} kind="volume" nullReason={noTrade} />
      ),
    },
    {
      label: "Turnover",
      value: (
        <CompactValue
          value={day.turnover}
          kind="large_value"
          nullReason={noTrade}
        />
      ),
    },
    {
      label: "Trades",
      value:
        day.trade_count === null ? (
          <NullValue reason={noTrade} />
        ) : (
          formatCount(day.trade_count)
        ),
    },
    {
      label: "Delivery",
      value: (
        <CompactValue
          value={day.delivery_pct_1d}
          kind="delivery_share"
          nullReason="No delivery file for this day"
        />
      ),
    },
    {
      label: "Venue spread",
      value: isSingleListed ? (
        <span className="text-text-subtle">Not dual-listed</span>
      ) : (
        <BpsCell
          value={day.venue_spread_bps}
          isDiverging={day.is_diverging ?? false}
          nullReason="No trade at the other venue"
        />
      ),
    },
  ];
  const dateLabel = day.trade_date
    ? `${day.venue}, ${formatDate(day.trade_date)}`
    : day.venue;
  const caption =
    day.is_day_complete === false ? (
      <span className="inline-flex items-center gap-1.5">
        {dateLabel}
        <StatusPill tone="flag" icon={TriangleAlert}>
          Partial
        </StatusPill>
      </span>
    ) : (
      dateLabel
    );
  return (
    <KeyFigureList
      caption={caption}
      figures={figures}
      sources={figureSources(day.venue, isSingleListed)}
    />
  );
}
