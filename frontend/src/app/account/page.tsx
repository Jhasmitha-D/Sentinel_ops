"use client";

import { PageHeader } from "@/components/PageHeader";
import { useState } from "react";
import { Icon, type IconName } from "@/components/Icon";
import { Notice } from "@/components/Notice";
import { MfaSetup } from "@/components/MfaSetup";
import { auth } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useSession } from "@/lib/session";

export default function AccountPage() {
  const { t } = useI18n();
  const { me, setMe } = useSession();
  const [setup, setSetup] = useState(false);
  const rows: [IconName, string, string][] = [
    ["mail", t("login.email"), me.email],
    ["building", t("account.organisation"), me.tenant_name],
    ["user", t("account.role"), t(`role.${me.role}`)],
    ["tag", t("account.departments"), me.all_departments ? t("account.allDepartments") : me.departments.map((d) => d.name).join(", ") || t("common.dash")],
  ];
  const done = () => { setSetup(false); setMe({ ...me, mfa_enabled: true }); };
  return (
    <>
      <PageHeader icon="user" title={t("account.title")} />
      <dl className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
        {rows.map(([icon, name, value]) => <div key={name} className="card flex items-center gap-3 p-3"><Icon name={icon} className="size-5 text-main" /><div className="min-w-0"><dt className="text-xs text-muted">{name}</dt><dd className="font-semibold wrap-anywhere">{value}</dd></div></div>)}
      </dl>
      <section className="card space-y-3">
        {setup ? <MfaSetup start={auth.startMfa} finish={auth.finishMfa} onDone={done} /> : (
          <>
            <h2 className="flex items-center gap-2"><Icon name="lock" className="size-5 text-main" />{t("account.mfa")}</h2>
            <Notice kind={me.mfa_enabled ? "success" : "warning"}>{t(me.mfa_enabled ? "account.mfaOn" : "account.mfaOff")}</Notice>
            {!me.mfa_enabled && <button type="button" className="btn btn-primary" onClick={() => setSetup(true)}>{t("account.mfaSetUp")}</button>}
          </>
        )}
      </section>
    </>
  );
}
