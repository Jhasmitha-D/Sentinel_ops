"use client";

import { Icon } from "@/components/Icon";
import { Badge } from "@/components/Badge";
import { useState } from "react";
import { PageHeader } from "@/components/PageHeader";
import { Problem } from "@/components/Problem";
import { PagedTable } from "@/components/PagedTable";
import { organisation } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { notify } from "@/lib/status";
import { useAction } from "@/lib/useAction";
import { usePagedList } from "@/lib/useLoad";

const HOURS = [1, 4, 24, 72, 168];

export default function AccessRequestsPage() {
  const { t, date } = useI18n();
  const { busy, error, run } = useAction();
  const list = usePagedList((page) => organisation.accessRequests(page), []);
  const [hours, setHours] = useState<Record<string, number>>({});
  const decide = (id: string, decision: "approve" | "deny") => run(async () => {
    const expires_at = new Date(Date.now() + (hours[id] ?? HOURS[0]) * 3_600_000).toISOString();
    await organisation.decideAccess(id, decision === "approve" ? { decision, expires_at } : { decision });
    notify(t("common.saved"));
    await list.reload();
  });
  return (
    <>
      <PageHeader icon="key" title={t("org.accessRequests")} help={t("access.help")} />
      <Problem error={error} />
      <PagedTable list={list} icon="key" headers={[t("access.requester"), t("common.reason"), t("common.created"), t("common.status"), t("access.expires"), t("common.actions")]} row={(r) => (
        <tr key={r.id}>
          <td>{r.requested_by}</td><td className="whitespace-pre-wrap">{r.reason}</td><td>{date(r.created_at)}</td>
          <td><Badge code={r.status}>{t(`accessStatus.${r.status}`)}</Badge></td><td>{date(r.expires_at)}</td>
          <td>
            {r.status === "pending" && (
              <div className="flex flex-wrap gap-1">
                <select aria-label={t("access.duration")} className="input w-auto" value={hours[r.id] ?? HOURS[0]} onChange={(e) => setHours({ ...hours, [r.id]: Number(e.target.value) })}>
                  {HOURS.map((h) => <option key={h} value={h}>{h > 24 ? t("access.days", { count: h / 24 }) : t("access.hours", { count: h })}</option>)}
                </select>
                <button type="button" className="btn btn-primary" disabled={busy} onClick={() => decide(r.id, "approve")}><Icon name="check" />{t("access.approve")}</button>
                <button type="button" className="btn" disabled={busy} onClick={() => decide(r.id, "deny")}><Icon name="close" />{t("access.deny")}</button>
              </div>
            )}
          </td>
        </tr>
      )} />
    </>
  );
}
