"use client";

import { Problem } from "@/components/Problem";
import { useI18n } from "@/lib/i18n";

/** Shown in place of a page that stopped working. The side panel stays usable. */
export default function ErrorPage({ reset }: { reset: () => void }) {
  const { t } = useI18n();
  return <Problem kind="server" error={t("error.other")} onRetry={reset} />;
}
