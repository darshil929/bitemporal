import { Plus } from "lucide-react";

import { Button } from "@/components/controls/Button";
import { SearchField } from "@/components/controls/SearchField";
import { EmptyState } from "@/components/layout/EmptyState";
import { PageFooter } from "@/components/layout/PageFooter";
import { PageHeader } from "@/components/layout/PageHeader";
import { DataStatusBanner } from "@/components/status/DataStatusBanner";
import { AsOfStamp } from "@/components/values/AsOfStamp";
import { formatDate } from "@/lib/format";
import { requireSession } from "@/lib/page-access";
import { serverApiClient } from "@/lib/server-api-client";
import {
  DEFAULT_LIST_NAME,
  emptyListTitle,
  resolveWatchlist,
  type WatchlistQuery,
} from "@/lib/watchlist";

import { ListSelect } from "./ListSelect";
import { WatchlistTable } from "./WatchlistTable";

type WatchlistPageProps = Readonly<{
  searchParams: Promise<WatchlistQuery>;
}>;

// A person's selected watchlist with daily figures on each entry's venue, changes measured against
// the previous complete trading day, and any failed or stale sync banner.
export default async function WatchlistPage({
  searchParams,
}: WatchlistPageProps) {
  const [person, query, api] = await Promise.all([
    requireSession(),
    searchParams,
    serverApiClient(),
  ]);
  const [lists, status] = await Promise.all([
    api.GET("/watchlists"),
    api.GET("/data/status"),
  ]);
  if (!lists.data) {
    throw new Error(`The watchlist read failed with ${lists.response.status}`);
  }
  const selected = resolveWatchlist(lists.data, query);
  const rowsResult = selected
    ? await api.GET("/watchlists/{watchlist_id}/rows", {
        params: { path: { watchlist_id: selected.id } },
      })
    : null;
  if (selected && !rowsResult?.data) {
    throw new Error(
      `The watchlist rows read failed with ${rowsResult?.response.status ?? 500}`,
    );
  }
  const data = rowsResult?.data ?? null;
  const publishedDay =
    data?.published_day ?? status.data?.published_day ?? null;
  const previousDay = data?.previous_day ?? null;
  const listName = selected?.name ?? DEFAULT_LIST_NAME;
  return (
    <>
      <PageHeader
        title="Watchlist"
        leading={
          <>
            <ListSelect watchlists={lists.data} selected={selected} />
            <Button kind="primary" type="button">
              <Plus aria-hidden="true" />
              Add instrument
            </Button>
          </>
        }
        trailing={
          <>
            {publishedDay ? <AsOfStamp isoDate={publishedDay} /> : null}
            {previousDay ? (
              <span className="text-header font-normal text-text-subtle">
                Changes against {formatDate(previousDay)}, the previous complete
                trading day
              </span>
            ) : null}
          </>
        }
      />
      {status.data ? (
        <DataStatusBanner
          status={status.data}
          isAdmin={person.role === "admin"}
        />
      ) : null}
      {data && data.rows.length > 0 ? (
        <WatchlistTable data={data} />
      ) : (
        <div className="rounded-sm border border-border bg-surface-raised p-card">
          <EmptyState
            title={emptyListTitle(listName)}
            text="Add an instrument to follow its daily change against the previous complete trading day, on either venue it trades at, with an optional alert."
            action={
              <div className="flex gap-2">
                <SearchField
                  label="Search instruments"
                  placeholder="Search name, symbol or ISIN"
                  className="w-80"
                />
                <Button kind="primary" type="button">
                  <Plus aria-hidden="true" />
                  Add instrument
                </Button>
              </div>
            }
          />
        </div>
      )}
      <PageFooter />
    </>
  );
}
