"use client";

import { useState } from "react";
import { AiModeCard } from "@/components/AiModeCard";
import { Icon, type IconName } from "@/components/Icon";
import { Loading } from "@/components/Loading";
import { Notice } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { Problem } from "@/components/Problem";
import { SECTIONS, SettingsForm, type SectionId } from "@/components/SettingsForm";
import { auth, organisation } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/useLoad";
import type { SettingsPatch } from "@/types/api";

const ICONS: Record<SectionId, IconName> = { ai: "spark", general: "globe", signIn: "key", privacy: "lock", documents: "document", chat: "chat", spend: "money" };

export default function SettingsPage() {
  const { t } = useI18n();
  const { setMe } = useSession();
  const { data, setData, error, reload } = useLoad(() => organisation.settings(), []);
  const [shown, setShown] = useState<SectionId>("ai");
  if (error) return <Problem error={error} onRetry={() => void reload()} />;
  if (!data) return <Loading rows={6} />;
  const save = async (patch: SettingsPatch) => {
    setData(await organisation.saveSettings(patch));
    setMe(await auth.me()); // History, languages and AI state also affect the other pages.
  };
  return (
    <>
      <PageHeader icon="settings" title={t("org.settings")} />
      {data.ai_ready ? <Notice kind="success">{t("settings.ready")}</Notice> : (
        <Notice kind="warning">
          <strong>{t("settings.setupTitle")}</strong>
          <ul className="flex flex-wrap gap-2 pt-1">
            {data.missing_setup.map((step) => <li key={step}><button type="button" className="btn" onClick={() => setShown(step === "ai_mode" ? "ai" : "general")}><Icon name={step === "ai_mode" ? "spark" : "globe"} />{t(`settings.setup.${step}`)}</button></li>)}
          </ul>
        </Notice>
      )}
      <div className="grid items-start gap-3 lg:grid-cols-[13rem_1fr]">
        <nav aria-label={t("org.settings")} className="flex gap-1 overflow-x-auto lg:sticky lg:top-3 lg:flex-col">
          {SECTIONS.map((id) => (
            <button key={id} type="button" aria-current={id === shown || undefined} onClick={() => setShown(id)}
              className="flex shrink-0 cursor-pointer items-center gap-2 rounded-md border-l-4 border-transparent px-2.5 py-2 text-left hover:bg-soft aria-[current=true]:border-accent aria-[current=true]:bg-soft aria-[current=true]:font-semibold"><Icon name={ICONS[id]} className="size-4 text-main" />{t(`settings.${id}`)}</button>
          ))}
        </nav>
        <div className="min-w-0 space-y-3">
          <div hidden={shown !== "ai"}><AiModeCard settings={data} onSave={save} /></div>
          <SettingsForm settings={data} shown={shown} onShow={setShown} onSave={save} />
        </div>
      </div>
    </>
  );
}
