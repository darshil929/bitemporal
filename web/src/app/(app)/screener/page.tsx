import { Pagination } from "@/components/controls/Pagination";
import { Banner } from "@/components/layout/Banner";
import { EmptyState } from "@/components/layout/EmptyState";
import { PageFooter } from "@/components/layout/PageFooter";
import { PageHeader } from "@/components/layout/PageHeader";
import { ProvenanceChip } from "@/components/status/ProvenanceChip";
import { AsOfStamp } from "@/components/values/AsOfStamp";
import { formatCount } from "@/lib/format";
import { requireSession } from "@/lib/page-access";
import { withPage } from "@/lib/screener-criteria";
import {
  GATE_OFF_NOTE,
  NO_MATCHES,
  noMatchesText,
  rowCapNote,
  type ScreenerQuery,
  screenCount,
  screenHref,
  screenParameters,
  screenSearch,
  screenView,
} from "@/lib/screener-page";
import { serverApiClient } from "@/lib/server-api-client";

import { CopyLink } from "./CopyLink";
import { ScreenCriteria } from "./ScreenCriteria";
import { ScreenerTable } from "./ScreenerTable";

type ScreenerPageProps = Readonly<{
  searchParams: Promise<ScreenerQuery>;
}>;

// The instruments passing the screen the address names, on the latest day complete at both
// venues: the gate, the kind and each criterion as chips, a column for each figure filtered on.
export default async function ScreenerPage({
  searchParams,
}: ScreenerPageProps) {
  await requireSession();
  const query = await searchParams;
  const api = await serverApiClient();
  const found = await api.GET("/screener", {
    params: { query: screenParameters(query) },
  });
  if (!found.data) {
    throw new Error(`The screen could not be read: ${found.response.status}`);
  }
  const screen = found.data;
  const view = screenView(query);
  const search = screenSearch(query);
  return (
    <>
      <PageHeader
        title="Screener"
        leading={<CopyLink />}
        trailing={
          <>
            <span className="text-header font-normal text-text-muted tabular-nums">
              {screenCount(screen)}
            </span>
            {screen.day ? <AsOfStamp isoDate={screen.day} /> : null}
          </>
        }
      />
      <div className="flex flex-col gap-3">
        <ScreenCriteria search={search.toString()} view={view} />
        {view.gate ? null : <Banner>{GATE_OFF_NOTE}</Banner>}
        {screen.matched > screen.row_cap ? (
          <Banner tone="neutral">{rowCapNote(screen)}</Banner>
        ) : null}
        <ScreenerTable
          screen={screen}
          view={view}
          search={search.toString()}
          footer={
            screen.matched === 0 ? (
              <div className="w-full">
                <EmptyState
                  title={NO_MATCHES}
                  text={noMatchesText(screen, view)}
                />
              </div>
            ) : (
              <>
                <span className="flex items-center gap-3">
                  {screen.day ? (
                    <ProvenanceChip
                      sources={screen.sources}
                      isoDate={screen.day}
                    />
                  ) : null}
                  <span>
                    Results stop at {formatCount(screen.row_cap)} rows
                  </span>
                </span>
                <Pagination
                  page={screen.page}
                  pageSize={screen.page_size}
                  matched={screen.matched}
                  rowCap={screen.row_cap}
                  hrefFor={(page) => screenHref(withPage(search, page))}
                />
              </>
            )
          }
        />
      </div>
      <PageFooter />
    </>
  );
}
