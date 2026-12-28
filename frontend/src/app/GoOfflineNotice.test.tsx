// Go with the planner out (lib/offlinePlan.ts): "Fallback mode" sits above the route it describes for as long as the route is
// the phone's own, whatever else is said; any other notice stays under the ride types.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "../testSupport/render.ts";
import { GoSheet, type GoPlaces } from "./Go.tsx";
import { GeoGate } from "../lib/geocode.ts";
import { OFFLINE_ROUTE_SAID } from "../lib/offlinePlan.ts";

const noop = () => {};
const places: GoPlaces = {
  homeReady: true, home: null, onHomePlace: noop, onClearHome: noop, homePicking: false, onPickHome: noop, signedIn: true, onHome: noop,
  favorites: [], onFavoritesOpen: noop, onFavorite: noop, onAddFavorite: noop, onRemoveFavorite: noop, onMoveFavorite: () => false,
  onFood: noop, onWater: noop, onRestroom: noop, onMetro: noop, onRepair: noop, onSights: noop, onSavedRoutes: noop, onRoam: noop,
};

async function sheet(fallback: string | null, notice: string | null) {
  return render(
    <GoSheet size="half" onSize={noop} pointCount={2} geoGate={new GeoGate()} searchBias={() => undefined} searchOrigin={() => undefined} onPick={noop}
      places={places} rides={<p className="test-rides">Ride types</p>} notice={notice} fallback={fallback}
      route={<section className="test-route">16 min, 3.0 mi</section>} startLine="Start: your current location" startMissing={false} onLeave={() => {}} onStartPick={noop} />,
  );
}

test("Fallback mode is named above the route, and stays with another notice under it", async () => {
  const screen = await sheet(OFFLINE_ROUTE_SAID, "Some other line.");
  const text = screen.text();
  const at = ["Fallback mode", OFFLINE_ROUTE_SAID, "16 min, 3.0 mi", "Some other line."].map((words) => text.indexOf(words));
  assert.ok(at.every((n) => n >= 0) && at.every((n, i) => i === 0 || n > at[i - 1]), String(at));
  await screen.unmount();
});

test("the planner's own route has no such line", async () => {
  const screen = await sheet(null, "Some other line.");
  assert.doesNotMatch(screen.text(), /Fallback mode/);
  assert.ok(screen.text().indexOf("Some other line.") > screen.text().indexOf("16 min, 3.0 mi"));
  await screen.unmount();
});
