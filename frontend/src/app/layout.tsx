import type { Metadata } from "next";
import { Suspense, type ReactNode } from "react";
import { AppShell } from "@/components/AppShell";
import { I18nProvider } from "@/lib/i18n";
import "./globals.css";

export const metadata: Metadata = { title: "SentinelOps AI", robots: { index: false } };

export default function RootLayout({ children }: { children: ReactNode }) {
  // Browser extensions add attributes to these two before React starts, which is not a fault of the page.
  return (
    <html lang="en" suppressHydrationWarning>
      <body suppressHydrationWarning>
        <I18nProvider><AppShell><Suspense>{children}</Suspense></AppShell></I18nProvider>
      </body>
    </html>
  );
}
