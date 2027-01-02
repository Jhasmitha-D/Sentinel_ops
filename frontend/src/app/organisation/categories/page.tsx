"use client";

import { Loading } from "@/components/Loading";
import { IconButton } from "@/components/IconButton";
import { Icon } from "@/components/Icon";
import { Empty } from "@/components/Empty";
import { useState, type FormEvent } from "react";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { SelectField, TextField } from "@/components/Field";
import { PageHeader } from "@/components/PageHeader";
import { Problem } from "@/components/Problem";
import { organisation } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { notify } from "@/lib/status";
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
      notify(t(form.id ? "toast.updated" : "toast.added", { name: body.name }));
      setForm(BLANK);
      await list.reload();
    });
  };
  return (
    <>
      <PageHeader icon="tag" title={t("org.categories")} help={t("categories.help")} />
      <form onSubmit={save} className="card flex flex-wrap items-end gap-2 p-3">
        <div className="min-w-44 flex-1"><TextField label={form.id ? t("common.name") : t("categories.new")} required maxLength={100} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
        <div className="min-w-44 flex-1">
          <SelectField label={t("categories.playbook")} value={form.playbook} onChange={(e) => setForm({ ...form, playbook: e.target.value as Playbook })}>
            {PLAYBOOKS.map((p) => <option key={p} value={p}>{t(`playbook.${p}`)}</option>)}
          </SelectField>
        </div>
        <button className="btn btn-primary" aria-busy={busy} disabled={busy}>{!busy && <Icon name={form.id ? "check" : "plus"} />}{t(form.id ? "common.save" : "common.add")}</button>
        {form.id && <button type="button" className="btn" onClick={() => setForm(BLANK)}>{t("common.cancel")}</button>}
      </form>
      <Problem error={error || list.error} />
      {!list.data && !list.error && <Loading />}
      {list.data?.length === 0 && <Empty icon="tag" />}
      <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
        {list.data?.map((c) => (
          <li key={c.id} className="card flex items-center gap-2 p-2.5">
            <Icon name="tag" className="size-4 text-main" /><span className="min-w-0 flex-1 wrap-anywhere"><span className="block font-medium">{c.name}</span><span className="text-xs text-muted">{t(`playbook.${c.playbook}`)}</span></span>
            <IconButton icon="pencil" label={`${t("common.edit")}: ${c.name}`} onClick={() => setForm(c)} />
            <IconButton icon="trash" danger label={`${t("common.delete")}: ${c.name}`} onClick={() => setRemoving(c)} />
          </li>
        ))}
      </ul>
      {removing && (
        <ConfirmDialog title={t("common.delete")} text={t("departments.deleteConfirm", { name: removing.name })} action={t("common.delete")} onClose={() => setRemoving(null)}
          onConfirm={async () => { await organisation.removeCategory(removing.id); notify(t("toast.removed", { name: removing.name })); await list.reload(); }} />
      )}
    </>
  );
}
