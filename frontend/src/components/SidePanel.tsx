"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Icon, type IconName } from "@/components/Icon";
import { useI18n, type Key } from "@/lib/i18n";

export interface MenuItem { href: string; key: Key; icon: IconName }
interface Props { title: string; user: string; menu: MenuItem[]; status?: ReactNode; language: ReactNode; onSignOut: () => Promise<void>; children: ReactNode }

const STORAGE_KEY = "panel";

/** The frame of every signed-in page. Closed, the panel is a strip of icons on a computer and hidden on a phone. */
export function SidePanel({ title, user, menu, status, language, onSignOut, children }: Props) {
  const { t } = useI18n();
  const path = usePathname();
  // This part is drawn only in the browser, after the session is loaded.
  const [open, setOpen] = useState(() => localStorage.getItem(STORAGE_KEY) !== "closed");
  const [drawer, setDrawer] = useState(false); // The same panel on a phone, where it lies over the page.
  const [leaving, setLeaving] = useState(false);
  const opener = useRef<HTMLButtonElement>(null);
  const closer = useRef<HTMLButtonElement>(null);
  // The longest matching address wins, so /platform/usage does not also mark /platform.
  const current = menu.filter((m) => path === m.href || path.startsWith(`${m.href}/`)).sort((a, b) => b.href.length - a.href.length)[0]?.href;
  const toggle = () => { localStorage.setItem(STORAGE_KEY, open ? "closed" : "open"); setOpen(!open); };
  useEffect(() => {
    if (!drawer) return;
    const back = opener.current;
    closer.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setDrawer(false); };
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("keydown", onKey); back?.focus(); };
  }, [drawer]);
  const words = open ? "" : "md:sr-only"; // Closed, the words stay for screen readers.
  const item = `flex min-h-10 w-full cursor-pointer items-center gap-3 rounded-md px-2.5 py-1.5 text-left font-medium ${open ? "" : "md:justify-center"}`;
  const signOut = async () => { setLeaving(true); await onSignOut(); };

  return (
    <div className="md:flex">
      <a href="#content" className="sr-only focus:not-sr-only">{t("app.skip")}</a>
      <div className="sticky top-0 z-30 flex items-center gap-2 bg-dark px-3 py-1.5 text-surface md:hidden">
        <button ref={opener} type="button" aria-label={t("panel.open")} aria-expanded={drawer} className="cursor-pointer rounded-md p-2 hover:bg-main" onClick={() => setDrawer(true)}><Icon name="menu" className="size-5" /></button>
        <span className="truncate font-semibold">{title}</span>
      </div>
      {drawer && <div data-testid="backdrop" className="fixed inset-0 z-40 bg-dark/60 md:hidden" onClick={() => setDrawer(false)} />}
      <aside className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col gap-3 overflow-y-auto bg-dark p-3 text-surface transition-transform md:visible md:sticky md:top-0 md:h-dvh md:shrink-0 md:translate-x-0 ${open ? "md:w-56" : "md:w-16"} ${drawer ? "" : "invisible -translate-x-full"}`}>
        <div className="flex items-center gap-2">
          {/* First and always in the same spot, so it stays under the pointer when the panel opens or closes. */}
          <button type="button" aria-label={t(open ? "panel.close" : "panel.open")} title={t(open ? "panel.close" : "panel.open")} aria-expanded={open} className="hidden size-10 shrink-0 cursor-pointer self-start place-items-center rounded-md hover:bg-main md:grid" onClick={toggle}><Icon name="panel" className="size-5" /></button>
          <span className={`grid size-9 shrink-0 place-items-center rounded-lg bg-accent text-dark ${open ? "" : "md:hidden"}`}><Icon name="shield" className="size-5" /></span>
          <div className={`min-w-0 flex-1 leading-tight ${words}`}><div className="font-bold">{t("app.name")}</div><div className="truncate text-xs text-light">{title}</div></div>
          <button ref={closer} type="button" aria-label={t("panel.close")} className="cursor-pointer rounded-md p-2 hover:bg-main md:hidden" onClick={() => setDrawer(false)}><Icon name="close" className="size-5" /></button>
        </div>
        <nav aria-label={t("menu.label")} className="flex-1 space-y-1">
          {menu.map((m) => (
            <Link
              key={m.href} href={m.href} title={t(m.key)} aria-current={current === m.href ? "page" : undefined} onClick={() => setDrawer(false)}
              className={`${item} border-l-4 border-transparent text-surface no-underline hover:bg-main hover:no-underline aria-[current=page]:border-accent aria-[current=page]:bg-main`}
            ><Icon name={m.icon} className="size-5" /><span className={words}>{t(m.key)}</span></Link>
          ))}
        </nav>
        {status}
        <div className={open ? "" : "md:hidden"}>{language}</div>
        <div className="space-y-1 border-t border-main pt-2">
          <p className={`flex items-center gap-2 px-2.5 text-xs text-light ${open ? "" : "md:hidden"}`}><Icon name="user" /><span className="truncate" title={user}>{user}</span></p>
          <button type="button" title={t("menu.signOut")} disabled={leaving} aria-busy={leaving} className={`${item} text-surface hover:bg-danger`} onClick={signOut}>
            <span className="grid size-7 shrink-0 place-items-center rounded-md bg-danger">{leaving ? <i className="spinner" /> : <Icon name="signOut" />}</span><span className={words}>{t("menu.signOut")}</span>
          </button>
        </div>
      </aside>
      <main id="content" className="min-w-0 flex-1 space-y-4 p-3 md:p-4">{children}</main>
    </div>
  );
}
