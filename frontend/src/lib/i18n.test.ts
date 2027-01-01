import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { ES } from "../i18n/es.ts";
import {
  LANGUAGES,
  LANGUAGE_NAME,
  RIGHT_TO_LEFT,
  deviceLanguage,
  englishOf,
  inPlanEnglish,
  firstWordAndRest,
  fullStop,
  locale,
  markPageLanguage,
  readLanguageChoice,
  rightToLeft,
  catalogOf,
  loadLanguage,
  setCatalogForTest,
  setLanguageForTest,
  clockLocale,
  startLanguage,
  speechLang,
  t,
  voiceTags,
  writeLanguageChoice,
  type Language,
  planLanguageAttributes,
  serverTextAttributes,
} from "./i18n.ts";
import { ACCESS_FINE_TUNE, ACCESS_HELP, ACCESS_LABEL, ACCESS_OFF_SAID, ACCESS_ON_SAID, ACCESS_SENTENCE_WHERE } from "./accessMode.ts";
import { arrivalSideWords, crossingWords, cueSpoken, endWords, exitWords, ontoWords, stopText, turnWords, type Cue } from "./navigate.ts";
import { spokenDistance } from "./format.ts";
import * as navigate from "./navigate.ts";
import { OUTPUT_LABELS } from "./rideOutput.ts";
import { PRESETS, presetLabel, presetSaid } from "./presets.ts";
import { REPORT_KINDS } from "./report311.ts";
import { kindLabel, kindShown } from "./report311Log.ts";
import { CUISINE_WORDS, foodKindText, type FoodPlace } from "./food.ts";
import { MASS_BANDS } from "../massStyle.js";

test("Spanish is fetched on choosing it, like every other language: no catalog is in the startup script", async () => {
  assert.equal(catalogOf("es"), null, "not there until loadLanguage");
  const i18n = readFileSync(new URL("./i18n.ts", import.meta.url), "utf8");
  assert.doesNotMatch(i18n, /^import .*\.\.\/i18n\//m);
  assert.match(i18n, /es: \(\) => import\("\.\.\/i18n\/es\.ts"\)\.then\(\(m\) => m\.ES\),/);
  await loadLanguage("es");
  assert.equal(catalogOf("es"), ES);
  // The Featured post page loads it too, before its labels are worded.
  const post = readFileSync(new URL("../post/main.ts", import.meta.url), "utf8");
  assert.match(post, /language\(\) === "es" \? loadLanguage\("es"\) : Promise\.resolve\(\)\)\s*\.then\(\(\) => import\("\.\/postPage\.tsx"\)\)/);
});

const SRC = fileURLToPath(new URL("..", import.meta.url));

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : [];
  });
}

/**
 * A t() call with a plain string, in double or single quotes, the quote on the same line or the next (a long call
 * broken across lines; the 2026-11-05 review found a phrase no catalog had that the one-line pattern missed).
 */
