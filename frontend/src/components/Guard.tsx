"use client";

import type { ReactNode } from "react";
import { Notice } from "@/components/Notice";
import { useI18n } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import type { Me } from "@/types/api";

/** Hides a page the role cannot use. The server refuses the data in any case. */
export function Guard({ allow, children }: { allow: (me: Me) => boolean; children: ReactNode }) {
  const { t } = useI18n();
  return allow(useSession().me) ? children : <Notice kind="error">{t("error.403")}</Notice>;
}
