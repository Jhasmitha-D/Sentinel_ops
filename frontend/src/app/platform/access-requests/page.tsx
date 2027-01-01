"use client";

import { useState, type FormEvent } from "react";
import { SelectField, TextField } from "@/components/Field";
import { Notice } from "@/components/Notice";
import { PagedTable } from "@/components/PagedTable";
import { platform } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";
import { useLoad, usePagedList } from "@/lib/useLoad";

export default function PlatformAccessRequestsPage() {
  const { t, date } = useI18n();
  const { busy, error, run } = useAction();
  const { data: orgs } = useLoad(() => platform.organisations({ limit: 200 }), []);
  const list = usePagedList((page) => platform.accessRequests(page), []);
  const [values, setValues] = useState({ tenant_id: "", reason: "" });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => { await platform.requestAccess(values.tenant_id, values.reason); setValues({ tenant_id: "", reason: "" }); await list.reload(); });
  };
  return (
    <>
      <h1>{t("menu.accessRequests")}</h1>
      <p className="text-sm text-slate-600">{t("platform.contentHelp")}</p>
      <form onSubmit={submit} className="grid items-end gap-3 sm:grid-cols-[1fr_2fr_auto]">
        <SelectField label={t("account.organisation")} required value={values.tenant_id} onChange={(e) => setValues({ ...values, tenant_id: e.target.value })}>
          <option value="" />
          {orgs?.filter((o) => o.status !== "offboarded").map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
        </SelectField>
        <TextField label={t("common.reason")} required maxLength={1000} value={values.reason} onChange={(e) => setValues({ ...values, reason: e.target.value })} />
        <button className="btn btn-primary" disabled={busy}>{t("platform.sendRequest")}</button>
      </form>
      <Notice kind="error">{error}</Notice>
      <PagedTable list={list} headers={[t("common.created"), t("account.organisation"), t("common.reason"), t("common.status"), t("access.expires")]} row={(r) => (
        <tr key={r.id}><td>{date(r.created_at)}</td><td>{r.tenant_name}</td><td>{r.reason}</td><td>{t(`accessStatus.${r.status}`)}</td><td>{date(r.expires_at)}</td></tr>
      )} />
    </>
  );
}
