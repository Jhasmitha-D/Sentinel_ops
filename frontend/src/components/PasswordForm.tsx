"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { TextField } from "@/components/Field";
import { Notice } from "@/components/Notice";
import { Problem } from "@/components/Problem";
import { ApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";

interface Props {
  title: string; help: string; label: string; submit: string; done: string;
  action: (token: string, password: string) => Promise<unknown>;
}

/** Sends a password with the single-use token from the emailed link. */
export function PasswordForm({ title, help, label, submit, done, action }: Props) {
  const { t } = useI18n();
  const token = useSearchParams().get("token") ?? "";
  const { busy, error, setError, run } = useAction();
  const [values, setValues] = useState({ password: "", repeat: "" });
  const [finished, setFinished] = useState(false);
  const [badLink, setBadLink] = useState(!token);

  const send = async (e: FormEvent) => {
    e.preventDefault();
    if (values.password !== values.repeat) { setError(t("password.mismatch")); return; }
    await run(async () => {
      try { await action(token, values.password); setFinished(true); } catch (failure) {
        if (!(failure instanceof ApiError && failure.status === 404)) throw failure;
        setBadLink(true);
      }
    });
  };
  const back = <Link href="/login" className="text-sm">{t("common.back")}</Link>;
  if (finished) return <div className="space-y-4"><h1 className="text-xl">{title}</h1><Notice kind="success">{done}</Notice>{back}</div>;
  if (badLink) return <div className="space-y-4"><h1 className="text-xl">{title}</h1><Problem error={t("link.invalid")} kind="missing" />{back}</div>;
  return (
    <form onSubmit={send} className="space-y-4">
      <h1 className="text-xl">{title}</h1>
      <p className="text-sm">{help}</p>
      <Problem error={error} />
      <TextField label={label} help={t("password.rule")} type="password" autoComplete="new-password" minLength={12} required value={values.password} onChange={(e) => setValues({ ...values, password: e.target.value })} />
      <TextField label={t("password.repeat")} type="password" autoComplete="new-password" required value={values.repeat} onChange={(e) => setValues({ ...values, repeat: e.target.value })} />
      <button className="btn btn-primary" aria-busy={busy} disabled={busy}>{submit}</button>
    </form>
  );
}
