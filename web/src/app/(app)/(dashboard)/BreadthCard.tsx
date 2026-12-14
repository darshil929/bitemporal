import { ProvenanceChip } from "@/components/status/ProvenanceChip";
import { BreadthBar } from "@/components/tables/BreadthBar";
import { Card } from "@/components/tables/Card";
import { Stat } from "@/components/tables/Stat";
import { DIRECTION_TONES } from "@/components/values/DeltaCell";
import { NullValue } from "@/components/values/NullValue";
import { type MarketSummary, NO_FIGURES_YET } from "@/lib/dashboard";
import { direction, formatCount, formatDate, formatReturn } from "@/lib/format";

function MedianChange({ value }: Readonly<{ value: number | null }>) {
  if (value === null) {
    return <NullValue reason="No company traded on the day" />;
  }
  const formatted = formatReturn(value);
  return (
    <span className={DIRECTION_TONES[direction(formatted)]}>
      {formatted.text}
    </span>
  );
}

// How many companies rose, fell and stood unchanged on the day breadth reads, each on its primary
// venue, with the new 52-week highs and lows and the median change.
export function BreadthCard({ summary }: Readonly<{ summary: MarketSummary }>) {
  const { day, breadth } = summary;
  if (!day || !breadth) {
    return (
      <Card title="Breadth">
        <p className="text-cell text-text-muted">{NO_FIGURES_YET}</p>
      </Card>
    );
  }
  return (
    <Card
      title="Breadth"
      caption={`${formatCount(breadth.companies)} instruments trading on ${formatDate(day)}, each on its primary venue.`}
      aside={<ProvenanceChip sources={summary.breadth_sources} isoDate={day} />}
      className="gap-4"
    >
      <dl className="flex flex-wrap gap-7">
        <Stat label="Advancing" keyColour="up">
          {formatCount(breadth.advancing)}
        </Stat>
        <Stat label="Declining" keyColour="down">
          {formatCount(breadth.declining)}
        </Stat>
        <Stat label="Unchanged" keyColour="neutral">
          {formatCount(breadth.unchanged)}
        </Stat>
        <Stat label="New 52-week highs">
          {formatCount(breadth.new_52w_highs)}
        </Stat>
        <Stat label="New 52-week lows">
          {formatCount(breadth.new_52w_lows)}
        </Stat>
        <Stat label="Median change">
          <MedianChange value={breadth.median_return_1d} />
        </Stat>
      </dl>
      <BreadthBar
        advancing={breadth.advancing}
        declining={breadth.declining}
        unchanged={breadth.unchanged}
      />
    </Card>
  );
}
