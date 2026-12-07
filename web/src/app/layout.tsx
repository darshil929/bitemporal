import type { Metadata } from "next";
import { IBM_Plex_Mono, IBM_Plex_Sans } from "next/font/google";

import { QueryProvider } from "@/components/layout/QueryProvider";
import { sessionTheme } from "@/lib/page-access";

import "./globals.css";

// Fetched when the application is built and served from it, so a browser never asks Google.
const plexSans = IBM_Plex_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-plex-sans",
});
const plexMono = IBM_Plex_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-plex-mono",
});

export const metadata: Metadata = {
  title: "Bitemporal",
  description: "Equity analysis for Indian, US and UK markets",
};

// The theme is set here, on the server, so a page is drawn in it from the first paint, menus and
// dialogs included.
export default async function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html
      lang="en"
      data-theme={await sessionTheme()}
      className={`${plexSans.variable} ${plexMono.variable}`}
    >
      <body>
        <QueryProvider>{children}</QueryProvider>
      </body>
    </html>
  );
}
