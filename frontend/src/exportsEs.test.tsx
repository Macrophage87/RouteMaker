// Exports in Spanish: the PDF cue sheets, course files, lock-screen images, share card, embed and post words, whole
// sentences and none left in English. What files and devices read (GPX point names, TCX point types) stays as it is.
import { register } from "node:module";
import { after, test } from "node:test";
import assert from "node:assert/strict";
import type { DescriptionEntry } from "./lib/api.ts";
import { loadLanguage, setLanguageForTest } from "./lib/i18n.ts";
import { sampleRoute } from "./lib/courseRoute.test.fixture.ts";
import { render } from "./testSupport/render.ts";

register("./testSupport/appHooks.mjs", import.meta.url);
// Before the modules that word their constants as they load.
setLanguageForTest("es");
await loadLanguage("es");
after(() => setLanguageForTest("en"));

const { cueSheetDocument } = await import("./lib/cueSheetDocument.ts");
const { cueRows, cueSheetLine } = await import("./lib/cueSheetPdf.ts");
const { TCX_CUE_NAME_CHARS, abbreviateStreet, compileCourse, courseLine, courseParts, partsLine } = await import("./lib/course.ts");
const { deviceProfile } = await import("./lib/deviceProfiles.ts");
const { writeTcx } = await import("./lib/tcx.ts");
const { writeFit } = await import("./lib/fit.ts");
const { writeGpx } = await import("./lib/gpx.ts");
const { exportOf } = await import("./lib/gpxText.ts");
const { descriptionText } = await import("./lib/routeDescription.ts");
const lock = await import("./lib/lockScreen.ts");
const card = await import("./lib/shareCard.ts");
const { embedCode } = await import("./lib/embedCode.ts");
const { pinsOf } = await import("./post/embedData.ts");
const { stressKey } = await import("./post/embedLayers.ts");
const { wireSends } = await import("./post/sends.ts");
const { signInHref } = await import("./lib/signIn.ts");
const { ShareCardDialog } = await import("./ShareCardDialog.tsx");

const entry = (kind: DescriptionEntry["kind"], from: number, to: number, text: string, street: string | null, turn: Partial<NonNullable<DescriptionEntry["turn"]>> | null = null) =>
  ({ kind, from_m: from, to_m: to, from_mi: 0, to_mi: 0, street, tier: 1, facility: null, text, severity: kind === "avoid" ? "avoid" : null, turn: turn && { onto: street, control: null, severity: null, ...turn } }) as DescriptionEntry;

/** The sample route as the server words it in Spanish, with a turn of each kind. */
const ROUTE = sampleRoute({
  description: [
    entry("stretch", 0, 300, "De 0 a 0.2 mi: R Street Northwest, LTS 1.", "R Street Northwest"),
    entry("stretch", 300, 600, "En 0.2 mi: gire.", "sidewalk beside East-West Highway", { movement: "bear_left" }),
    entry("avoid", 600, 600, "En 0.4 mi: Intersección calificada Avoid más adelante: Dupont Circle.", "Dupont Circle"),
    entry("via", 900, 900, "En 0.6 mi: Parada 1.", null),
    entry("stretch", 1200, 1500, "En 0.7 mi: tome la salida.", "P Street Northwest", { movement: "right", exit: { number: 3, circle: "Dupont Circle Northwest" } }),
    entry("stretch", 1800, 1820, "En 1.1 mi: gire.", "Q Street Northwest", { movement: "left" }),
    entry("stretch", 1820, 3000, "En 1.1 mi: gire.", "9th Street Northwest protected bike lane", { movement: "right" }),
  ],
});
(ROUTE.description![3] as { via?: number }).via = 1;

