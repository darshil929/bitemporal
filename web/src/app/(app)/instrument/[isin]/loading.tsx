import { Skeleton } from "@/components/layout/Skeleton";

const KEY_FIGURE_ROWS = 8;

// Shaped like the instrument header, chart and key figures while their reads run.
export default function InstrumentLoading() {
  return (
    <div role="status" className="flex flex-col gap-section">
      <span className="sr-only">Loading instrument</span>
      <div className="flex flex-wrap items-end justify-between gap-6">
        <div className="flex flex-col gap-2.5">
          <Skeleton className="h-6 w-[260px]" />
          <Skeleton className="w-[340px]" />
        </div>
        <div className="flex flex-col items-end gap-2.5">
          <Skeleton className="h-9 w-[220px]" />
          <Skeleton className="h-[11px] w-[160px]" />
        </div>
      </div>
      <div className="grid grid-cols-1 items-start gap-section xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="flex flex-col gap-3 rounded-sm border border-border bg-surface-raised p-card">
          <Skeleton className="h-4 w-[180px]" />
          <Skeleton className="w-[260px]" />
          <div
            aria-hidden="true"
            className="h-[330px] rounded-[3px] bg-surface-sunken"
          />
          <div
            aria-hidden="true"
            className="h-24 rounded-[3px] bg-surface-sunken"
          />
        </div>
        <div className="flex flex-col rounded-sm border border-border bg-surface-raised">
          <div className="px-card py-3.5">
            <Skeleton className="h-4 w-[120px]" />
          </div>
          {Array.from({ length: KEY_FIGURE_ROWS }, (_, index) => (
            <div
              key={index}
              className="flex h-8 items-center justify-between border-t border-border px-card"
            >
              <Skeleton className="w-20" />
              <Skeleton className="w-16" />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
