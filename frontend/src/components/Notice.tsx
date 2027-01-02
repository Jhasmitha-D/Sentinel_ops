import type { ReactNode } from "react";
import { Icon, type IconName } from "@/components/Icon";

const STYLES: Record<"warning" | "success" | "info", { box: string; icon: IconName }> = {
  warning: { box: "border-warn-line bg-warn-soft text-warn", icon: "alert" },
  success: { box: "border-ok-line bg-ok-soft text-ok", icon: "check" },
  info: { box: "border-light bg-soft text-dark", icon: "info" },
};

/** News that is not an error. Errors use Problem. */
export function Notice({ kind = "info", children }: { kind?: keyof typeof STYLES; children: ReactNode }) {
  if (!children) return null;
  return (
    <div role="status" className={`flex items-start gap-2 rounded-md border px-3 py-2 ${STYLES[kind].box}`}>
      <Icon name={STYLES[kind].icon} className="mt-0.5 size-4" /><div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}
