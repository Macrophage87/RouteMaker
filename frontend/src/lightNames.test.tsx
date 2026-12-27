// The page's colors (lib/themeClock.ts, imported by main.tsx) load the light times before the language's catalog, so
// "Sunset" and "Dusk" stayed English in every language. Loaded here in the page's own order, in Spanish.
import { test } from "node:test";
import assert from "node:assert/strict";
import "./lib/themeClock.ts";
import { loadLanguage, setLanguageForTest } from "./lib/i18n.ts";

setLanguageForTest("es");
await loadLanguage("es");
const { render } = await import("./testSupport/render.ts");
const { RouteSummary } = await import("./app/RoutePanel.tsx");
const { SHARE_KEEP_DEFAULT } = await import("./lib/sharedRoutes.ts");
const { choiceLabel } = await import("./lib/routeChoice.ts");
type RouteResponse = import("./lib/api.ts").RouteResponse;
type LightMark = import("./lib/lightTimes.ts").LightMark;

const route = {
  geometry: { type: "LineString", coordinates: [[-77.05, 38.9], [-77.0, 38.9]] },
  distance_m: 4000,
  duration_s: 960,
  stress_spans: [{ from_m: 0, to_m: 4000, tier: 1, facility: null }],
  stress_m: { "1": 4000 },
  facility_m: { none: 4000 },
  attribution: [],
  description: [],
} as unknown as RouteResponse;

const light = [
  { kind: "sunset", at: Date.parse("2026-12-23T21:50:00Z"), where: "after", alongM: null, point: null },
  { kind: "civil_dusk", at: Date.parse("2026-12-23T22:20:00Z"), where: "after", alongM: null, point: null },
] as unknown as LightMark[];

test("Go's light line says sunset and dusk in the rider's language", async () => {
  const noop = () => {};
  const screen = await render(
    <RouteSummary
      route={route} answer={null} choice={0} around={false} onAround={noop} points={[[-77.05, 38.9], [-77.0, 38.9]]} federal={[]} narrow={false}
      ride={{ onStart: noop, startRef: { current: null } }} onSelectJunction={noop} onScrub={noop} picker={null} pickerCount={0} rideSize={0}
      onEnding={noop} water={null} climbs={null} mode="go" preset="default" go={{ onGroupRideNoTrails: noop, peek: false, full: false, options: null }}
      weather={null} light={light}
      actions={{
        shown: route, routedPoints: [], routedLoop: false, federalRoute: [], linkNote: "", shareImage: noop, copyEmbed: noop,
        keepShown: false, keepForOffline: async () => undefined, keeping: false, keepSpoken: { text: "", count: 0 }, downloadRoute: noop, save: null, savedNote: null,
        share: { route: noop, ride: noop, said: { text: "", count: 0 }, box: "", keep: SHARE_KEEP_DEFAULT, onKeep: null },
      }}
    />,
  );
  assert.match(screen.text(), /Atardecer .*; anochecer /);
  assert.doesNotMatch(screen.text(), /[Ss]unset|[Dd]usk/);
});

test("the rider's own route is named on the map in their language", () => {
  assert.equal(choiceLabel([route], 0), "Su ruta, 16 min");
});
