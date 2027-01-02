"use client";

import { useState, type FormEvent } from "react";
import { TextField } from "@/components/Field";
import { Problem } from "@/components/Problem";
import { useI18n } from "@/lib/i18n";

export function MfaVerify({ busy, error, onSubmit }: { busy: boolean; error: unknown; onSubmit: (code: string) => void }) {
  const { t } = useI18n();
  const [code, setCode] = useState("");
  const submit = (e: FormEvent) => { e.preventDefault(); onSubmit(code.trim()); };
  return (
    <form onSubmit={submit} className="space-y-4">
      <h1 className="text-xl">{t("mfa.title")}</h1>
      <p className="text-sm">{t("mfa.help")}</p>
      <Problem error={error} />
      <TextField label={t("mfa.code")} value={code} onChange={(e) => setCode(e.target.value)} autoComplete="one-time-code" autoFocus required />
      <button className="btn btn-primary" aria-busy={busy} disabled={busy}>{t("common.continue")}</button>
    </form>
  );
}
