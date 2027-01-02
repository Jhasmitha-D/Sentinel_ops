import Link from "next/link";
import type { ReactNode } from "react";
import { Icon, type IconName } from "@/components/Icon";

interface Props { icon: IconName; label: string; value: ReactNode; href?: string; alert?: boolean; children?: ReactNode }

/** One large number with its name. An alert tile stands out, because it needs someone to act. */
export function StatTile({ icon, label, value, href, alert, children }: Props) {
  const body = (
    <>
      <span className={`grid size-10 shrink-0 place-items-center rounded-lg ${alert ? "bg-accent text-dark" : "bg-soft text-main"}`}><Icon name={icon} className="size-5" /></span>
      <span className="min-w-0 flex-1"><span className="block text-2xl leading-tight font-bold">{value}</span><span className="block text-xs text-muted">{label}</span>{children}</span>
    </>
  );
  const look = `card flex items-center gap-3 p-3 ${alert ? "border-accent" : ""}`;
  return href ? <Link href={href} className={`${look} font-normal text-dark no-underline hover:border-main hover:no-underline`}>{body}</Link> : <div className={look}>{body}</div>;
}
