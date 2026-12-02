// Go's sheet and Ride, rendered in Arabic (the 2026-12-02 review, A9): every phrase t() is asked for that the
// catalog lacks fails here, so a phrase added to Go or Ride is found from what they show, not from a list of files.
// Arabic is in force before any component loads, as on an Arabic phone.
import { test } from "node:test";
import assert from "node:assert/strict";
import { loadLanguage, recordMissing, setLanguageForTest } from "./lib/i18n.ts";

setLanguageForTest("ar");
await loadLanguage("ar");
const { click, render } = await import("./testSupport/render.ts");
const { GoSheet } = await import("./app/Go.tsx");
type GoPlaces = import("./app/Go.tsx").GoPlaces;
const { GeoGate } = await import("./lib/geocode.ts");
const { RideMode } = await import("./RideMode.tsx");
const { startDials } = await import("./lib/dials.ts");
const { readRidePrefs } = await import("./lib/rideOutput.ts");
type RouteResponse = import("./lib/api.ts").RouteResponse;
type LonLat = import("./lib/geo.ts").LonLat;

const noop = () => {};
const places: GoPlaces = {
  homeReady: true, home: null, onHomePlace: noop, onClearHome: noop, homePicking: false, onPickHome: noop, signedIn: true, onHome: noop,
  favorites: [], onFavoritesOpen: noop, onFavorite: noop, onAddFavorite: noop, onRemoveFavorite: noop, onMoveFavorite: () => false,
  onFood: noop, onWater: noop, onRestroom: noop, onMetro: noop, onRepair: noop, onSights: noop, onSavedRoutes: noop, onRoam: noop,
};

test("Go's sheet, More opened, asks for no phrase the Arabic catalog lacks (A9)", async () => {
  recordMissing();
  const screen = await render(
    <GoSheet size="half" onSize={noop} pointCount={0} geoGate={new GeoGate()} searchBias={() => undefined} searchOrigin={() => undefined} onPick={noop}
      places={places} rides={null} notice={null} route={null} startLine="Start: your current location" startMissing={false} onStartPick={noop} />,
  );
  const more = screen.all("button").find((b) => b.getAttribute("aria-haspopup") || b.getAttribute("aria-expanded") === "false");
  if (more) await click(more);
  assert.match(screen.text(), /[\u0600-\u06ff]/, "Go shows Arabic");
  assert.deepEqual(recordMissing(), []);
  await screen.unmount();
});

const LINE: LonLat[] = Array.from({ length: 50 }, (_, i) => [-77.05 + i * 0.0005, 38.9]);
const ROUTE = {
  geometry: { type: "LineString", coordinates: LINE },
  distance_m: 2150,
  duration_s: 500,
  preset: "default",
  stress_spans: [{ from_m: 0, to_m: 2150, tier: 2, facility: null }],
  description: [{ text: "Turn left onto Big Road.", turn: { movement: "left", onto: "Big Road", control: "signal", severity: "red" }, distance_m: 1000, street: "Big Road", tier: 3 }],
  steps: [],
} as unknown as RouteResponse;

test("Ride, its panels opened, asks for no phrase the Arabic catalog lacks (A9)", async () => {
  recordMissing();
  const screen = await render(
    <div className="app">
      <RideMode route={ROUTE} points={[LINE[0], LINE[LINE.length - 1]]} loop={false} preset="default" dials={startDials("default")} prefs={readRidePrefs(null)}
        onPrefs={noop} follow onFollow={noop} headingUp={false} onHeadingUp={noop} textSize="normal" onTextSize={noop} onView={noop} onEnd={noop}
        geoEnv={{ isSecureContext: true, geolocation: { watchPosition: () => 1, clearWatch: noop, getCurrentPosition: noop } } as never} />
    </div>,
  );
  // Each button that opens something (the menu, sound, settings), once each, as a rider looking round would.
  for (const button of screen.all("button").filter((b) => b.getAttribute("aria-expanded") === "false" || b.getAttribute("aria-haspopup"))) {
    if (button.isConnected) await click(button);
  }
  assert.match(screen.text(), /[\u0600-\u06ff]/, "Ride shows Arabic");
  assert.deepEqual(recordMissing(), []);
  await screen.unmount();
});
