"use client";

import { Dialog } from "@/components/Dialog";
import { Notice } from "@/components/Notice";
import { documents } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";
import { useLoad } from "@/lib/useLoad";
import type { DocumentItem } from "@/types/api";

export function VersionsDialog({ document, onClose }: { document: DocumentItem; onClose: () => void }) {
  const { t, label, date } = useI18n();
  const { data, error } = useLoad(() => documents.versions(document.id), [document.id]);
  const action = useAction();
  return (
    <Dialog title={t("documents.versionsTitle", { title: document.title })} onClose={onClose}>
      <Notice kind="error">{error ? errorText(error, t) : action.error}</Notice>
      <ul className="divide-y divide-slate-200 text-sm">
        {data?.map((v) => (
          <li key={v.id} className="flex items-center justify-between gap-4 py-2">
            <div>
              <div className="font-medium">{t("documents.version")} {v.version}{v.is_current && ` (${t("documents.current")})`}</div>
              <div className="text-slate-600">{label("docStatus", v.status)} · {date(v.created_at)}</div>
              {v.uploaded_by && <div className="text-slate-600">{t("documents.uploadedBy")}: {v.uploaded_by}</div>}
            </div>
            <button type="button" className="btn" disabled={action.busy} onClick={() => action.run(() => documents.downloadVersion(document.id, v.version))}>{t("documents.download")}</button>
          </li>
        ))}
      </ul>
      <div className="flex justify-end"><button type="button" className="btn" onClick={onClose}>{t("common.close")}</button></div>
    </Dialog>
  );
}