/** Fixed English words of these exports, none of them in a name or a credit here. */
const ENGLISH = /\b(?:the|of|and|on|onto|at|then|part|page|route|left|right|cues?|start|finish|stop|road|turn|with|planned|distance|climb|descent|moving|about|miles|notes|exit|caution|walk|note|cross|data|sheet|sidewalk|bike|lane|circle's|map|high|low|marked)\b/i;
const allSpanish = (text: string) => assert.doesNotMatch(text.replaceAll("Avoid", ""), ENGLISH);

/** The PDF's text runs, unescaped (WinAnsi, read as Latin-1). */
const shown = (bytes: Uint8Array) =>
  Array.from(Array.from(bytes, (b) => String.fromCharCode(b)).join("").matchAll(/\(((?:\\.|[^\\)])*)\) Tj/g), (m) =>
    m[1].replace(/\\([0-7]{3}|.)/g, (_, e: string) => (e.length === 3 ? String.fromCharCode(parseInt(e, 8)) : e)),
  );

test("the PDF sheet and strip are wholly in Spanish, their accents drawn and their language tag es-US", () => {
  for (const kind of ["sheet", "strip"] as const) {
    const { bytes } = cueSheetDocument(ROUTE, kind);
    const text = shown(bytes);
    const whole = text.join("|");
    allSpanish(whole);
    for (const words of ["Precaución", "Página 1 de 1", "Millas (km)"]) assert.ok(whole.includes(words), whole);
    assert.ok(!text.some((run) => run.includes("?")), "no character the font lacks");
    assert.match(Buffer.from(bytes).toString("latin1"), /\/Lang \(es-US\)/);
  }
  const text = shown(cueSheetDocument(ROUTE, "sheet").bytes).join("");
  assert.match(text, /Hoja de indicaciones\. Distancia 1\.9 mi \(3\.0 km\)\. Subida 39 ft \(12 m\), bajada 26 ft \(8 m\)\. Tiempo en movimiento: unos 10 min\./);
  assert.match(text, /La acera junto a East-West Highway/);
  assert.equal(cueSheetLine(ROUTE, "sheet"), `Hoja de indicaciones PDF: ${cueRows(ROUTE, "sheet").length} indicaciones, en papel carta.`);
});

test("a circle's exit and a jog's second turn are said in Spanish", () => {
  const rows = cueRows(ROUTE, "strip");
  assert.ok(rows.some((r) => r.reason === "3.ª salida"));
  assert.deepEqual(rows.map((r) => r.then).filter(Boolean), ["luego a la derecha hacia 9th St NW, carril bici"]);
  assert.equal(abbreviateStreet("service road beside East-West Highway"), "Vía de servicio");
});

test("a course: Spanish names within the device's limit, the format's own types as they are", () => {
  const course = compileCourse(ROUTE, deviceProfile("generic"), "tcx");
  const names = course.cues.map((c) => c.name);
  assert.deepEqual([names[0], names[1], names.at(-1)], ["Inicio", "Acera", "Llegada"]);
  assert.ok(names.includes("Parada 1") && names.every((n) => Array.from(n).length <= TCX_CUE_NAME_CHARS), names.join("|"));
  allSpanish([course.name, course.notes, ...names, ...course.cues.map((c) => c.text)].join("\n"));
  const types = new Set(Array.from(writeTcx(course).matchAll(/<PointType>(\w+)</g), (m) => m[1]));
  assert.ok([...types].every((type) => ["Generic", "Left", "Right", "Danger"].includes(type)), [...types].join());
  assert.equal(courseLine(course), `Recorrido TCX para Cualquier ciclocomputador: caben las ${course.cues.length} indicaciones y los 301 puntos.`);
  const small = compileCourse(ROUTE, { ...deviceProfile("generic"), maxCues: 3 }, "fit");
  const parts = courseParts(small);
  assert.ok(parts.length > 1 && writeFit(parts[0]).length > 0);
  allSpanish([partsLine(parts), ...parts.flatMap((p) => p.cues.map((c) => c.text))].join("\n"));
});

