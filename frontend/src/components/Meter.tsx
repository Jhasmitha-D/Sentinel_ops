"use client";

import { useI18n } from "@/lib/i18n";

const money = (value: number) => value.toFixed(2);

export function Meter({ label, used, limit }: { label: string; used: number; limit: number }) {
  const { t } = useI18n();
  const share = limit > 0 ? Math.min(100, (used / limit) * 100) : 100;
  const color = share >= 100 ? "bg-red-700" : share >= 80 ? "bg-amber-500" : "bg-blue-700";
  const text = t("usage.used", { used: money(used), limit: money(limit) });
  return (
    <div className="min-w-40 space-y-1 text-sm">
      <div role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(share)} aria-valuetext={text} className="h-2 overflow-hidden rounded-full bg-slate-200">
        <div className={`h-full ${color}`} style={{ width: `${share}%` }} />
      </div>
      <span>{text}</span>
    </div>
  );
}
