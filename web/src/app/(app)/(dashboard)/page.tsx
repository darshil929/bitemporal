import { Banner } from "@/components/layout/Banner";
import { PageFooter } from "@/components/layout/PageFooter";
import { PageHeader } from "@/components/layout/PageHeader";
import { DataStatusBanner } from "@/components/status/DataStatusBanner";
import { DayCompleteness } from "@/components/status/DayCompleteness";
import { AsOfStamp } from "@/components/values/AsOfStamp";
import { incompleteDayNotice } from "@/lib/dashboard";
import { requireSession } from "@/lib/page-access";
import { serverApiClient } from "@/lib/server-api-client";

import { AttentionCard } from "./AttentionCard";
import { BreadthCard } from "./BreadthCard";
import { MoversCard } from "./MoversCard";

// The market on the published day: each venue's verdict on it, what needs the person's attention,
// then breadth and the companies that moved most on the last day complete at both venues.
export default async function DashboardPage() {
  const [person, api] = await Promise.all([
    requireSession(),
    serverApiClient(),
  ]);
  const [market, summary, attention, status] = await Promise.all([
    api.GET("/market/day"),
    api.GET("/market/summary"),
    api.GET("/attention"),
    api.GET("/data/status"),
  ]);
  if (!market.data || !summary.data || !attention.data) {
    throw new Error(
      `The dashboard reads failed with ${market.response.status}, ${summary.response.status} and ${attention.response.status}`,
    );
  }
  const day = summary.data.day;
  const notice = incompleteDayNotice(market.data);
  return (
    <>
      <PageHeader
        title="Market"
        trailing={
          market.data.published_day ? (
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
        <DataStatusBanner
          status={status.data}
          isAdmin={person.role === "admin"}
        />
      ) : null}
      {notice ? <Banner>{notice}</Banner> : null}
      <div className="grid grid-cols-1 items-stretch gap-section xl:grid-cols-2">
        <AttentionCard
          attention={attention.data}
          isAdmin={person.role === "admin"}
        />
        <BreadthCard summary={summary.data} />
      </div>
      <div className="grid grid-cols-1 items-start gap-section xl:grid-cols-2">
        <MoversCard
          direction="up"
          moved={summary.data.moved_up}
          day={day}
          sources={summary.data.mover_sources}
        />
        <MoversCard
          direction="down"
          moved={summary.data.moved_down}
          day={day}
          sources={summary.data.mover_sources}
        />
      </div>
      <PageFooter />
    </>
  );
}
