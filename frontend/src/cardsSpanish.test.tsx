// The road card and a junction's card in Spanish (the owner, 2026-12-31), as a rider reads them: the server's words
// come in Spanish (core/cards_es.py), the app's own are worded here, and a rater's note stays English, marked so.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { loadLanguage, setLanguageForTest } from "./lib/i18n.ts";
import type { RoadFact, SegmentInfo } from "./lib/roadInfo.ts";
import type { RouteResponse } from "./lib/api.ts";

// The page reloads to change language, so the words worded once as a module loads are worded in Spanish.
await loadLanguage("es");
setLanguageForTest("es");
const { RoadInfoDialog } = await import("./RoadInfoDialog.tsx");
const { IntersectionList } = await import("./IntersectionList.tsx");
const roadInfo = await import("./lib/roadInfo.ts");
const markers = await import("./lib/intersectionMarkers.ts");
const cards = await import("./lib/junctionCard.ts");
const junctions = await import("./lib/junctionFacts.ts");

const fact = (id: string, label: string, value: string, kind: RoadFact["kind"] = "record"): RoadFact => ({ id, label, value, kind, source: "OpenStreetMap", date: null, detail: "Fuente: OpenStreetMap.", input: true });
const ROAD: SegmentInfo = {
  found: true, title: "Path beside Kemp Mill Road", kind: "Calle principal", tier: 3, step: 3, open: true, osm_way_id: 1, distance_m: 3, lang: "es", narrative_lang: "es",
  narrative: "Carril compartido con autos.",
  summary: [
    { id: "stress", label: "Estrés del tráfico", value: "LTS 3 · Para ciclistas con experiencia" },
    { id: "why", label: "Por qué", value: "30 mph (48 km/h), carril compartido con autos" },
    { id: "bikes", label: "Bicis", value: "Permitidas" },
  ],
  facts: [fact("lanes", "Carriles", "2 por sentido"), fact("traffic", "Vehículos al día", "Sin conteo", "estimated")],
  evidence: { records: 1, inputs: 2, strength: "some", words: "Alguna evidencia: 1 de 2 vienen de registros" },
  sections: [{ id: "access", heading: "Acceso en bici", rows: [{ label: "Acceso en bici", value: "Abierta a bicicletas", source: "OpenStreetMap" }] }],
  attribution: ["© OpenStreetMap contributors (ODbL)"],
};
const NOTE = "Drivers pass close here.";
const ENGLISH = /\b(?:the|and|of|with|for|this|not|road|here|bikes?|traffic|from|level|about|way|day|junction|stress|start|end|costs|mapped|estimated)\b/i;

async function card(info: SegmentInfo) {
  const asked: string[] = [];
  globalThis.fetch = (async (url: string) => {
    asked.push(String(url));
    return String(url).includes("/api/segment-info") ? new Response(JSON.stringify(info), { status: 200 }) : new Response("{}", { status: 503 });
  }) as typeof fetch;
  const screen = await render(<RoadInfoDialog request={{ point: [-77, 38.9], origin: "centre" }} massRide={false} station={null} plan={{ count: 0, loop: false }} onClose={() => {}} onPlace={() => {}} />);
  const { act } = await import("react");
  await act(() => new Promise((resolve) => setTimeout(resolve, 10)));
  return { screen, asked };
}

test("the road card asks for Spanish and is Spanish, the way's own title and what is said included", async () => {
  const { screen, asked } = await card(ROAD);
  assert.ok(asked.some((url) => /segment-info\?.*&lang=es$/.test(url)));
  assert.equal(screen.container.querySelector("h2")?.textContent, "Sendero junto a Kemp Mill Road");
  assert.match(screen.container.querySelector("[role=status]")?.textContent ?? "", /^Sendero junto a Kemp Mill Road: LTS 3, para ciclistas con experiencia\.$/);
  const text = screen.text();
  for (const said of ["Calle principal, lo más cercano al centro del mapa", "Fijar como inicio", "Primero fije un inicio.", "Carril compartido con autos.", "2 por sentido", "Vía de OpenStreetMap"]) assert.ok(text.includes(said), said);
  // Plain "Allowed" and a count's "estimated" are left out, as in English.
  assert.doesNotMatch(text, /Permitidas|estimado/);
  assert.equal(screen.container.querySelectorAll("[lang=en]").length, 0);
  // Names and credits, and two links whose words belong to other screens (lib/stressLegend.ts, lib/suggestions.ts).
  const names = /Kemp Mill Road|© OpenStreetMap contributors \(ODbL\)|Street View|How stress ratings work|Suggest a change/g;
  assert.doesNotMatch(text.replace(names, ""), ENGLISH);
});

test("a rater's note on it stays English and is marked so", async () => {
  const { screen } = await card({ ...ROAD, narrative: NOTE, narrative_lang: "en", sections: [{ ...ROAD.sections[0], rows: [{ label: "Por qué", value: NOTE, source: null, lang: "en" }] }] });
  assert.deepEqual([...screen.container.querySelectorAll("[lang=en]")].map((el) => el.textContent), [NOTE, NOTE]);
});

