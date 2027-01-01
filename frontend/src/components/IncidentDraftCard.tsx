"use client";

import { useEffect, useState } from "react";
import { Notice } from "@/components/Notice";
import { incidents } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";
import type { IncidentDraft } from "@/types/api";

export function IncidentDraftCard({ draft }: { draft: IncidentDraft }) {
  const { t, date } = useI18n();
  const { busy, error, run } = useAction();
  const [outcome, setOutcome] = useState<"confirmed" | "cancelled" | "expired" | null>(null);
  useEffect(() => {
    const timer = setTimeout(() => setOutcome((now) => now ?? "expired"), Math.max(0, new Date(draft.expires_at).getTime() - Date.now()));
    return () => clearTimeout(timer);
  }, [draft.expires_at]);
  // Buttons stay disabled after one press and come back only if the request failed.
  const press = async (action: () => Promise<unknown>, result: "confirmed" | "cancelled") => { if (await run(action)) setOutcome(result); };

  return (
    <section aria-label={t("draft.title")} className="space-y-3 rounded-lg border-2 border-amber-400 bg-amber-50 p-4 text-sm">
      {outcome === "confirmed" ? <Notice kind="success">{t("draft.confirmed")}</Notice> : <h3 className="font-semibold">{t("draft.title")}</h3>}
      <p className="whitespace-pre-wrap">{draft.summary}</p>
      <p>{t("incidents.severity")}: <strong>{t(`severity.${draft.severity}`)}</strong></p>
      {outcome === "cancelled" && <Notice>{t("draft.cancelled")}</Notice>}
      {outcome === "expired" && <Notice kind="warning">{t("draft.expired")}</Notice>}
      {!outcome && (
        <>
          <p>{t("draft.help")} {t("draft.expires", { time: date(draft.expires_at) })}.</p>
          <Notice kind="error">{error}</Notice>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn btn-danger" disabled={busy} onClick={() => press(() => incidents.confirm(draft.id), "confirmed")}>{t("draft.confirm")}</button>
            <button type="button" className="btn" disabled={busy} onClick={() => press(() => incidents.cancel(draft.id), "cancelled")}>{t("draft.cancel")}</button>
          </div>
        </>
      )}
    </section>
  );
}
