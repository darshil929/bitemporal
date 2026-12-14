"use client";

import { useRouter } from "next/navigation";

import { ErrorState } from "@/components/layout/ErrorState";
import { Card } from "@/components/tables/Card";

type FailedReadProps = Readonly<{
  /** The card the failed read fills. */
  card: string;
  title: string;
}>;

// In a card's body where its read failed; Retry reads the page again, and the other cards keep
// their own figures.
export function FailedRead({ card, title }: FailedReadProps) {
  const router = useRouter();
  return (
    <Card title={card}>
      <ErrorState
        title={title}
        text="The request to the API failed. Figures shown elsewhere on the page are unaffected."
        onRetry={() => router.refresh()}
      />
    </Card>
  );
}
