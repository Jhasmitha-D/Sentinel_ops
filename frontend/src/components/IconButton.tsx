import type { ButtonHTMLAttributes } from "react";
import { Icon, type IconName } from "@/components/Icon";

/** A button that is only a symbol. Its words show on hover and are read by screen readers. */
export function IconButton({ icon, label, danger, ...props }: { icon: IconName; label: string; danger?: boolean } & ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type="button" aria-label={label} title={label} className={`btn px-2 ${danger ? "text-danger hover:bg-danger-soft" : ""}`} {...props}><Icon name={icon} /></button>;
}
