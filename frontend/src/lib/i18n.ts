/**
 * The app's languages (the owner, 2026-10-27: "have this app compatible with multiple languages"; Spanish
 * first, the most spoken language after English in the DC area). English is the source: every phrase is
 * written in English in the code and passed through `t`, which looks it up in the language's catalog
 * (src/i18n/es.ts) and falls back to the English where a phrase has no translation yet. Street, trail
 * and place names and agency notices stay as they come; miles stay first. The route's own sentences
 * (description list, hazards, work-zone lines) come from the server already in the language: the
 * request carries `lang` (lib/api.ts routeRequestBody, the server's routemaker.lang).
 *
 * The language is read once, when the page loads: the rider's choice (Settings > Display > Language,
 * kept on this device like accessibility mode), else the device's own (startLanguage). Choosing another
 * reloads the page, so the many labels the code builds once at load (module constants) follow it too.
 */
import { browserStore, type KeyValueStore } from "./accessMode.ts";

/**
 * The languages (the owner, 2026-10-28: "These are all the languages supported in DC", the city's Language ID
 * poster): English and Spanish in the whole app; the rest in Go and Ride (the owner: "planning requires nuances
 * that can't be easily done by automatic translation"), Plan staying in English. Mandarin ("zh") is written in
 * Simplified characters, Cantonese ("yue") in Traditional. Tagalog, Gujarati, Polish, Nepali, Italian and Urdu since
 * 2026-12-31, for the wider map (the owner), in Go and Ride too. Every catalog but English is a Claude draft.
 */
export const LANGUAGES = [
  "en", "es", "am", "ar", "bn", "yue", "fa", "fr", "ht", "hi", "id", "ja", "ko", "zh", "ps", "pt", "ru", "th", "ti", "tr", "vi",
  "tl", "gu", "pl", "ne", "it", "ur",
] as const;
export type Language = (typeof LANGUAGES)[number];
/** The stored choice: "" is unset (the device's language). */
export type LanguageChoice = "" | Language;

export const LANGUAGE_KEY = "routemaker.language";

/** Each language in its own words, as a language picker names them. */
export const LANGUAGE_NAME: Record<Language, string> = {
  en: "English",
  es: "Español",
  am: "አማርኛ",
  ar: "العربية",
  bn: "বাংলা",
  yue: "廣東話",
  fa: "فارسی",
  fr: "Français",
  ht: "Kreyòl ayisyen",
  hi: "हिन्दी",
  id: "Bahasa Indonesia",
  ja: "日本語",
  ko: "한국어",
  zh: "中文（普通话）",
  ps: "پښتو",
  pt: "Português",
  ru: "Русский",
  th: "ไทย",
  ti: "ትግርኛ",
  tr: "Türkçe",
  vi: "Tiếng Việt",
  tl: "Tagalog (Filipino)",
  gu: "ગુજરાતી",
  pl: "Polski",
  ne: "नेपाली",
  it: "Italiano",
  ur: "اردو",
};

/** The languages written right to left: the page is mirrored for them (markPageLanguage). */
export const RIGHT_TO_LEFT: ReadonlySet<Language> = new Set<Language>(["ar", "fa", "ps", "ur"]);

/**
 * Each language's tag for the page, dates and numbers: the script named for Chinese, so the browser picks a
 * Simplified or a Traditional font.
 */
const LOCALE: Record<Language, string> = {
  en: "en-US", es: "es-US", am: "am-ET", ar: "ar", bn: "bn", yue: "yue-Hant-HK", fa: "fa-IR", fr: "fr", ht: "ht",
  hi: "hi-IN", id: "id-ID", ja: "ja-JP", ko: "ko-KR", zh: "zh-Hans-CN", ps: "ps-AF", pt: "pt-BR", ru: "ru-RU",
  th: "th-TH", ti: "ti-ER", tr: "tr-TR", vi: "vi-VN",
  tl: "fil-PH", gu: "gu-IN", pl: "pl-PL", ne: "ne-NP", it: "it-IT", ur: "ur-PK",
};

/**
 * The voice's language, and the other tags a phone may file its voice under (Cantonese is "yue-HK" on some, "zh-HK"
 * on others). Mandarin asks for any Mandarin voice (Taiwan's, Singapore's) before "zh" alone, which could match a
 * Hong Kong voice, Cantonese (backlog 2026-11-12, languages). US Spanish, so the voices made for the US are picked where a phone has several.
 */
