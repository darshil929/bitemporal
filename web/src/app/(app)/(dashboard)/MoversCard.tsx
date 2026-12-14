import type { components } from "@/lib/api";
import { ProvenanceChip } from "@/components/status/ProvenanceChip";
import { UnhandledActionNote } from "@/components/status/UnhandledActionNote";
import { Card } from "@/components/tables/Card";
import { DataTable, type DataTableColumn } from "@/components/tables/DataTable";
import { CompactValue } from "@/components/values/CompactValue";
import { DeltaCell } from "@/components/values/DeltaCell";
import { InstrumentCell } from "@/components/values/InstrumentCell";
import { PriceCell } from "@/components/values/PriceCell";
import {
  type MoveDirection,
  type MovedMost,
  type Mover,
  moversCaption,
  NO_FIGURES_YET,
  noMoversText,
} from "@/lib/dashboard";

type Source = components["schemas"]["SourceResponse"];

const TITLES = { up: "Moved most, up", down: "Moved most, down" } as const;

const COLUMNS: readonly DataTableColumn<Mover>[] = [
  {
    key: "instrument",
    header: "Instrument",
    cell: (row) => (
      <div className="flex min-w-0 items-center gap-2">
        <InstrumentCell
          displayName={row.display_name}
          symbol={row.symbol ?? row.isin}
          isin={row.isin}
        />
        <UnhandledActionNote actions={row.unhandled_actions} />
      </div>
    ),
  },
  {
    key: "close",
    header: "Close",
    width: "112px",
    align: "end",
    cell: (row) => (
      <PriceCell
        value={row.close}
        nullReason={`No close on ${row.primary_venue}`}
      />
    ),
  },
  {
    key: "return_1d",
    header: "1D",
    width: "84px",
    align: "end",
    cell: (row) => (
      <DeltaCell
        value={row.return_1d}
        kind="return"
        nullReason="No previous session for a 1D return"
      />
    ),
  },
  {
    key: "volume_ratio_20d",
    header: "Volume vs 20D",
    width: "112px",
    align: "end",
    cell: (row) => (
      <CompactValue
        value={row.volume_ratio_20d}
        kind="multiple"
        nullReason="Fewer than 20 sessions for an average volume"
      />
    ),
  },
  {
    key: "delivery_pct_1d",
    header: "Delivery",
    width: "84px",
    align: "end",
    cell: (row) => (
      <CompactValue
        value={row.delivery_pct_1d}
        kind="delivery_share"
        nullReason="No delivery figure for the day"
      />
    ),
  },
];

type MoversCardProps = Readonly<{
  direction: MoveDirection;
  moved: MovedMost;
  /** The day the movers are read for, absent before the first publish. */
  day: string | null;
  sources: readonly Source[];
}>;

// The companies past the liquidity gate that moved most one way, largest first, and those below
// the gate that would have ranked; a row whose move runs through an unhandled action is flagged.
export function MoversCard({
  direction,
  moved,
  day,
  sources,
}: MoversCardProps) {
  const title = TITLES[direction];
  if (!day) {
    return (
      <Card title={title}>
        <p className="text-cell text-text-muted">{NO_FIGURES_YET}</p>
      </Card>
    );
  }
  return (
    <Card title={title} caption={moversCaption(moved, day)}>
      {moved.rows.length === 0 ? (
        <p className="text-cell text-text-muted">
          {noMoversText(direction, day)}
        </p>
      ) : (
        <DataTable
          caption={title}
          columns={COLUMNS}
          rows={moved.rows}
          rowKey={(row) => row.isin}
          isFlagged={(row) => row.unhandled_actions.length > 0}
          footer={
            <>
              <span />
              <ProvenanceChip sources={sources} isoDate={day} />
            </>
          }
        />
      )}
    </Card>
  );
}
