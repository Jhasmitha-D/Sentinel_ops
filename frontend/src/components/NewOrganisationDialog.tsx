"use client";

import { useState, type FormEvent } from "react";
import { Dialog } from "@/components/Dialog";
import { TextArea, TextField } from "@/components/Field";
import { Problem } from "@/components/Problem";
import { useI18n } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";
import type { OrganisationCreate } from "@/types/api";

export function NewOrganisationDialog({ onSave, onClose }: { onSave: (body: OrganisationCreate) => Promise<unknown>; onClose: () => void }) {
  const { t } = useI18n();
  const { busy, error, run } = useAction();
  const [values, setValues] = useState<OrganisationCreate>({ name: "", admin_email: "", contract_terms: "" });
  const submit = async (e: FormEvent) => { e.preventDefault(); if (await run(() => onSave(values))) onClose(); };
  return (
    <Dialog title={t("platform.new")} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <TextField label={t("common.name")} required maxLength={200} value={values.name} onChange={(e) => setValues({ ...values, name: e.target.value })} />
        <TextField label={t("platform.adminEmail")} type="email" required value={values.admin_email} onChange={(e) => setValues({ ...values, admin_email: e.target.value })} />
        <TextArea label={t("platform.contract")} help={t("platform.contractHelp")} required value={values.contract_terms} onChange={(e) => setValues({ ...values, contract_terms: e.target.value })} />
        <Problem error={error} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn btn-primary" aria-busy={busy} disabled={busy}>{t("platform.create")}</button>
        </div>
      </form>
    </Dialog>
  );
}
