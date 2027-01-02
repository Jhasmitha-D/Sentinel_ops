"use client";

import { Icon, type IconName } from "@/components/Icon";
import { useI18n } from "@/lib/i18n";

export function Empty({ icon = "list", text }: { icon?: IconName; text?: string }) {
  const { t } = useI18n();
  return <div className="flex flex-col items-center gap-2 rounded-lg border border-dashed border-line bg-surface p-6 text-center text-muted"><Icon name={icon} className="size-6" /><p>{text ?? t("common.empty")}</p></div>;
}
