"use client";

import { useI18n } from "@/lib/i18n";

/** Grey bars in the place of content that is on its way. */
export function Loading({ rows = 3 }: { rows?: number }) {
  const { t } = useI18n();
  return (
    <div role="status" className="card space-y-3">
      <p className="flex items-center gap-2 text-muted"><i className="spinner" />{t("common.loading")}</p>
      {Array.from({ length: rows }, (_, i) => <div key={i} className="skeleton h-5" />)}
    </div>
  );
}
