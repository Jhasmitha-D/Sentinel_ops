"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";
import { Icon, type IconName } from "@/components/Icon";
import { useI18n } from "@/lib/i18n";

const GAP = 4;

interface Action { icon: IconName; label: string; danger?: boolean; disabled?: boolean; onClick: () => void }

/** One action inside a RowMenu. In a table too narrow for the words, it is a symbol and the words show on hover. */
export function RowAction({ icon, label, danger, ...props }: Action) {
  return <button type="button" title={label} className={`row-action ${danger ? "text-danger" : ""}`} {...props}><Icon name={icon} /><span>{label}</span></button>;
}

/** The actions of one table row. In a narrow table they are a menu behind one button, which Escape or a click outside closes.
 * With `many` actions, the words need a wider table. */
export function RowMenu({ name, many, children }: { name: string; many?: boolean; children: ReactNode }) {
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
      <button ref={button} type="button" className="btn px-2 @3xl:hidden" aria-label={t("common.more", { name })} popoverTarget={id}><Icon name="more" /></button>
      <div ref={menu} id={id} popover="auto" onToggle={place} onClick={close} className={`row-menu ${many ? "row-menu-many" : ""}`}>{children}</div>
    </>
  );
}
