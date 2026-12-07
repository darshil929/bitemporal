import { redirect } from "next/navigation";

import { DISCLAIMER, Disclaimer } from "@/components/layout/Disclaimer";
import { SetupSteps } from "@/components/layout/SetupSteps";
import { SignedOutHeader } from "@/components/layout/SignedOutHeader";
import { readSession } from "@/lib/page-access";
import { signInAddress } from "@/lib/return-address";
import { serverApiClient } from "@/lib/server-api-client";

import { FirstAdminForm } from "./FirstAdminForm";
import { HistoryLoad } from "./HistoryLoad";

// Offered while the installation has no admin, then to its admin while no day is published or the
// history load runs; otherwise there is nothing to set up.
export default async function SetupPage() {
  const client = await serverApiClient();
  const { data } = await client.GET("/setup");
  if (!data) {
    throw new Error("The installation's setup could not be read");
  }
  if (!data.admin_exists) {
    return (
      <>
        <SignedOutHeader>
          <SetupSteps />
        </SignedOutHeader>
        <main className="flex flex-wrap items-start gap-gutter p-gutter">
          <FirstAdminForm />
          <div className="w-[440px]">
            <Disclaimer />
          </div>
        </main>
      </>
    );
  }
  const session = await readSession();
  if (!session.data || session.data.must_change_password) {
    redirect(signInAddress("/setup"));
  }
  if (session.data.role !== "admin") {
    redirect("/");
  }
  const status = await client.GET("/data/status");
  if (status.data?.published_day && status.data.running?.flow !== "bootstrap") {
    redirect("/");
  }
  return (
    <>
      <SignedOutHeader>
        <SetupSteps current={2} />
      </SignedOutHeader>
      <main className="flex flex-col gap-section p-gutter">
        <HistoryLoad />
        <p className="max-w-[980px] text-caption leading-normal text-text-subtle">
          {DISCLAIMER}
        </p>
      </main>
    </>
  );
}
