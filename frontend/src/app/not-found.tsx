"use client";

import Link from "next/link";
import { Problem } from "@/components/Problem";
import { useI18n } from "@/lib/i18n";

export default function NotFoundPage() {
  const { t } = useI18n();
  return <Problem kind="missing" error={t("error.404")}><Link href="/">{t("menu.dashboard")}</Link></Problem>;
}
