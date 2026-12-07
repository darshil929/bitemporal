import { PageHeader } from "@/components/layout/PageHeader";
import { requireSession } from "@/lib/page-access";
import { serverApiClient } from "@/lib/server-api-client";

import { PasswordCard } from "./PasswordCard";
import { ProfileCard } from "./ProfileCard";

// The signed-in person's own account: everything on it is theirs alone.
export default async function AccountPage() {
  await requireSession();
  const { data: account } = await (await serverApiClient()).GET("/account");
  if (!account) {
    throw new Error("The account could not be read");
  }
  return (
    <>
      <PageHeader title="Account" />
      <div className="grid grid-cols-1 items-start gap-section xl:grid-cols-2">
        <div className="flex flex-col gap-section">
          <ProfileCard account={account} />
          <PasswordCard />
        </div>
      </div>
    </>
  );
}