test("a GPX file says its words in Spanish, and names its points in English, as opening it reads them", () => {
  const line = ROUTE.geometry.coordinates;
  const gpx = writeGpx(exportOf(ROUTE, [line[0], line[90], line[300]]));
  assert.match(gpx, /<name>Ruta: Diario, 1\.9 mi \(3\.0 km\)<\/name>/);
  assert.match(gpx, /Diario\. 1\.9 mi \(3\.0 km\), subida 39 ft \(12 m\), bajada 26 ft \(8 m\)\. Planeada con RouteMaker\./);
  assert.deepEqual(Array.from(gpx.matchAll(/<rtept[^>]*>\s*<name>([^<]*)</g), (m) => m[1]), ["Start", "Stop 1", "End"]);
  assert.match(descriptionText(ROUTE, "full"), /^Ruta de RouteMaker: Diario, 1\.9 mi \(3\.0 km\)\./);
});

test("the lock-screen images and their lines are in Spanish; a stop with no name says its number once", () => {
  const measure = (text: string, px: number) => text.length * px * 0.55;
  const pages = lock.lockScreenLayout(ROUTE, measure);
  const text = pages.flatMap((p) => p.lines.map((l) => l.text));
  allSpanish(text.join("\n"));
  assert.ok(text.includes("Parte 1 de 2"));
  assert.equal(text.filter((line) => line === "Parada 1").length, 1);
  assert.equal(lock.lockPartLine(1, 3, 12), "Hoja de indicaciones: parte 1 de 3 guardada (12 indicaciones). Siguiente: Descargar parte 2 de 3.");
  assert.equal(lock.lockCancelledLine(3), "No se guardó: se canceló el envío. Presione Descargar parte 1 de 3.");
});

test("the share card: its dialog, its words and its text alternative", async () => {
  assert.equal(
    card.cardAlt({ name: null, distanceM: 3000, climbM: 12, stops: 2, startShown: true, finishShown: true, profile: null, qr: true }),
    "Mapa de la ruta, 1.9 mi (3.0 km), 39 ft (12 m) de subida. Marcado: inicio, 2 paradas, llegada. Código QR del enlace compartido. RouteMaker. Mapa: © OpenStreetMap contributors (ODbL) · Protomaps.",
  );
  const line = ROUTE.geometry.coordinates;
  const source = { line, points: [line[0], line[300]], home: { label: "Casa", point: line[0] }, name: null, distanceM: 3000, climbM: 12, profile: null, homeCheck: [] };
  const screen = await render(<ShareCardDialog open source={source as never} settled keepKey="" makeLink={async () => null} onClose={() => undefined} />);
  allSpanish(screen.text());
  assert.match(screen.text(), /Ocultar la parte cerca de Casa/);
});

test("the embed and the Featured post's sends", async () => {
  assert.match(embedCode("https://x.org", "ab", 3000), /title="Mapa de la ruta, 1\.9 mi \(3\.0 km\)"/);
  const line = ROUTE.geometry.coordinates as [number, number][];
  assert.deepEqual(pinsOf({ line, stops: [line[90]] }).map((p) => p.label), ["Inicio", "Parada 1", "Llegada"]);
  assert.equal(stressKey(document).textContent, "Estrés del tráfico:Sendero fuera de la calle1 tranquila234 con mucho tráficoMejor evitar");
  const button = document.createElement("button");
  button.dataset.send = "garmin";
  const said = document.createElement("p");
  document.body.append(button, said);
  wireSends(document, said, { garmin: () => Promise.reject(new Error("no")) }, () => 0);
  button.click();
  assert.equal(said.textContent, "Enviando…");
  await new Promise((resolve) => setTimeout(resolve));
  assert.equal(said.textContent, "No se pudo enviar el recorrido. Inténtelo de nuevo.");
  assert.equal(said.lang, "es-US", "marked on the post's English page");
});

test("the sign-in links carry the app's language where the browser's could say another", () => {
  assert.equal(signInHref("/auth/login"), "/auth/login?lang=es");
  setLanguageForTest("en");
  assert.equal(signInHref("/auth/sign-ins"), "/auth/sign-ins");
  setLanguageForTest("es");
});
