"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { TextField } from "@/components/Field";
import { LoginSteps } from "@/components/LoginSteps";
import { Notice } from "@/components/Notice";
import { ApiError, auth } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";
import type { LoginResult } from "@/types/api";

export default function LoginPage() {
  const { t } = useI18n();
  const { busy, error, setError, run } = useAction();
  const [values, setValues] = useState({ email: "", password: "" });
  const [result, setResult] = useState<LoginResult | null>(null);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      try { setResult(await auth.login(values)); } catch (failure) {
        if (!(failure instanceof ApiError && failure.status === 401)) throw failure;
        setError(t("login.failed"));
      }
    });
  };
  return (
    <LoginSteps result={result} onResult={setResult} choose={(tenant_id) => auth.login({ ...values, tenant_id })}>
      <form onSubmit={submit} className="space-y-4">
        <h1 className="text-xl">{t("login.title")}</h1>
        <Notice kind="error">{error}</Notice>
        <TextField label={t("login.email")} type="email" autoComplete="username" required value={values.email} onChange={(e) => setValues({ ...values, email: e.target.value })} />
        <TextField label={t("login.password")} type="password" autoComplete="current-password" required value={values.password} onChange={(e) => setValues({ ...values, password: e.target.value })} />
        <button className="btn btn-primary w-full" disabled={busy}>{t("login.submit")}</button>
      </form>
      <Link href="/forgot-password" className="block text-sm">{t("login.forgot")}</Link>
      <div className="border-t border-slate-200 pt-4">
        <a href={auth.googleStartUrl} className="btn w-full no-underline hover:no-underline">{t("login.google")}</a>
        <p className="mt-1 text-xs text-slate-600">{t("login.googleHelp")}</p>
      </div>
    </LoginSteps>
  );
}
