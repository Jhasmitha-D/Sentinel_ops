"use client";

import { IconButton } from "@/components/IconButton";
import { Icon } from "@/components/Icon";
import { useState, type FormEvent } from "react";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { SelectField, TextField } from "@/components/Field";
import { PageHeader } from "@/components/PageHeader";
import { Problem } from "@/components/Problem";
import { PagedTable } from "@/components/PagedTable";
import { organisation } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { notify } from "@/lib/status";
import { useAction } from "@/lib/useAction";
import { usePagedList } from "@/lib/useLoad";
import type { ApprovedContact, ApprovedContactInput } from "@/types/api";

const BLANK: ApprovedContactInput = { type: "email", value: "", label: "" };

export default function ContactsPage() {
  const { t, date } = useI18n();
  const { busy, error, run } = useAction();
  const list = usePagedList((page) => organisation.contacts(page), []);
  const [form, setForm] = useState(BLANK);
  const [removing, setRemoving] = useState<ApprovedContact | null>(null);
  const add = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => { await organisation.addContact({ ...form, value: form.value.trim(), label: form.label.trim() }); notify(t("toast.added", { name: form.label.trim() })); setForm({ ...BLANK, type: form.type }); await list.reload(); });
  };
  return (
    <>
      <PageHeader icon="mail" title={t("org.contacts")} help={t("contacts.help")} />
      <form onSubmit={add} className="card grid items-end gap-2 p-3 sm:grid-cols-[1fr_2fr_2fr_auto]">
        <SelectField label={t("contacts.type")} value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value as ApprovedContactInput["type"] })}>
          <option value="email">{t("contacts.email")}</option>
          <option value="phone">{t("contacts.phone")}</option>
        </SelectField>
        <TextField label={t("contacts.value")} type={form.type === "email" ? "email" : "tel"} required value={form.value} onChange={(e) => setForm({ ...form, value: e.target.value })} />
        <TextField label={t("contacts.label")} required maxLength={100} value={form.label} onChange={(e) => setForm({ ...form, label: e.target.value })} />
        <button className="btn btn-primary" aria-busy={busy} disabled={busy}>{!busy && <Icon name="plus" />}{t("common.add")}</button>
      </form>
      <Problem error={error} />
      <PagedTable list={list} icon="mail" headers={[t("contacts.label"), t("contacts.type"), t("contacts.value"), t("common.created"), t("common.actions")]} row={(c) => (
        <tr key={c.id}>
          <td>{c.label}</td><td>{t(`contacts.${c.type}`)}</td><td>{c.value}</td><td>{date(c.created_at)}</td>
          <td><IconButton icon="trash" danger label={`${t("common.delete")}: ${c.value}`} onClick={() => setRemoving(c)} /></td>
        </tr>
      )} />
      {removing && (
        <ConfirmDialog title={t("common.delete")} text={t("contacts.deleteConfirm", { name: removing.value })} action={t("common.delete")} onClose={() => setRemoving(null)}
          onConfirm={async () => { await organisation.removeContact(removing.id); notify(t("toast.removed", { name: removing.value })); await list.reload(); }} />
      )}
    </>
  );
}
