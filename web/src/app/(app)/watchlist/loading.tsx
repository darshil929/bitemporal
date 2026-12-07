import { Skeleton } from "@/components/layout/Skeleton";

const PLACEHOLDER_ROWS = 5;

// Matches the watchlist header and five-row table card while reads are in flight.
export default function WatchlistLoading() {
  return (
    <div role="status" className="flex flex-col gap-section">
      <span className="sr-only">Loading watchlist</span>
      <div className="flex min-h-control items-center justify-between gap-4">
        <div className="flex items-center gap-4">
          <Skeleton className="h-6 w-[110px]" />
          <Skeleton className="h-8 w-[120px]" />
          <Skeleton className="h-8 w-[140px]" />
        </div>
        <Skeleton className="w-[340px]" />
      </div>
      <div className="flex flex-col gap-3 rounded-sm border border-border bg-surface-raised p-card">
        {Array.from({ length: PLACEHOLDER_ROWS }, (_, index) => (
          <div key={index} className="flex h-9 items-center gap-8">
            <Skeleton className="w-[240px]" />
            <Skeleton className="w-[56px]" />
            <Skeleton className="w-[96px]" />
            <Skeleton className="w-[64px]" />
            <Skeleton className="w-[64px]" />
            <Skeleton className="h-[18px] w-[96px]" />
            <Skeleton className="w-[180px]" />
            <Skeleton className="h-[18px] w-[88px]" />
          </div>
        ))}
      </div>
    </div>
  );
}
