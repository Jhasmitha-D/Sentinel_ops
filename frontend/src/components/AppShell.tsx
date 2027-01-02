"use client";

import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { ExportPanel } from "@/components/ExportPanel";
import { LanguageSelect } from "@/components/LanguageSelect";
import { Notice } from "@/components/Notice";
import { Icon } from "@/components/Icon";
import { Problem } from "@/components/Problem";
import { SidePanel, type MenuItem } from "@/components/SidePanel";
import { SystemStatus } from "@/components/SystemStatus";
import { auth, platform, setSignedOutHandler } from "@/lib/api";
import { clearTurns } from "@/lib/browserTurns";
import { LANGUAGES, useI18n } from "@/lib/i18n";
import { isAnalyst, isWideAdmin, SessionProvider } from "@/lib/session";
import { markSignedIn, wasSignedIn } from "@/lib/status";
import type { Language, Me } from "@/types/api";

const PUBLIC = ["/login", "/accept-invite", "/forgot-password", "/reset-password", "/google-callback", "/platform/login"];
const MENU: (MenuItem & { show: (me: Me) => boolean })[] = [
  { href: "/dashboard", key: "menu.dashboard", icon: "dashboard", show: () => true },
  { href: "/workspace", key: "menu.workspace", icon: "chat", show: () => true },
  { href: "/documents", key: "menu.documents", icon: "document", show: () => true },
  { href: "/incidents", key: "menu.incidents", icon: "alert", show: isAnalyst },
  { href: "/security", key: "menu.audit", icon: "list", show: isAnalyst },
  { href: "/organisation", key: "menu.organisation", icon: "building", show: isWideAdmin },
  { href: "/account", key: "menu.account", icon: "user", show: () => true },
];
const PLATFORM_MENU: MenuItem[] = [
  { href: "/platform", key: "menu.organisations", icon: "building" },
  { href: "/platform/usage", key: "menu.usage", icon: "money" },
  { href: "/platform/access-requests", key: "menu.accessRequests", icon: "key" },
];

/** Chooses the frame for the page: sign-in pages, platform admin pages or organisation pages. */
export function AppShell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  useEffect(() => {
    setSignedOutHandler((area) => {
      if (area === "organisation") clearTurns();
      const page = area === "platform" ? "/platform/login" : "/login";
      router.replace(wasSignedIn() ? `${page}?ended=1` : page); // Several requests can end here at once.
    });
  }, [router]);
  const Frame = PUBLIC.includes(path) ? PublicFrame : path.startsWith("/platform") ? PlatformFrame : OrganisationFrame;
  return <><SystemStatus /><Frame>{children}</Frame></>;
}

function PublicFrame({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-2">
      <div className="flex items-center gap-3 bg-dark p-4 text-surface lg:flex-col lg:items-start lg:justify-center lg:gap-6 lg:p-12">
        <span className="grid size-10 place-items-center rounded-xl bg-accent text-dark lg:size-16"><Icon name="shield" className="size-6 lg:size-9" /></span>
        <div><div className="text-lg font-bold lg:text-4xl">{t("app.name")}</div><p className="text-light lg:mt-2 lg:text-lg">{t("app.tagline")}</p></div>
        <ul className="hidden space-y-3 lg:block">
          {([["document", "app.point1"], ["lock", "app.point2"], ["alert", "app.point3"]] as const).map(([icon, key]) => <li key={key} className="flex items-center gap-3"><Icon name={icon} className="size-5 text-accent" />{t(key)}</li>)}
        </ul>
      </div>
      <div className="mx-auto flex w-full max-w-md flex-col justify-center gap-3 p-4">
        <div className="ml-auto text-muted"><LanguageSelect languages={LANGUAGES} /></div>
        <main className="card space-y-4">{children}</main>
      </div>
    </div>
  );
}

function OrganisationFrame({ children }: { children: ReactNode }) {
  const { setLanguage } = useI18n();
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<unknown>(null);
  const load = useCallback(() => auth.me().then((user) => {
    setMe(user); setError(null); setLanguage(user.language); markSignedIn(true);
  }, setError), [setLanguage]);
  useEffect(() => { void load(); }, [load]);
  const session = useMemo(() => me && { me, setMe }, [me]);

  if (!session) return <Waiting error={error} retry={load} />;
  const leaving = session.me.tenant_status === "offboarded";
  const signOut = async () => {
    await auth.logout().catch(() => {});
    markSignedIn(false);
    clearTurns();
    router.replace("/login");
  };
  const saveLanguage = (language: Language) => { auth.setLanguage(language).then(setMe, () => {}); };
  return (
    <SessionProvider value={session}>
      <SidePanel
        title={session.me.tenant_name} user={session.me.email} onSignOut={signOut}
        menu={leaving ? [] : MENU.filter((item) => item.show(session.me))}
        language={<LanguageSelect languages={session.me.languages} onChange={saveLanguage} />} status={leaving ? undefined : <AiStatus ready={session.me.ai_ready} />}
      >
        {leaving ? <Leaving me={session.me} /> : children}
      </SidePanel>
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
  const load = useCallback(() => platform.me().then((admin) => { setEmail(admin.email); setError(null); markSignedIn(true); }, setError), []);
  useEffect(() => { void load(); }, [load]);
  if (!email) return <Waiting error={error} retry={load} />;
  const signOut = async () => {
    await platform.logout().catch(() => {});
    markSignedIn(false);
    router.replace("/platform/login");
  };
  return <SidePanel title={t("app.platform")} user={email} onSignOut={signOut} menu={PLATFORM_MENU} language={<LanguageSelect languages={LANGUAGES} />}>{children}</SidePanel>;
}

function Waiting({ error, retry }: { error: unknown; retry: () => void }) {
  const { t } = useI18n();
  return (
    <main className="mx-auto grid min-h-dvh max-w-md content-center gap-3 p-4">
      {error ? <Problem error={error} onRetry={retry} /> : (
        <div role="status" className="flex flex-col items-center gap-3 text-muted"><Icon name="shield" className="size-10 text-main" /><span className="flex items-center gap-2"><i className="spinner" />{t("common.loading")}</span></div>
      )}
    </main>
  );
}

function AiStatus({ ready }: { ready: boolean }) {
  const { t } = useI18n();
  const text = t(ready ? "status.aiReady" : "status.aiOff");
  return <p title={text} className="flex items-center gap-2 px-2.5 text-xs"><span className={`size-2.5 shrink-0 rounded-full ${ready ? "bg-light" : "bg-accent"}`} /><Icon name="spark" /><span className="truncate">{text}</span></p>;
}
