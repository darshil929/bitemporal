import { PriceChart } from "@/components/charts/PriceChart";
import { PriceTable } from "@/components/charts/PriceTable";
import { InstrumentSearch } from "@/components/controls/InstrumentSearch";
import { Banner } from "@/components/layout/Banner";
import { NotFound } from "@/components/layout/NotFound";
import { PageFooter } from "@/components/layout/PageFooter";
import {
  type AddressQuery,
  instrumentView,
  isSingleVenue,
  unhandledActionNotice,
} from "@/lib/instrument-page";
import { requireSession } from "@/lib/page-access";
import { serverApiClient } from "@/lib/server-api-client";

import { CorporateActionsCard } from "./CorporateActionsCard";
import { InstrumentHeader } from "./InstrumentHeader";
import { InstrumentToolbar, PriceViewSwitch } from "./InstrumentToolbar";
import { KeyFiguresCard } from "./KeyFiguresCard";
import { ListingsCard } from "./ListingsCard";

type InstrumentPageProps = Readonly<{
  params: Promise<{ isin: string }>;
  searchParams: Promise<AddressQuery>;
}>;

// One instrument at one venue over a range: its close as traded, its adjusted chart and its key
// figures, the venue, range and overlays carried in the address.
export default async function InstrumentPage({
  params,
  searchParams,
}: InstrumentPageProps) {
  await requireSession();
  const [{ isin }, query] = await Promise.all([params, searchParams]);
  const api = await serverApiClient();
  const path = { isin };
  const found = await api.GET("/instruments/{isin}", { params: { path } });
  if (!found.data) {
    if (found.response.status === 404) {
      return (
        <div className="py-12">
          <NotFound
            isin={isin}
            action={<InstrumentSearch className="w-80 border-border-strong" />}
          />
        </div>
      );
    }
    throw new Error(`The instrument read failed with ${found.response.status}`);
  }
  const instrument = found.data;
  const view = instrumentView(instrument, query);
  const [day, prices, actions, market] = await Promise.all([
    api.GET("/instruments/{isin}/day", {
      params: { path, query: { venue: view.venue } },
    }),
    api.GET("/instruments/{isin}/prices", {
      params: { path, query: { venue: view.venue, range: view.range } },
    }),
    api.GET("/instruments/{isin}/actions", { params: { path } }),
    api.GET("/market/day"),
  ]);
  if (!day.data || !prices.data || !actions.data) {
    throw new Error("The instrument's figures could not be read");
  }
  const latestCompleteDay =
    market.data?.last_complete_day ?? market.data?.published_day ?? null;
  const unhandledNotice = unhandledActionNotice(prices.data.days, actions.data);
  const singleVenue = isSingleVenue(instrument);
  const viewSwitch = <PriceViewSwitch isin={instrument.isin} view={view} />;
  return (
    <>
      <InstrumentHeader
        instrument={instrument}
        day={day.data}
        latestCompleteDay={latestCompleteDay}
      />
      <div className="flex flex-col gap-4">
        <InstrumentToolbar instrument={instrument} view={view} />
        {unhandledNotice ? (
          <Banner tone="flag">{unhandledNotice}</Banner>
        ) : null}
        <div className="grid grid-cols-1 items-start gap-section xl:grid-cols-[minmax(0,1fr)_360px]">
          {view.showsTable ? (
            <PriceTable
              history={prices.data}
              indicators={view.indicators}
              viewSwitch={viewSwitch}
            />
          ) : (
            <PriceChart
              history={prices.data}
              actions={actions.data}
              indicators={view.indicators}
              viewSwitch={viewSwitch}
            />
          )}
          <KeyFiguresCard day={day.data} isSingleListed={singleVenue} />
        </div>
      </div>
      <div className="grid grid-cols-1 items-start gap-section xl:grid-cols-2">
        <ListingsCard listings={instrument.listings} />
        <CorporateActionsCard
          isin={instrument.isin}
          actions={actions.data}
          through={day.data.trade_date}
          view={view}
        />
      </div>
      <PageFooter />
    </>
  );
}
