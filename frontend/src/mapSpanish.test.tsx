// The map's own words in Spanish: legends, zoom notes, place search, federal land, hazards and the rider's forms
// (the owner, 2026-12-31: Plan and the road cards in Spanish). Whole sentences, as the rider reads them.
import { test } from "node:test";
import assert from "node:assert/strict";
import { createElement as h } from "react";
import { ES } from "./i18n/es.ts";
import { loadLanguage, setLanguageForTest } from "./lib/i18n.ts";
import { render } from "./testSupport/render.ts";

// Before the modules load: their constants are worded as they load.
await loadLanguage("es");
setLanguageForTest("es");

/** English words no Spanish sentence here holds. */
const ENGLISH = /\b(the|and|of|with|from|your|roads?|trails?|streets?|lanes?|paths?|stress|busy|only|not|show|shows|zoomed|tap|rated|route|routes)\b/i;

test("the zoom notes are whole Spanish sentences, no English word left at any zoom", async () => {
  const { StressZoomNotes, stressZoomNotice } = await import("./lib/stressLegend.ts");
  const screen = await render(h(StressZoomNotes, { zoom: 12, shown: true }));
  assert.doesNotMatch(screen.text(), ENGLISH);
  assert.match(screen.text(), /El mapa está en el zoom 12\./);
  await screen.unmount();
  for (const zoom of [3, 7, 9, 10, 11, 13, 16]) assert.doesNotMatch(stressZoomNotice(zoom, true) ?? "", ENGLISH);
});

test("the legend: levels, surfaces and what a tap does, no English word left; Avoid stays Avoid", async () => {
  const { StressLegend } = await import("./lib/stressLegend.ts");
  const { ratingWords } = await import("./lib/stepWords.ts");
  const screen = await render(h(StressLegend, { facilities: new Set(["path", "protected", "painted"]), zoom: 12, shown: true }));
  // The link names the English page's language itself.
  assert.doesNotMatch(screen.text(), ENGLISH);
  assert.match(screen.text(), /Estrés alto: tráfico intenso y rápido/);
  assert.match(screen.text(), /\bAvoid\b/);
  assert.doesNotMatch(screen.text(), /Evitar/);
  await screen.unmount();
  assert.equal(ratingWords("Avoid"), "Avoid");
  assert.equal(ratingWords("Fine for adults"), "Bien para adultos");
});

test("every table the map words by its English has its Spanish", async () => {
  const { STEP_WORDS } = await import("./lib/stepWords.ts");
  const { JUNCTION_LEVELS, DIRECTION_WORDS } = await import("./lib/junctionSuggest.ts");
  const { FEDERAL_STYLE } = await import("./lib/federalLand.ts");
  const { MTB_LEVELS } = await import("./stressStyle.js");
  const phrases = [
    ...Object.values(STEP_WORDS).filter((words) => words !== "Avoid"),
    ...JUNCTION_LEVELS.map((level) => level.words),
    ...Object.values(DIRECTION_WORDS),
    ...Object.values(FEDERAL_STYLE).flatMap((style) => [style.label, style.describe, style.cue]),
    ...MTB_LEVELS.map((level: { scale: string }) => level.scale),
  ];
  assert.deepEqual(phrases.filter((phrase) => !(phrase in ES)), []);
});

test("a stop on federal land, a hazard on the route and a trail's card", async () => {
  const { stopWarning } = await import("./lib/federalStops.ts");
  assert.equal(
    stopWarning("Final", { name: "Lincoln Park", agency: "National Park Service", kind: "nps", near: false } as never),
    "Final está dentro de Lincoln Park, a cargo de National Park Service. Terreno federal: consulte qué permisos hacen falta para reunirse aquí.",
  );
  const { hazardsSaid } = await import("./lib/massHazards.ts");
  const span = { level: "warning", level_name: "Warning", road: "Oak Street", from_m: 1000, to_m: 1300, reason: "Deep holes" };
  assert.equal(
    hazardsSaid({ mass_hazards: [span] } as never),
    "Esta ruta pasa por 1 peligro marcado por ciclistas: Advertencia en Oak Street. Está en las indicaciones.",
  );
  const { trailHoverWords } = await import("./lib/featureHover.ts");
  const card = trailHoverWords({ mtb: true, atv: true });
  assert.deepEqual([card.title, card.detail], ["Sendero de bicicleta de montaña", "Compartido con ATV. Sin calificar: el mapa no indica la dificultad de este sendero"]);
});

test("the suggestion forms: the slider, their own checks and the server's answers", async () => {
  const { quickValueText, quickProblem } = await import("./lib/suggestions.ts");
  const { serverSaid } = await import("./lib/serverSaid.ts");
  assert.equal(quickValueText(2.5), "Entre 2 y 3: Bien para la mayoría de los adultos con confianza al pedalear");
  assert.equal(quickValueText(5), "Avoid");
  assert.equal(quickProblem(3, 2, [], "")?.message, "Elija al menos un motivo.");
  assert.equal(
    serverSaid("Thanks. Your suggestion for Oak Street was sent to the map's admins. Nothing changes on the map until one of them reviews it."),
    "Gracias. Su sugerencia para Oak Street se envió a los administradores del mapa. Nada cambia en el mapa hasta que uno de ellos la revise.",
  );
  assert.equal(serverSaid("That is the road's level already."), "La calle ya tiene ese nivel.");
});

test("the right-click menu's words", async () => {
  const { SPOT_ACTION_TEXT, NO_ROAD_HINT, infoError } = await import("./lib/roadInfo.ts");
  assert.equal(SPOT_ACTION_TEXT.start, "Fijar como inicio");
  assert.equal(SPOT_ACTION_TEXT.end, "Fijar como final");
  assert.match(NO_ROAD_HINT, /^No hay calle ni sendero a menos de unos .+ de este punto\.$/);
  assert.equal(infoError(400), "Este punto está fuera del área que cubre RouteMaker.");
});
