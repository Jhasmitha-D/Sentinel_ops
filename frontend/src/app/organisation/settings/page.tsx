"use client";

import { AiModeCard } from "@/components/AiModeCard";
import { Notice } from "@/components/Notice";
import { SettingsForm } from "@/components/SettingsForm";
import { auth, organisation } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/useLoad";
import type { SettingsPatch } from "@/types/api";

export default function SettingsPage() {
  const { t } = useI18n();
  const { setMe } = useSession();
  const { data, setData, error } = useLoad(() => organisation.settings(), []);
  if (error) return <Notice kind="error">{errorText(error, t)}</Notice>;
  if (!data) return <p className="text-sm">{t("common.loading")}</p>;
  const save = async (patch: SettingsPatch) => {
    setData(await organisation.saveSettings(patch));
    setMe(await auth.me()); // History, languages and AI state also affect the other pages.
  };
  return (
    <>
      <h1>{t("org.settings")}</h1>
      {data.ai_ready ? <Notice kind="success">{t("settings.ready")}</Notice> : (
        <Notice kind="warning">
          <strong>{t("settings.setupTitle")}</strong>
          <ul className="list-disc pl-5">{data.missing_setup.map((step) => <li key={step}>{t(`settings.setup.${step}`)}</li>)}</ul>
        </Notice>
      )}
      <AiModeCard settings={data} onSave={save} />
      <SettingsForm settings={data} onSave={save} />
    </>
  );
}
