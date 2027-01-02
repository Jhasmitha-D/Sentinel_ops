"use client";

import { RowMenu } from "@/components/RowMenu";
import { PageHeader } from "@/components/PageHeader";
import { IconButton } from "@/components/IconButton";
import { Icon } from "@/components/Icon";
import { Badge } from "@/components/Badge";
import { useState } from "react";
import { AccessDialog } from "@/components/AccessDialog";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { Notice } from "@/components/Notice";
import { Problem } from "@/components/Problem";
import { PagedTable } from "@/components/PagedTable";
import { organisation } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import { notify } from "@/lib/status";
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
      <PageHeader icon="users" title={t("org.users")} help={t("grants.adminWide")}>
        <button type="button" className="btn btn-primary" disabled={!departments} onClick={() => setOpen({ kind: "invite" })}><Icon name="plus" />{t("users.invite")}</button>
      </PageHeader>
      <Notice kind="success">{message}</Notice>
      <Problem error={error} />
      <PagedTable
        list={list}
        headers={[t("login.email"), t("users.role"), t("users.access"), t("grants.primary"), t("common.status"), t("common.actions")]}
        row={(u) => (
          <tr key={u.id}>
            <td className="font-semibold">{u.email}</td>
            <td>{t(`role.${u.role}`)}</td>
            <td>{names(u)}</td>
            <td>{departments?.find((d) => d.id === u.primary_department_id)?.name ?? t("common.dash")}</td>
            <td><Badge code={u.status}>{t(`userStatus.${u.status}`)}</Badge></td>
            <td>
              {u.id === me.user_id ? <span className="text-muted">{t("users.self")}</span> : (
                <div className="flex gap-1">
                  <IconButton icon="pencil" label={t("users.changeAccess")} onClick={() => setOpen({ kind: "access", user: u })} />
                  <RowMenu name={u.email}>
                    {u.status === "active" && <button type="button" className="menu-item" disabled={busy} onClick={() => act(() => organisation.resetUser(u.id), t("users.resetSent", { email: u.email }))}><Icon name="mail" />{t("users.reset")}</button>}
                    {u.status === "disabled"
                      ? <button type="button" className="menu-item" disabled={busy} onClick={() => act(() => organisation.updateUser(u.id, { status: "active" }), t("toast.updated", { name: u.email }))}><Icon name="check" />{t("users.enable")}</button>
                      : <button type="button" className="menu-item text-danger" onClick={() => setOpen({ kind: "disable", user: u })}><Icon name="power" />{t("users.disable")}</button>}
                  </RowMenu>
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
            notify(t("toast.updated", { name: open.user.email }));
            await list.reload();
          }} />
      )}
      {open?.kind === "disable" && (
        <ConfirmDialog title={t("users.disable")} action={t("users.disable")} text={t("users.disableConfirm", { email: open.user.email })} onClose={close}
          onConfirm={async () => { await organisation.updateUser(open.user.id, { status: "disabled" }); notify(t("toast.updated", { name: open.user.email })); await list.reload(); }} />
      )}
    </>
  );
}
