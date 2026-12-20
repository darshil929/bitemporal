import Link from "next/link";

type InstrumentCellProps = Readonly<{
  displayName: string;
  symbol: string;
  isin: string;
  /** The ISIN beside the symbol, where the symbol alone does not tell instruments apart. */
  showIsin?: boolean;
}>;

// The name opens the instrument's page; a long one is cut short rather than wrapped. Prefetching a
// dynamic route under a loading boundary can commit an empty page when clicked in flight
// (https://github.com/vercel/next.js/issues/101831).
export function InstrumentCell({
  displayName,
  symbol,
  isin,
  showIsin = false,
}: InstrumentCellProps) {
  return (
    <div className="flex min-w-0 flex-col gap-px">
      <Link
        href={`/instrument/${isin}`}
        prefetch={false}
        className="truncate text-cell font-medium text-text"
      >
        {displayName}
      </Link>
      <span className="font-mono text-caption text-text-subtle">
        {showIsin ? `${symbol} · ${isin}` : symbol}
      </span>
    </div>
  );
}
