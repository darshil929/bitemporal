import { Card } from "@/components/tables/Card";
import { type DataTableColumn, DataTable } from "@/components/tables/DataTable";
import { NullValue } from "@/components/values/NullValue";
import { formatDate } from "@/lib/format";
import { type Listing, listingClosureReason } from "@/lib/instrument-page";

function mono(text: string, isMuted = false) {
  return (
    <span
      className={
        isMuted
          ? "font-mono text-header font-normal text-text-muted"
          : "font-mono text-header font-normal"
      }
    >
      {text}
    </span>
  );
}

function day(iso: string) {
  return <span className="whitespace-nowrap">{formatDate(iso)}</span>;
}

function closedCell(row: Listing) {
  const reason = listingClosureReason(row);
  return reason ? (
    <span className="block py-1.5 leading-snug">{reason}</span>
  ) : (
    <NullValue reason="Open listing" />
  );
}

const COLUMNS: readonly DataTableColumn<Listing>[] = [
  {
    key: "venue",
    header: "Venue",
    width: "64px",
    cell: (row) => mono(row.exchange, true),
  },
  {
    key: "symbol",
    header: "Symbol",
    width: "128px",
    cell: (row) => mono(row.local_symbol),
  },
  {
    key: "scrip",
    header: "Scrip code",
    width: "96px",
    cell: (row) =>
      row.scrip_code ? (
        mono(row.scrip_code)
      ) : (
        <NullValue reason="NSE uses a symbol, not a scrip code" />
      ),
  },
  {
    key: "from",
    header: "From",
    width: "104px",
    cell: (row) => day(row.listing_date),
  },
  {
    key: "to",
    header: "To",
    width: "104px",
    cell: (row) =>
      row.delisting_date ? (
        day(row.delisting_date)
      ) : (
        <NullValue reason="Open listing" />
      ),
  },
  { key: "closed", header: "Closed because", cell: closedCell },
];

// Every listing stretch recorded for the instrument at either venue.
export function ListingsCard({
  listings,
}: Readonly<{ listings: readonly Listing[] }>) {
  return (
    <Card
      title="Listings"
      caption="From is the first day in the recorded window, not the day the instrument listed."
    >
      <DataTable
        caption="Exchange listings"
        columns={COLUMNS}
        rows={listings}
        rowKey={(row) =>
          `${row.exchange}:${row.local_symbol}:${row.listing_date}`
        }
        rowHeight={32}
      />
    </Card>
  );
}
