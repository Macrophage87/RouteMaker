// Go's sheet and Ride, rendered in Arabic (the 2026-12-02 review, A9): every phrase t() is asked for that the
// catalog lacks fails here, so a phrase added to Go or Ride is found from what they show, not from a list of files.
// Arabic is in force before any component loads, as on an Arabic phone.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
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
      places={places} rides={null} notice={null} route={null} startLine="Start: your current location" startMissing={false} onLeave={() => {}} onStartPick={noop} />,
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

test("started part way along, the question about the stops behind is wholly in Arabic", async () => {
  recordMissing();
  let send: ((position: unknown) => void) | null = null;
  const at = (i: number) => [{ kind: "via", via: i, from_m: i * 600, to_m: i * 600, street: null, tier: 1, facility: null, turn: null, text: "Stop" }];
  const route = { ...ROUTE, description: [{ kind: "stretch", from_m: 0, to_m: 2150, street: null, tier: 1, facility: null, turn: null, text: "Start" }, ...at(1), ...at(2)] } as unknown as RouteResponse;
  const screen = await render(
    <RideMode route={route} points={[LINE[0], LINE[14], LINE[28], LINE[LINE.length - 1]]} loop={false} preset="default" dials={startDials("default")} prefs={{ ...readRidePrefs(null), output: "neither" }}
      onPrefs={noop} follow onFollow={noop} headingUp={false} onHeadingUp={noop} textSize="normal" onTextSize={noop} onView={noop} onEnd={noop}
      geoEnv={{ isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => ((send = ok), 1), clearWatch: noop, getCurrentPosition: noop } } as never} />,
  );
  await act(async () => send?.({ coords: { longitude: LINE[40][0], latitude: LINE[40][1], accuracy: 5, heading: 90, speed: 5 }, timestamp: Date.now() }));
  const dialog = screen.container.querySelector(".restart-stops-dialog");
  assert.ok(dialog && dialog.querySelector("button"), "asked");
  assert.doesNotMatch(dialog.textContent ?? "", /[a-z]/i, "the stops and the button too");
  assert.doesNotMatch(screen.all("status").map((s) => s.textContent).join(" "), /part way|marked done/, "and what is said");
  assert.deepEqual(recordMissing(), []);
  // A nearest place's "Instead of stop", the outcome of the picks: the same words through the catalog.
  const { insteadLabel, insteadName, insteadSaid, restartReplanSaid, restartSaid } = await import("./lib/rideStops.ts");
  const stop = { point: LINE[14], number: 2, name: "\u0645" };
  const behind = [{ index: 1, number: 1, passed: true }];
  for (const said of [insteadLabel(stop), insteadName("\u0645", stop), insteadName("\u0645", { point: LINE[14], number: 2 }), insteadSaid("\u0645", stop), restartSaid(behind), restartReplanSaid(behind, new Set()), restartReplanSaid(behind, new Set([1]))])
    assert.doesNotMatch(said, /[a-z]/i);
  assert.deepEqual(recordMissing(), []);
  await screen.unmount();
});
