// The closure cards, the stations, the transit notes and the server's refusals in Spanish (the owner, 2026-12-31).
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { loadLanguage, setLanguageForTest } from "./lib/i18n.ts";

await loadLanguage("es");
setLanguageForTest("es");
// Loaded in Spanish, as a page is: their labels are worded as they load.
const { ClosureDialog } = await import("./ClosureDialog.tsx");
const { NearbyStations } = await import("./NearbyStations.tsx");
const map = await import("./lib/closureMap.ts");
const { reroutedSaid } = await import("./lib/closureCheck.ts");
const { serverSaid } = await import("./lib/serverSaid.ts");
const { describeError } = await import("./lib/api.ts");
const { tripNotes } = await import("./lib/transit.ts");
const { stationTimeRows, liveRows } = await import("./lib/stationTimes.ts");
const { vehicleMark, vehicleShown } = await import("./lib/nextVehicle.ts");
const { closedReason } = await import("./lib/railClosures.ts");

/** Words no Spanish sentence of ours holds. */
const ENGLISH = /\b(the|closed|road|your|route|until|through|today|tomorrow|from|to|and|is|dock|away|lane|full|nearest|station|stations|planner|closures?|again|park)\b/i;

const item = (over = {}) =>
  ({
    id: "mpd-1", source: "mpd", source_name: "MPD advisory", url: null, kind: "closed", severity: "red", title: "G St NW: cerrada", road: "G St NW",
    when_text: "Cerrada hasta el 20 de oct", start: null, end: null, effect: "routed_round", delay_s: 240, effect_text: "El desvío suma unos 4 min",
    can_bypass: true, bypassed: false, from_m: null, to_m: null, point: [-77, 38.9], line: [], ...over,
  }) as unknown as import("./lib/closureMap.ts").ClosureItem;

test("a closure's card and its sign's name, whole, in Spanish", () => {
  const card = map.closureCard(item());
  assert.deepEqual(
    [card.heading, card.what, card.when, card.effect, card.source.name, card.action?.label],
    ["Calle cerrada hasta el 20 de oct", "G St NW", "", "El desvío suma unos 4 min", "Fuente: MPD advisory", "Pasar de todos modos"],
  );
  assert.equal(map.closureMarkerName(item()), "Calle cerrada: G St NW. El desvío suma unos 4 min");
  assert.equal(map.closureCard(item({ bypassed: true })).action?.label, "Deshacer: volver a rodearlo");
  const soon = item({ soon: "hoy 9 pm", when_text: "Cerrada hoy 9 pm hasta mañana 5 am", effect: "none", effect_text: "Abierta hasta entonces." });
  assert.equal(map.closureCard(soon).heading, "La calle cierra más tarde hoy");
  assert.equal(map.soonLabel(soon), "Hoy 9 pm");
  assert.equal(map.closureCard(item({ soon: "mañana", when_text: "Cerrada mañana" })).when, "");
  assert.equal(map.closureCard(item({ kind: "lane", soon: "mañana" })).heading, "Carril bici bloqueado desde mañana");
  for (const over of [{}, { kind: "lane" }, { kind: "penalty" }, { winter: true }, { effect: "possible" }, { effect: "possible", kind: "lane" }, { bypassed: true }, { soon: "hoy 9 pm" }]) {
    const made = map.closureCard(item(over));
    const said = [made.heading, made.what, made.when, made.effect, made.action?.label ?? "", map.closureMarkerName(item(over))].join(" ").replaceAll("G St NW", "");
    assert.doesNotMatch(said, ENGLISH);
  }
  assert.doesNotMatch(map.closuresMarkerName([item(), item(), item(), item()]).replaceAll("G St NW", ""), ENGLISH);
});

test("an agency's own words stay English, and say so", () => {
  const card = map.closureCard(item({ title: "Police activity: streets closed", title_lang: "en" }));
  assert.equal(card.whatLang, "en");
  const notice = { id: "n", source: "nps", source_name: "NPS", title: "Trail closed", text: "The trail is closed.", url: null, area: "x", area_name: null, point: null, category: null, when_text: "Sin fechas" };
  const park = map.noticeCard(notice);
  assert.deepEqual([park.heading, park.whatLang, park.effectLang], ["Verifique antes de ir: parque", "en", "en"]);
});

