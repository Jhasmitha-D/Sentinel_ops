"use client";

import { Icon } from "@/components/Icon";
import { useI18n } from "@/lib/i18n";
import type { Language } from "@/types/api";

export function LanguageSelect({ languages, onChange }: { languages: Language[]; onChange?: (language: Language) => void }) {
  const { t, language, setLanguage } = useI18n();
  return (
    <div className="flex items-center gap-2">
      <Icon name="globe" />
      <select
        aria-label={t("common.language")} className="input text-dark" value={language}
        onChange={(e) => { const next = e.target.value as Language; setLanguage(next); onChange?.(next); }}
      >
        {languages.map((code) => <option key={code} value={code} lang={code}>{t(`language.${code}`)}</option>)}
      </select>
    </div>
  );
}
