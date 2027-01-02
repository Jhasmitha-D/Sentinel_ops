"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { MfaSetup } from "@/components/MfaSetup";
import { MfaVerify } from "@/components/MfaVerify";
import { Problem } from "@/components/Problem";
import { ApiError, auth } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";
import type { LoginResult } from "@/types/api";

interface Props {
  result: LoginResult | null;
  onResult: (result: LoginResult) => void;
  /** How to send the chosen organisation; password sign-in repeats the login request with it. */
  choose: (tenantId: string, challenge: string) => Promise<LoginResult>;
  children: ReactNode;
}

/** The steps after identity is proven: organisation choice, then the code. Shows children before that. */
export function LoginSteps({ result, onResult, choose, children }: Props) {
  const { t } = useI18n();
  const router = useRouter();
  const { busy, error, setError, run } = useAction();
  const [finished, setFinished] = useState(false);
  const enter = () => { setFinished(true); router.replace("/dashboard"); };
  const next = (r: LoginResult) => { if (r.status === "ok") enter(); else onResult(r); };
  const signedIn = result?.status === "ok";
  useEffect(() => { if (signedIn) router.replace("/dashboard"); }, [signedIn, router]);

  if (finished || signedIn) return <p role="status" className="flex items-center gap-2"><i className="spinner" />{t("common.loading")}</p>;
  if (result?.status === "choose_organisation") {
    return (
      <div className="space-y-4">
        <h1 className="text-xl">{t("login.choose")}</h1>
        <p className="text-sm">{t("login.chooseHelp")}</p>
        <Problem error={error} />
        {result.organisations.map((o) => (
          <button key={o.tenant_id} type="button" className="btn w-full" disabled={busy} onClick={() => run(async () => next(await choose(o.tenant_id, result.challenge)))}>{o.name}</button>
        ))}
      </div>
    );
  }
  if (result?.status === "mfa_required") {
    const verify = async (code: string) => {
      try { next(await auth.verifyMfa(result.challenge, code)); } catch (e) {
        if (!(e instanceof ApiError && [400, 401].includes(e.status))) throw e;
        setError(t("mfa.failed"));
      }
    };
    return <MfaVerify busy={busy} error={error} onSubmit={(code) => run(() => verify(code))} />;
  }
  if (result?.status === "mfa_setup_required") return <MfaSetup challenge={result.challenge} start={auth.startMfa} finish={auth.finishMfa} onDone={enter} />;
  return children;
}
