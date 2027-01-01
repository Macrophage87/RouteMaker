/** Plan's notes in Spanish: whole sentences, with no English word left in them. English is each module's own test. */
import assert from "node:assert/strict";
import { test } from "node:test";
import { loadLanguage, setLanguageForTest } from "./i18n.ts";

// Before the modules are read: their constants are worded as they load.
setLanguageForTest("es");
await loadLanguage("es");
const { announceRoute, seekNote, tolerateNote } = await import("./summary.ts");
const { importGpx } = await import("./gpxImport.ts");
const { insertedSaid } = await import("./pointText.ts");
const { alertText, dotName, dotSaid, ridersSaid } = await import("./rideGroup.ts");
const { repairFoundSaid, repairText } = await import("./repair.ts");

const ENGLISH = /\b(the|of|and|is|are|this|route|routes|longer|shorter|more|than|away|from|with|your|you|at|on|to|by|file|ago|rider|riders|stop|climb|climbs|target|direct|streets?)\b/i;

test("what the hills settings did is whole Spanish sentences", () => {
  assert.equal(tolerateNote({ chosen: 1, candidates: 3, extra_climb_m: 30, extra_distance_m: -500 } as never), "0.3 mi (0.5 km) más corta, 98 ft (30 m) más de subida: elegida entre 3 rutas.");
  assert.equal(seekNote({ chosen: 1, candidates: 4, extra_climb_m: 60, extra_distance_m: 1000 } as never), "197 ft (60 m) más de subida, 0.6 mi (1.0 km) más larga: elegida entre 4 rutas.");
});

test("a stop put in is said between its neighbors, a via point by its own name", () => {
  assert.equal(insertedSaid(0, 3, false), "Se agregó: Parada 1, entre Inicio y Final.");
  assert.equal(insertedSaid(1, 3, true, "Via point"), "Se agregó: Punto de paso, entre Parada 1 y la salida.");
});

test("a planned route is announced with no English word left", () => {
  const route = {
    distance_m: 9000,
    duration_s: 2400,
    preset: "default",
    geometry: { type: "LineString", coordinates: [[-77.05, 38.9], [-77, 38.92]] },
    detour: { basis: "direct_route", level: "warning", ratio: 1.6, reference_m: 5000, extra_m: 4000, avoided_m: 1200 },
    calm_search: { limited: "time", target_distance_m: 8000, over_target_m: 1000 },
    stress_m: { "1": 3000, "3": 4000, "4": 1500, unknown: 500 },
    intersections: [],
    elevation: null,
  };
  const said = announceRoute(route as never, [[-77.05, 38.9], [-77, 38.92]]);
  assert.ok(said.length > 40, said);
  assert.doesNotMatch(said, ENGLISH);
});

test("a file that cannot be opened is explained in Spanish", async () => {
  for (const text of ["<kml/>", "%PDF-1.7", '<gpx xmlns="http://www.topografix.com/GPX/1/1" version="1.1"></gpx>']) {
    const bad = await importGpx(new Blob([text]), null);
    assert.ok(!bad.ok);
    assert.doesNotMatch(bad.message, ENGLISH);
  }
});

test("riders on a shared ride: who, how far and how long ago", () => {
  const dot = (o: object) => ({ role: "sweep", leader: false, lon: -77, lat: 38.9, alongM: 500, age_s: 40, ...o }) as never;
  assert.deepEqual(ridersSaid([dot({}), dot({ leader: true, role: "lead", alongM: 2000 })], 1000, null, true), [
    "3 ciclistas en la ruta.",
    "Líder del recorrido, 0.6 mi (1.0 km) adelante, visto hace 40 s.",
    "Ciclista más cercano atrás, 0.3 mi (0.5 km), visto hace 40 s.",
    "Escoba, 0.3 mi (0.5 km) atrás.",
  ]);
  assert.equal(dotSaid(5, dotName("sweep", 900, 100)), "Escoba, 0.5 mi (0.8 km) adelante. Visto ahora mismo.");
  const alert = { kind: "flat", label: "Llanta ponchada", text: "", lon: -77, lat: 38.9, age_s: 5, count: 2 };
  assert.equal(alertText(alert as never, [], null, 0, [-77, 38.91]), "Llanta ponchada, a 0.7 mi (1.1 km), ahora mismo. Lo reportaron 2 ciclistas.");
});

test("a repair stand: its kit, its fee and the detour to it", () => {
  const stand = { place: { kind: "stand", name: "", lon: -77, lat: 38.9, kit: "ptc", fee: "no" }, metres: 500, detour: { alongM: 3000, extraM: 640 } } as never;
  assert.equal(repairText(stand, new Date()), "Puesto de reparación: +0.4 mi (0.6 km) de desvío, saliendo de la ruta a 1.9 mi (3.0 km). Bomba, herramientas y tronchacadenas. Gratis.");
  assert.doesNotMatch(repairFoundSaid([stand], true), ENGLISH);
});
