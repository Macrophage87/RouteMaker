// The route's charts, the climbs and the Mass Ride figures on a Spanish page: whole sentences, and no English word left
// in what each shows, names for a screen reader included. Loaded in the page's own order: the language, then the app.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { loadLanguage, setLanguageForTest } from "./lib/i18n.ts";
import type { ProfileCrossing, RouteProfile, RouteResponse } from "./lib/api.ts";
import type { Climb } from "./lib/climbs.ts";

setLanguageForTest("es");
await loadLanguage("es");
const chart = await import("./lib/profileChart.ts");
const { ElevationChart } = await import("./ElevationChart.tsx");
const { ClimbCardView, climbEndName, profileEnds, rideClimbEdit } = await import("./lib/climbCard.ts");
const { climbHoverWords } = await import("./lib/featureHover.ts");
const { climbAlongCount, climbAlongText, climbNamedLabel } = await import("./lib/climbs.ts");
const { ClimbsLayerControls } = await import("./lib/climbsLegend.ts");
const { CapacityFigures, MassLegend, MassZoomNotes } = await import("./lib/massLegend.ts");
const { massBandsSaid, capacityDescription, capacitySummary } = await import("./lib/massCapacity.ts");
const { hazardLines, hazardsSaid } = await import("./lib/massHazards.ts");
const { steepGradesSaid, SteepGradeKey } = await import("./lib/steepGrades.ts");
const { TrailProfileBody, trailProfileSummary } = await import("./lib/trailProfile.ts");
const { summaryRows } = await import("./lib/rideStats.ts");
const { formatMileRange } = await import("./lib/format.ts");

const MILE = 1609.344;
const LINE = { type: "LineString", coordinates: [[-77, 38.9], [-77.01, 38.9]] };

/** English words that no Spanish sentence here has (names in the fixtures are Spanish-looking or single letters). */
const ENGLISH =
  /\b(the|of|at|and|with|for|from|to|is|are|was|were|not|none|on|by|its?|along|about|under|over|near|ahead|next|riders?|corkers?|routes?|roads?|streets?|trails?|paths?|miles?|feet|meters|grades?|climbs?|hills?|junctions?|intersections?|lanes?|level|stress|steep(est)?|uphill|downhill|calm|busy|dirt|gravel|unpaved|elevation|category|hazards?|capacity|narrowest|known|needed|checked|rated|key|legend|zoom in|section|north|south|east|west|up|down)\b/i;

/** Everything a rider or a screen reader gets: the text, and each name, value and description. */
function allText(root: Element): string {
  const attributes = [...root.querySelectorAll("*")].flatMap((el) => ["aria-label", "aria-valuetext", "title", "alt"].map((name) => el.getAttribute(name) ?? ""));
  const texts: string[] = [];
  const walk = (node: Node) => {
    if (node.nodeType === 3) texts.push(node.textContent ?? "");
    node.childNodes.forEach(walk);
  };
  walk(root);
  return [...texts, ...attributes].filter((s) => s.trim()).join("\n");
}

function noEnglish(text: string, allow: readonly string[] = []): void {
  const plain = allow.reduce((s, name) => s.replaceAll(name, ""), text);
  for (const line of plain.split("\n")) assert.doesNotMatch(line, ENGLISH, line);
}

/** The credits, kept as their owners write them. */
const CREDITS = ["DC Open Data, Roadway Block", "DC Bike Party", "OpenStreetMap", "Bikeshare", "CC BY 4.0"];

function crossing(m: number, over: Partial<ProfileCrossing> = {}): ProfileCrossing {
  return { m, street: "M", severity: null, control: "signal", lanes: 2, crossed_tier: 3, kind: "crossing", corkers_needed: true, oneway: false, ...over };
}

