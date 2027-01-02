"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { TextField } from "@/components/Field";
import { Notice } from "@/components/Notice";
import { Problem } from "@/components/Problem";
import { auth } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";

export default function ForgotPasswordPage() {
  const { t } = useI18n();
  const { busy, error, run } = useAction();
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const submit = async (e: FormEvent) => { e.preventDefault(); if (await run(() => auth.forgot(email))) setSent(true); };
  return (
    <>
      <h1 className="text-xl">{t("forgot.title")}</h1>
      <Problem error={error} />
      {sent ? <Notice kind="success">{t("forgot.done")}</Notice> : (
        <form onSubmit={submit} className="space-y-4">
          <TextField label={t("login.email")} type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
          <button className="btn btn-primary" aria-busy={busy} disabled={busy}>{t("forgot.submit")}</button>
        </form>
      )}
      <Link href="/login" className="block text-sm">{t("common.back")}</Link>
    </>
  );
}
