"use client";

import { useState } from "react";

import type { OwnAccount, OwnSession } from "@/lib/account-settings";

import { AppearanceCard } from "./AppearanceCard";
import { PasswordCard } from "./PasswordCard";
import { ProfileCard } from "./ProfileCard";
import { SessionsCard } from "./SessionsCard";

type AccountSettingsProps = Readonly<{
  account: OwnAccount;
  sessions: readonly OwnSession[];
}>;

// The account's cards in two columns. A password change and signing out the other sessions both end
// sessions, and the sessions card says how many.
export function AccountSettings({ account, sessions }: AccountSettingsProps) {
  const [ended, setEnded] = useState<number | null>(null);
  return (
    <div className="grid grid-cols-1 items-start gap-section xl:grid-cols-2">
      <div className="flex flex-col gap-section">
        <ProfileCard account={account} />
        <PasswordCard onChanged={setEnded} />
      </div>
      <div className="flex flex-col gap-section">
        <SessionsCard sessions={sessions} ended={ended} onEnded={setEnded} />
        <AppearanceCard key={account.theme} theme={account.theme} />
      </div>
    </div>
  );
}
