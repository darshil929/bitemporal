import { notFound } from "next/navigation";

import { PriceChart } from "@/components/charts/PriceChart";
import { PageFooter } from "@/components/layout/PageFooter";
import { type AddressQuery, instrumentView } from "@/lib/instrument-page";
import { requireSession } from "@/lib/page-access";
import { serverApiClient } from "@/lib/server-api-client";

import { InstrumentHeader } from "./InstrumentHeader";
import { InstrumentToolbar } from "./InstrumentToolbar";

type InstrumentPageProps = Readonly<{
  params: Promise<{ isin: string }>;
  searchParams: Promise<AddressQuery>;
}>;

// One instrument at one venue over a range: its close as traded and its adjusted chart, the venue
// and range carried in the address.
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
      notFound();
    }
    throw new Error(`The instrument read failed with ${found.response.status}`);
  }
  const instrument = found.data;
  const view = instrumentView(instrument, query);
  const [day, prices, actions] = await Promise.all([
    api.GET("/instruments/{isin}/day", {
      params: { path, query: { venue: view.venue } },
    }),
    api.GET("/instruments/{isin}/prices", {
      params: { path, query: { venue: view.venue, range: view.range } },
    }),
    api.GET("/instruments/{isin}/actions", { params: { path } }),
  ]);
  if (!day.data || !prices.data || !actions.data) {
    throw new Error("The instrument's figures could not be read");
  }
  return (
    <>
      <InstrumentHeader instrument={instrument} day={day.data} />
      <div className="flex flex-col gap-4">
        <InstrumentToolbar instrument={instrument} view={view} />
        <PriceChart history={prices.data} actions={actions.data} />
      </div>
      <PageFooter />
    </>
  );
}
