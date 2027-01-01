import { describe, expect, it } from "vitest";
import en from "@/locales/en.json";
import hi from "@/locales/hi.json";
import ta from "@/locales/ta.json";

const slots = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort();
// Product names and symbols stay the same in every language.
const SAME = ["app.name", "common.dash", "language.en", "language.hi", "language.ta"];

describe.each([["hi", hi, /[\u0900-\u097F]/], ["ta", ta, /[\u0B80-\u0BFF]/]] as const)("%s.json", (_name, file, script) => {
  const texts: Record<string, string> = file;
  it("has exactly the keys of en.json", () => expect(Object.keys(texts).sort()).toEqual(Object.keys(en).sort()));
  it("keeps every placeholder", () => Object.entries(en).forEach(([key, text]) => expect(slots(texts[key] ?? ""), key).toEqual(slots(text))));
  it("is translated", () => {
    const missing = Object.keys(en).filter((key) => !SAME.includes(key) && !script.test(texts[key] ?? ""));
    expect(missing).toEqual([]);
  });
});