function stressRoute(): { route: RouteResponse; profile: RouteProfile } {
  const n = Math.round((2 * MILE) / 30) + 1;
  const m = Array.from({ length: n }, (_, i) => Math.min(i * 30, 2 * MILE));
  const profile: RouteProfile = {
    interval_m: 30,
    m,
    elevation_m: m.map((d) => 20 + d * 0.01),
    grade_pct: m.map((d) => (Math.abs(d - MILE) < 100 ? -6 : 2)),
    climbs: [{ from_m: 0, to_m: MILE, gain_m: 40, avg_grade_pct: 3, max_grade_pct: 6, tier: 3 }] as unknown as RouteProfile["climbs"],
    calm: {
      window_m: Math.round(MILE),
      ratio: m.map((d) => (Math.abs(d - MILE) <= MILE / 2 ? 3.2 : 1)),
      steps: [
        { from_m: 0, to_m: 1500, ratio: 1, tier: 2 },
        { from_m: 1500, to_m: 2 * MILE, ratio: 3, tier: 5 },
      ],
      points: [
        { m: Math.round(MILE), calm_m: 1006, kind: "junction", severity: "red" },
        { m: Math.round(MILE) + 50, calm_m: 300, kind: "junction", severity: "orange" },
      ],
      total_calm_m: 4000,
      rated_m: Math.round(2 * MILE),
      junctions_counted: false,
      bands: [2.67, 9.34],
      estimate: true,
    },
  };
  const spans = [
    { from_m: 0, to_m: 800, tier: 1, facility: "path" },
    { from_m: 800, to_m: 1500, tier: 1, facility: "path", unpaved: true, rough: true },
    { from_m: 1500, to_m: 2000, tier: 3, facility: "none", unpaved: true, rough: false },
    { from_m: 2000, to_m: 2 * MILE, tier: 5, facility: "none" },
  ];
  const route = { preset: "default", distance_m: 2 * MILE, geometry: LINE, stress_spans: spans } as unknown as RouteResponse;
  return { route, profile };
}

function massRoute(over: Partial<RouteProfile> = {}): { route: RouteResponse; profile: RouteProfile } {
  const length = 3 * MILE;
  const m = Array.from({ length: 162 }, (_, i) => Math.min(i * 30, length));
  const profile = {
    interval_m: 30,
    m,
    elevation_m: m.map((d) => 30 + d * 0.01),
    grade_pct: m.map((_, i) => (i < 20 ? 3 : -5)),
    climbs: [{ from_m: 0, to_m: 600, gain_m: 20, avg_grade_pct: 3, max_grade_pct: 5, tier: 2, capacity_drop_pct: 52, min_riders_per_min: 50 }],
    riders_per_min: m.map((d) => (d < 600 ? 50 : 190)),
    level_riders_per_min: m.map(() => 198),
    flow: { narrowest_riders_per_min: 50, narrowest_m: 300, typical_riders_per_min: 190, cruise_pace_ms: 3.13, default_level_riders_per_min: 198 },
    avoid: [{ from_m: 2000, to_m: 2200 }],
    unchecked: [{ from_m: 4000, to_m: 4300 }],
    crossings: [
      crossing(500, { street: null, severity: "red" }),
      crossing(700, { control: "none", approach_lanes: 2 } as Partial<ProfileCrossing>),
      crossing(1400, { control: "cross_stop", kind: "joining", corkers_needed: false }),
      crossing(3000, { severity: "orange", oneway: true }),
    ],
    crossings_complete: true,
    ...over,
  } as unknown as RouteProfile;
  const spans = [
    { from_m: 0, to_m: 2000, tier: 2, facility: "none", rpm: 90 },
    { from_m: 2000, to_m: 2200, tier: 5, facility: "none" },
    { from_m: 2200, to_m: length, tier: 2, facility: "none", rpm: 250 },
  ];
  return { route: { preset: "mass-ride", distance_m: length, geometry: LINE, stress_spans: spans } as unknown as RouteResponse, profile };
}

const climb = (over: Partial<Climb> = {}): Climb => ({
  id: "a", category: "4", lengthM: 1300, gainM: 80, gradePct: 6.2, lon: -77, lat: 38.91, line: [[-77, 38.9], [-77, 38.91]], surface: "gravel", busy: true, ...over,
});

test("the elevation and stress chart: its reading, summary, key and tables in Spanish, whole", async () => {
  const { route, profile } = stressRoute();
  assert.equal(
    chart.readingAt(route, profile, 1000).text,
    "Milla 0.6: elevación 98 pies (30 metros), pendiente de 2%, sendero de tierra sin tráfico. En la milla alrededor: 3.2 millas tranquilas por milla, nivel LTS 3, Avoid cerca. Siguiente intersección a vigilar: estrés muy alto, en la milla 1.0.",
  );
  const summary = chart.summaryText(route, profile);
  assert.match(summary, /Máxima pendiente: 6% cuesta abajo en la milla 1\.0\. 1 subida sostenida, en la tabla\./);
  assert.match(summary, /Estrés de tráfico en la ruta: 25% sendero sin tráfico, 22% sendero de tierra sin tráfico, 16% grava, LTS 3, 38% Avoid\./);
  assert.match(summary, /LTS 3 o peor empieza en las millas 0\.9 y 1\.2\./);
  assert.match(summary, /, con 1 intersección de estrés muy alto\./);
  const screen = await render(<ElevationChart route={route as never} profile={profile} />);
  noEnglish(allText(screen.container), CREDITS);
});

