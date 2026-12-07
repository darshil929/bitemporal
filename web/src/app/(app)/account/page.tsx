import { PageHeader } from "@/components/layout/PageHeader";
import { requireSession } from "@/lib/page-access";
import { serverApiClient } from "@/lib/server-api-client";

import { AccountSettings } from "./AccountSettings";

// The signed-in person's own account: everything on it is theirs alone.
export default async function AccountPage() {
  await requireSession();
  const api = await serverApiClient();
  const [account, sessions] = await Promise.all([
    api.GET("/account"),
    api.GET("/account/sessions"),
  ]);
  if (!account.data || !sessions.data) {
    throw new Error("The account could not be read");
  }
  return (
    <>
      <PageHeader title="Account" />
      <AccountSettings account={account.data} sessions={sessions.data} />
    </>
  );
}
