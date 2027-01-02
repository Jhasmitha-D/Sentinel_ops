"use client";

import { useState, type FormEvent } from "react";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { TextField } from "@/components/Field";
import { Notice } from "@/components/Notice";
import { auth, organisation } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import { useAction } from "@/lib/useAction";
import { useLoad } from "@/lib/useLoad";
import type { IdName } from "@/types/api";

export default function DepartmentsPage() {
  const { t } = useI18n();
  const { busy, error, run } = useAction();
  const { setMe } = useSession();
  const list = useLoad(() => organisation.departments(), []);
  // The other pages offer the departments of the session, so it is loaded again too.
  const refresh = async () => { await list.reload(); setMe(await auth.me()); };
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<IdName | null>(null);
  const [removing, setRemoving] = useState<IdName | null>(null);
  const add = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => { await organisation.addDepartment(name.trim()); setName(""); await refresh(); });
  };
  const rename = () => run(async () => {
    await organisation.renameDepartment(editing!.id, editing!.name.trim());
    setEditing(null);
    await refresh();
  });
  return (
    <>
      <h1>{t("org.departments")}</h1>
      <p className="text-sm text-slate-600">{t("departments.help")}</p>
      <form onSubmit={add} className="flex max-w-md items-end gap-2">
        <div className="flex-1"><TextField label={t("departments.new")} required maxLength={100} value={name} onChange={(e) => setName(e.target.value)} /></div>
        <button className="btn btn-primary" disabled={busy}>{t("common.add")}</button>
      </form>
      <Notice kind="error">{error || (list.error ? errorText(list.error, t) : "")}</Notice>
      <ul className="max-w-md divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white text-sm">
        {list.data?.map((d) => (
          <li key={d.id} className="flex items-center gap-2 px-3 py-2">
            {editing?.id === d.id ? (
              <form className="flex flex-1 gap-2" onSubmit={(e) => { e.preventDefault(); void rename(); }}>
                <input aria-label={t("common.name")} className="input" required maxLength={100} value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} />
                <button className="btn" disabled={busy}>{t("common.save")}</button>
                <button type="button" className="btn" onClick={() => setEditing(null)}>{t("common.cancel")}</button>
              </form>
            ) : (
              <>
                <span className="flex-1">{d.name}</span>
                <button type="button" className="btn" aria-label={`${t("common.edit")}: ${d.name}`} onClick={() => setEditing(d)}>{t("common.edit")}</button>
                <button type="button" className="btn text-red-800" aria-label={`${t("common.delete")}: ${d.name}`} onClick={() => setRemoving(d)}>{t("common.delete")}</button>
              </>
            )}
          </li>
        ))}
      </ul>
      {removing && (
        <ConfirmDialog title={t("common.delete")} text={t("departments.deleteConfirm", { name: removing.name })} action={t("common.delete")} onClose={() => setRemoving(null)}
          onConfirm={async () => { await organisation.removeDepartment(removing.id); await refresh(); }} />
      )}
    </>
  );
}
