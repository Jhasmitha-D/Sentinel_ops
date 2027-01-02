"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";
import { Icon } from "@/components/Icon";
import { useI18n } from "@/lib/i18n";

const GAP = 4;

/** The less common actions of one table row, behind one button. Escape or a click outside closes it. */
export function RowMenu({ name, children }: { name: string; children: ReactNode }) {
  const { t } = useI18n();
  const id = useId();
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const close = () => menu.current?.hidePopover?.();
  // The menu is above the page, not inside the table, so the table cannot cut it off.
  const place = () => {
    if (!button.current || !menu.current) return;
    const at = button.current.getBoundingClientRect();
    const { offsetHeight, offsetWidth, style } = menu.current;
    const below = at.bottom + GAP + offsetHeight <= window.innerHeight;
    style.top = `${Math.max(GAP, below ? at.bottom + GAP : at.top - GAP - offsetHeight)}px`;
    style.left = `${Math.max(GAP, at.right - offsetWidth)}px`;
  };
  useEffect(() => {
    window.addEventListener("scroll", close, true);
    window.addEventListener("resize", close);
    return () => { window.removeEventListener("scroll", close, true); window.removeEventListener("resize", close); };
  }, []);
  return (
    <>
      <button ref={button} type="button" className="btn px-2" aria-label={t("common.more", { name })} popoverTarget={id}><Icon name="more" /></button>
      <div ref={menu} id={id} popover="auto" onToggle={place} onClick={close} className="fixed inset-auto m-0 w-max max-w-72 rounded-lg border border-line bg-surface p-1 font-normal text-dark shadow-lg">{children}</div>
    </>
  );
}