const VOICE: Record<Language, readonly string[]> = {
  en: ["en-US"], es: ["es-US", "es-MX", "es"], am: ["am-ET", "am"], ar: ["ar-SA", "ar"], bn: ["bn-BD", "bn-IN", "bn"],
  yue: ["yue-HK", "zh-HK", "yue"], fa: ["fa-IR", "fa"], fr: ["fr-FR", "fr"], ht: ["ht-HT", "ht"], hi: ["hi-IN", "hi"],
  id: ["id-ID", "in-ID", "id"], ja: ["ja-JP", "ja"], ko: ["ko-KR", "ko"], zh: ["zh-CN", "cmn-CN", "zh-TW", "cmn-TW", "zh-SG", "zh"], ps: ["ps-AF", "ps"],
  pt: ["pt-BR", "pt"], ru: ["ru-RU", "ru"], th: ["th-TH", "th"], ti: ["ti-ER", "ti-ET", "ti"], tr: ["tr-TR", "tr"], vi: ["vi-VN", "vi"],
  tl: ["fil-PH", "tl-PH", "fil", "tl"], gu: ["gu-IN", "gu"], pl: ["pl-PL", "pl"], ne: ["ne-NP", "ne-IN", "ne"], it: ["it-IT", "it"], ur: ["ur-PK", "ur-IN", "ur"],
};

/**
 * The catalogs (src/i18n/<language>.ts), Spanish's too: each is fetched before the app starts (loadLanguage, main.tsx;
 * the Featured post page's post/main.ts), so a rider downloads only the one they read and an English reader none. The
 * service worker keeps each on first use (swCore.mjs LAZY_ASSET), and fetches it again across an update for a rider who used it.
 */
const LOADERS: Partial<Record<Language, () => Promise<Readonly<Record<string, string>>>>> = {
  es: () => import("../i18n/es.ts").then((m) => m.ES),
  am: () => import("../i18n/am.ts").then((m) => m.CATALOG),
  ar: () => import("../i18n/ar.ts").then((m) => m.CATALOG),
  bn: () => import("../i18n/bn.ts").then((m) => m.CATALOG),
  yue: () => import("../i18n/yue.ts").then((m) => m.CATALOG),
  fa: () => import("../i18n/fa.ts").then((m) => m.CATALOG),
  fr: () => import("../i18n/fr.ts").then((m) => m.CATALOG),
  ht: () => import("../i18n/ht.ts").then((m) => m.CATALOG),
  hi: () => import("../i18n/hi.ts").then((m) => m.CATALOG),
  id: () => import("../i18n/id.ts").then((m) => m.CATALOG),
  ja: () => import("../i18n/ja.ts").then((m) => m.CATALOG),
  ko: () => import("../i18n/ko.ts").then((m) => m.CATALOG),
  zh: () => import("../i18n/zh.ts").then((m) => m.CATALOG),
  ps: () => import("../i18n/ps.ts").then((m) => m.CATALOG),
  pt: () => import("../i18n/pt.ts").then((m) => m.CATALOG),
  ru: () => import("../i18n/ru.ts").then((m) => m.CATALOG),
  th: () => import("../i18n/th.ts").then((m) => m.CATALOG),
  ti: () => import("../i18n/ti.ts").then((m) => m.CATALOG),
  tr: () => import("../i18n/tr.ts").then((m) => m.CATALOG),
  vi: () => import("../i18n/vi.ts").then((m) => m.CATALOG),
  tl: () => import("../i18n/tl.ts").then((m) => m.CATALOG),
  gu: () => import("../i18n/gu.ts").then((m) => m.CATALOG),
  pl: () => import("../i18n/pl.ts").then((m) => m.CATALOG),
  ne: () => import("../i18n/ne.ts").then((m) => m.CATALOG),
  it: () => import("../i18n/it.ts").then((m) => m.CATALOG),
  ur: () => import("../i18n/ur.ts").then((m) => m.CATALOG),
};
const CATALOGS: Partial<Record<Language, Readonly<Record<string, string>>>> = {};

