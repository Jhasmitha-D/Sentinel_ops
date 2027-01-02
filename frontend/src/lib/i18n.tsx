"use client";

import { useEffect, useSyncExternalStore, type ReactNode } from "react";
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

const listeners = new Set<() => void>();
const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
};
const savedLanguage = (): Language => {
  const saved = localStorage.getItem(STORAGE_KEY) as Language | null;
  return saved && LANGUAGES.includes(saved) ? saved : "en";
};
const setLanguage = (next: Language) => {
  localStorage.setItem(STORAGE_KEY, next);
  listeners.forEach((listener) => listener());
};

function build(language: Language): I18n {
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
}
const I18N: Record<Language, I18n> = { en: build("en"), hi: build("hi"), ta: build("ta") };

/** The server renders in English, so each component starts in English too and then takes the saved language. */
export const useI18n = () => I18N[useSyncExternalStore<Language>(subscribe, savedLanguage, () => "en")];

/** Tells the browser and screen readers which language the page is in. */
export function I18nProvider({ children }: { children: ReactNode }) {
  const { language } = useI18n();
  useEffect(() => { document.documentElement.lang = language; }, [language]);
  return children;
}
