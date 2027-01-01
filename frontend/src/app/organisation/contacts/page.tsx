"use client";

import { useState, type FormEvent } from "react";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { SelectField, TextField } from "@/components/Field";
import { Notice } from "@/components/Notice";
import { PagedTable } from "@/components/PagedTable";
import { organisation } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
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
    void run(async () => { await organisation.addContact({ ...form, value: form.value.trim(), label: form.label.trim() }); setForm({ ...BLANK, type: form.type }); await list.reload(); });
  };
  return (
    <>
      <h1>{t("org.contacts")}</h1>
      <p className="text-sm text-slate-600">{t("contacts.help")}</p>
      <form onSubmit={add} className="grid items-end gap-2 sm:grid-cols-4">
        <SelectField label={t("contacts.type")} value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value as ApprovedContactInput["type"] })}>
          <option value="email">{t("contacts.email")}</option>
          <option value="phone">{t("contacts.phone")}</option>
        </SelectField>
        <TextField label={t("contacts.value")} type={form.type === "email" ? "email" : "tel"} required value={form.value} onChange={(e) => setForm({ ...form, value: e.target.value })} />
        <TextField label={t("contacts.label")} required maxLength={100} value={form.label} onChange={(e) => setForm({ ...form, label: e.target.value })} />
        <button className="btn btn-primary" disabled={busy}>{t("common.add")}</button>
      </form>
      <Notice kind="error">{error}</Notice>
      <PagedTable list={list} headers={[t("contacts.label"), t("contacts.type"), t("contacts.value"), t("common.created"), t("common.actions")]} row={(c) => (
        <tr key={c.id}>
          <td>{c.label}</td><td>{t(`contacts.${c.type}`)}</td><td>{c.value}</td><td>{date(c.created_at)}</td>
          <td><button type="button" className="btn text-red-800" aria-label={`${t("common.delete")}: ${c.value}`} onClick={() => setRemoving(c)}>{t("common.delete")}</button></td>
        </tr>
      )} />
      {removing && (
        <ConfirmDialog title={t("common.delete")} text={t("contacts.deleteConfirm", { name: removing.value })} action={t("common.delete")} onClose={() => setRemoving(null)}
          onConfirm={async () => { await organisation.removeContact(removing.id); await list.reload(); }} />
      )}
    </>
  );
}