test("the Mass Ride charts: riders, corkers and elevation in Spanish, whole, with the ride's corkers leading", async () => {
  const { route, profile } = massRoute();
  const load = chart.corkerLoad(profile, 3 * MILE, 500);
  const leads = chart.massLeads(route, profile, load, 500);
  assert.match(leads.corkers.lead, /^Al menos unos \d+ cortadores para el paseo: 2 veces el máximo a la vez, para que puedan ir adelantándose; la cuenta puede ser baja, porque parte de la ruta no se revisó/);
  assert.match(leads.riders.lead, /^Lo más estrecho en plano: unos 90 ciclistas por minuto \(justo\), en la milla 0\.0\.|^Lo más estrecho: /);
  assert.match(
    chart.massReadings(route, profile, load, 300, 500).riders,
    /^Milla 0\.2: pendiente de 3%, unos 50 ciclistas por minuto \(cuello de botella, más lento por la subida, por debajo de los 100 propuestos para 500 ciclistas\)\. Siguiente: una calle sin nombre en la milla 0\.3, hacen falta 2 cortadores\.$/,
  );
  for (const over of [{}, { crossings_complete: false }, { crossings: null }, { crossings: [] }, { flow: null }] as Partial<RouteProfile>[]) {
    const shown = massRoute(over);
    const screen = await render(<ElevationChart route={shown.route as never} profile={shown.profile} rideSize={500} />);
    noEnglish(allText(screen.container), CREDITS);
  }
});

test("the climbs layer, its list and the climb card, a climb's joining words in Spanish and its names as they are", async () => {
  const named = climb({ name: "Ridge Road up Sugarloaf Mountain" });
  assert.equal(climbNamedLabel(climb()), "Subida de categoría 4, 0.8 millas (1.3 km) al 6.2%");
  assert.equal(climbNamedLabel(named), "Ridge Road hacia Sugarloaf Mountain, Subida de categoría 4, 0.8 millas (1.3 km) al 6.2%");
  assert.equal(climbEndName(climb({ category: "HC" }), "Bottom"), "Base de una subida de categoría especial (HC)");
  assert.equal(climbEndName(climb({ name: "Climb near Thurmont" }), "Top"), "Cima de la subida cerca de Thurmont");
  assert.equal(climbEndName(climb({ name: "Sugarloaf Mountain climb" }), "the top"), "la cima de la subida a Sugarloaf Mountain");
  assert.equal(climbHoverWords(named).detail, "Categoría 4, 0.8 millas (1.3 km) al 6.2%, sube 262 ft (80 m)");
  const items = [{ climb: climb(), startM: 2000, summitM: 3300 }, { climb: climb({ id: "b", category: "HC" }), startM: 5000, summitM: 6000 }];
  assert.equal(climbAlongCount(items), "2 subidas en su ruta: 1 de categoría especial (HC), 1 de categoría 4.");
  assert.match(climbAlongText(items[0]), /^A 1\.2 mi \(2\.0 km\): Subida de categoría 4, .* Desnivel de 262 ft \(80 m\)\. En su mayoría grava o tierra\. En su mayoría por calles con mucho tráfico \(LTS 3 o más\)\.$/);
  const edit = rideClimbEdit([[-77.1, 38.9], [-77.2, 38.9]], { bottom: [-77, 38.9], top: [-77, 38.91] }, false);
  assert.equal("said" in edit && edit.said, "Parada 1: en la base de la subida. Parada 2: en la cima.");
  assert.deepEqual(profileEnds([-77, 38.9], [-77.01, 38.91]), { start: "SE", end: "NO", words: "Va de sureste a noroeste." });

  const nothing = () => undefined;
  const layer = await render(<ClimbsLayerControls on onChange={nothing} status="ready" items={items} from="4" onFromChange={nothing} />);
  noEnglish(allText(layer.container));
  const profile = { id: "a", category: "4", length_m: 1300, gain_m: 80, avg_grade_pct: 6.2, max_grade_pct: 9, interval_m: 650, m: [0, 650, 1300], elevation_m: [10, 50, 90], grade_pct: [6, 9, 6] };
  for (const state of [{ kind: "ready" as const, profile }, { kind: "loading" as const }, { kind: "none" as const }, { kind: "error" as const }]) {
    const card = await render(<ClimbCardView climb={climb({ unpaved: true })} state={state} uid="c" onRide={nothing} />);
    noEnglish(allText(card.container));
  }
});

