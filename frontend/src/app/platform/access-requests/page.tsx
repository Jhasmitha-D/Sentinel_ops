"use client";

import { Icon } from "@/components/Icon";
import { Badge } from "@/components/Badge";
import { useState, type FormEvent } from "react";
import { SelectField, TextField } from "@/components/Field";
import { PageHeader } from "@/components/PageHeader";
import { Problem } from "@/components/Problem";
import { PagedTable } from "@/components/PagedTable";
import { platform } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { notify } from "@/lib/status";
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
    void run(async () => { await platform.requestAccess(values.tenant_id, values.reason); notify(t("common.saved")); setValues({ tenant_id: "", reason: "" }); await list.reload(); });
  };
  return (
    <>
      <PageHeader icon="key" title={t("menu.accessRequests")} help={t("platform.contentHelp")} />
      <form onSubmit={submit} className="card grid items-end gap-2 p-3 sm:grid-cols-[1fr_2fr_auto]">
        <SelectField label={t("account.organisation")} required value={values.tenant_id} onChange={(e) => setValues({ ...values, tenant_id: e.target.value })}>
          <option value="" />
          {orgs?.filter((o) => o.status !== "offboarded").map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
        </SelectField>
        <TextField label={t("common.reason")} required maxLength={1000} value={values.reason} onChange={(e) => setValues({ ...values, reason: e.target.value })} />
        <button className="btn btn-primary" aria-busy={busy} disabled={busy}>{!busy && <Icon name="send" />}{t("platform.sendRequest")}</button>
      </form>
      <Problem error={error} />
      <PagedTable list={list} icon="key" headers={[t("common.created"), t("account.organisation"), t("common.reason"), t("common.status"), t("access.expires")]} row={(r) => (
        <tr key={r.id}><td>{date(r.created_at)}</td><td>{r.tenant_name}</td><td>{r.reason}</td><td><Badge code={r.status}>{t(`accessStatus.${r.status}`)}</Badge></td><td>{date(r.expires_at)}</td></tr>
      )} />
    </>
  );
}
