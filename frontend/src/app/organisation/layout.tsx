"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { Guard } from "@/components/Guard";
import { useI18n, type Key } from "@/lib/i18n";
import { isWideAdmin } from "@/lib/session";

const TABS: [string, Key][] = [
  ["users", "org.users"], ["departments", "org.departments"], ["categories", "org.categories"], ["contacts", "org.contacts"],
  ["settings", "org.settings"], ["usage", "org.usage"], ["access-requests", "org.accessRequests"], ["export", "org.export"],
];

export default function OrganisationLayout({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  const path = usePathname();
  return (
    <Guard allow={isWideAdmin}>
      <nav aria-label={t("org.menu")} className="flex flex-wrap gap-1 border-b border-slate-300">
        {TABS.map(([slug, key]) => (
          <Link key={slug} href={`/organisation/${slug}`} aria-current={path === `/organisation/${slug}` ? "page" : undefined}
            className="border-b-2 border-transparent px-3 py-2 text-sm text-slate-700 no-underline hover:border-slate-400 hover:no-underline aria-[current=page]:border-blue-800 aria-[current=page]:font-medium aria-[current=page]:text-slate-900">{t(key)}</Link>
        ))}
      </nav>
      {children}
    </Guard>
  );
}