test("a trail's profile: its words, and which way a one-way one is ridden", async () => {
  const profile = { way: 1, length_m: 1000, gain_m: 37, loss_m: 24, max_grade_pct: 14, interval_m: 500, m: [0, 500, 1000], elevation_m: [10, 50, 30], grade_pct: [6, 9, -6], start: [-77, 38.91] as [number, number], end: [-77, 38.9] as [number, number] };
  assert.equal(trailProfileSummary(profile), "Este tramo: 0.6 mi (1.0 km), sube 121 ft (37 m), baja 79 ft (24 m), máxima pendiente 14%.");
  const oneWay = await render(<TrailProfileBody state={{ kind: "ready", profile: { ...profile, oneway: "forward" } }} uid="t" />);
  assert.match(allText(oneWay.container), /Un solo sentido: de norte a sur\./);
  noEnglish(allText(oneWay.container));
  const loop = await render(<TrailProfileBody state={{ kind: "ready", profile: { ...profile, start: null, end: null, oneway: "forward" } }} uid="t" />);
  assert.match(allText(loop.container), /Un solo sentido: de izquierda a derecha\./);
});

test("the Mass Ride map's legend, bands, hazards and the capacity sentence", async () => {
  assert.equal(
    massBandsSaid(12),
    "Se muestran las calles de nivel muy amplio y bueno (120 o más ciclistas por minuto). Acerque el mapa para ver las de nivel justo y cuello de botella (zoom 14).",
  );
  assert.match(massBandsSaid(10) ?? "", /^Se muestran solo las calles de nivel muy amplio \(200 o más ciclistas por minuto\), de 0\.5 mi \(0\.8 km\) o más\. Acerque el mapa para ver las de nivel bueno \(zoom 12\), luego las de nivel/);
  const { route } = massRoute();
  noEnglish(capacityDescription(capacitySummary(route.stress_spans)!));
  const hazard = { from_m: 966, to_m: 1287, level: "warning", level_name: "Warning", road: "Oak", reason: "hoyos" };
  const hazards = { mass_hazards: [hazard, { ...hazard, level: "caution", level_name: "Caution", road: "an unnamed road" }] } as never;
  assert.deepEqual(hazardLines(hazards), [
    "2 peligros marcados por ciclistas en esta ruta, en el orden del recorrido:",
    "Advertencia en Oak, 0.6 a 0.8 mi (1.0 a 1.3 km): los ciclistas tuvieron problemas graves aquí. Motivo de los ciclistas: hoyos",
    "Precaución en una calle sin nombre, 0.6 a 0.8 mi (1.0 a 1.3 km): los ciclistas tuvieron problemas aquí. Motivo de los ciclistas: hoyos",
  ]);
  assert.equal(hazardsSaid(hazards), "Esta ruta pasa por 2 peligros marcados por ciclistas: Advertencia en Oak, Precaución en una calle sin nombre. Están en las indicaciones.");
  assert.equal(formatMileRange(1931, 2022), "1.2 mi (1.9 km), durante 300 ft (91 m)");
  const legend = await render(
    <div>
      <MassLegend />
      <MassZoomNotes zoom={12} shown />
      <CapacityFigures route={route} />
    </div>,
  );
  assert.match(allText(legend.container), /Líneas negras de raya y punto a los lados\./);
  noEnglish(allText(legend.container), CREDITS);
});

test("steep grades, said and in the key, and the ride summary's figures", async () => {
  const steep = [{ level: "steep", grade_pct: 6, direction: "up" }, { level: "very_steep", grade_pct: 10, direction: "down" }];
  assert.equal(steepGradesSaid({ steep_grades: steep } as never), "2 pendientes empinadas de más de 5%, 1 de más de 8%. La mayor: 10% cuesta abajo.");
  for (const preset of ["mass-ride", "cargo", "ebike"]) {
    const key = await render(<SteepGradeKey preset={preset} />);
    noEnglish(allText(key.container));
  }
  const rows = summaryRows({ startedAt: 0, movingMs: 600_000, distanceM: 3000, climbM: 20 } as never, 900_000);
  assert.deepEqual(rows.map((row) => row.name), ["Distancia", "Tiempo en movimiento", "Velocidad media", "Tiempo total", "Desnivel subido"]);
});