const MARKED = /\bt\(\s*(["'])((?:(?!\1)[^\\]|\\.)*)\1/g;

/** The phrase a MARKED match holds, its escapes read. */
function phraseOf(m: RegExpMatchArray): string {
  const body = m[1] === '"' ? m[2] : m[2].replace(/\\'/g, "'").replace(/"/g, '\\"');
  return JSON.parse(`"${body}"`) as string;
}

/** Every phrase the code passes to t() as it is written: t("...") with a plain string. */
function markedPhrases(): Map<string, string> {
  const found = new Map<string, string>();
  for (const path of sources(SRC)) {
    const text = readFileSync(path, "utf8");
    for (const m of [...text.matchAll(MARKED), ...text.matchAll(MARKED_ES)]) found.set(phraseOf(m), path);
  }
  return found;
}

/** Spanish covers the phrases marked tEs("...") too: Plan's and the cards', in English and Spanish only (lib/i18n.ts). */
const MARKED_ES = /\btEs\(\s*(["'])((?:(?!\1)[^\\]|\\.)*)\1/g;

const places = (text: string) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();

test("every phrase the code marks has its Spanish, with the same {places}", () => {
  const phrases = markedPhrases();
  assert.ok(phrases.size > 250, `${phrases.size} phrases marked`);
  const missing = [...phrases].filter(([english]) => !(english in ES)).map(([english, path]) => `${english} (${path})`);
  assert.deepEqual(missing, []);
  for (const [english, spanish] of Object.entries(ES)) assert.deepEqual(places(spanish), places(english), english);
});

test("t: the language's phrase, its places filled; English, or a phrase not in the list, as written", () => {
  assert.equal(t("Stop {number}, {name}.", { number: 2, name: "Union Market" }, "en"), "Stop 2, Union Market.");
  assert.equal(t("Stop {number}, {name}.", { number: 2, name: "Union Market" }, "es"), "Parada 2, Union Market.");
  assert.equal(t("Not a phrase in the list", undefined, "es"), "Not a phrase in the list");
  // A name holding braces is left as it is: places are filled once.
  assert.equal(t("To {place}", { place: "{odd}" }, "es"), "A {odd}");
});

test("the language: the rider's choice, else the device's first language the app has, else English", () => {
  const kept = new Map<string, string>();
  const store = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v) };
  assert.equal(readLanguageChoice(store), "");
  writeLanguageChoice("es", store);
  assert.equal(readLanguageChoice(store), "es");
  writeLanguageChoice("ti", store);
  assert.equal(readLanguageChoice(store), "ti");
  kept.set("routemaker.language", "xx");
  assert.equal(readLanguageChoice(store), "", "a language the app does not have is no choice");
  writeLanguageChoice("", store);
  assert.equal(readLanguageChoice(store), "");
  assert.equal(deviceLanguage(["es-US", "en-US"]), "es");
  assert.equal(deviceLanguage(["fr-FR", "es-MX"]), "fr");
  assert.equal(deviceLanguage(["de-DE", "es-MX"]), "es");
  assert.equal(deviceLanguage(["de-DE"]), "en");
  // DC's languages (the owner, 2026-10-28): Chinese by its region, Cantonese for Hong Kong and Macau; Dari as Farsi.
  assert.equal(deviceLanguage(["zh-CN"]), "zh");
  assert.equal(deviceLanguage(["zh-Hans"]), "zh");
  assert.equal(deviceLanguage(["zh-HK"]), "yue");
  assert.equal(deviceLanguage(["yue-Hant-HK"]), "yue");
  assert.equal(deviceLanguage(["prs-AF"]), "fa");
  assert.equal(deviceLanguage(["am-ET"]), "am");
  // Android names Tagalog "fil", older phones "tl".
  assert.equal(deviceLanguage(["fil-PH"]), "tl");
  assert.equal(deviceLanguage(["tl-PH"]), "tl");
  assert.equal(deviceLanguage(["ur-PK"]), "ur");
  assert.equal(deviceLanguage(["ti-ER"]), "ti");
  assert.equal(deviceLanguage(undefined), "en");
  assert.equal(speechLang("es"), "es-US");
  assert.equal(speechLang("en"), "en-US");
});

test("the app starts in the rider's choice, else the phone's language, drafts included (the owner, 2026-10-29)", () => {
  assert.equal(startLanguage("", "es"), "es");
  assert.equal(startLanguage("", "en"), "en");
  assert.equal(startLanguage("", "fr"), "fr", "a French phone opens Go and Ride in French, with no Settings step");
  assert.equal(startLanguage("", "ar"), "ar");
  assert.equal(startLanguage("fr", "en"), "fr", "chosen in Settings, a draft is used");
  assert.equal(startLanguage("en", "fr"), "en", "a saved English choice wins over a draft phone");
  assert.equal(startLanguage("es", "ar"), "es");
  assert.equal(startLanguage("", deviceLanguage(["fr-FR", "es-MX"])), "fr", "the phone's first language the app has");
  assert.equal(startLanguage("", deviceLanguage(["de-DE"])), "en");
});

test("arrival clocks: the phone's own 12- or 24-hour clock when it reads the app's language, else the app's language", () => {
  try {
    setLanguageForTest("en");
    assert.equal(clockLocale(["en-GB"]), undefined, "an English phone keeps its own clock");
    assert.equal(clockLocale(["es-MX"]), "en-US");
    setLanguageForTest("fr");
    assert.equal(clockLocale(["fr-CA"]), undefined);
    assert.equal(clockLocale(["en-US"]), "fr", "French chosen on an English phone writes French times");
  } finally {
    setLanguageForTest("en");
  }
});

test("Spanish turn directions are whole Spanish sentences, the street names as they are", () => {
  setLanguageForTest("es");
  try {
    assert.equal(turnWords("left", "R Street Northwest"), "Gire a la izquierda hacia R Street Northwest.");
    assert.equal(turnWords("bear_right", "Paint Branch Trail", true), "Manténgase a la derecha para seguir en Paint Branch Trail.");
    assert.equal(turnWords("right", "unnamed path"), "Gire a la derecha hacia el sendero.");
    assert.equal(turnWords("right", "path", false, null, "Rock Creek Trail"), "Gire a la derecha hacia el sendero que lleva a Rock Creek Trail.");
    assert.equal(turnWords("right", "service road beside East-West Highway"), "Gire a la derecha hacia la vía de servicio junto a East-West Highway.");
    assert.equal(turnWords("left", null), "Gire a la izquierda.");
    // A bear is a turn, not "keep" (manténgase is only for staying on a way at a fork).
    assert.equal(turnWords("bear_left", "Rhode Island Avenue"), "Gire ligeramente a la izquierda hacia Rhode Island Avenue.");
    // The API's way names are said in Spanish in a crossing too.
    assert.equal(crossingWords("sidewalk beside Georgia Avenue", "none"), "Intersección con mucho tráfico en la acera junto a Georgia Avenue, sin semáforo.");
    assert.equal(turnWords("uturn", "R Street"), "Dé la vuelta en U.");
    assert.equal(exitWords({ number: 3, circle: "Dupont Circle" }, "P Street Northwest"), "Tome la 3.ª salida hacia P Street Northwest en Dupont Circle");
    assert.equal(exitWords({ number: 1, circle: null }, null), "Tome la 1.ª salida en la rotonda");
    assert.equal(ontoWords("Mount Vernon Trail"), "Continúe por Mount Vernon Trail.");
    assert.equal(crossingWords("C Street", "signal"), "Intersección con mucho tráfico en C Street, con semáforo.");
    assert.equal(crossingWords(null, "none"), "Intersección con mucho tráfico, sin semáforo.");
    assert.equal(endWords("right"), "El final de la ruta. El destino está a su derecha.");
    assert.equal(stopText(2, "Union Market"), "Parada 2, Union Market.");
    assert.equal(spokenDistance(150), "500 pies");
    assert.equal(spokenDistance(1609.344 * 2.5), "2.5 millas");
    const cue = { index: 0, kind: "turn", atM: 0, text: turnWords("left", "R Street"), movement: "left", street: "R Street", severity: "red", tier: null, stop: null } as Cue;
    assert.equal(cueSpoken(cue, "now", 0), "Gire a la izquierda ahora hacia R Street.");
    assert.equal(cueSpoken(cue, "advance", 150), "En 500 pies, gire a la izquierda hacia R Street. Intersección con mucho tráfico.");
    const end = { index: 1, kind: "end", atM: 0, text: endWords("left"), movement: null, street: null, severity: null, tier: null, stop: null } as Cue;
    assert.equal(cueSpoken(end, "arrive", 0), `Ha llegado al final de la ruta. ${arrivalSideWords("left")}`);
  } finally {
    setLanguageForTest("en");
  }
});

test("English is unchanged by the lookup", () => {
  assert.equal(turnWords("left", "R Street Northwest"), "Left onto R Street Northwest.");
  assert.equal(turnWords("right", "unnamed path"), "Right onto the path.");
  assert.equal(crossingWords("C Street", "signal"), "Busy crossing at C Street, signal.");
  assert.equal(crossingWords(null, undefined), "Busy crossing.");
  assert.equal(exitWords({ number: 3, circle: "Dupont Circle" }, "P Street Northwest"), "Take the 3rd exit onto P Street Northwest at Dupont Circle");
  assert.equal(spokenDistance(150), "500 feet");
  assert.equal(crossingWords("sidewalk beside Georgia Avenue", "none"), "Busy crossing at sidewalk beside Georgia Avenue, no signal.");
});

test("every off-route, re-plan, weak-GPS and back-on-route sentence Ride says has its Spanish (routing audit D4)", () => {
  // Module constants are made once at load (in English here), so each one's English is looked up in the catalog.
  const said = Object.entries(navigate).filter(([name, value]) => /_SAID$|^REPLAN_/.test(name) && typeof value === "string") as [string, string][];
  for (const name of ["OFF_ROUTE_SAID", "OFF_ROUTE_KEPT_SAID", "BACK_ON_ROUTE_SAID", "GPS_WEAK_SAID", "CUE_SHEET_SAID", "REPLAN_NO_AHEAD", "REPLAN_FINDING"])
    assert.ok(said.some(([n]) => n === name), name);
  assert.deepEqual(said.filter(([, english]) => !(english in ES)).map(([name]) => name), []);
  const labels = [...Object.values(navigate.VERBOSITY_LABELS), ...Object.values(OUTPUT_LABELS)];
  assert.deepEqual(labels.filter((english) => !(english in ES)), []);
  // A level's short label is its name before the colon (lib/shortLabel.ts), in Spanish too.
  for (const english of Object.values(navigate.VERBOSITY_LABELS)) assert.match(ES[english], /^[^:]+: /, english);
  assert.equal(t("In {distance}", { distance: "0.4 mi (0.6 km)" }, "es"), "En 0.4 mi (0.6 km)");
  assert.equal(t("Then in {distance}", { distance: "0.4 mi (0.6 km)" }, "es"), "Luego en 0.4 mi (0.6 km)");
});

test("a narrow button's first word and the rest, in either language", () => {
  assert.deepEqual(firstWordAndRest("Save route"), ["Save", " route"]);
  assert.deepEqual(firstWordAndRest(t("Start ride", undefined, "es")), ["Iniciar", " recorrido"]);
  assert.deepEqual(firstWordAndRest("Loop"), ["Loop", ""]);
});

test("DC's languages: each named in its own words, the right-to-left ones mirrored, each with its voice", () => {
  assert.equal(LANGUAGES.length, 27);
  for (const lang of LANGUAGES) {
    assert.ok(LANGUAGE_NAME[lang], lang);
    assert.ok(speechLang(lang), lang);
  }
  assert.deepEqual([...RIGHT_TO_LEFT].sort(), ["ar", "fa", "ps", "ur"]);
  assert.equal(rightToLeft("ar"), true);
  assert.equal(rightToLeft("am"), false, "Amharic's script reads left to right");
  assert.equal(locale("zh"), "zh-Hans-CN");
  assert.equal(locale("yue"), "yue-Hant-HK");
  assert.deepEqual(voiceTags("yue"), ["yue-HK", "zh-HK", "yue"]);
  const doc = { documentElement: { lang: "", dir: "" } } as unknown as Document;
  setLanguageForTest("fa");
  try {
    markPageLanguage(doc);
    assert.equal(doc.documentElement.dir, "rtl");
    assert.equal(doc.documentElement.lang, "fa-IR");
  } finally {
    setLanguageForTest("en");
  }
  markPageLanguage(doc);
  assert.equal(doc.documentElement.dir, "ltr");
});

test("every language's catalog keeps the {places} of the English it translates", async () => {
  for (const lang of LANGUAGES.filter((l) => l !== "en" && l !== "es")) {
    const { CATALOG } = (await import(`../i18n/${lang}.ts`)) as { CATALOG: Record<string, string> };
    for (const [english, text] of Object.entries(CATALOG)) assert.deepEqual(places(text), places(english), `${lang}: ${english}`);
  }
});

test("a phrase joined to the next keeps the English's edge spaces, except in the languages written without them", async () => {
  for (const lang of LANGUAGES.filter((l) => !["en", "es", "ja", "zh", "yue"].includes(l))) {
    const { CATALOG } = (await import(`../i18n/${lang}.ts`)) as { CATALOG: Record<string, string> };
    for (const [english, text] of Object.entries(CATALOG)) {
      if (english.endsWith(" ")) assert.ok(text.endsWith(" "), `${lang}: "${english}" ends with a space`);
      if (english.startsWith(" ")) assert.ok(text.startsWith(" "), `${lang}: "${english}" starts with a space`);
    }
  }
});

test("every language bolds the menu names its English bolds, in pairs of marks", async () => {
  for (const lang of LANGUAGES.filter((l) => l !== "en")) {
    const catalog = lang === "es" ? ES : ((await import(`../i18n/${lang}.ts`)) as { CATALOG: Record<string, string> }).CATALOG;
    for (const [english, text] of Object.entries(catalog)) {
      if (!english.includes("**")) continue;
      const marks = text.split("**").length - 1;
      assert.ok(marks > 0 && marks % 2 === 0, `${lang}: ${english}`);
    }
  }
});

test("a phrase read back to its English, for a phone with no voice in the language", () => {
  setCatalogForTest("ti", { "Left onto {street}.": "ናብ {street} ጸጋም ተጠወ።", "the path": "እቲ መንገዲ", "Ride started.": "ጉዕዞ ጀሚሩ።" });
  assert.equal(englishOf("ናብ R Street Northwest ጸጋም ተጠወ።", "ti"), "Left onto R Street Northwest.");
  // A place's words that are a phrase themselves are read back too; a street's name stays as it is.
  assert.equal(englishOf("ናብ እቲ መንገዲ ጸጋም ተጠወ።", "ti"), "Left onto the path.");
  // Sentence by sentence where the whole is not one phrase.
  assert.equal(englishOf("ጉዕዞ ጀሚሩ። ናብ R Street ጸጋም ተጠወ።", "ti"), "Ride started. Left onto R Street.");
  assert.equal(englishOf("ዘይፍለጥ ሓረግ።", "ti"), null);
  assert.equal(englishOf("Ride started.", "en"), "Ride started.");
});

/** The phrases Ride's turn sentences are made of: every t("...") in lib/navigate.ts and lib/format.ts. */
function turnPhrases(): string[] {
  return ["lib/navigate.ts", "lib/format.ts"].flatMap((name) =>
    [...readFileSync(join(SRC, name), "utf8").matchAll(MARKED)].map((m) => phraseOf(m) as string),
  );
}

async function catalogOfFile(lang: string): Promise<Record<string, string>> {
  return ((await import(`../i18n/${lang}.ts`)) as { CATALOG: Record<string, string> }).CATALOG;
}

test("each of DC's languages has every turn sentence Ride says (the owner, 2026-10-28: Go and Ride)", async () => {
  const phrases = turnPhrases();
  assert.ok(phrases.length > 90, `${phrases.length} turn phrases`);
  for (const lang of LANGUAGES.filter((l) => l !== "en")) {
    const catalog = lang === "es" ? ES : await catalogOfFile(lang);
    assert.deepEqual(phrases.filter((p) => !(p in catalog)), [], lang);
  }
});

/**
 * Go and Ride, where the draft languages apply (the owner, 2026-10-28): the screens, the lib modules they import, and the
 * modules whose words they show through App (route errors, the skip links, Go's re-plan lines, the offline line).
 */
const GO_RIDE_SCREENS = ["app/Go.tsx", "RideMode.tsx", "RideGroup.tsx", "RoamMode.tsx", "app/Sheets.tsx", "app/PopupSheets.tsx"];
const GO_RIDE_ALSO = [
  // A ride's stop card (2026-12-13), opened from the Next line and a stop's pin (held: rideStopPin.ts).
  "RideStopCard.tsx",
  "rideStopPin.ts",
  // The ride weather sheet (2026-12-03): opened from Go's route and Ride's Weather bubble, its image's words too.
  "WeatherSheet.tsx",
  "WeatherLead.tsx",
  // The ice and snow card under that line (2026-12-06).
  "IceCard.tsx",
  // Ride's snow and ice report (2026-12-06).
  "lib/rideWinter.ts",
  "lib/weatherCard.ts",
  // The road panel opens from Go's spot dialog too (the v0.27.0 accessibility review); lib/roadInfo.ts's panel
  // words are in every catalog as well, but it also holds Plan's map tools.
  "RoadFacts.tsx",
  // Ready for a dozen testers (2026-11-12): Send feedback, the server's status line, the battery line.
  "FeedbackBox.tsx",
  "BatteryNote.tsx",
  "lib/serverStatus.ts",
  // The simulated ride's bar over Ride (2026-12-24).
  "sim/simRide.tsx",
  "TransitSummary.tsx",
  // The trip options, the alerts and the short lines around them (2026-12-24).
  "TransitAlerts.tsx",
  "BikeshareOptions.tsx",
  "BikeshareSummary.tsx",
  "lib/bikeshareOptions.ts",
  // A trip's legs (the v0.26.0 release review): their words come through lib/transit.ts legWords.
  "lib/transitMarks.ts",
  "lib/transit.ts",
  // Stop by stop and turn by turn on foot (2026-11-02): the on-board card and its words.
  "OnBoardCard.tsx",
  "lib/onBoard.ts",
  "lib/onBoardStep.ts",
  // Settings' Avoid stairs (2026-11-02), for Go and Plan alike.
  "lib/avoidStairs.ts",
  // Settings' fallback map (off-grid riding, v0.27.0).
  "RegionPackSetting.tsx",
  "RegionPackDialog.tsx",
  "RouteMapOffer.tsx",
  "lib/regionPack.ts",
  "AvoidNotice.tsx",
  // The blaze beside a trail's name on Ride's turn card, read by screen readers.
  "BlazeChip.tsx",
  "lib/accessMode.ts",
  "lib/skipLink.ts",
  "lib/neighbours.ts",
  "lib/progressive.ts",
  "lib/stopCard.ts",
  // The Campsites layer's cards, opened in Ride and Roam too (2026-12-23).
  "lib/campsites.ts",
  // Layers' map views (2026-12-26); saving and editing them (app/MyMaps.tsx) is Plan's.
  "app/MapViews.tsx",
  "lib/mapViews.ts",
  // Load route's popup, from Go's More (2026-12-24).
  "LoadRouteDialog.tsx",
  "LoadRouteGpx.tsx",
  "lib/loadRows.ts",
  "lib/gpxAdd.ts",
  "lib/appWorker.ts",
  "lib/transit.ts",
  "lib/avoidJunctions.ts",
  // Said or shown in Go and Ride through App (the v0.15.0 end review found 30 phrases these held that no catalog had).
  "App.tsx",
  "lib/spokenFigures.ts",
  "lib/rideLinks.ts",
  "lib/sendToGarmin.ts",
  "lib/summary.ts",
  // Go's Where to? microphone (PlaceSearch.tsx, which is Plan's too, so only this module's phrases).
  "lib/placeDictation.ts",
  // Ride's transit departure timer and the weather alerts said in Ride and Roam (the 2026-11-04 review).
  "DepartureTimer.tsx",
  "lib/departure.ts",
  "lib/weather.ts",
  // Shown or said in Go and Ride through App and the shared components (the 2026-11-04 review): Share live and opening
  // a shared link, the end of a ride, Back held during a ride, Start ride on a computer, a shared place in Where to?,
  // the alert panel's Speak, and the account's settings and Home at sign-in.
  "lib/sharedRoutes.ts",
  "RideSummaryCard.tsx",
  "lib/rideBack.ts",
  "StartOnComputerDialog.tsx",
  "lib/startOnComputer.ts",
  "lib/sharedLocation.ts",
  "lib/speechInput.ts",
  "lib/accountSettings.ts",
  "lib/homeMove.ts",
  // A place shared into Go with no map point, and the Bikeshare docks layer's Closed (the 2026-11-05 review).
  "app/sharedLaunch.ts",
  "lib/bikeshareDocks.ts",
  // The ride summary's two lines that learn from the ride (the v0.26.0 release review); the suggestion form they open
  // is Plan's, in English, and marked lang="en" there.
  "RideFeedback.tsx",
  "lib/rideFeedback.ts",
  // Go's tapped-spot card and, with a route on the map, the route at the spot (2026-11-22).
  "GoSpotDialog.tsx",
  "lib/spotNearby.ts",
  "lib/routeSpot.ts",
  // Go's beach note and the junction dots' names on Go's map (the v0.31.0 release review).
  "lib/beaches.ts",
  "lib/ratedMap.ts",
];

function goRideFiles(): string[] {
  const files = new Set([...GO_RIDE_SCREENS, ...GO_RIDE_ALSO]);
  for (const screen of GO_RIDE_SCREENS) {
    const dir = join(SRC, screen, "..");
    for (const m of readFileSync(join(SRC, screen), "utf8").matchAll(/from "(\.[^"]+\.tsx?)"/g)) {
      const path = relative(SRC, join(dir, m[1])).split("\\").join("/");
      if (path.startsWith("lib/")) files.add(path);
    }
  }
  return [...files];
}

/** Every `export const NAME = "..."` in the source, so t(NAME) counts as its phrase. */
function exportedStrings(): Map<string, string> {
  const found = new Map<string, string>();
  for (const path of sources(SRC)) {
    for (const m of readFileSync(path, "utf8").matchAll(/\bexport const ([A-Z][A-Z0-9_]*) = "((?:[^"\\]|\\.)*)";/g)) found.set(m[1], JSON.parse(`"${m[2]}"`));
  }
  return found;
}

/** The phrases Go and Ride show: t("...") as written, and t(NAME) of an exported constant. */
function goRidePhrases(): Map<string, string> {
  const named = exportedStrings();
  const found = new Map<string, string>();
  for (const file of goRideFiles()) {
    const text = readFileSync(join(SRC, file), "utf8");
    for (const m of text.matchAll(MARKED)) found.set(phraseOf(m), file);
    for (const m of text.matchAll(/\bt\(\s*([A-Z][A-Z0-9_]*)[,)]/g)) {
      const english = named.get(m[1]);
      if (english !== undefined) found.set(english, file);
    }
  }
  return found;
}

test("accessibility mode's spoken confirmation and its help are in each of DC's languages (2026-11-04 review)", async () => {
  // Said through t(step.said) and shown through t(ACCESS_HELP): built strings the t("...") scan above cannot see.
  const phrases = { ACCESS_LABEL, ACCESS_ON_SAID, ACCESS_OFF_SAID, ACCESS_HELP, ACCESS_SENTENCE_WHERE, ACCESS_FINE_TUNE };
  for (const lang of LANGUAGES.filter((l) => l !== "en")) {
    const catalog = lang === "es" ? ES : await catalogOfFile(lang);
    assert.deepEqual(Object.entries(phrases).filter(([, english]) => !(english in catalog)).map(([name]) => name), [], lang);
  }
});

test("each (i) button's name is in the page's language: every about= in Spanish, and Go and Ride's in all (2026-11-04 review)", async () => {
  // InfoButton names itself t("About {about}", { about: t(about) }); an about missing from a catalog reads half in English.
  const aboutsIn = (files: readonly string[]) => files.flatMap((path) => [...readFileSync(path, "utf8").matchAll(/\babout="([^"]+)"/g)].map((m) => m[1]));
  const everywhere = aboutsIn(sources(SRC).filter((path) => path.endsWith(".tsx")));
  assert.ok(everywhere.includes("running pace") && everywhere.includes("screen-reader detail"));
  assert.deepEqual(everywhere.filter((about) => !(about in ES)), [], "es");
  const goRide = aboutsIn(goRideFiles().filter((file) => file.endsWith(".tsx")).map((file) => join(SRC, file)));
  assert.ok(goRide.includes("screen-reader detail"), "Settings > Display's Screen-reader detail is Go's");
  for (const lang of LANGUAGES.filter((l) => l !== "en" && l !== "es")) {
    const catalog = await catalogOfFile(lang);
    assert.deepEqual(goRide.filter((about) => !(about in catalog)), [], lang);
  }
});

test("Go's outside-the-area notice is in the page's language (2026-11-04 review)", async () => {
  const english = "That point is outside the area this map covers.";
  for (const lang of LANGUAGES.filter((l) => l !== "en")) {
    const catalog = lang === "es" ? ES : await catalogOfFile(lang);
    assert.ok(english in catalog, lang);
  }
});

test("each of DC's languages has every phrase Go and Ride show, constants passed to t() too (the 2026-10-29 review)", async () => {
  const phrases = goRidePhrases();
  assert.ok(phrases.size > 900, `${phrases.size} Go and Ride phrases`);
  assert.ok(phrases.has("Accessibility mode"), "t(ACCESS_LABEL) is resolved to its phrase");
  for (const lang of LANGUAGES.filter((l) => l !== "en")) {
    const catalog = lang === "es" ? ES : await catalogOfFile(lang);
    assert.deepEqual([...phrases].filter(([english]) => !(english in catalog)).map(([english, file]) => `${english} (${file})`), [], lang);
  }
});

test("Go and Ride's named phrases are worded in the language in force as their modules load (the 2026-11-04 review)", async () => {
  await loadLanguage("es");
  setLanguageForTest("es");
  try {
    // A fresh copy of each module, loaded with Spanish in force as the app loads them after the catalog.
    const fresh = <M,>(path: string): Promise<M> => import(`${path}?es-${Date.now()}`) as Promise<M>;
    const back = await fresh<typeof import("./rideBack.ts")>("./rideBack.ts");
    assert.equal(back.STILL_RIDING_SAID, ES["Still riding. Use End ride to stop."]);
    const roam = await fresh<typeof import("./roam.ts")>("./roam.ts");
    assert.equal(roam.ROAM_NAME, ES["Roam"]);
    const group = await fresh<typeof import("./rideGroup.ts")>("./rideGroup.ts");
    assert.equal(group.LEADER_LABEL, "Líder del recorrido");
    const speech = await fresh<typeof import("./speechInput.ts")>("./speechInput.ts");
    assert.equal(speech.SPEAK_LABEL, "Hablar");
    assert.equal(speech.SPEECH_FAILED["no-speech"], "No se oyó nada. Toca Hablar e inténtalo de nuevo, o escribe el problema.");
    const computer = await fresh<typeof import("./startOnComputer.ts")>("./startOnComputer.ts");
    assert.equal(computer.COMPUTER_HEADING, "Esto parece una computadora");
    const shared = await fresh<typeof import("./sharedLocation.ts")>("./sharedLocation.ts");
    assert.equal(shared.SHARED_OPENING, "Abriendo el enlace compartido…");
    const nav = await fresh<typeof import("./navigate.ts")>("./navigate.ts");
    assert.match(nav.RIDE_TOO_LONG, /^Iniciar recorrido en un navegador es para recorridos de hasta 30 mi/);
    assert.match(nav.IPHONE_RIDE_LINE, /^Recorridos en iPhone: mantenga la pantalla encendida/);
  } finally {
    setLanguageForTest("en");
  }
});

/**
 * Each language's words for left and right, as its turn sentences write them. A sentence on the wrong side sends a rider
 * the wrong way, so a reviewer's edit that swaps them fails here (the 2026-10-29 review).
 */
const LEFT_RIGHT: Record<Exclude<Language, "en">, readonly [RegExp, RegExp]> = {
  es: [/izquierda/i, /derecha/i],
  am: [/ግራ/, /ቀኝ/],
  ar: [/يسار/, /يمين/],
  bn: [/বাঁ/, /ডান/],
  fa: [/چپ/, /راست/],
  fr: [/gauche/, /droite/],
  hi: [/बाएँ|बाईं|बाएं|बायें/, /दाएँ|दाईं|दाएं|दायें/],
  ht: [/goch/, /dwat/],
  id: [/kiri/, /kanan/],
  ja: [/左/, /右/],
  ko: [/왼|좌/, /오른|우회전/],
  ps: [/کیڼ/, /ښي/],
  pt: [/esquerda/, /direita/],
  ru: [/налево|левее|слева|влево|левой|левую/, /направо|правее|справа|вправо|правой|правую/],
  th: [/ซ้าย/, /ขวา/],
  ti: [/ጸጋም/, /የማን/],
  tr: [/(^|\s)sol/i, /(^|\s)sağ/i],
  vi: [/trái/, /(rẽ|sang|bên) phải/i],
  tl: [/kaliwa/i, /kanan/i],
  gu: [/ડાબ/, /જમણ/],
  pl: [/(^|\s)lew(o|a|ą|ej|y|ego)(?!\p{L})/iu, /(^|\s)praw(o|a|ą|ej|y|ego)(?!\p{L})/iu],
  ne: [/बायाँ/, /दायाँ/],
  it: [/sinistra/i, /destra/i],
  ur: [/بائیں/, /دائیں/],
  yue: [/左/, /右/],
  zh: [/左/, /右/],
};

test("no language swaps left and right: each turn sentence keyed left says its left word and not its right, and the reverse", async () => {
  // Turns, keep-left and keep-right, the side the destination is on, and the end-ride slide (laid out left to right).
  const sided = Object.keys(ES).filter(
    (p) =>
      /^(Left|Right|Bear (left|right)|Keep (left|right))(?![-\w])|on your (left|right)|^Slide right/.test(p) &&
      /\bleft\b/i.test(p) !== /\bright\b/i.test(p),
  );
  assert.ok(sided.length >= 25, `${sided.length} sided phrases`);
  for (const lang of LANGUAGES.filter((l): l is Exclude<Language, "en"> => l !== "en")) {
    const catalog = lang === "es" ? ES : await catalogOfFile(lang);
    const [left, right] = LEFT_RIGHT[lang];
    for (const english of sided) {
      const text = catalog[english];
      if (text === undefined) continue;
      const [says, not] = /\bleft\b/i.test(english) ? [left, right] : [right, left];
      assert.ok(says.test(text) && !not.test(text), `${lang}: "${english}" is "${text}"`);
    }
  }
});

test("turn sentences in other scripts: the stop each writes, names as they are, isolated where the page reads right to left", async () => {
  const said = async (lang: Language, words: () => string) => {
    setCatalogForTest(lang, await catalogOfFile(lang));
    setLanguageForTest(lang);
    try {
      return words();
    } finally {
      setLanguageForTest("en");
    }
  };
  assert.equal(await said("fr", () => turnWords("right", "path beside East-West Highway")), "Tournez à droite sur le sentier le long de East-West Highway.");
  assert.equal(await said("ja", () => turnWords("left", "R Street Northwest")), "左折してR Street Northwestに入ります。");
  assert.equal(await said("zh", () => exitWords({ number: 3, circle: null }, "P Street Northwest")), "在环岛从第3个出口驶出，进入P Street Northwest");
  // Arabic: the Latin name held apart from the sentence's own direction (FSI ... PDI).
  assert.equal(await said("ar", () => crossingWords("C Street", "signal")), "تقاطع مزدحم عند ⁨C Street⁩، توجد إشارة مرور.");
  // Amharic, read back to the English for a phone with no Amharic voice: the advance cue whole.
  const amharic = await said("am", () => {
    const cue = { index: 0, kind: "turn", atM: 0, text: turnWords("left", "R Street"), movement: "left", street: "R Street", severity: "red", tier: null, stop: null } as Cue;
    return cueSpoken(cue, "advance", 150);
  });
  assert.equal(amharic, "በ500 ጫማ ውስጥ፣ ወደ ግራ ታጥፈው ወደ R Street ይግቡ። የተጨናነቀ መጋጠሚያ።");
  assert.equal(englishOf(amharic, "am"), "In 500 feet, Left onto R Street. Busy junction.");
  assert.equal(fullStop("ja"), "。");
  assert.equal(fullStop("fr"), ".");
});

test("the words shown from lists (ride types, 311 problems, cuisines, capacity bands) have their Spanish (the 2026-10-28 audit, P9)", () => {
  const listed = [
    ...PRESETS.flatMap((p) => [p.label, p.summary, p.description, ...(p.spoken ? [p.spoken] : [])]),
    ...REPORT_KINDS.map((k) => k.label),
    ...CUISINE_WORDS,
    ...MASS_BANDS.flatMap((b: { name: string; short: string }) => [b.name, b.short]),
  ];
  assert.deepEqual(listed.filter((english) => !(english in ES)), []);
});

test("Spanish shows the Spanish, and what is sent or kept stays English (P9)", () => {
  const place = { id: "n1", lon: -77, lat: 38.9, kind: "r", name: "Alta Strada", cuisine: ["italian", "kosher"] } as FoodPlace;
  setLanguageForTest("es");
  try {
    assert.equal(presetLabel("group-ride"), "Paseo en grupo");
    assert.equal(presetSaid("bike-transit"), "Bicicleta propia más tren o autobús");
    // A 311 report's words are DC's, in English; the button the rider presses is in Spanish.
    assert.equal(kindLabel("pothole"), "Pothole");
    assert.equal(kindShown("pothole"), "Bache");
    // OSM's cuisine values in words; one with no Spanish word is left out, not shown raw. (The kind's label is made
    // at load, in English here.)
    assert.equal(foodKindText(place), "Restaurant: italiano");
  } finally {
    setLanguageForTest("en");
  }
  assert.equal(presetLabel("group-ride"), "Group Ride");
  assert.equal(foodKindText(place), "Restaurant: italian, kosher");
});

test("Plan is marked English and left to right for the draft languages, not for English or Spanish", () => {
  assert.deepEqual(planLanguageAttributes("en"), {});
  assert.deepEqual(planLanguageAttributes("es"), {});
  for (const lang of ["ar", "fa", "ps", "th", "zh"] as const) assert.deepEqual(planLanguageAttributes(lang), { lang: "en-US", dir: "ltr" });
});

test("inside Plan, the route's own sentences are marked back to the rider's language for the drafts", () => {
  assert.deepEqual(serverTextAttributes("en"), {});
  assert.deepEqual(serverTextAttributes("es"), {});
  assert.deepEqual(serverTextAttributes("ar"), { lang: "ar", dir: "auto" });
  assert.deepEqual(serverTextAttributes("zh"), { lang: "zh-Hans-CN", dir: "auto" });
});

test("Plan's panel and map bar carry the English mark, so a draft phone's Plan is marked English and left to right", () => {
  const app = readFileSync(join(SRC, "App.tsx"), "utf8");
  assert.match(app, /className="plan-map-bar"\s+\{\.\.\.planLanguageAttributes\(\)\}/, "the map bar");
  assert.match(app, /aria-label=\{t\("Route planner"\)\}\s+\{\.\.\.\(goMode \? \{\} : planLanguageAttributes\(\)\)\}/, "the panel, outside Go");
});

test("the voice's English of a sentence t made is the English it was made from, a street of two words too (2026-12-02 A2)", async () => {
  // Read back by pattern, "Continue on {street}." in Pashto took "R Street NW" as a {street} and a {distance}.
  const name = "R Street NW";
  for (const lang of LANGUAGES.filter((l) => l !== "en")) {
    const catalog = lang === "es" ? ES : await catalogOfFile(lang);
    const server = ((await import(`../i18n/server/${lang}.ts`)) as { SERVER: Record<string, string> }).SERVER;
    setCatalogForTest(lang, catalog, server);
    const wrong: string[] = [];
    for (const english of Object.keys(catalog)) {
      const names = places(english);
      if (!names.length) continue;
      // A phrase that is its place alone ("the {trail}" with no article) says the name, nothing to read back.
      if (!/\p{L}/u.test(catalog[english].replace(/\{\w+\}/g, ""))) continue;
      const vars = Object.fromEntries(names.map((n) => [n, name]));
      const said = t(english, vars, lang);
      const back = englishOf(said, lang);
      if (back !== t(english, vars, "en")) wrong.push(`${english} -> ${back}`);
    }
    assert.deepEqual(wrong, [], lang);
  }
});

test("a cue made of a turn inside a distance reads back whole, the turn lowered as the sentence took it", () => {
  setCatalogForTest("ps", {
    "Continue on {street}.": "په {street} دوام ورکړئ.",
    "Continue on {street} for {distance}.": "په {street} د {distance} لپاره دوام ورکړئ.",
    "In {distance}, {cue}": "په {distance} کې، {cue}",
  });
  const turn = t("Continue on {street}.", { street: "R Street NW" }, "ps");
  const cue = t("In {distance}, {cue}", { distance: "500 feet", cue: turn.charAt(0).toLowerCase() + turn.slice(1) }, "ps");
  assert.equal(englishOf(turn, "ps"), "Continue on R Street NW.");
  assert.equal(englishOf(cue, "ps"), "In 500 feet, Continue on R Street NW.");
  assert.equal(englishOf(`${turn} ${turn}`, "ps"), "Continue on R Street NW. Continue on R Street NW.");
});

test("Plan's English: inside Plan a phrase is English in the draft languages and stays Spanish in Spanish (A1)", async () => {
  setCatalogForTest("ar", { "Turns at junctions": "المنعطفات الحادة" });
  await loadLanguage("es");
  assert.equal(inPlanEnglish(true, () => t("Turns at junctions", undefined, "ar")), "Turns at junctions");
  assert.equal(inPlanEnglish(true, () => t("Turns at junctions", undefined, "es")), ES["Turns at junctions"]);
  assert.equal(inPlanEnglish(false, () => t("Turns at junctions", undefined, "ar")), "المنعطفات الحادة");
  assert.equal(t("Turns at junctions", undefined, "ar"), "المنعطفات الحادة", "Go, outside Plan");
});