test("the map's closures are asked for in the page's language", () => {
  const view = { west: -77.05, south: 38.89, east: -77.03, north: 38.91 };
  assert.match(map.areaClosuresPath(view, 14) ?? "", /&lang=es$/);
  setLanguageForTest("en");
  assert.doesNotMatch(map.areaClosuresPath(view, 14) ?? "", /lang/);
  setLanguageForTest("es");
});

test("the closure dialog, its agency title marked English", async () => {
  const closure = { id: "a", kind: "closed" as const, road: null, from_m: 644, to_m: 1287, end: null, source: "mpd", text: "", when_text: "Cerrada hasta el 20 de oct", source_name: "MPD", url: null };
  const ask = { why: "ride" as const, unchecked: null, closures: [{ ...closure, title: "G St NW: cerrada" }, { ...closure, id: "b", title: "Streets closed near G St", title_lang: "en" as const }] };
  const screen = await render(<ClosureDialog ask={ask} onReroute={() => {}} onAnyway={() => {}} onCancel={() => {}} />);
  const [ours, theirs] = screen.container.querySelectorAll("strong");
  assert.deepEqual([ours.textContent, ours.getAttribute("lang")], ["G St NW", null]);
  assert.deepEqual([theirs.textContent, theirs.getAttribute("lang")], ["Streets closed near G St", "en"]);
  const said = [...screen.container.querySelectorAll("h2, p, button")].map((e) => e.textContent ?? "").filter((words) => !/ mi \(|Streets closed/.test(words));
  assert.doesNotMatch(said.join(" "), ENGLISH);
  assert.equal(reroutedSaid(3, 1), "La ruta ahora rodea 2 de 3 cierres. No se encontró cómo rodear los demás.");
});

test("the nearby stations' list", async () => {
  const station = { station_id: "s1", name: "3rd & H St NE", lon: -77, lat: 38.9, percent_full: 82, distance_m: 320, bikes: 9, ebikes: 1, docks: 2, extra_m: 160, on_the_way: false };
  globalThis.fetch = (async () => new Response(JSON.stringify({ action: "pickup", availability: "live", stations: [station], credit: "" }))) as typeof fetch;
  const screen = await render(<NearbyStations points={[[-77.04, 38.91], [-77, 38.9]]} pins={{}} startOnly onChoose={() => {}} />);
  assert.ok(screen.button("3rd & H St NE, 82% llena: 8 clásicas, 1 eléctrica, 2 anclajes libres, 0.2 mi (320 m), agrega 520 ft (160 m) en bicicleta"));
  assert.doesNotMatch(screen.text(), ENGLISH);
});

test("a station's times, WMATA's own alert marked English", () => {
  const line = { system: "MARC", line: "Penn Line", mode: "rail", kind: "next", every_min: null, toward: "Baltimore", time: "5:42 pm", today: true };
  const rows = stationTimeRows([line, { ...line, line: "Camden Line", kind: "none", time: null }] as never);
  assert.deepEqual(rows.map((r) => r.shown), ["🚆Penn hacia Baltimore 5:42 pm, según horario", "🚆Camden hacia Baltimore: no hay más trenes hoy"]);
  const [every] = stationTimeRows([{ ...line, system: "Metro", line: "Red Line", mode: "metro", kind: "every", every_min: 8 }] as never);
  assert.deepEqual([every.shown, every.spoken], ["🔴 Red Line: cada 8 min, según horario", "Red Line cada 8 minutos, según horario"]);
  const live = liveRows({ trains: [{ line: "Red Line", toward: "Shady Grove", when: "arriving, 9 min" }], elevators: [{ where: "x", words: "Elevator out at Union Station: carry your bike on the stairs." }], alerts: ["Red Line: single tracking"], credit: "Data: WMATA" } as never);
  assert.deepEqual(live.map((r) => [r.spoken, r.lang]), [
    ["Red Line hacia Shady Grove llegando, 9 minutos, en tiempo real", undefined],
    ["Ascensor fuera de servicio en Union Station: lleve la bici por las escaleras.", undefined],
    ["Red Line: single tracking", "en"],
    ["Data: WMATA", undefined],
  ]);
  const bus = { kind: "bus", text: "Bus 52 is 0.8 mi away (1.3 km), 3 stops back.", label: "", point: [0, 0], away: 3, credit: "Data: WMATA" } as never;
  assert.equal(vehicleShown(bus), "El autobús 52 está a 0.8 mi (1.3 km), 3 paradas antes de la suya. (Data: WMATA, en tiempo real)");
  assert.equal(vehicleMark(bus)?.label, "Próximo autobús: El autobús 52 está a 0.8 mi (1.3 km), 3 paradas antes de la suya (Data: WMATA, en tiempo real)");
  const penn = { id: "p", metro: [], penn: true } as never;
  assert.equal(closedReason(penn, { metro: true, marc: true }, new Map([["p", { marc: "no MARC weekend service" }]])), "sin servicio de MARC en fin de semana");
});

test("a transit trip's notes are sorted by their English and said in Spanish", () => {
  const notes = ["VRE Manassas Line: no service at this time.", "MARC Penn Line: no bikes on board at this time.", "Metro: use the elevators and a car's end doors.", "Tide: no bikes weekdays 6-9:30 am or 4-7 pm, but on holidays."];
  const said = tripNotes({ notes, note_kinds: ["idle", "idle", "rule", "shown"], steps: [{ lines: ["Penn Line"] }] } as never);
  assert.deepEqual(said, {
    shown: ["MARC Penn Line: no se admiten bicicletas a bordo a esta hora.", "Tide: sin bicicletas entre semana de 6 a 9:30 am ni de 4 a 7 pm, salvo en feriados."],
    steps: ["Metro: use los ascensores y las puertas de los extremos del vagón."],
  });
});

test("a refusal is known by its English and shown in Spanish", () => {
  const said = (status: number, error: string, code?: string) => describeError(status, { error, code }, null);
  const long = said(400, "the route is too long for the router to plan in one request; split it into shorter parts");
  assert.deepEqual([long.kind, long.message], ["too-long", "La ruta es demasiado larga para planearla de una vez; divídala en partes más cortas."]);
  assert.equal(said(400, "points: Value error, point 1 is outside the area this map covers").message, "Uno de los puntos está fuera del área que cubre este mapa. Muévalo de nuevo hacia adentro.");
  assert.match(said(400, "Bikeshare does not plan loops").message, /Con bicicletas compartidas no se planean circuitos/);
  const joins = said(422, 'No route joins these points on this preset. With "Keep to roads, not trails" on, this ride uses only roadways, and there may be no roadway-legal connection between two points.');
  assert.match(joins.message, /Con "Solo calles, sin senderos" activado/);
  assert.equal(said(503, "Planning this long ride ran out of time. Try again in 30 seconds, or split it into shorter parts.", "long_ride_timed_out").message, "Se acabó el tiempo para planear este recorrido largo. Intente de nuevo en 30 segundos, o divídalo en partes más cortas.");
  for (const error of [long, joins]) assert.doesNotMatch(error.message, ENGLISH);
});

test("words with no Spanish, and any other language, stay as they came", () => {
  assert.equal(serverSaid("A refusal nobody has put in the catalog."), "A refusal nobody has put in the catalog.");
  assert.equal(serverSaid("No hay camino a pie."), "No hay camino a pie.");
  setLanguageForTest("en");
  assert.equal(serverSaid("Suggestions are not open to your account."), "Suggestions are not open to your account.");
  assert.equal(describeError(400, { error: "Bikeshare does not plan loops" }, null).message, "The planner could not use these points: Bikeshare does not plan loops. Try another start or destination.");
  setLanguageForTest("es");
});
