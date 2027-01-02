"use client";

import { useId, useState, type ReactNode } from "react";
import { Icon, type IconName } from "@/components/Icon";
import { useI18n } from "@/lib/i18n";

/** The top of each page: an icon, what it is, and its one main action. Help opens from the i symbol. */
export function PageHeader({ icon, title, help, children }: { icon: IconName; title: ReactNode; help?: string; children?: ReactNode }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-main text-surface"><Icon name={icon} className="size-5" /></span>
          <h1 className="min-w-0 wrap-anywhere">{title}</h1>
          {help && <button type="button" aria-label={t("common.help")} title={t("common.help")} aria-expanded={open} aria-controls={id} className="cursor-pointer rounded-full p-1 text-main hover:bg-soft" onClick={() => setOpen(!open)}><Icon name="info" className="size-5" /></button>}
        </div>
        {children}
      </div>
      {help && <p id={id} hidden={!open} className="max-w-3xl text-muted">{help}</p>}
    </div>
  );
}
