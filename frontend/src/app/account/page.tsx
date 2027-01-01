"use client";

import { useState } from "react";
import { MfaSetup } from "@/components/MfaSetup";
import { auth } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useSession } from "@/lib/session";

export default function AccountPage() {
  const { t } = useI18n();
  const { me, setMe } = useSession();
  const [setup, setSetup] = useState(false);
  const rows = [
    [t("login.email"), me.email],
    [t("account.organisation"), me.tenant_name],
    [t("account.role"), t(`role.${me.role}`)],
    [t("account.departments"), me.all_departments ? t("account.allDepartments") : me.departments.map((d) => d.name).join(", ") || t("common.dash")],
  ];
  const done = () => { setSetup(false); setMe({ ...me, mfa_enabled: true }); };
  return (
    <>
      <h1>{t("account.title")}</h1>
      <dl className="card grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
        {rows.map(([name, value]) => <div key={name} className="contents"><dt className="text-slate-600">{name}</dt><dd>{value}</dd></div>)}
      </dl>
      <section className="card max-w-md space-y-3">
        {setup ? <MfaSetup start={auth.startMfa} finish={auth.finishMfa} onDone={done} /> : (
          <>
            <h2>{t("account.mfa")}</h2>
            <p className="text-sm">{t(me.mfa_enabled ? "account.mfaOn" : "account.mfaOff")}</p>
            {!me.mfa_enabled && <button type="button" className="btn" onClick={() => setSetup(true)}>{t("account.mfaSetUp")}</button>}
          </>
        )}
      </section>
    </>
  );
}
