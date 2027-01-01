import type { ReactNode } from "react";

const STYLES = {
  error: "border-red-300 bg-red-50 text-red-900",
  warning: "border-amber-300 bg-amber-50 text-amber-950",
  success: "border-green-300 bg-green-50 text-green-900",
  info: "border-slate-300 bg-slate-100 text-slate-800",
};

export function Notice({ kind = "info", children }: { kind?: keyof typeof STYLES; children: ReactNode }) {
  if (!children) return null;
  return <div role={kind === "error" ? "alert" : "status"} className={`rounded-md border px-3 py-2 text-sm ${STYLES[kind]}`}>{children}</div>;
}
