"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/controls/Button";
import { ConfirmDialog } from "@/components/layout/ConfirmDialog";
import { apiClient, apiQueries } from "@/lib/api-client";
import {
  CANCEL_FAILED,
  cancelChanges,
  type FlowRequest,
} from "@/lib/sync-requests";

// Asks first what cancelling changes, then asks the flows to stop the run after the step under way.
export function SyncCancel({
  request,
  publishedDay,
}: Readonly<{ request: FlowRequest; publishedDay: string | null }>) {
  const queryClient = useQueryClient();
  const [isConfirming, setIsConfirming] = useState(false);
  const [isBusy, setIsBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function cancel() {
    setIsBusy(true);
    setError(null);
    const path = { request_id: request.id };
    const answer = await apiClient
      .POST("/data/requests/{request_id}/cancel", { params: { path } })
      .catch(() => null);
    setIsBusy(false);
    // A request that ended meanwhile answers 409 and is read again as it ended.
    if (!answer || (!answer.data && answer.response.status !== 409)) {
      return setError(CANCEL_FAILED);
    }
    const { queryKey } = apiQueries.queryOptions(
      "get",
      "/data/requests/{request_id}",
      { params: { path } },
    );
    if (answer.data) queryClient.setQueryData(queryKey, answer.data);
    else void queryClient.invalidateQueries({ queryKey });
    void queryClient.invalidateQueries({ queryKey: ["get", "/data/status"] });
    setIsConfirming(false);
  }

  return (
    <>
      <Button onClick={() => setIsConfirming(true)}>Cancel sync</Button>
      <ConfirmDialog
        open={isConfirming}
        onOpenChange={(next) => {
          setIsConfirming(next);
          setError(null);
        }}
        title="Cancel the sync"
        description="The run stops after the step under way."
        changes={cancelChanges(publishedDay)}
        confirmLabel="Cancel sync"
        cancelLabel="Keep running"
        busyLabel="Cancelling"
        isBusy={isBusy}
        error={error}
        onConfirm={() => void cancel()}
      />
    </>
  );
}
