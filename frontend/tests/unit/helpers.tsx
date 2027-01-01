import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { useState } from "react";
import { auth } from "@/lib/api";
import { I18nProvider } from "@/lib/i18n";
import { SessionProvider } from "@/lib/session";
import type { Me } from "@/types/api";
import { MFA_CODE, PASSWORD } from "../mock/data";

export async function signIn(name: string, tenant_id?: string): Promise<Me> {
  const result = await auth.login({ email: `${name}@demo.test`, password: PASSWORD, tenant_id });
  if (result.status === "mfa_required") await auth.verifyMfa(result.challenge, MFA_CODE);
  return auth.me();
}

function WithSession({ initial, children }: { initial: Me; children: ReactNode }) {
  const [me, setMe] = useState(initial);
  return <SessionProvider value={{ me, setMe }}>{children}</SessionProvider>;
}

export function show(page: ReactNode, me?: Me) {
  render(<I18nProvider>{me ? <WithSession initial={me}>{page}</WithSession> : page}</I18nProvider>);
  return userEvent.setup();
}
export const button = (name: string | RegExp) => screen.findByRole("button", { name });
