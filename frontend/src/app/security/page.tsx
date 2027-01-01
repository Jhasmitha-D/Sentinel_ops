"use client";

import { useState } from "react";
import { SelectField, TextField } from "@/components/Field";
import { Guard } from "@/components/Guard";
import { PagedTable } from "@/components/PagedTable";
import { audit } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { isAnalyst } from "@/lib/session";
import { usePagedList } from "@/lib/useLoad";

const EMPTY = { event: "", severity: "", date_from: "", date_to: "" };

export default function SecurityPage() {
  return <Guard allow={isAnalyst}><AuditLogView /></Guard>;
}

function AuditLogView() {
  const { t, label, date } = useI18n();
  const [draft, setDraft] = useState(EMPTY);
  const [filters, setFilters] = useState(EMPTY);
  const list = usePagedList((page) => audit.logs({ ...filters, ...page }), [filters]);
  const set = (name: keyof typeof EMPTY) => (e: { target: { value: string } }) => setDraft({ ...draft, [name]: e.target.value });
  return (
    <>
      <h1>{t("audit.title")}</h1>
      <p className="text-sm text-slate-600">{t("audit.help")}</p>
      <form className="grid items-end gap-3 sm:grid-cols-2 lg:grid-cols-5" onSubmit={(e) => { e.preventDefault(); setFilters({ ...draft, event: draft.event.trim().toUpperCase().replaceAll(" ", "_") }); }}>
        <TextField label={t("audit.event")} placeholder="REQUEST_COMPLETED" value={draft.event} onChange={set("event")} />
        <SelectField label={t("incidents.severity")} value={draft.severity} onChange={set("severity")}>
          <option value="">{t("common.all")}</option>
          {(["LOW", "MEDIUM", "HIGH"] as const).map((s) => <option key={s} value={s}>{t(`severity.${s}`)}</option>)}
        </SelectField>
        <TextField label={t("audit.from")} type="date" value={draft.date_from} onChange={set("date_from")} />
        <TextField label={t("audit.to")} type="date" value={draft.date_to} onChange={set("date_to")} />
        <button className="btn btn-primary">{t("common.apply")}</button>
      </form>
      <PagedTable
        list={list}
        headers={[t("audit.time"), t("audit.event"), t("incidents.severity"), t("audit.user"), t("documents.department"), t("workspace.playbook"), t("workspace.tools"), t("workspace.proofHash")]}
        row={(log) => (
          <tr key={log.id}>
            <td className="whitespace-nowrap">{date(log.created_at)}</td>
            <td className="font-mono text-xs">{log.event_type}</td>
            <td>{label("severity", log.severity)}</td>
            <td>{log.user_email ?? t("common.dash")}</td>
            <td>{log.departments.join(", ") || t("common.dash")}</td>
            <td>{label("playbook", log.playbook_used)}</td>
            <td>{log.tools_invoked?.map((name) => label("tool", name)).join(", ") || t("common.dash")}</td>
            <td className="font-mono text-xs" title={log.proof_hash ?? undefined}>{log.proof_hash ? `${log.proof_hash.slice(0, 18)}…` : t("common.dash")}</td>
          </tr>
        )}
      />
    </>
  );
}
