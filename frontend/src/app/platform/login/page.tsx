"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { TextField } from "@/components/Field";
import { MfaSetup } from "@/components/MfaSetup";
import { MfaVerify } from "@/components/MfaVerify";
import { Problem } from "@/components/Problem";
import { ApiError, platform } from "@/lib/api";
import { useI18n, type Key } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";
import type { PlatformLoginResult } from "@/types/api";

export default function PlatformLoginPage() {
  const { t } = useI18n();
  const router = useRouter();
  const params = useSearchParams();
  const { busy, error, setError, run } = useAction();
  const [values, setValues] = useState({ email: "", password: "" });
  const [result, setResult] = useState<PlatformLoginResult | null>(null);
  const enter = () => router.replace("/platform");
  const step = (request: () => Promise<PlatformLoginResult>, failure: Key) => run(async () => {
    try {
      const next = await request();
      if (next.status === "ok") enter(); else setResult(next);
    } catch (e) {
      if (!(e instanceof ApiError && [400, 401].includes(e.status))) throw e;
      setError(t(failure));
    }
  });

  if (result?.status === "mfa_setup_required") return <MfaSetup challenge={result.challenge} start={platform.startMfa} finish={platform.finishMfa} onDone={enter} />;
  if (result?.status === "mfa_required") return <MfaVerify busy={busy} error={error} onSubmit={(code) => step(() => platform.verifyMfa(result.challenge, code), "mfa.failed")} />;
  const submit = (e: FormEvent) => { e.preventDefault(); void step(() => platform.login(values.email, values.password), "login.failed"); };
  return (
    <form onSubmit={submit} className="space-y-4">
      <h1 className="text-xl">{t("login.platformTitle")}</h1>
      {params.has("ended") && !error && <Problem kind="session" error={t("error.401")} />}
      <Problem error={error} kind={typeof error === "string" ? "session" : undefined} />
      <TextField label={t("login.email")} type="email" autoComplete="username" required value={values.email} onChange={(e) => setValues({ ...values, email: e.target.value })} />
      <TextField label={t("login.password")} type="password" autoComplete="current-password" required value={values.password} onChange={(e) => setValues({ ...values, password: e.target.value })} />
      <button className="btn btn-primary w-full" aria-busy={busy} disabled={busy}>{t("login.submit")}</button>
    </form>
  );
}
