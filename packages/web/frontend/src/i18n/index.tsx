import { createContext, useContext, type ReactNode } from "react";
import type { Language } from "@/lib/api";
import { en, type MessageKey, type Messages } from "./en";
import { zh } from "./zh";

export type { MessageKey } from "./en";
export type Params = Record<string, string | number>;
const catalogs: Record<Language, Messages> = { en, zh };

/** Between Chinese characters and a name in Latin letters, or a number, stands a space. */
const gap = (...sides: (string | undefined)[]) =>
  sides.some((one) => /\p{Script=Han}/u.test(one ?? "")) && sides.some((one) => /[A-Za-z0-9]/.test(one ?? "")) ? " " : "";
export function translate(language: Language, key: MessageKey, params: Params = {}): string {
  const text = catalogs[language][key];
  return text.replace(/\{(\w+)\}/g, (whole, name: string, at: number) => {
    if (!(name in params)) return whole;
    const value = String(params[name]);
    return gap(text[at - 1], value[0]) + value + gap(value.at(-1), text[at + whole.length]);
  });
}

export function browserLanguage(): Language {
  const first = navigator.languages?.[0] ?? navigator.language ?? "en";
  return first.toLowerCase().startsWith("zh") ? "zh" : "en";
}

export const localeOf = (language: Language) => (language === "zh" ? "zh-CN" : "en");

/** A key built from a server code, or the fallback when this version has no text for that code. */
export function keyOr(candidate: string, fallback: MessageKey): MessageKey {
  return Object.hasOwn(en, candidate) ? (candidate as MessageKey) : fallback;
}

const LanguageContext = createContext<Language>("en");

export function LanguageProvider({ language, children }: { language: Language; children: ReactNode }) {
  return <LanguageContext.Provider value={language}>{children}</LanguageContext.Provider>;
}

export function useI18n() {
  const language = useContext(LanguageContext);
  return {
    language,
    locale: localeOf(language),
    t: (key: MessageKey, params?: Params) => translate(language, key, params),
  };
}
