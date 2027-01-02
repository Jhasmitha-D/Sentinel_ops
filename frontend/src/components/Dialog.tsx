"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";
import { Icon } from "@/components/Icon";
import { useI18n } from "@/lib/i18n";

/** A modal window. Mount it to open; Escape calls onClose. */
export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  const { t } = useI18n();
  useEffect(() => { ref.current?.showModal(); }, []);
  return (
    <dialog
      ref={ref} aria-labelledby={id} onCancel={(e) => { e.preventDefault(); onClose(); }}
      className="m-auto w-[calc(100%-1.5rem)] max-w-lg rounded-xl border border-line bg-surface p-4 text-dark backdrop:bg-dark/60"
    >
      <div className="mb-3 flex items-start justify-between gap-2">
        <h2 id={id} className="min-w-0 text-lg wrap-anywhere">{title}</h2>
        <button type="button" aria-label={t("common.close")} className="cursor-pointer rounded-md p-1 hover:bg-soft" onClick={onClose}><Icon name="close" className="size-5" /></button>
      </div>
      <div className="space-y-3">{children}</div>
    </dialog>
  );
}
