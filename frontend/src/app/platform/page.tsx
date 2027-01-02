"use client";

import { StatTile } from "@/components/StatTile";
import { RowMenu } from "@/components/RowMenu";
import { PageHeader } from "@/components/PageHeader";
import { Meter } from "@/components/Meter";
import { Icon } from "@/components/Icon";
import { Badge } from "@/components/Badge";
import { useState } from "react";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { NewOrganisationDialog } from "@/components/NewOrganisationDialog";
import { Notice } from "@/components/Notice";
import { Problem } from "@/components/Problem";
import { OffboardDialog } from "@/components/OffboardDialog";
import { PagedTable } from "@/components/PagedTable";
import { platform } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { notify } from "@/lib/status";
import { useAction } from "@/lib/useAction";
import { useLoad, usePagedList } from "@/lib/useLoad";
import type { Organisation } from "@/types/api";
import Link from "next/link";

type Open = { kind: "new" } | { kind: "suspend" | "offboard"; org: Organisation };

export default function PlatformPage() {
  const { t, label, date } = useI18n();
  const { busy, error, run } = useAction();
  const [open, setOpen] = useState<Open | null>(null);
  const [created, setCreated] = useState(false);
  const list = usePagedList((page) => platform.organisations(page), []);
  const usage = useLoad(() => platform.usage(), []);
  const close = () => setOpen(null);
  return (
    <>
      <PageHeader icon="building" title={t("menu.organisations")}>
        <button type="button" className="btn btn-primary" onClick={() => setOpen({ kind: "new" })}><Icon name="plus" />{t("platform.new")}</button>
      </PageHeader>
      <Problem error={usage.error} onRetry={() => void usage.reload()} />
      {usage.data && (
        <div className="grid gap-2 sm:grid-cols-2">
          <StatTile icon="building" label={t("menu.organisations")} value={usage.data.organisations.length} />
          <StatTile icon="money" label={t("platform.usedCap")} value={`$${usage.data.used_usd.toFixed(2)}`} alert={usage.data.used_usd >= usage.data.cap_usd * 0.8} href="/platform/usage"><Meter label={t("platform.usedCap")} used={usage.data.used_usd} limit={usage.data.cap_usd} /></StatTile>
        </div>
      )}
      {created && <Notice kind="success">{t("platform.created")}</Notice>}
      <Problem error={error} />
      <PagedTable list={list} icon="building" headers={[t("common.name"), t("common.status"), t("common.created"), t("common.actions")]} row={(org) => (
        <tr key={org.id}>
          <td className="font-medium">{org.name}</td>
          <td><Badge code={org.status}>{t(`orgStatus.${org.status}`)}</Badge>{org.offboarding_choice && <div className="text-xs text-muted">{label("offboard", org.offboarding_choice)} {org.keep_until}</div>}</td>
          <td>{date(org.created_at)}</td>
          <td>
            {org.status !== "offboarded" && (
              <div className="flex gap-1">
                <Link className="btn no-underline hover:no-underline" href={`/platform/organisation?id=${encodeURIComponent(org.id)}&name=${encodeURIComponent(org.name)}`}>{t("platform.open")}</Link>
                <RowMenu name={org.name}>
                  {org.status === "suspended"
                    ? <button type="button" className="menu-item" disabled={busy} onClick={() => run(async () => { await platform.updateOrganisation(org.id, { status: "active" }); notify(t("toast.updated", { name: org.name })); await list.reload(); })}><Icon name="check" />{t("platform.activate")}</button>
                    : <button type="button" className="menu-item" onClick={() => setOpen({ kind: "suspend", org })}><Icon name="lock" />{t("platform.suspend")}</button>}
                  <button type="button" className="menu-item text-danger" onClick={() => setOpen({ kind: "offboard", org })}><Icon name="power" />{t("platform.offboard")}</button>
                </RowMenu>
              </div>
            )}
          </td>
        </tr>
      )} />
      {open?.kind === "new" && <NewOrganisationDialog onClose={close} onSave={async (body) => { await platform.createOrganisation(body); setCreated(true); await list.reload(); }} />}
      {open?.kind === "suspend" && (
        <ConfirmDialog title={t("platform.suspend")} text={t("platform.suspendConfirm", { name: open.org.name })} action={t("platform.suspend")} onClose={close}
          onConfirm={async () => { await platform.updateOrganisation(open.org.id, { status: "suspended" }); notify(t("toast.updated", { name: open.org.name })); await list.reload(); }} />
      )}
      {open?.kind === "offboard" && <OffboardDialog org={open.org} onClose={close} onSave={async (body) => { await platform.offboard(open.org.id, body); notify(t("toast.updated", { name: open.org.name })); await list.reload(); }} />}
    </>
  );
}
