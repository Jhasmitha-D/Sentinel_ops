"use client";

import { useState } from "react";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { NewOrganisationDialog } from "@/components/NewOrganisationDialog";
import { Notice } from "@/components/Notice";
import { OffboardDialog } from "@/components/OffboardDialog";
import { PagedTable } from "@/components/PagedTable";
import { platform } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";
import { usePagedList } from "@/lib/useLoad";
import type { Organisation } from "@/types/api";
import Link from "next/link";

type Open = { kind: "new" } | { kind: "suspend" | "offboard"; org: Organisation };

export default function PlatformPage() {
  const { t, label, date } = useI18n();
  const { busy, error, run } = useAction();
  const [open, setOpen] = useState<Open | null>(null);
  const [created, setCreated] = useState(false);
  const list = usePagedList((page) => platform.organisations(page), []);
  const close = () => setOpen(null);
  return (
    <>
      <div className="flex items-center justify-between gap-4">
        <h1>{t("menu.organisations")}</h1>
        <button type="button" className="btn btn-primary" onClick={() => setOpen({ kind: "new" })}>{t("platform.new")}</button>
      </div>
      {created && <Notice kind="success">{t("platform.created")}</Notice>}
      <Notice kind="error">{error}</Notice>
      <PagedTable list={list} headers={[t("common.name"), t("common.status"), t("common.created"), t("common.actions")]} row={(org) => (
        <tr key={org.id}>
          <td className="font-medium">{org.name}</td>
          <td>{t(`orgStatus.${org.status}`)}{org.offboarding_choice && <div className="text-xs text-slate-600">{label("offboard", org.offboarding_choice)} {org.keep_until}</div>}</td>
          <td>{date(org.created_at)}</td>
          <td>
            {org.status !== "offboarded" && (
              <div className="flex flex-wrap gap-1">
                <Link className="btn no-underline hover:no-underline" href={`/platform/organisation?id=${encodeURIComponent(org.id)}&name=${encodeURIComponent(org.name)}`}>{t("platform.open")}</Link>
                {org.status === "suspended"
                  ? <button type="button" className="btn" disabled={busy} onClick={() => run(async () => { await platform.updateOrganisation(org.id, { status: "active" }); await list.reload(); })}>{t("platform.activate")}</button>
                  : <button type="button" className="btn" onClick={() => setOpen({ kind: "suspend", org })}>{t("platform.suspend")}</button>}
                <button type="button" className="btn text-red-800" onClick={() => setOpen({ kind: "offboard", org })}>{t("platform.offboard")}</button>
              </div>
            )}
          </td>
        </tr>
      )} />
      {open?.kind === "new" && <NewOrganisationDialog onClose={close} onSave={async (body) => { await platform.createOrganisation(body); setCreated(true); await list.reload(); }} />}
      {open?.kind === "suspend" && (
        <ConfirmDialog title={t("platform.suspend")} text={t("platform.suspendConfirm", { name: open.org.name })} action={t("platform.suspend")} onClose={close}
          onConfirm={async () => { await platform.updateOrganisation(open.org.id, { status: "suspended" }); await list.reload(); }} />
      )}
      {open?.kind === "offboard" && <OffboardDialog org={open.org} onClose={close} onSave={async (body) => { await platform.offboard(open.org.id, body); await list.reload(); }} />}
    </>
  );
}
