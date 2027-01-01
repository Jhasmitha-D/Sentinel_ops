"use client";

import { useState } from "react";
import { AccessDialog } from "@/components/AccessDialog";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { Notice } from "@/components/Notice";
import { PagedTable } from "@/components/PagedTable";
import { organisation } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import { useAction } from "@/lib/useAction";
import { useLoad, usePagedList } from "@/lib/useLoad";
import type { OrgUser } from "@/types/api";

type Open = { kind: "invite" } | { kind: "access" | "disable"; user: OrgUser };

export default function UsersPage() {
  const { t } = useI18n();
  const { me } = useSession();
  const { busy, error, run } = useAction();
  const [open, setOpen] = useState<Open | null>(null);
  const [message, setMessage] = useState("");
  const { data: departments } = useLoad(() => organisation.departments(), []);
  const list = usePagedList((page) => organisation.users(page), []);
  const close = () => setOpen(null);
  const names = (u: OrgUser) => u.all_departments
    ? t("account.allDepartments")
    : departments?.filter((d) => u.department_ids.includes(d.id)).map((d) => d.name).join(", ") || t("common.dash");

  const act = (action: () => Promise<unknown>, text = "") => run(async () => { setMessage(""); await action(); setMessage(text); await list.reload(); });
  return (
    <>
      <div className="flex items-center justify-between gap-4">
        <h1>{t("org.users")}</h1>
        <button type="button" className="btn btn-primary" disabled={!departments} onClick={() => setOpen({ kind: "invite" })}>{t("users.invite")}</button>
      </div>
      <Notice kind="success">{message}</Notice>
      <Notice kind="error">{error}</Notice>
      <PagedTable
        list={list}
        headers={[t("login.email"), t("users.role"), t("users.access"), t("grants.primary"), t("common.status"), t("common.actions")]}
        row={(u) => (
          <tr key={u.id}>
            <td className="font-medium">{u.email}</td>
            <td>{t(`role.${u.role}`)}</td>
            <td>{names(u)}</td>
            <td>{departments?.find((d) => d.id === u.primary_department_id)?.name ?? t("common.dash")}</td>
            <td>{t(`userStatus.${u.status}`)}</td>
            <td>
              {u.id === me.user_id ? <span className="text-slate-600">{t("users.self")}</span> : (
                <div className="flex flex-wrap gap-1">
                  <button type="button" className="btn" onClick={() => setOpen({ kind: "access", user: u })}>{t("users.changeAccess")}</button>
                  {u.status === "active" && <button type="button" className="btn" disabled={busy} onClick={() => act(() => organisation.resetUser(u.id), t("users.resetSent", { email: u.email }))}>{t("users.reset")}</button>}
                  {u.status === "disabled"
                    ? <button type="button" className="btn" disabled={busy} onClick={() => act(() => organisation.updateUser(u.id, { status: "active" }))}>{t("users.enable")}</button>
                    : <button type="button" className="btn text-red-800" onClick={() => setOpen({ kind: "disable", user: u })}>{t("users.disable")}</button>}
                </div>
              )}
            </td>
          </tr>
        )}
      />
      {open?.kind === "invite" && (
        <AccessDialog user={null} departments={departments ?? []} onClose={close}
          onSave={async (values) => { await organisation.invite(values); setMessage(t("users.inviteSent")); await list.reload(); }} />
      )}
      {open?.kind === "access" && (
        <AccessDialog user={open.user} departments={departments ?? []} onClose={close}
          onSave={async ({ role, all_departments, department_ids, primary_department_id }) => {
            if (role !== open.user.role) await organisation.updateUser(open.user.id, { role });
            await organisation.setGrants(open.user.id, { all_departments, department_ids, primary_department_id });
            await list.reload();
          }} />
      )}
      {open?.kind === "disable" && (
        <ConfirmDialog title={t("users.disable")} action={t("users.disable")} text={t("users.disableConfirm", { email: open.user.email })} onClose={close}
          onConfirm={async () => { await organisation.updateUser(open.user.id, { status: "disabled" }); await list.reload(); }} />
      )}
    </>
  );
}
