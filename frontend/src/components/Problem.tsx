"use client";

import type { ReactNode } from "react";
import { Icon, type IconName } from "@/components/Icon";
import { errorText, problemKind, type ProblemKind } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";

/** One design for each kind of error, so a person can tell at a glance whose turn it is to act. */
const DESIGNS: Record<ProblemKind, { icon: IconName; box: string; badge: string }> = {
  network: { icon: "offline", box: "border-dark bg-dark text-surface", badge: "bg-accent text-dark" },
  session: { icon: "key", box: "border-main bg-soft", badge: "bg-main text-surface" },
  forbidden: { icon: "lock", box: "border-dashed border-edge bg-surface", badge: "bg-dark text-surface" },
  missing: { icon: "search", box: "border-dashed border-edge bg-page", badge: "bg-light text-dark" },
  conflict: { icon: "swap", box: "border-warn-line bg-surface", badge: "bg-accent text-dark" },
  limit: { icon: "clock", box: "border-warn-line bg-warn-soft", badge: "bg-accent text-dark" },
  input: { icon: "pencil", box: "border-danger-line bg-surface", badge: "bg-danger-soft text-danger" },
  file: { icon: "document", box: "border-danger-line bg-surface", badge: "bg-danger-soft text-danger" },
  blocked: { icon: "shield", box: "border-danger border-l-4 bg-danger-soft", badge: "bg-danger text-surface" },
  server: { icon: "wrench", box: "border-danger-line bg-danger-soft", badge: "bg-danger text-surface" },
};

interface Props { error: unknown; kind?: ProblemKind; title?: string; onRetry?: () => void; children?: ReactNode }

export function Problem({ error, kind = problemKind(error), title, onRetry, children }: Props) {
  const { t } = useI18n();
  if (!error) return null;
  const { icon, box, badge } = DESIGNS[kind];
  return (
    <div role="alert" data-problem={kind} className={`flex items-start gap-3 rounded-lg border p-3 ${box}`}>
      <span className={`grid size-8 shrink-0 place-items-center rounded-full ${badge}`}><Icon name={icon} /></span>
      <div className="min-w-0 flex-1 space-y-1">
        <strong className="block font-semibold">{title ?? t(`problem.${kind}`)}</strong>
        <p className="wrap-anywhere">{errorText(error, t)}</p>
        {children}
        {onRetry && <button type="button" className="btn mt-1" onClick={onRetry}><Icon name="refresh" />{t("common.retry")}</button>}
      </div>
    </div>
  );
}
