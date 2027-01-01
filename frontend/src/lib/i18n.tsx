"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import en from "@/locales/en.json";
import hi from "@/locales/hi.json";
import ta from "@/locales/ta.json";
import type { Language } from "@/types/api";

export type Key = keyof typeof en;
export const TRANSLATIONS: Record<Language, Record<Key, string>> = { en, hi, ta };
export const LANGUAGES = Object.keys(TRANSLATIONS) as Language[];
const LOCALES: Record<Language, string> = { en: "en-IN", hi: "hi-IN", ta: "ta-IN" };
const STORAGE_KEY = "language";

interface I18n {
  language: Language;
  setLanguage: (language: Language) => void;
  t: (key: Key, values?: Record<string, string | number>) => string;
  /** Translates a code from the server, or shows the code itself if it is unknown. */
  label: (group: string, code: string | null | undefined) => string;
  date: (iso: string | null | undefined) => string;
}

const Context = createContext<I18n | null>(null);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [language, setState] = useState<Language>("en");
  const setLanguage = useCallback((next: Language) => {
    setState(next);
    localStorage.setItem(STORAGE_KEY, next);
  }, []);
  useEffect(() => {
    const saved = localStorage.getItem(STORAGE_KEY) as Language | null;
    // The server renders in English, so the saved choice can only be applied after that.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (saved && LANGUAGES.includes(saved)) setState(saved);
  }, []);
  useEffect(() => { document.documentElement.lang = language; }, [language]);

  const value = useMemo<I18n>(() => {
    const t: I18n["t"] = (key, values = {}) =>
      Object.entries(values).reduce((text, [name, v]) => text.replaceAll(`{${name}}`, String(v)), TRANSLATIONS[language][key]);
    return {
      language, setLanguage, t,
      label: (group, code) => {
        if (!code) return t("common.dash");
        const key = `${group}.${code}`;
        return key in en ? t(key as Key) : code;
      },
      date: (iso) => iso ? new Intl.DateTimeFormat(LOCALES[language], { dateStyle: "medium", timeStyle: "short" }).format(new Date(iso)) : t("common.dash"),
    };
  }, [language, setLanguage]);
  return <Context value={value}>{children}</Context>;
}

export function useI18n() {
  const value = useContext(Context);
  if (!value) throw new Error("useI18n needs I18nProvider");
  return value;
}
