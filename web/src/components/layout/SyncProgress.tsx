"use client";

import type { ReactNode } from "react";

import { Skeleton } from "@/components/layout/Skeleton";
import { ProgressList } from "@/components/status/ProgressList";
import { type DataTableColumn, DataTable } from "@/components/tables/DataTable";
import type { components } from "@/lib/api";
import { apiQueries } from "@/lib/api-client";
import { formatCount, formatWeekday } from "@/lib/format";
import { DAILY_SOURCES, type DailySourceKey } from "@/lib/run-history";
import {
  cancelledRows,
  type FlowRequest,
  type RunProgress,
  stageRows,
} from "@/lib/sync-requests";

type DayAnswers = components["schemas"]["DayAnswersResponse"];

// A run's progress is read again every five seconds while it waits, runs or stops.
const READ_PROGRESS_EVERY_MS = 5_000;
const UNDER_WAY = new Set<RunProgress["status"]>([
  "requested",
  "running",
  "cancelling",
]);
const DAYS_NOTE =
  "Rows stored per day and file. A weekend or holiday is not published.";

function dayCell(day: DayAnswers, source: DailySourceKey): ReactNode {
  const outcome = day.outcomes[source];
  const rows = day.rows[source];
  if (outcome === undefined) {
    return <span className="text-text-subtle">Pending</span>;
  }
  if (outcome === "succeeded" && rows !== undefined) return formatCount(rows);
  if (outcome === "not_published") {
    return <span className="text-text-muted">Not published</span>;
  }
  return <span className="font-semibold text-flag">Failed</span>;
}

const DAY_COLUMNS: readonly DataTableColumn<DayAnswers>[] = [
  { key: "day", header: "Day", cell: (day) => formatWeekday(day.day) },
  ...DAILY_SOURCES.map<DataTableColumn<DayAnswers>>(([key, header]) => ({
    key,
    header,
    width: "112px",
    align: "end",
    cell: (day) => dayCell(day, key),
  })),
];

// A run's stages as they stand, with the time left on the one running, and each day's rows stored
// per daily file.
export function SyncProgress({ request }: Readonly<{ request: FlowRequest }>) {
  const { data } = apiQueries.useQuery(
    "get",
    "/data/requests/{request_id}/progress",
    { params: { path: { request_id: request.id } } },
    {
      refetchInterval: (query) =>
        query.state.data && !UNDER_WAY.has(query.state.data.status)
          ? false
          : READ_PROGRESS_EVERY_MS,
    },
  );
  if (!data) return <Skeleton className="h-64 w-full" />;
  const days = data.fetches?.days;
  return (
    <>
      <ProgressList
        rows={
          request.status === "cancelled"
            ? cancelledRows(data, request.finished_at)
            : stageRows(data)
        }
      />
      {days ? (
        <div className="flex flex-col gap-1.5">
          <DataTable
            caption="Rows stored per day and daily file"
            columns={DAY_COLUMNS}
            rows={days}
            rowKey={(day) => day.day}
            rowHeight={32}
          />
          <p className="text-header leading-normal font-normal text-text-subtle">
            {DAYS_NOTE}
          </p>
        </div>
      ) : null}
    </>
  );
}
