"use client";

import { ExportPanel } from "@/components/ExportPanel";
import { useI18n } from "@/lib/i18n";

export default function ExportPage() {
  const { t } = useI18n();
  return <><h1>{t("org.export")}</h1><ExportPanel intro={t("export.help")} /></>;
}
