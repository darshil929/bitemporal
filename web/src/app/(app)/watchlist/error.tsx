"use client";

import { ErrorState } from "@/components/layout/ErrorState";

type WatchlistErrorProps = Readonly<{
  error: Error;
  /** Reads the page again from the API, then shows it in place of this state. */
  unstable_retry: () => void;
}>;

// The watchlist's reads failed; the shell and its status pill keep their own figures.
export default function WatchlistError({
  unstable_retry,
}: WatchlistErrorProps) {
  return (
    <div className="rounded-sm border border-border bg-surface-raised">
      <ErrorState
        title="The watchlist could not be loaded"
        text="The request to the API failed. Figures shown elsewhere on the page are unaffected."
        onRetry={unstable_retry}
      />
    </div>
  );
}
