"use client";

import { useState } from "react";

import { cn } from "cn";

import { Button } from "@/components/controls/Button";
import { DayRangeInput } from "@/components/controls/DayRangeInput";
import { Dialog, DialogActions } from "@/components/layout/Dialog";
import { Skeleton } from "@/components/layout/Skeleton";
import { type DataTableColumn, DataTable } from "@/components/tables/DataTable";
import { apiQueries } from "@/lib/api-client";
import { formatCount } from "@/lib/format";
import {
  estimateBasis,
  estimateHeadline,
  estimateRows,
  estimateSplit,
  INDIA_TIME,
  rangeBounds,
  type SyncEstimate,
} from "@/lib/sync-requests";

type Range = Readonly<{ first_day: string; last_day: string }>;
type EstimateRow = ReturnType<typeof estimateRows>[number];

const SUBTITLE =
  "Brings the data up to date over a range of days, the seven ending today by default.";
const ESTIMATE_FAILED = "The estimate is unavailable. Try again.";

const countColumn = (
  key: "days" | "held" | "to_request" | "asked_again",
  header: string,
  width: string,
): DataTableColumn<EstimateRow> => ({
  key,
  header,
  width,
  align: "end",
  cell: (row) => formatCount(row[key]),
});

const ESTIMATE_COLUMNS: readonly DataTableColumn<EstimateRow>[] = [
  { key: "label", header: "Daily file", cell: (row) => row.label },
  countColumn("days", "Days", "80px"),
  countColumn("held", "Held", "80px"),
  countColumn("to_request", "To request", "100px"),
  countColumn("asked_again", "Asked again", "100px"),
];

// Each daily file's days, then the duration: typical, the last runs' range, and its split.
function EstimateFigures({
  estimate,
  isStale,
}: Readonly<{ estimate: SyncEstimate; isStale: boolean }>) {
  const headline = estimateHeadline(estimate);
  return (
    <div className={cn("flex flex-col gap-2.5", isStale && "opacity-50")}>
      <DataTable
        caption="Days each daily file is asked for"
        columns={ESTIMATE_COLUMNS}
        rows={estimateRows(estimate)}
        rowKey={(row) => row.source_id}
        rowHeight={32}
      />
      <p className="text-body leading-normal">
        <span className="font-semibold text-text">{headline.typical}</span>
        {headline.range ? (
          <span className="text-text-muted"> {headline.range}</span>
        ) : null}
      </p>
      <p className="text-cell leading-normal text-text-muted">
        {estimateSplit(estimate)}
      </p>
      <p className="text-header leading-normal font-normal text-text-subtle">
        {estimateBasis(estimate)}
      </p>
    </div>
  );
}

// A range of days and what a sync over it asks each daily file for and takes.
export function SyncDialog({
  open,
  onClose,
}: Readonly<{ open: boolean; onClose: () => void }>) {
  const [range, setRange] = useState<Range | null>(null);
  const estimate = apiQueries.useQuery(
    "get",
    "/data/sync/estimate",
    { params: { query: range ?? {} } },
    { enabled: open, placeholderData: (previous) => previous, staleTime: 0 },
  );
  const data = estimate.data;
  const shown = range ?? data?.requests;

  function close() {
    setRange(null);
    onClose();
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) close();
      }}
      title="Sync"
      subtitle={SUBTITLE}
      width="large"
      footer={
        <DialogActions
          left={
            <span className="text-header font-normal text-text-subtle">
              {INDIA_TIME}
            </span>
          }
          right={<Button onClick={close}>Cancel</Button>}
        />
      }
    >
      {data && shown ? (
        <>
          <fieldset className="flex flex-col gap-1.5">
            <legend className="mb-1.5 text-header text-text-muted">Days</legend>
            <DayRangeInput
              firstDay={shown.first_day}
              lastDay={shown.last_day}
              minDay={data.history_first_day ?? data.requests.first_day}
              maxDay={data.today}
              bounds={rangeBounds(data)}
              onChange={(first_day, last_day) =>
                setRange({ first_day, last_day })
              }
            />
          </fieldset>
          <EstimateFigures
            estimate={data}
            isStale={estimate.isPlaceholderData}
          />
        </>
      ) : estimate.isError ? (
        <p className="text-cell leading-normal text-flag">{ESTIMATE_FAILED}</p>
      ) : (
        <Skeleton className="h-48 w-full" />
      )}
    </Dialog>
  );
}
