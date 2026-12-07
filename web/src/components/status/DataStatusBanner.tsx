import Link from "next/link";

import { Banner } from "@/components/layout/Banner";
import { bannerNotice, type DataStatus } from "@/lib/data-status";

type DataStatusBannerProps = Readonly<{
  status: DataStatus;
  isAdmin: boolean;
}>;

// Stated beside market figures whenever the last sync failed or data is stale; admins get a link to
// `/data`.
export function DataStatusBanner({ status, isAdmin }: DataStatusBannerProps) {
  const notice = bannerNotice(status);
  if (!notice) {
    return null;
  }
  return (
    <Banner
      tone="flag"
      action={
        isAdmin ? (
          <Link
            href="/data"
            className="text-cell whitespace-nowrap text-accent hover:underline"
          >
            {notice.linkLabel}
          </Link>
        ) : undefined
      }
    >
      {notice.text}
    </Banner>
  );
}
