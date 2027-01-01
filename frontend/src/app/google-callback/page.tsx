"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { LoginSteps } from "@/components/LoginSteps";
import { Notice } from "@/components/Notice";
import { auth } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { LoginResult } from "@/types/api";

export default function GoogleCallbackPage() {
  const { t } = useI18n();
  const params = useSearchParams();
  const sent = useRef(false); // Google's code works once, so never send it twice.
  const [result, setResult] = useState<LoginResult | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (sent.current) return;
    sent.current = true;
    auth.googleCallback(params.get("code") ?? "", params.get("state") ?? "").then(setResult, () => setFailed(true));
  }, [params]);
  return (
    <LoginSteps result={result} onResult={setResult} choose={(tenantId, challenge) => auth.selectOrganisation(challenge, tenantId)}>
      <h1 className="text-xl">{t("login.google")}</h1>
      {failed ? <><Notice kind="error">{t("login.googleFailed")}</Notice><Link href="/login" className="text-sm">{t("common.back")}</Link></> : <p className="text-sm">{t("common.loading")}</p>}
    </LoginSteps>
  );
}
