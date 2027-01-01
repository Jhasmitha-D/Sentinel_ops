"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { ExportPanel } from "@/components/ExportPanel";
import { LanguageSelect } from "@/components/LanguageSelect";
import { Notice } from "@/components/Notice";
import { auth, platform, setSignedOutHandler } from "@/lib/api";
import { clearTurns } from "@/lib/browserTurns";
import { errorText } from "@/lib/errors";
import { LANGUAGES, useI18n, type Key } from "@/lib/i18n";
import { isAnalyst, isWideAdmin, SessionProvider } from "@/lib/session";
import type { Language, Me } from "@/types/api";

const PUBLIC = ["/login", "/accept-invite", "/forgot-password", "/reset-password", "/google-callback", "/platform/login"];
const MENU: { href: string; key: Key; show: (me: Me) => boolean }[] = [
  { href: "/workspace", key: "menu.workspace", show: () => true },
  { href: "/documents", key: "menu.documents", show: () => true },
  { href: "/incidents", key: "menu.incidents", show: isAnalyst },
  { href: "/security", key: "menu.audit", show: isAnalyst },
  { href: "/organisation", key: "menu.organisation", show: isWideAdmin },
  { href: "/account", key: "menu.account", show: () => true },
];
const PLATFORM_MENU: { href: string; key: Key }[] = [
  { href: "/platform", key: "menu.organisations" },
  { href: "/platform/usage", key: "menu.usage" },
  { href: "/platform/access-requests", key: "menu.accessRequests" },
];

/** Chooses the frame for the page: sign-in pages, platform admin pages or organisation pages. */
export function AppShell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  useEffect(() => {
    setSignedOutHandler((area) => {
      if (area === "organisation") clearTurns();
      router.replace(area === "platform" ? "/platform/login" : "/login");
    });
  }, [router]);
  if (PUBLIC.includes(path)) return <PublicFrame>{children}</PublicFrame>;
  return path.startsWith("/platform") ? <PlatformFrame>{children}</PlatformFrame> : <OrganisationFrame>{children}</OrganisationFrame>;
}

function PublicFrame({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  return (
    <div className="mx-auto flex min-h-screen max-w-md flex-col px-4 py-10">
      <header className="mb-6 flex items-center justify-between gap-4">
        <span className="font-semibold">{t("app.name")}</span>
        <LanguageSelect languages={LANGUAGES} />
      </header>
      <main className="card space-y-4">{children}</main>
    </div>
  );
}

function OrganisationFrame({ children }: { children: ReactNode }) {
  const { setLanguage } = useI18n();
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<unknown>(null);
  const load = useCallback(() => auth.me().then((user) => {
    setMe(user); setError(null); setLanguage(user.language);
  }, setError), [setLanguage]);
  useEffect(() => { void load(); }, [load]);
  const session = useMemo(() => me && { me, setMe }, [me]);

  if (!session) return <Waiting error={error} retry={load} />;
  const leaving = session.me.tenant_status === "offboarded";
  const signOut = async () => {
    await auth.logout().catch(() => {});
    clearTurns();
    router.replace("/login");
  };
  const saveLanguage = (language: Language) => { auth.setLanguage(language).then(setMe, () => {}); };
  return (
    <SessionProvider value={session}>
      <Frame
        title={session.me.tenant_name} user={session.me.email} onSignOut={signOut}
        menu={leaving ? [] : MENU.filter((item) => item.show(session.me))}
        language={<LanguageSelect languages={session.me.languages} onChange={saveLanguage} />}
      >
        {leaving ? <Leaving me={session.me} /> : children}
      </Frame>
    </SessionProvider>
  );
}

function Leaving({ me }: { me: Me }) {
  const { t } = useI18n();
  return isWideAdmin(me) ? <ExportPanel intro={t("export.leaving")} /> : <Notice kind="warning">{t("export.leavingOther")}</Notice>;
}

function PlatformFrame({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [error, setError] = useState<unknown>(null);
  const load = useCallback(() => platform.me().then((admin) => { setEmail(admin.email); setError(null); }, setError), []);
  useEffect(() => { void load(); }, [load]);
  if (!email) return <Waiting error={error} retry={load} />;
  const signOut = async () => {
    await platform.logout().catch(() => {});
    router.replace("/platform/login");
  };
  return <Frame title={t("app.platform")} user={email} onSignOut={signOut} menu={PLATFORM_MENU} language={<LanguageSelect languages={LANGUAGES} />}>{children}</Frame>;
}

function Waiting({ error, retry }: { error: unknown; retry: () => void }) {
  const { t } = useI18n();
  return (
    <main className="mx-auto max-w-md space-y-3 p-10 text-sm">
      {error ? <><Notice kind="error">{errorText(error, t)}</Notice><button type="button" className="btn" onClick={retry}>{t("common.retry")}</button></> : t("common.loading")}
    </main>
  );
}

interface FrameProps { title: string; user: string; menu: { href: string; key: Key }[]; language: ReactNode; onSignOut: () => void; children: ReactNode }

function Frame({ title, user, menu, language, onSignOut, children }: FrameProps) {
  const { t } = useI18n();
  const path = usePathname();
  // The longest matching address wins, so /platform/usage does not also mark /platform.
  const current = menu.filter((m) => path === m.href || path.startsWith(`${m.href}/`)).sort((a, b) => b.href.length - a.href.length)[0]?.href;
  return (
    <>
      <a href="#content" className="sr-only focus:not-sr-only">{t("app.skip")}</a>
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
          <div className="text-sm leading-tight"><div className="font-semibold">{t("app.name")}</div><div className="text-slate-600">{title}</div></div>
          <nav aria-label={t("menu.label")} className="flex flex-1 flex-wrap gap-1">
            {menu.map((item) => (
              <Link
                key={item.href} href={item.href} aria-current={current === item.href ? "page" : undefined}
                className="rounded-md px-3 py-2 text-sm text-slate-700 no-underline hover:bg-slate-100 hover:no-underline aria-[current=page]:bg-slate-200 aria-[current=page]:font-medium aria-[current=page]:text-slate-900"
              >{t(item.key)}</Link>
            ))}
          </nav>
          <div className="flex items-center gap-2">
            {language}
            <button type="button" className="btn" title={user} onClick={onSignOut}>{t("menu.signOut")}</button>
          </div>
        </div>
      </header>
      <main id="content" className="mx-auto max-w-6xl space-y-5 px-4 py-6">{children}</main>
    </>
  );
}
