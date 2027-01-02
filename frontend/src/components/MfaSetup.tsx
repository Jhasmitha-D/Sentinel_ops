"use client";

import { QRCodeSVG } from "qrcode.react";
import { useEffect, useState, type FormEvent } from "react";
import { TextField } from "@/components/Field";
import { Problem } from "@/components/Problem";
import { useI18n } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";
import type { MfaSetupDone, MfaSetupStart } from "@/types/api";

interface Props {
  challenge?: string;
  start: (challenge?: string) => Promise<MfaSetupStart>;
  finish: (code: string, challenge?: string) => Promise<MfaSetupDone>;
  onDone: () => void;
}

export function MfaSetup({ challenge, start, finish, onDone }: Props) {
  const { t } = useI18n();
  const { busy, error, run } = useAction();
  const [setup, setSetup] = useState<MfaSetupStart | null>(null);
  const [codes, setCodes] = useState<string[]>([]);
  const [code, setCode] = useState("");
  useEffect(() => {
     
    void run(async () => setSetup(await start(challenge)));
  }, [run, start, challenge]);

  if (codes.length) {
    return (
      <div className="space-y-4">
        <h1 className="text-xl">{t("mfa.codesTitle")}</h1>
        <p className="text-sm">{t("mfa.codesHelp")}</p>
        <ul className="grid grid-cols-2 gap-2 rounded-md bg-soft p-3 font-mono text-sm">{codes.map((c) => <li key={c}>{c}</li>)}</ul>
        <button type="button" className="btn btn-primary" onClick={onDone}>{t("mfa.codesSaved")}</button>
      </div>
    );
  }
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => setCodes((await finish(code.trim(), challenge)).recovery_codes));
  };
  return (
    <form onSubmit={submit} className="space-y-4">
      <h1 className="text-xl">{t("mfa.setupTitle")}</h1>
      <p className="text-sm">{t("mfa.setupHelp")}</p>
      {setup && (
        <>
          <QRCodeSVG value={setup.otpauth_uri} size={176} marginSize={2} title={t("mfa.qr")} />
          <p className="text-sm">{t("mfa.secret")} <code className="break-all">{setup.secret}</code></p>
        </>
      )}
      <Problem error={error} />
      <TextField label={t("mfa.code")} value={code} onChange={(e) => setCode(e.target.value)} inputMode="numeric" autoComplete="one-time-code" required />
      <button className="btn btn-primary" aria-busy={busy} disabled={busy || !setup}>{t("common.continue")}</button>
    </form>
  );
}
