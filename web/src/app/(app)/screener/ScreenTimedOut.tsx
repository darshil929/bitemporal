"use client";

import { useRouter } from "next/navigation";

import { ErrorState } from "@/components/layout/ErrorState";

// A screen that ran past the time a query may take; no part of it is shown.
export function ScreenTimedOut() {
  const router = useRouter();
  return (
    <div className="w-full">
      <ErrorState
        title="The screen did not finish within 10 seconds"
        text="No partial result is shown. A narrower criterion, or the same one again, usually completes."
        onRetry={() => router.refresh()}
      />
    </div>
  );
}
