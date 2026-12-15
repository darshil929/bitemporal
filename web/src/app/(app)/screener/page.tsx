import Link from "next/link";
import type { ReactNode } from "react";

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
  type Screen,
  type ScreenerQuery,
  screenCount,
  screenHref,
  screenParameters,
  screenSearch,
  screenView,
} from "@/lib/screener-page";
import { serverApiClient } from "@/lib/server-api-client";

import { CopyLink } from "./CopyLink";
import { SavedViews } from "./SavedViews";
import { ScreenCriteria } from "./ScreenCriteria";
import { ScreenerTable } from "./ScreenerTable";
import { ScreenNavigation, ScreenResults } from "./ScreenNavigation";
import { ScreenTimedOut } from "./ScreenTimedOut";

type ScreenerPageProps = Readonly<{
  searchParams: Promise<ScreenerQuery>;
}>;

function Results({
  screen,
  search,
}: Readonly<{ screen: Screen; search: URLSearchParams }>): ReactNode {
  if (screen.matched === 0) {
    return null;
  }
  return (
    <>
      <span className="flex items-center gap-3">
        {screen.day ? (
          <ProvenanceChip sources={screen.sources} isoDate={screen.day} />
        ) : null}
        <span>Results stop at {formatCount(screen.row_cap)} rows</span>
      </span>
      <Pagination
        page={screen.page}
        pageSize={screen.page_size}
        matched={screen.matched}
        rowCap={screen.row_cap}
        hrefFor={(page) => screenHref(withPage(search, page))}
      />
    </>
  );
}

// The instruments passing the screen the address names, on the latest day complete at both
// venues: the gate, the kind and each criterion as chips, a column for each figure filtered on.
// A screen that ran too long, or an address the API cannot read, shows no result.
export default async function ScreenerPage({
  searchParams,
}: ScreenerPageProps) {
  await requireSession();
  const query = await searchParams;
  const api = await serverApiClient();
  const [found, views] = await Promise.all([
    api.GET("/screener", { params: { query: screenParameters(query) } }),
    api.GET("/screener/views"),
  ]);
  const failure = found.error?.detail;
  const isTimedOut = failure?.reason === "screener_query_timed_out";
  const refused = failure && "part" in failure ? failure.part : null;
  if (!found.data && !isTimedOut && refused === null) {
    throw new Error(`The screen could not be read: ${found.response.status}`);
  }
  const screen = found.data;
  const view = screenView(query);
  const search = screenSearch(query);
  let footer: ReactNode = <ScreenTimedOut />;
  if (refused !== null) {
    footer = (
      <div className="w-full">
        <EmptyState
          title="The screener cannot read this address"
          text={`${refused} is not a criterion it knows.`}
          action={
            <Link href="/screener" className="text-cell text-accent">
              Open the default screen
            </Link>
          }
        />
      </div>
    );
  } else if (screen?.matched === 0) {
    footer = (
      <div className="w-full">
        <EmptyState title={NO_MATCHES} text={noMatchesText(screen, view)} />
      </div>
    );
  } else if (screen) {
    footer = <Results screen={screen} search={search} />;
  }
  return (
    <>
      <PageHeader
        title="Screener"
        leading={
          <>
            <SavedViews views={views.data ?? []} search={search.toString()} />
            <CopyLink />
          </>
        }
        trailing={
          screen ? (
            <>
              <span className="text-header font-normal text-text-muted tabular-nums">
                {screenCount(screen)}
              </span>
              {screen.day ? <AsOfStamp isoDate={screen.day} /> : null}
            </>
          ) : null
        }
      />
      <ScreenNavigation search={search.toString()}>
        <ScreenCriteria search={search.toString()} view={view} />
        {view.gate ? null : <Banner>{GATE_OFF_NOTE}</Banner>}
        {screen && screen.matched > screen.row_cap ? (
          <Banner tone="neutral">{rowCapNote(screen)}</Banner>
        ) : null}
        <ScreenResults>
          <ScreenerTable
            rows={screen?.rows ?? []}
            view={view}
            search={search.toString()}
            footer={footer}
          />
        </ScreenResults>
      </ScreenNavigation>
      <PageFooter />
    </>
  );
}
