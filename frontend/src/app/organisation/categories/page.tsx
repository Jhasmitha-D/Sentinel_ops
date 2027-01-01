"use client";

import { useState, type FormEvent } from "react";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { SelectField, TextField } from "@/components/Field";
import { Notice } from "@/components/Notice";
import { organisation } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";
import { useLoad } from "@/lib/useLoad";
import type { Category, Playbook } from "@/types/api";

const PLAYBOOKS: Playbook[] = ["general_policy", "hr_policy", "it_policy", "finops_ops", "security_incident"];
const BLANK = { id: "", name: "", playbook: PLAYBOOKS[0] };

export default function CategoriesPage() {
  const { t } = useI18n();
  const { busy, error, run } = useAction();
  const list = useLoad(() => organisation.categories(), []);
  const [form, setForm] = useState<Category>(BLANK); // An empty id means a new category.
  const [removing, setRemoving] = useState<Category | null>(null);
  const save = (e: FormEvent) => {
    e.preventDefault();
    const body = { name: form.name.trim(), playbook: form.playbook };
    void run(async () => {
      await (form.id ? organisation.updateCategory(form.id, body) : organisation.addCategory(body));
      setForm(BLANK);
      await list.reload();
    });
  };
  return (
    <>
      <h1>{t("org.categories")}</h1>
      <p className="text-sm text-slate-600">{t("categories.help")}</p>
      <form onSubmit={save} className="flex max-w-2xl flex-wrap items-end gap-2">
        <div className="flex-1"><TextField label={form.id ? t("common.name") : t("categories.new")} required maxLength={100} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
        <div className="flex-1">
          <SelectField label={t("categories.playbook")} value={form.playbook} onChange={(e) => setForm({ ...form, playbook: e.target.value as Playbook })}>
            {PLAYBOOKS.map((p) => <option key={p} value={p}>{t(`playbook.${p}`)}</option>)}
          </SelectField>
        </div>
        <button className="btn btn-primary" disabled={busy}>{t(form.id ? "common.save" : "common.add")}</button>
        {form.id && <button type="button" className="btn" onClick={() => setForm(BLANK)}>{t("common.cancel")}</button>}
      </form>
      <Notice kind="error">{error || (list.error ? errorText(list.error, t) : "")}</Notice>
      <ul className="max-w-2xl divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white text-sm">
        {list.data?.map((c) => (
          <li key={c.id} className="flex items-center gap-2 px-3 py-2">
            <span className="flex-1">{c.name} <span className="text-slate-600">· {t(`playbook.${c.playbook}`)}</span></span>
            <button type="button" className="btn" aria-label={`${t("common.edit")}: ${c.name}`} onClick={() => setForm(c)}>{t("common.edit")}</button>
            <button type="button" className="btn text-red-800" aria-label={`${t("common.delete")}: ${c.name}`} onClick={() => setRemoving(c)}>{t("common.delete")}</button>
          </li>
        ))}
      </ul>
      {removing && (
        <ConfirmDialog title={t("common.delete")} text={t("departments.deleteConfirm", { name: removing.name })} action={t("common.delete")} onClose={() => setRemoving(null)}
          onConfirm={async () => { await organisation.removeCategory(removing.id); await list.reload(); }} />
      )}
    </>
  );
}