test("a title is worded only where it says what the way is", () => {
  const { titleWords } = roadInfo;
  assert.deepEqual(["Unnamed Trail", "Sidewalk", "9th Street protected bike lane", "Service road beside East-West Highway"].map(titleWords), ["Sendero sin nombre", "Acera", "Carril bici protegido de 9th Street", "Vía de servicio junto a East-West Highway"]);
  assert.deepEqual(["Path Valley Road", "Alley Street", "Beach Drive"].map(titleWords), ["Path Valley Road", "Alley Street", "Beach Drive"]);
});

test("why a trail or a place is not offered, and what is said once one is", () => {
  const trail = { ...ROAD, mtb_trail: true, trail_open: "mtb" as const, trail_level: 3 };
  assert.equal(roadInfo.trailNotRouted(trail, { rideType: "gravel", mtbLevel: null }), "Solo las rutas de Bicicleta de montaña usan este sendero.");
  const at: [number, number] = [-77, 38.9];
  assert.equal(roadInfo.placeAtSpot([], at, "start", false).said, "Inicio fijado aquí.");
  assert.equal(roadInfo.placeAtSpot([[-77, 38], [-77, 39]], at, "via", false).said, "Parada 1 fijada aquí.");
  assert.equal(roadInfo.infoError(429), "Demasiadas consultas a la vez; espere un momento e intente de nuevo.");
});

const JUNCTION = { m: 1931, lon: -77, lat: 38.9, movement: "straight", control: "stop", severity: "red", cost_ft: 3907, time_band: "weekday_rush", reason: "Cruce de una calle de 4 carriles y 35 mph (56 km/h), señal de alto de su lado" };

test("a route's junctions, listed and on their card", async () => {
  const route = { intersections: [JUNCTION] } as unknown as RouteResponse;
  const [item] = markers.junctionItems(route);
  assert.equal(cards.cardName(item), "Estrés muy alto en la intersección, a 1.2 mi (1.9 km)");
  const body = cards.junctionCardBody(item);
  const lines = [...body.children].map((el) => el.textContent);
  assert.deepEqual(lines, [
    "Estrés muy alto", "Cruce de una calle de 4 carriles y 35 mph (56 km/h)", "Señal de alto de su lado", "A 1.2 mi (1.9 km)", "Street View",
    "Cuesta 0.74 mi tranquilas (1.19 km tranquilos)", "Más en hora pico", "Arrastre la ruta lejos de la intersección para evitarla.",
  ]);
  const { container } = await render(<IntersectionList route={route} onSelect={() => {}} />);
  assert.equal(container.querySelector("figcaption")?.textContent, "Intersecciones a vigilar: 1 de estrés muy alto");
  assert.doesNotMatch(container.textContent ?? "", ENGLISH);
});

test("a rated junction's title says its level, so its reason does not, in either language", () => {
  const rated = { level: 4, move: "cross", moves: [{ move: "cross", level: 4, wait_s: null }] };
  for (const end of ["(calificado LTS 4)", "(rated LTS 4)"]) {
    const [item] = markers.junctionItems({ intersections: [{ ...JUNCTION, rated, reason: `Cruce de una calle ${end}` }] } as unknown as RouteResponse);
    assert.equal(item.reason, "Cruce de una calle");
  }
});

const FACTS = {
  found: true, lang: "es", control: { ...fact("control", "Control", "Ninguno en el mapa", "estimated"), source: "No está en el mapa" }, control_key: "none",
  roads: [
    { name: "Main Street", level: "LTS 3", step: 3, path: false, arms: [0, 180], facts: [fact("lanes", "Carriles", "2 por sentido")] },
    { name: "Unnamed Trail", level: "LTS 1", step: 1, path: true, arms: [90, 270], facts: [] },
  ],
  evidence: ROAD.evidence, assumed: "Las esperas son estimaciones de los evaluadores.",
};

test("what a junction's rating rests on", async () => {
  const body = cards.junctionCardBody(markers.junctionItems({ intersections: [{ ...JUNCTION, control: "none", reason: "Cruce de una calle, sin semáforo en el mapa" }] } as unknown as RouteResponse)[0]);
  const asked: string[] = [];
  const fetcher = async (url: string) => {
    asked.push(url);
    return { ok: true, json: async () => FACTS };
  };
  assert.equal(await junctions.attachJunctionFacts(body, { lon: -77, lat: 38.9 }, [{ move: "cross", level: 3, wait_s: null }], null, undefined, fetcher), true);
  assert.match(asked[0], /&lang=es$/);
  // The card already says there is no signal: not twice.
  assert.equal(body.querySelector(".junction-control"), null);
  const names = [...body.querySelectorAll<HTMLElement>(".junction-facts-road-name")];
  assert.deepEqual(names.map((el) => [el.textContent, el.lang]), [["Main Street · LTS 3", "en"], ["Sendero sin nombre · LTS 1", ""]]);
  assert.deepEqual([...body.querySelectorAll("[lang=en]")].map((el) => el.textContent), ["Main Street · LTS 3"]);
  const labels = [...body.querySelectorAll("[aria-label]")].map((el) => el.getAttribute("aria-label")).join(" ");
  assert.doesNotMatch(`${body.textContent} ${labels}`.replace(/Main St(?:reet)?/g, ""), ENGLISH);
});