/**
 * The route's own sentences in each language (src/routemaker/lang_<code>.py, copied to src/i18n/server/ by
 * scripts/translation_sheet.py sync): the server words hazards, work zones and climbs in the rider's language, and
 * these read them back to English for the voice on a phone with no voice for it (englishOf). Fetched with the catalog.
 */
const SERVER_LOADERS: Partial<Record<Language, () => Promise<Readonly<Record<string, string>>>>> = {
  es: () => import("../i18n/server/es.ts").then((m) => m.SERVER),
  am: () => import("../i18n/server/am.ts").then((m) => m.SERVER),
  ar: () => import("../i18n/server/ar.ts").then((m) => m.SERVER),
  bn: () => import("../i18n/server/bn.ts").then((m) => m.SERVER),
  yue: () => import("../i18n/server/yue.ts").then((m) => m.SERVER),
  fa: () => import("../i18n/server/fa.ts").then((m) => m.SERVER),
  fr: () => import("../i18n/server/fr.ts").then((m) => m.SERVER),
  ht: () => import("../i18n/server/ht.ts").then((m) => m.SERVER),
  hi: () => import("../i18n/server/hi.ts").then((m) => m.SERVER),
  id: () => import("../i18n/server/id.ts").then((m) => m.SERVER),
  ja: () => import("../i18n/server/ja.ts").then((m) => m.SERVER),
  ko: () => import("../i18n/server/ko.ts").then((m) => m.SERVER),
  zh: () => import("../i18n/server/zh.ts").then((m) => m.SERVER),
  ps: () => import("../i18n/server/ps.ts").then((m) => m.SERVER),
  pt: () => import("../i18n/server/pt.ts").then((m) => m.SERVER),
  ru: () => import("../i18n/server/ru.ts").then((m) => m.SERVER),
  th: () => import("../i18n/server/th.ts").then((m) => m.SERVER),
  ti: () => import("../i18n/server/ti.ts").then((m) => m.SERVER),
  tr: () => import("../i18n/server/tr.ts").then((m) => m.SERVER),
  vi: () => import("../i18n/server/vi.ts").then((m) => m.SERVER),
  tl: () => import("../i18n/server/tl.ts").then((m) => m.SERVER),
  gu: () => import("../i18n/server/gu.ts").then((m) => m.SERVER),
  pl: () => import("../i18n/server/pl.ts").then((m) => m.SERVER),
  ne: () => import("../i18n/server/ne.ts").then((m) => m.SERVER),
  it: () => import("../i18n/server/it.ts").then((m) => m.SERVER),
  ur: () => import("../i18n/server/ur.ts").then((m) => m.SERVER),
};
const SERVER_CATALOGS: Partial<Record<Language, Readonly<Record<string, string>>>> = {};

function isLanguage(raw: unknown): raw is Language {
  return typeof raw === "string" && (LANGUAGES as readonly string[]).includes(raw);
}

export function readLanguageChoice(store: KeyValueStore | null = browserStore()): LanguageChoice {
  try {
    const raw = store?.getItem(LANGUAGE_KEY);
    return isLanguage(raw) ? raw : "";
  } catch {
    return "";
  }
}

export function writeLanguageChoice(choice: LanguageChoice, store: KeyValueStore | null = browserStore()): void {
  try {
    store?.setItem(LANGUAGE_KEY, choice);
  } catch {
    // Blocked site data: the choice holds for this visit only.
  }
}

/** A device's language tag as one of the app's: Cantonese by its Hong Kong or Macau Chinese, Dari as Farsi, Filipino as Tagalog. */
function fromTag(tag: string): Language | null {
  const parts = tag.toLowerCase().split(/[-_]/);
  const base = parts[0];
  if (base === "zh") return parts.includes("hk") || parts.includes("mo") ? "yue" : "zh";
  if (base === "cmn") return "zh";
  if (base === "prs" || base === "pes") return "fa";
  if (base === "in") return "id";
  if (base === "fil") return "tl";
  return isLanguage(base) ? base : null;
}

/** The device's language, where it is one the app has: the first of the browser's that is; else English. */
export function deviceLanguage(preferred: readonly string[] | undefined = typeof navigator !== "undefined" ? navigator.languages : undefined): Language {
  for (const tag of preferred ?? []) {
    const lang = fromTag(tag);
    if (lang) return lang;
  }
  return "en";
}

