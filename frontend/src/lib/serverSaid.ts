/**
 * The server's own English sentences (its refusals, and its transit notes) in Spanish, swapped where they are shown (the
 * owner, 2026-12-31). The words that travel stay English, since the app reads some of them ("too long", "at least 2"),
 * and so does a sentence with no Spanish: tests/test_spanish_errors.py keeps the catalog up with the server's.
 */
import { catalogOf, language, t } from "./i18n.ts";

/** Fewer fixed letters than this and a phrase with places could claim another's words ("{a} or {b}"). Our default. */
const FIXED_LETTERS = 8;

let read: { from: object; phrases: { english: string; places: string[]; match: RegExp }[] } | null = null;

/** The catalog's phrases with places, the most fixed words first. */
function phrasesOf(catalog: Readonly<Record<string, string>>) {
  if (read?.from === catalog) return read.phrases;
  const fixed = (english: string) => english.replace(/\{\w+\}|[^\p{L}]/gu, "").length;
  const phrases = Object.keys(catalog)
    .filter((english) => english.includes("{") && fixed(english) >= FIXED_LETTERS)
    .sort((a, b) => fixed(b) - fixed(a))
    .map((english) => {
      const parts = english.split(/\{(\w+)\}/);
      const match = parts.map((part, i) => (i % 2 ? "(.+?)" : part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))).join("");
      return { english, places: parts.filter((_, i) => i % 2), match: new RegExp(`^${match}$`, "s") };
    });
  read = { from: catalog, phrases };
  return phrases;
}

export function serverSaid(text: string): string {
  const catalog = language() === "es" ? catalogOf() : null;
  if (!catalog || !text) return text;
  if (Object.hasOwn(catalog, text)) return t(text);
  for (const { english, places, match } of phrasesOf(catalog)) {
    const found = match.exec(text);
    if (found) return t(english, Object.fromEntries(places.map((place, i) => [place, found[i + 1]])));
  }
  return text;
}
