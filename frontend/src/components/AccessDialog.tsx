"use client";

import { useState, type FormEvent } from "react";
import { Dialog } from "@/components/Dialog";
import { SelectField, TextField } from "@/components/Field";
import { GrantsFields, NO_GRANTS } from "@/components/GrantsFields";
import { Problem } from "@/components/Problem";
import { useI18n } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";
import type { Grants, IdName, OrgUser, Role } from "@/types/api";

interface Props {
  /** The user to change, or null to invite a new one. */
  user: OrgUser | null;
  departments: IdName[];
  withRole?: boolean;
  onSave: (values: Grants & { email: string; role: Role }) => Promise<unknown>;
  onClose: () => void;
}

/** One form for an invitation and for changing role and grants. */
export function AccessDialog({ user, departments, withRole = true, onSave, onClose }: Props) {
  const { t } = useI18n();
  const { busy, error, run } = useAction();
  const [email, setEmail] = useState(user?.email ?? "");
  const [role, setRole] = useState<Role>(user?.role ?? "viewer");
  const [grants, setGrants] = useState<Grants>(user
    ? { all_departments: user.all_departments, department_ids: user.department_ids, primary_department_id: user.primary_department_id }
    : NO_GRANTS);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const clean = grants.all_departments ? { ...grants, department_ids: [] } : grants;
    if (await run(() => onSave({ ...clean, email: email.trim(), role }))) onClose();
  };
  return (
    <Dialog title={user ? t("users.accessTitle", { email: user.email }) : t("users.invite")} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        {!user && <TextField label={t("login.email")} type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />}
        {withRole && (
          <SelectField label={t("users.role")} value={role} onChange={(e) => setRole(e.target.value as Role)}>
            {(["viewer", "analyst", "admin"] as const).map((r) => <option key={r} value={r}>{t(`role.${r}`)}</option>)}
          </SelectField>
        )}
        <GrantsFields departments={departments} value={grants} onChange={setGrants} />
        <Problem error={error} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn btn-primary" aria-busy={busy} disabled={busy}>{t(user ? "common.save" : "users.invite")}</button>
        </div>
      </form>
    </Dialog>
  );
}
