import { Banner } from "@/components/layout/Banner";
import { PageFooter } from "@/components/layout/PageFooter";
import { PageHeader } from "@/components/layout/PageHeader";
import { DataStatusBanner } from "@/components/status/DataStatusBanner";
import { DayCompleteness } from "@/components/status/DayCompleteness";
import { AsOfStamp } from "@/components/values/AsOfStamp";
import { incompleteDayNotice } from "@/lib/dashboard";
import { requireSession } from "@/lib/page-access";
import { serverApiClient } from "@/lib/server-api-client";
import { resolveWatchlist } from "@/lib/watchlist";

import { AttentionCard } from "./AttentionCard";
import { BreadthCard } from "./BreadthCard";
import { FailedRead } from "./FailedRead";
import { MoversCard } from "./MoversCard";
import { WatchlistCard } from "./WatchlistCard";

// One read feeds breadth and both lists of movers.
const SUMMARY_FAILED = "Breadth and movers could not be loaded";

// The market on the published day: each venue's verdict on it, what needs the person's attention,
// then breadth and the companies that moved most on the last day complete at both venues, and the
// default watchlist. A read that fails leaves its own cards with a retry and the others in place.
export default async function DashboardPage() {
  const [person, api] = await Promise.all([
    requireSession(),
    serverApiClient(),
  ]);
  const [market, summary, attention, lists, status] = await Promise.all([
    api.GET("/market/day"),
    api.GET("/market/summary"),
    api.GET("/attention"),
    api.GET("/watchlists"),
    api.GET("/data/status"),
  ]);
  const list = lists.data ? resolveWatchlist(lists.data, {}) : null;
  const rows = list
    ? await api.GET("/watchlists/{watchlist_id}/rows", {
        params: { path: { watchlist_id: list.id } },
      })
    : null;
  const isAdmin = person.role === "admin";
  const notice = market.data ? incompleteDayNotice(market.data) : null;
  return (
    <>
      <PageHeader
        title="Market"
        trailing={
          market.data?.published_day ? (
            <>
              <AsOfStamp isoDate={market.data.published_day} />
              {market.data.venues.map((venue) => (
                <DayCompleteness
                  key={venue.venue}
                  venue={venue.venue}
                  isComplete={venue.is_complete}
                />
              ))}
            </>
          ) : null
        }
      />
      {status.data ? (
        <DataStatusBanner status={status.data} isAdmin={isAdmin} />
      ) : null}
      {notice ? <Banner>{notice}</Banner> : null}
      <div className="grid grid-cols-1 items-stretch gap-section xl:grid-cols-2">
        {attention.data ? (
          <AttentionCard attention={attention.data} isAdmin={isAdmin} />
        ) : (
          <FailedRead
            card="Needs attention"
            title="Needs attention could not be loaded"
          />
        )}
        {summary.data ? (
          <BreadthCard summary={summary.data} />
        ) : (
          <FailedRead card="Breadth" title={SUMMARY_FAILED} />
        )}
      </div>
      <div className="grid grid-cols-1 items-start gap-section xl:grid-cols-2">
        {summary.data ? (
          <>
            <MoversCard
              direction="up"
              moved={summary.data.moved_up}
              day={summary.data.day}
              sources={summary.data.mover_sources}
            />
            <MoversCard
              direction="down"
              moved={summary.data.moved_down}
              day={summary.data.day}
              sources={summary.data.mover_sources}
            />
          </>
        ) : (
          <>
            <FailedRead card="Moved most, up" title={SUMMARY_FAILED} />
            <FailedRead card="Moved most, down" title={SUMMARY_FAILED} />
          </>
        )}
      </div>
      {lists.data && (!rows || rows.data) ? (
        <WatchlistCard list={list} rows={rows?.data ?? null} />
      ) : (
        <FailedRead
          card="Watchlist"
          title="The watchlist could not be loaded"
        />
      )}
      <PageFooter />
    </>
  );
}