/**
 * The language a page opens in: the rider's choice, else the device's, drafts included, so a phone in one of DC's
 * languages opens Go and Ride in it with no Settings step (the owner, 2026-10-29: "It should show it when they open it
 * ... It's best to make things easy"). Plan stays in English for the drafts (planStaysEnglish).
 */
export function startLanguage(choice: LanguageChoice = readLanguageChoice(), device: Language = deviceLanguage()): Language {
  return choice || device;
}

let current: Language = startLanguage();

/** The language in force for this page load. */
export function language(): Language {
  return current;
}

/** For tests: the language `t` translates into. The app sets it only by `chooseLanguage`'s reload. */
export function setLanguageForTest(next: Language): void {
  current = next;
}

/** The voice's language: US Spanish, so the voices made for the US are picked where a phone has several. */
export function speechLang(lang: Language = current): string {
  return VOICE[lang][0];
}

/** Every tag a phone may file this language's voice under, the first the one asked for. */
export function voiceTags(lang: Language = current): readonly string[] {
  return VOICE[lang];
}

/** The language's tag for dates and numbers ("es-US", "zh-Hans-CN"). */
export function locale(lang: Language = current): string {
  return LOCALE[lang];
}

/**
 * The tag for a clock time: the device's own (its 12 or 24 hour clock) where the device reads the language in force,
 * else the language's, so a Spanish page on an English phone says "6:42 p.m." and not "6:42 PM".
 */
export function clockLocale(preferred: readonly string[] | undefined = typeof navigator !== "undefined" ? navigator.languages : undefined): string | undefined {
  const first = preferred?.[0];
  return first !== undefined && fromTag(first) === current ? undefined : LOCALE[current];
}

/** The language's full stop, to end a sentence the code joins from parts: "。" in Chinese and Japanese, "।" in Hindi, Bengali and Nepali, "۔" in Urdu, "።" in Amharic and Tigrinya. */
export function fullStop(lang: Language = current): string {
  return ({ zh: "。", yue: "。", ja: "。", hi: "।", bn: "।", ne: "।", ur: "۔", am: "።", ti: "።" } as Partial<Record<Language, string>>)[lang] ?? ".";
}

/** Whether the language in force is written right to left. */
export function rightToLeft(lang: Language = current): boolean {
  return RIGHT_TO_LEFT.has(lang);
}

/** The catalog of the language in force, fetched once before the app starts; English if it cannot be had. */
export async function loadLanguage(lang: Language = current): Promise<void> {
  const load = LOADERS[lang];
  if (!load || CATALOGS[lang]) return;
  try {
    const [catalog, server] = await Promise.all([load(), SERVER_LOADERS[lang]?.().catch(() => undefined)]);
    CATALOGS[lang] = catalog;
    if (server) SERVER_CATALOGS[lang] = server;
  } catch {
    // Offline before the worker kept it: English this visit, as for any phrase not yet translated.
  }
}

/** For tests: a catalog (and the route's sentences) as if loadLanguage had fetched them. */
export function setCatalogForTest(lang: Language, catalog: Readonly<Record<string, string>>, server?: Readonly<Record<string, string>>): void {
  CATALOGS[lang] = catalog;
  if (server) SERVER_CATALOGS[lang] = server;
  else delete SERVER_CATALOGS[lang];
  REVERSE.delete(lang);
  MADE.clear();
}

/** A language's catalog, or null for English or one not loaded: to read a phrase back to its English. */
export function catalogOf(lang: Language = current): Readonly<Record<string, string>> | null {
  return CATALOGS[lang] ?? null;
}

/** Set while a Plan component renders (inPlanEnglish): t gives the English there, for the draft languages. */
let planEnglish = false;

/**
 * Runs `render` as Plan: for the languages Plan stays English in (planStaysEnglish), every t() it makes gives the
 * English, its own and those of the lib functions it calls, so a component shared by Go and Plan (the Ride settings
 * popup) reads in the rider's language in Go and in English in Plan. Spanish Plan stays Spanish. Components take it
 * through lib/planScope.ts planScoped, under the PlanEnglish context Plan's containers set.
 */
