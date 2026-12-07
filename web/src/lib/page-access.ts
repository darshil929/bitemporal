import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { cache } from "react";

import type { components } from "@/lib/api";
import {
  REQUESTED_ADDRESS_HEADER,
  returnAddress,
  signInAddress,
} from "@/lib/return-address";
import { serverApiClient } from "@/lib/server-api-client";

export type SignedInPerson = components["schemas"]["SessionResponse"];
type Theme = SignedInPerson["theme"];

const DEFAULT_THEME: Theme = "light";

// The session a request carries, read once however many server components ask: the root layout for
// the theme, then the page and its layouts for the person.
export const readSession = cache(async () =>
  (await serverApiClient()).GET("/session"),
);

// The person a page is shown to. Without a running session, or while a temporary password stands,
// the page gives way to sign-in, which says why and returns to the page once signed in.
export const requireSession = cache(async (): Promise<SignedInPerson> => {
  const { data, response } = await readSession();
  if (data && !data.must_change_password) {
    return data;
  }
  if (data || response.status === 401) {
    const requested = (await headers()).get(REQUESTED_ADDRESS_HEADER);
    redirect(signInAddress(returnAddress(requested ?? undefined)));
  }
  throw new Error(`The session read failed with status ${response.status}`);
});

// The theme a page is drawn in from its first paint: the signed-in person's, light without a session
// or while the API cannot be read.
export async function sessionTheme(): Promise<Theme> {
  const session = await readSession().catch(() => undefined);
  return session?.data?.theme ?? DEFAULT_THEME;
}
