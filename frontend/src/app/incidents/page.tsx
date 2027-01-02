"use client";

import { useState } from "react";
import { Badge } from "@/components/Badge";
import { SelectField } from "@/components/Field";
import { Guard } from "@/components/Guard";
import { Notice } from "@/components/Notice";
import { Problem } from "@/components/Problem";
import { PageHeader } from "@/components/PageHeader";
import { PagedTable } from "@/components/PagedTable";
import { incidents } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { isAdmin, isAnalyst, useSession } from "@/lib/session";
import { notify } from "@/lib/status";
import { useAction } from "@/lib/useAction";
import { usePagedList } from "@/lib/useLoad";
import type { IncidentStatus } from "@/types/api";

const STATUSES = ["open", "acknowledged", "closed"] as const;

export default function IncidentsPage() {
  return <Guard allow={isAnalyst}><IncidentListView /></Guard>;
}

function IncidentListView() {
  const { t, label, date } = useI18n();
  const admin = isAdmin(useSession().me);
  const { busy, error, run } = useAction();
  const [filters, setFilters] = useState({ status: "", severity: "" });
  const list = usePagedList((page) => incidents.list({ ...filters, ...page }), [filters]);
  const failed = list.items?.filter((i) => i.email_status === "failed").length ?? 0;
  const change = (id: string, status: IncidentStatus) => run(async () => { await incidents.setStatus(id, status); notify(t("common.saved")); await list.reload(); });
  return (
    <>
      <PageHeader icon="alert" title={t("incidents.title")} />
      {admin && failed > 0 && <Notice kind="warning">{t("incidents.emailFailed", { count: failed })}</Notice>}
      <Problem error={error} />
      <div className="grid grid-cols-2 gap-2">
        <SelectField label={t("common.status")} value={filters.status} onChange={(e) => setFilters({ ...filters, status: e.target.value })}>
          <option value="">{t("common.all")}</option>
          {STATUSES.map((s) => <option key={s} value={s}>{t(`incidentStatus.${s}`)}</option>)}
        </SelectField>
        <SelectField label={t("incidents.severity")} value={filters.severity} onChange={(e) => setFilters({ ...filters, severity: e.target.value })}>
          <option value="">{t("common.all")}</option>
          {(["LOW", "MEDIUM", "HIGH"] as const).map((s) => <option key={s} value={s}>{t(`severity.${s}`)}</option>)}
        </SelectField>
      </div>
      <PagedTable
        list={list} icon="alert"
        headers={[t("incidents.summary"), t("incidents.severity"), t("documents.department"), t("incidents.reporter"), t("common.status"), ...(admin ? [t("incidents.email")] : [])]}
        row={(i) => (
          <tr key={i.id}>
            <td><div className="font-semibold whitespace-pre-wrap">{i.summary}</div><div className="text-xs font-normal text-muted">{date(i.confirmed_at ?? i.created_at)}</div></td>
            <td><Badge code={i.severity}>{t(`severity.${i.severity}`)}</Badge></td>
            <td>{i.department_name ?? t("common.dash")}</td>
            <td>{i.reporter_email ?? t("common.dash")}</td>
            <td>
              {admin ? (
                <select aria-label={`${t("common.status")}: ${i.summary}`} className="input w-auto" disabled={busy} value={i.status} onChange={(e) => change(i.id, e.target.value as IncidentStatus)}>
                  {STATUSES.map((s) => <option key={s} value={s}>{t(`incidentStatus.${s}`)}</option>)}
                </select>
              ) : <Badge code={i.status}>{label("incidentStatus", i.status)}</Badge>}
            </td>
            {admin && <td><Badge code={i.email_status}>{label("emailStatus", i.email_status)}</Badge></td>}
          </tr>
        )}
      />
    </>
  );
}
