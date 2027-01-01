"use client";

import { useI18n } from "@/lib/i18n";
import type { Language } from "@/types/api";

export function LanguageSelect({ languages, onChange }: { languages: Language[]; onChange?: (language: Language) => void }) {
  const { t, language, setLanguage } = useI18n();
  return (
    <select
      aria-label={t("common.language")} className="input w-auto" value={language}
      onChange={(e) => { const next = e.target.value as Language; setLanguage(next); onChange?.(next); }}
    >
      {languages.map((code) => <option key={code} value={code} lang={code}>{t(`language.${code}`)}</option>)}
    </select>
  );
}
