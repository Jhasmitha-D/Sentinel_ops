"use client";

import { useState } from "react";
import { SelectField } from "@/components/Field";
import { Guard } from "@/components/Guard";
import { Notice } from "@/components/Notice";
import { PagedTable } from "@/components/PagedTable";
import { incidents } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { isAdmin, isAnalyst, useSession } from "@/lib/session";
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
  const change = (id: string, status: IncidentStatus) => run(async () => { await incidents.setStatus(id, status); await list.reload(); });
  return (
    <>
      <h1>{t("incidents.title")}</h1>
      {admin && failed > 0 && <Notice kind="warning">{t("incidents.emailFailed", { count: failed })}</Notice>}
      <Notice kind="error">{error}</Notice>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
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
        list={list}
        headers={[t("common.created"), t("incidents.summary"), t("incidents.severity"), t("documents.department"), t("incidents.reporter"), t("common.status"), ...(admin ? [t("incidents.email")] : [])]}
        row={(i) => (
          <tr key={i.id}>
            <td className="whitespace-nowrap">{date(i.confirmed_at ?? i.created_at)}</td>
            <td className="max-w-md whitespace-pre-wrap">{i.summary}</td>
            <td>{t(`severity.${i.severity}`)}</td>
            <td>{i.department_name ?? t("common.dash")}</td>
            <td>{i.reporter_email ?? t("common.dash")}</td>
            <td>
              {admin ? (
                <select aria-label={`${t("common.status")}: ${i.summary}`} className="input w-auto" disabled={busy} value={i.status} onChange={(e) => change(i.id, e.target.value as IncidentStatus)}>
                  {STATUSES.map((s) => <option key={s} value={s}>{t(`incidentStatus.${s}`)}</option>)}
                </select>
              ) : label("incidentStatus", i.status)}
            </td>
            {admin && <td className={i.email_status === "failed" ? "font-medium text-red-800" : undefined}>{label("emailStatus", i.email_status)}</td>}
          </tr>
        )}
      />
    </>
  );
}
