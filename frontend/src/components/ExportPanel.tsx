"use client";

import { Notice } from "@/components/Notice";
import { Problem } from "@/components/Problem";
import { ApiError, organisation } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";
import { useState } from "react";

export function ExportPanel({ intro }: { intro: string }) {
  const { t } = useI18n();
  const { busy, error, run } = useAction();
  const [missing, setMissing] = useState(false);
  const download = () => run(async () => {
    setMissing(false);
    try { await organisation.downloadExport(); } catch (e) {
      if (!(e instanceof ApiError && e.status === 404)) throw e;
      setMissing(true);
    }
  });
  return (
    <div className="space-y-4">
      <p className="text-sm">{intro}</p>
      <Problem error={error} />
      {missing && <Notice>{t("export.notReady")}</Notice>}
      <button type="button" className="btn btn-primary" disabled={busy} onClick={download}>{t("export.download")}</button>
    </div>
  );
}