export function inPlanEnglish<T>(on: boolean, render: () => T): T {
  const was = planEnglish;
  planEnglish = on;
  try {
    return render();
  } finally {
    planEnglish = was;
  }
}

/**
 * Phrases looked up in another language that its catalog does not have (recordMissing): a test renders Go and Ride
 * in a language and fails on any, so a phrase shown there is found from what is rendered, not from a list.
 */
let missing: Set<string> | null = null;

/** For tests: start noting the phrases t could not translate, outside Plan; returns those noted since the last call. */
export function recordMissing(): string[] {
  const found = missing ? [...missing] : [];
  missing = new Set();
  return found;
}

/**
 * The English of each sentence t made in another language, by its words: the voice of a phone with no voice for the
 * language says it, rather than reading the sentence back by pattern (englishOf), which a street of two words could
 * fit into the wrong phrase ("Continue on R Street NW." as "Continue on R for Street NW."). Kept with the places it
 * was filled with, worded back only when asked; the oldest go first past MADE_KEPT.
 */
interface Made {
  english: string;
  vars?: Readonly<Record<string, string | number>>;
  /** The words as t made them, trimmed: a caller may lower the first letter or drop the full stop ("Next: {cue}"). */
  said?: string;
}
const MADE = new Map<string, Made>();
const MADE_KEPT = 10_000;
const ISOLATES = /[\u2068\u2069]/g;
const STOP_AT_END = /[.。।።۔]$/u;
/** Keyed without the first letter's case or a full stop at the end, which a sentence built round it may change. */
const madeKey = (lang: Language, text: string) => {
  const plain = text.replace(ISOLATES, "").trim().replace(STOP_AT_END, "");
  return `${lang}\u0000${plain.charAt(0).toLowerCase()}${plain.slice(1)}`;
};

function remember(lang: Language, text: string, made: Made): void {
  const key = madeKey(lang, text);
  made.said = text.replace(ISOLATES, "").trim();
  MADE.delete(key);
  MADE.set(key, made);
  if (MADE.size > MADE_KEPT) MADE.delete(MADE.keys().next().value as string);
}

/**
 * A phrase in the language in force, from its English. `{name}` places are filled from `vars` after the
 * lookup, so a translation can put them where its own grammar wants them.
 */
export function t(english: string, vars?: Readonly<Record<string, string | number>>, lang: Language = current): string {
  const catalog = planEnglish && planStaysEnglish(lang) ? undefined : CATALOGS[lang];
  const translated = catalog?.[english];
  if (translated === undefined && missing && catalog) missing.add(english);
  const text = translated ?? english;
  // In a right-to-left sentence a name in Latin letters is isolated (FSI ... PDI), so its own punctuation and
  // numbers stay with it ("R Street NW." would otherwise show its full stop at the wrong end).
  const fill = RIGHT_TO_LEFT.has(lang) && text !== english ? (value: string) => `\u2068${value}\u2069` : (value: string) => value;
  const said = vars ? text.replace(/\{(\w+)\}/g, (all, key: string) => (key in vars ? fill(String(vars[key])) : all)) : text;
  // A phrase that is its place alone ("the {trail}" with no article, "{road}。") is kept out: a name is no phrase. One
  // that joins two ("{cue}, {surface}.") is kept: read back by pattern, a longer phrase could claim its words.
  if (translated !== undefined && lang !== "en" && (/\p{L}/u.test(translated.replace(/\{\w+\}/g, "")) || /\}.*\{/s.test(translated))) {
    remember(lang, said, { english, vars });
  }
  return said;
}

/**
 * A phrase in English and Spanish only (the owner, 2026-12-31: Plan's own notes and the road and junction cards in
 * Spanish): the draft languages read its English, wherever it shows, and their catalogs do not hold it. For words Go and
 * Ride show every rider, use t.
 */
export function tEs(english: string, vars?: Readonly<Record<string, string | number>>): string {
  return t(english, vars, current === "es" ? "es" : "en");
}

/**
 * A short label and the rest of it, for a button that shows only its first word on a narrow screen ("Save" and
 * " route"), in the language in force: "Guardar" and " ruta".
 */
export function firstWordAndRest(text: string): [string, string] {
  const at = text.indexOf(" ");
  return at < 0 ? [text, ""] : [text.slice(0, at), text.slice(at)];
}

