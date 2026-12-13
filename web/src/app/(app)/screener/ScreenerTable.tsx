import type { ReactNode } from "react";

import { Tooltip } from "@/components/layout/Tooltip";
import { NoteChip } from "@/components/status/NoteChip";
import { DataTable, type DataTableColumn } from "@/components/tables/DataTable";
import { Sparkline } from "@/components/tables/Sparkline";
import { BpsCell } from "@/components/values/BpsCell";
import { CompactValue } from "@/components/values/CompactValue";
import { DeltaCell } from "@/components/values/DeltaCell";
import { InstrumentCell } from "@/components/values/InstrumentCell";
import { NullValue } from "@/components/values/NullValue";
import { PriceCell } from "@/components/values/PriceCell";
import { formatDate } from "@/lib/format";
import { FIGURES, type FigureName, figureText } from "@/lib/screener-criteria";
import {
  figureColumns,
  isScreenedOn,
  type Screen,
  type ScreenedRow,
  screenHref,
  type ScreenView,
  sortedBy,
} from "@/lib/screener-page";

const NO_FIGURE = "No figure for this day";
const NO_ADTV =
  "No 20-day average yet: fewer than 20 trading days at this venue, so neither past nor below the gate.";
// Returns are price moves, coloured by their sign; every other figure reads in the text colour.
const MOVES: readonly FigureName[] = [
  "return_1w",
  "return_1m",
  "return_3m",
  "return_6m",
  "return_1y",
  "momentum_12_1",
];

function unhandledNote(row: ScreenedRow): string {
  const actions = row.unhandled_actions
    .map((action) => `${action.purpose}, ${formatDate(action.ex_date)}`)
    .join("; ");
  return `Not adjusted for in the prices: ${actions}.`;
}

function Notes({ row }: Readonly<{ row: ScreenedRow }>) {
  return (
    <>
      {row.is_fund ? <NoteChip>Fund</NoteChip> : null}
      {row.is_below_gate ? <NoteChip>Below gate</NoteChip> : null}
      {row.unhandled_actions.length > 0 ? (
        <Tooltip text={unhandledNote(row)}>
          <span tabIndex={0} className="inline-flex">
            <NoteChip tone="flag">Unhandled action in range</NoteChip>
          </span>
        </Tooltip>
      ) : null}
    </>
  );
}

function FigureCell({
  figure,
  value,
}: Readonly<{
  figure: FigureName;
  value: number | boolean | null | undefined;
}>) {
  const nullReason = figure === "adtv_20d" ? NO_ADTV : NO_FIGURE;
  if (typeof value !== "number") {
    return <NullValue reason={nullReason} />;
  }
  if (MOVES.includes(figure)) {
    return <DeltaCell value={value} kind="return" nullReason={nullReason} />;
  }
  switch (FIGURES[figure].unit) {
    case "crore":
      return (
        <CompactValue
          value={value}
          kind="large_value"
          nullReason={nullReason}
        />
      );
    case "percent":
      return (
        <CompactValue
          value={value}
          kind="delivery_share"
          nullReason={nullReason}
        />
      );
    case "multiple":
      return (
        <CompactValue value={value} kind="multiple" nullReason={nullReason} />
      );
    default:
      return figureText(figure, value);
  }
}

function columnsOf(
  view: ScreenView,
  search: URLSearchParams,
): DataTableColumn<ScreenedRow>[] {
  const marks = (figure: string) => ({
    isCriterion: isScreenedOn(view, figure),
    isSorted: view.sort.figure === figure,
    isAscending: view.sort.figure === figure && view.sort.direction === "asc",
    sortHref: screenHref(sortedBy(search, view, figure)),
  });
  return [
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
          <Notes row={row} />
        </div>
      ),
    },
    {
      key: "venue",
      header: "Venue",
      width: "72px",
      cell: (row) => (
        <span className="font-mono text-header text-text-muted">
          {row.primary_venue}
        </span>
      ),
    },
    {
      key: "close",
      header: "Close",
      width: "120px",
      align: "end",
      cell: (row) => (
        <PriceCell
          value={row.close}
          nullReason={`No close on ${row.primary_venue ?? "the venue"}`}
        />
      ),
    },
    {
      key: "return_1d",
      header: "1D",
      width: "84px",
      align: "end",
      ...marks("return_1d"),
      cell: (row) => (
        <DeltaCell
          value={row.return_1d}
          kind="return"
          nullReason="No previous session for a 1D return"
        />
      ),
    },
    {
      key: "trend",
      header: "3M trend",
      width: "128px",
      cell: (row) =>
        row.trend_3m ? <Sparkline closes={row.trend_3m} /> : null,
    },
    ...figureColumns(view).map((figure): DataTableColumn<ScreenedRow> => ({
      key: figure,
      header: FIGURES[figure].label,
      width: FIGURES[figure].unit === "crore" ? "120px" : "112px",
      align: "end",
      ...marks(figure),
      cell: (row) => <FigureCell figure={figure} value={row.figures[figure]} />,
    })),
    {
      key: "venue_spread_bps",
      header: "Spread",
      width: "88px",
      align: "end",
      ...marks("venue_spread_bps"),
      cell: (row) => (
        <BpsCell
          value={row.venue_spread_bps}
          isDiverging={row.is_diverging === true}
          nullReason="Not dual-listed"
        />
      ),
    },
  ];
}

type ScreenerTableProps = Readonly<{
  screen: Screen;
  view: ScreenView;
  /** The screen's address, which each figure's header reorders. */
  search: string;
  /** Under the rows: the sources, the row cap and the pages. */
  footer: ReactNode;
}>;

// The instruments passing a screen, a column for each figure it filters on; a row whose figures
// span an unhandled action is flagged.
export function ScreenerTable({
  screen,
  view,
  search,
  footer,
}: ScreenerTableProps) {
  return (
    <DataTable
      caption="Instruments passing the screen"
      columns={columnsOf(view, new URLSearchParams(search))}
      rows={screen.rows}
      rowKey={(row) => row.isin}
      isFlagged={(row) => row.unhandled_actions.length > 0}
      rowHeight={48}
      footer={footer}
    />
  );
}
