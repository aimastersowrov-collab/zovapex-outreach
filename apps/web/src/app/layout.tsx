import "@fontsource-variable/instrument-sans";
import type { Metadata } from "next";
import { connection } from "next/server";
import type { ReactNode } from "react";

import { Providers } from "@/components/providers";

import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Zovapex Outreach AI", template: "%s · Zovapex" },
  description: "Cold outreach written from evidence on each prospect's own website.",
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  // Pages must render per request so that scripts carry that request's CSP nonce.
  await connection();
  return (
    <html lang="en">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
