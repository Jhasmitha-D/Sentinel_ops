"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { Icon, type IconName } from "@/components/Icon";
import { Guard } from "@/components/Guard";
import { useI18n, type Key } from "@/lib/i18n";
import { isWideAdmin } from "@/lib/session";

const TABS: [string, Key, IconName][] = [
  ["users", "org.users", "users"], ["departments", "org.departments", "building"], ["categories", "org.categories", "tag"], ["contacts", "org.contacts", "mail"],
  ["settings", "org.settings", "settings"], ["usage", "org.usage", "money"], ["access-requests", "org.accessRequests", "key"], ["export", "org.export", "download"],
];

export default function OrganisationLayout({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  const path = usePathname();
  return (
    <Guard allow={isWideAdmin}>
      <nav aria-label={t("org.menu")} className="flex gap-1 overflow-x-auto border-b border-line">
        {TABS.map(([slug, key, icon]) => (
          <Link key={slug} href={`/organisation/${slug}`} aria-current={path === `/organisation/${slug}` ? "page" : undefined}
            className="flex shrink-0 items-center gap-1.5 border-b-3 border-transparent px-2.5 py-2 text-muted no-underline hover:border-light hover:no-underline aria-[current=page]:border-accent aria-[current=page]:font-semibold aria-[current=page]:text-dark"><Icon name={icon} />{t(key)}</Link>
        ))}
      </nav>
      {children}
    </Guard>
  );
}
