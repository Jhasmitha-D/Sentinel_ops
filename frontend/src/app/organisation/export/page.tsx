"use client";

import { PageHeader } from "@/components/PageHeader";
import { ExportPanel } from "@/components/ExportPanel";
import { useI18n } from "@/lib/i18n";

export default function ExportPage() {
  const { t } = useI18n();
  return <><PageHeader icon="download" title={t("org.export")} /><ExportPanel intro={t("export.help")} /></>;
}
