"use client";

import { useState } from "react";
import { Dialog } from "@/components/Dialog";
import { CheckField } from "@/components/Field";
import { Notice } from "@/components/Notice";
import { Problem } from "@/components/Problem";
import { useI18n, type Key } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";
import type { OrgSettings, SettingsPatch } from "@/types/api";

type Mode = "paid" | "gemini" | "lm_studio";
const NAMES: Record<Mode, Key> = { paid: "settings.paid", gemini: "settings.gemini", lm_studio: "settings.lmStudio" };
const HELP: Record<Mode, Key> = { paid: "settings.paidHelp", gemini: "settings.geminiHelp", lm_studio: "settings.lmStudioHelp" };

/** The AI mode is never changed with the other settings, because it needs its own confirmation. */
export function AiModeCard({ settings, onSave }: { settings: OrgSettings; onSave: (patch: SettingsPatch) => Promise<unknown> }) {
  const { t } = useI18n();
  const { busy, error, run } = useAction();
  const current: Mode | null = settings.ai_mode === "free" ? settings.free_provider : settings.ai_mode;
  const [chosen, setChosen] = useState<Mode | null>(current);
  const [confirming, setConfirming] = useState(false);
  const [accepted, setAccepted] = useState(false);
  const modes: Mode[] = settings.lm_studio_available ? ["paid", "gemini", "lm_studio"] : ["paid", "gemini"];
  const save = async () => {
    const patch: SettingsPatch = { confirm_ai_mode: true, ...(chosen === "paid" ? { ai_mode: "paid" } : { ai_mode: "free", free_provider: chosen! }), ...(chosen === "gemini" && { accept_gemini_warning: true }) };
    if (await run(() => onSave(patch))) setConfirming(false);
  };
  return (
    <section className="card space-y-3">
      <h2>{t("settings.ai")}</h2>
      <p className="text-sm">{current ? t("settings.aiNow", { mode: t(NAMES[current]) }) : t("settings.aiNone")}</p>
      <fieldset className="space-y-2">
        <legend className="sr-only">{t("settings.ai")}</legend>
        {modes.map((m) => (
          <label key={m} className="flex items-start gap-2 text-sm">
            <input type="radio" name="ai-mode" className="mt-0.5 size-4 accent-main" checked={chosen === m} onChange={() => setChosen(m)} />
            <span><span className="font-medium">{t(NAMES[m])}</span><span className="block text-xs text-muted">{t(HELP[m])}</span></span>
          </label>
        ))}
      </fieldset>
      <button type="button" className="btn btn-primary" disabled={!chosen || chosen === current} onClick={() => { setAccepted(false); setConfirming(true); }}>{t("settings.aiChange")}</button>
      {confirming && chosen && (
        <Dialog title={t("settings.aiChange")} onClose={() => setConfirming(false)}>
          <p className="text-sm">{t("settings.aiConfirm", { mode: t(NAMES[chosen]) })}</p>
          {chosen === "gemini" && <><Notice kind="warning">{t("settings.geminiWarning")}</Notice><CheckField label={t("settings.geminiAccept")} checked={accepted} onChange={(e) => setAccepted(e.target.checked)} /></>}
          <Problem error={error} />
          <div className="flex justify-end gap-2">
            <button type="button" className="btn" onClick={() => setConfirming(false)}>{t("common.cancel")}</button>
            <button type="button" className="btn btn-primary" disabled={busy || (chosen === "gemini" && !accepted)} onClick={save}>{t("settings.aiChange")}</button>
          </div>
        </Dialog>
      )}
    </section>
  );
}
