// Go with no signal (lib/offlinePlan.ts): the Fallback route line sits above the route it describes, where the rider
// reads it first, and once only; any other notice stays under the ride types.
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

async function sheet(noticeFirst: boolean, notice: string) {
  return render(
    <GoSheet size="half" onSize={noop} pointCount={2} geoGate={new GeoGate()} searchBias={() => undefined} searchOrigin={() => undefined} onPick={noop}
      places={places} rides={<p className="test-rides">Ride types</p>} notice={notice} noticeFirst={noticeFirst}
      route={<section className="test-route">16 min, 3.0 mi</section>} startLine="Start: your current location" startMissing={false} onLeave={() => {}} onStartPick={noop} />,
  );
}

test("the Fallback route line is shown once, before the route", async () => {
  const screen = await sheet(true, OFFLINE_ROUTE_SAID);
  const text = screen.text();
  assert.equal(text.split(OFFLINE_ROUTE_SAID).length - 1, 1, "said once");
  assert.ok(text.indexOf(OFFLINE_ROUTE_SAID) < text.indexOf("16 min, 3.0 mi"), "above the route");
  await screen.unmount();
});

test("any other notice stays after the route", async () => {
  const screen = await sheet(false, "Some other line.");
  const text = screen.text();
  assert.ok(text.indexOf("Some other line.") > text.indexOf("16 min, 3.0 mi"));
  await screen.unmount();
});