/**
 * Whether Plan (and Review) stay in English for this language: Spanish covers the whole app, the others Go and Ride
 * only (the owner, 2026-10-28: "planning requires nuances that can't be easily done by automatic translation").
 * Plan's panel and map bar are then marked English and left to right, so a right-to-left page does not mirror them.
 */
export function planStaysEnglish(lang: Language = current): boolean {
  return lang !== "en" && lang !== "es";
}

/**
 * The route's own sentences inside Plan (its Directions and hazard lines): the server words them in the rider's
 * language, so where Plan is marked English they are marked back, for screen readers and right to left (`dir="auto"`).
 */
export function serverTextAttributes(lang: Language = current): { lang?: string; dir?: "auto" } {
  return planStaysEnglish(lang) ? { lang: LOCALE[lang], dir: "auto" } : {};
}

/** Plan's English mark (planStaysEnglish), spread onto its containers. */
export function planLanguageAttributes(lang: Language = current): { lang?: string; dir?: "ltr" } {
  return planStaysEnglish(lang) ? { lang: "en-US", dir: "ltr" } : {};
}

/** The page's own language, for screen readers and the browser's hyphenation and voice. */
export function markPageLanguage(doc: Document | undefined = typeof document !== "undefined" ? document : undefined): void {
  if (!doc) return;
  doc.documentElement.lang = LOCALE[current];
  doc.documentElement.dir = rightToLeft() ? "rtl" : "ltr";
}

/** Keeps the choice and reloads, so every label follows it. */
export function chooseLanguage(choice: LanguageChoice): void {
  writeLanguageChoice(choice);
  if (startLanguage(choice) !== current && typeof location !== "undefined") location.reload();
}

/** A language's phrases read back: the exact ones by their words, the ones with {places} as patterns. */
interface Reverse {
  lang: Language;
  exact: Map<string, string>;
  patterns: { re: RegExp; english: string; names: string[] }[];
}
const REVERSE = new Map<Language, Reverse>();

function reverseOf(lang: Language): Reverse | null {
  const catalog = CATALOGS[lang];
  if (!catalog) return null;
  let found = REVERSE.get(lang);
  if (!found) {
    found = { lang, exact: new Map(), patterns: [] };
    // The app's own phrases first, then the route's sentences the server sent (an app phrase wins a tie).
    for (const [english, text] of [...Object.entries(catalog), ...Object.entries(SERVER_CATALOGS[lang] ?? {})]) {
      const names = [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]);
      if (!names.length) {
        if (!found.exact.has(text)) found.exact.set(text, english);
        continue;
      }
      const parts = text.split(/\{\w+\}/);
      // A phrase that is all places ("the {trail}" as "{trail}") would read anything back: it is left out.
      if (!parts.join("").trim()) continue;
      const body = parts.map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("(.+?)");
      found.patterns.push({ re: new RegExp(`^${body}$`, "s"), english, names });
    }
    // The longest pattern first: the one with the most fixed words is the likeliest phrase.
    found.patterns.sort((a, b) => b.re.source.length - a.re.source.length);
    REVERSE.set(lang, found);
  }
  return found;
}

/** The sentence ends a phrase may carry, in the scripts of the app's languages. */
// A space after it, except where the script writes none ("0.6 miles" is one sentence; "。" ends one outright).
const SENTENCE_END = /(?<=[.!?।።؟۔])\s+|(?<=[。！？])\s*/u;

const upperFirst = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
const lowerFirst = (text: string) => text.charAt(0).toLowerCase() + text.slice(1);

/** A name or a number as it came in: no letters of another script, so nothing to read back. */
const AS_IT_CAME = /^[\x00-\x7F\u2068\u2069]*$/;

/**
 * One phrase of the catalog read back, its {places} too where they are phrases themselves; null if it is none. Of the
 * phrases the words fit, the first whose every place reads back or is a name ("{cue}、{surface}。" fits a Japanese
 * advance cue too, but its places are no phrases); none, where no phrase reads back whole.
 */
