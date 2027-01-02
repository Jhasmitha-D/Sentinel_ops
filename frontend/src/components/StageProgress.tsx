"use client";

import { useEffect, useState } from "react";
import { Icon } from "@/components/Icon";
import { useI18n } from "@/lib/i18n";
import type { Stage } from "@/types/api";

const STAGES: Stage[] = ["checking", "searching", "writing", "reviewing"];
const SLOW_MS = 15_000;

/** Shows which of the four steps an answer is in, and says so when it takes long. */
export function StageProgress({ stage }: { stage: Stage }) {
  const { t } = useI18n();
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), SLOW_MS);
    return () => clearTimeout(timer);
  }, []);
  const at = STAGES.indexOf(stage);
  return (
    <div className="space-y-2">
      <ol aria-hidden="true" className="flex gap-1">{STAGES.map((s, i) => <li key={s} className={`h-1.5 flex-1 rounded-full ${i < at ? "bg-main" : i === at ? "bg-accent motion-safe:animate-pulse" : "bg-soft"}`} />)}</ol>
      <p className="flex items-center gap-2 font-medium"><i className="spinner text-main" />{t(`stage.${stage}`)}…</p>
      {slow && <p className="flex items-center gap-2 text-muted"><Icon name="clock" />{t("workspace.slow")}</p>}
    </div>
  );
}
