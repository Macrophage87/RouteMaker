// Go with the planner out (lib/offlinePlan.ts): "Fallback mode" sits above the route it describes for as long as the route is
// the phone's own, whatever else is said; any other notice is above the route too, or under the first screen without one.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "../testSupport/render.ts";
import { GoSheet, type GoPlaces } from "./Go.tsx";
import { GeoGate } from "../lib/geocode.ts";
import { DENIED_IN_IOS_APP, IOS_LOCATION_HELP_TITLE } from "../lib/geolocation.ts";
import { OFFLINE_ROUTE_SAID } from "../lib/offlinePlan.ts";
import { FULL_PLAN_FAILED } from "../lib/progressive.ts";

const noop = () => {};
const places: GoPlaces = {
  homeReady: true, home: null, onHomePlace: noop, onClearHome: noop, homePicking: false, onPickHome: noop, signedIn: true, onHome: noop,
  favorites: [], onFavoritesOpen: noop, onFavorite: noop, onAddFavorite: noop, onRemoveFavorite: noop, onMoveFavorite: () => false,
  onFood: noop, onWater: noop, onRestroom: noop, onMetro: noop, onRepair: noop, onSights: noop, onSavedRoutes: noop, onRoam: noop,
};

async function sheet(fallback: string | null, notice: string | null, routed = true) {
  return render(
    <GoSheet size="half" onSize={noop} pointCount={routed ? 2 : 0} geoGate={new GeoGate()} searchBias={() => undefined} searchOrigin={() => undefined} onPick={noop}
      places={places} rides={<p className="test-rides">Ride types</p>} notice={notice} fallback={fallback}
      route={routed ? <section className="test-route">16 min, 3.0 mi</section> : null} startLine="Start: your current location" startMissing={false} onLeave={() => {}} onStartPick={noop} />,
  );
}

/** The words are on the sheet, once each, in this order. */
function inOrder(text: string, words: string[]) {
  const at = words.map((w) => text.indexOf(w));
  assert.ok(at.every((n, i) => n > (i === 0 ? -1 : at[i - 1])), String(at));
  for (const w of words) assert.equal(text.split(w).length, 2, w);
}

test("Fallback mode is named above the route, and stays with another notice under it", async () => {
  const screen = await sheet(OFFLINE_ROUTE_SAID, "Some other line.");
  inOrder(screen.text(), ["Fallback mode", OFFLINE_ROUTE_SAID, "Some other line.", "16 min, 3.0 mi"]);
  await screen.unmount();
});

test("with the planner's own route, a notice is above it: under it, it was below the screen", async () => {
  const screen = await sheet(null, FULL_PLAN_FAILED);
  assert.doesNotMatch(screen.text(), /Fallback mode/);
  inOrder(screen.text(), [FULL_PLAN_FAILED, "16 min, 3.0 mi"]);
  await screen.unmount();
});

test("location blocked on an iPhone: how to turn it on stays right under the notice, above the route", async () => {
  const screen = await sheet(null, DENIED_IN_IOS_APP);
  inOrder(screen.text(), [DENIED_IN_IOS_APP, IOS_LOCATION_HELP_TITLE, "16 min, 3.0 mi"]);
  await screen.unmount();
});

test("with no route, a notice stays last, under the ride types", async () => {
  const screen = await sheet(null, "Some other line.", false);
  inOrder(screen.text(), ["Start: your current location", "Ride types", "Some other line."]);
  await screen.unmount();
});
