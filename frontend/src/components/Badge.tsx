import type { ReactNode } from "react";
import { Icon, type IconName } from "@/components/Icon";

type Tone = "ok" | "warn" | "danger" | "info" | "neutral";
const STYLES: Record<Tone, string> = {
  ok: "border-ok-line bg-ok-soft text-ok",
  warn: "border-warn-line bg-warn-soft text-warn",
  danger: "border-danger-line bg-danger-soft text-danger",
  info: "border-light bg-soft text-dark",
  neutral: "border-line bg-page text-muted",
};
const ICONS: Partial<Record<Tone, IconName>> = { ok: "check", warn: "clock", danger: "alert" };
const TONES: Record<string, Tone> = {
  ready: "ok", clean: "ok", active: "ok", approved: "ok", sent: "ok", ok: "ok",
  held: "warn", pending: "warn", open: "warn", invited: "warn", setup: "warn", suspended: "warn", low_cost: "warn", MEDIUM: "warn",
  failed: "danger", infected: "danger", blocked: "danger", HIGH: "danger", CRITICAL: "danger",
  queued: "info", processing: "info", acknowledged: "info",
};
const WORKING = ["queued", "processing"];

/** A status as colour, icon and words. The code from the server chooses the look. */
export function Badge({ code, children }: { code: string | null; children: ReactNode }) {
  const tone = TONES[code ?? ""] ?? "neutral";
  const icon = code === "MEDIUM" ? "alert" : ICONS[tone];
  return (
    <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-left text-xs font-medium ${STYLES[tone]}`}>
      {WORKING.includes(code ?? "") ? <i className="spinner size-3" /> : icon && <Icon name={icon} className="size-3" />}{children}
    </span>
  );
}