function phraseToEnglish(text: string, rev: Reverse, depth: number): string | null {
  const made = madeEnglish(text, rev.lang, depth);
  if (made !== null) return made;
  const exact = rev.exact.get(text);
  if (exact !== undefined) return exact;
  for (const { re, english, names } of rev.patterns) {
    const m = re.exec(text);
    if (!m) continue;
    let whole = true;
    const vars: Record<string, string> = {};
    names.forEach((name, i) => {
      const said = m[i + 1];
      const back = depth < 3 ? toEnglish(said, rev, depth + 1) : null;
      if (back === null && !AS_IT_CAME.test(said)) whole = false;
      vars[name] = back ?? said;
    });
    if (whole) return english.replace(/\{(\w+)\}/g, (all, key: string) => vars[key] ?? all);
  }
  return null;
}

/**
 * A sentence t made (MADE), in English: its phrase's English with each place's own English, a place t made too read
 * back the same way, a name or a number as it came; null if t did not make it.
 */
function madeEnglish(text: string, lang: Language, depth: number): string | null {
  const key = madeKey(lang, text);
  const made = MADE.get(key);
  if (!made) return null;
  MADE.delete(key);
  MADE.set(key, made);
  const { english, vars, said = "" } = made;
  const whole = !vars
    ? english
    : english.replace(/\{(\w+)\}/g, (all, name: string) => {
        if (!(name in vars)) return all;
        const value = String(vars[name]).replace(ISOLATES, "");
        if (depth >= 6) return value;
        // A place t made is read back first, even in Latin letters ("vire agoch" is Haitian, not a name); else a
        // name or a number as it came, and only other words by the catalog's patterns.
        const made = madeEnglish(value, lang, depth + 1);
        if (made !== null) return made;
        if (AS_IT_CAME.test(value)) return value;
        const rev = reverseOf(lang);
        return (rev ? toEnglish(value, rev, depth + 1) : null) ?? value;
      });
  return asAsked(whole, said, text.replace(ISOLATES, "").trim());
}

/** The English with the same first-letter case and full stop the asked words have, where they differ from t's. */
function asAsked(english: string, said: string, asked: string): string {
  let out = english;
  if (STOP_AT_END.test(said) && !STOP_AT_END.test(asked)) out = out.replace(STOP_AT_END, "");
  else if (!STOP_AT_END.test(said) && STOP_AT_END.test(asked) && !STOP_AT_END.test(out)) out += ".";
  const first = (x: string) => x.charAt(0);
  if (first(said) !== first(asked)) {
    if (first(asked) === first(asked).toLowerCase() && first(said) !== first(said).toLowerCase()) out = lowerFirst(out);
    else if (first(asked) === first(asked).toUpperCase() && first(said) !== first(said).toUpperCase()) out = upperFirst(out);
  }
  return out;
}

/**
 * Words read back: as one phrase, else sentence by sentence (so a place never swallows the next sentence: "Turn left onto
 * {street}." must not take "R Street. Busy junction." as its street), each with the capital a joined sentence took off
 * ("..., then left") put back for the lookup.
 */
function toEnglish(text: string, rev: Reverse, depth: number): string | null {
  const trimmed = text.trim();
  const made = madeEnglish(trimmed, rev.lang, depth);
  if (made !== null) return made;
  const exact = rev.exact.get(trimmed);
  if (exact !== undefined) return exact;
  const sentences = trimmed.split(SENTENCE_END).filter(Boolean);
  if (sentences.length > 1) {
    const english = sentences.map((s) => sentenceToEnglish(s, rev, depth));
    if (english.every((s) => s !== null)) return english.join(" ");
  }
  return sentenceToEnglish(trimmed, rev, depth);
}

function sentenceToEnglish(text: string, rev: Reverse, depth: number): string | null {
  const found = phraseToEnglish(text, rev, depth);
  if (found !== null || !text || text === upperFirst(text)) return found;
  const capital = phraseToEnglish(upperFirst(text), rev, depth);
  return capital === null ? null : lowerFirst(capital);
}

/**
 * Words said in the language in force, in their English (the voice where a phone has no voice for the language): the
 * English t made them from (MADE), else read back by the catalog's patterns (the server's sentences); whole, else
 * sentence by sentence; null where a sentence is neither.
 */
export function englishOf(text: string, lang: Language = current): string | null {
  if (lang === "en") return text;
  const rev = reverseOf(lang);
  if (!rev) return text;
  return toEnglish(text.replace(/[\u2068\u2069]/g, ""), rev, 0);
}
