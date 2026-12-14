import { Skeleton } from "@/components/layout/Skeleton";

const PLACEHOLDER_CARDS = 2;
const PLACEHOLDER_ROWS = 5;

// The header and the first two cards' shape while the dashboard's reads are in flight.
export default function DashboardLoading() {
  return (
    <div role="status" className="flex flex-col gap-section">
      <span className="sr-only">Loading the dashboard</span>
      <div className="flex min-h-control items-center justify-between gap-4">
        <Skeleton className="h-6 w-[90px]" />
        <Skeleton className="w-[300px]" />
      </div>
      <div className="grid grid-cols-1 gap-section xl:grid-cols-2">
        {Array.from({ length: PLACEHOLDER_CARDS }, (_, card) => (
          <div
            key={card}
            className="flex flex-col gap-3 rounded-sm border border-border bg-surface-raised p-card"
          >
            <Skeleton className="h-4 w-[160px]" />
            <Skeleton className="h-[11px] w-[280px]" />
            <div className="mt-2 flex flex-col gap-3.5">
              {Array.from({ length: PLACEHOLDER_ROWS }, (_, row) => (
                <div key={row} className="flex justify-between">
                  <Skeleton className="w-[220px]" />
                  <Skeleton className="w-[80px]" />
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
