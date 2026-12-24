// The intuitiveness review of v0.30.0 in Go (Stephen, 2026-11-21): a short map key in plain words with what a station
// dot is, and a transit trip on one screen (its legs' rows: LegRows.test.tsx). Rendered and looked at as the rider sees
// it (testSupport/render.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import type { ReactNode } from "react";
import { click, render } from "./testSupport/render.ts";
import { GoSheet, type GoPlaces } from "./app/Go.tsx";
import { GeoGate } from "./lib/geocode.ts";
import { GoMapKey } from "./lib/stressLegend.ts";
import { TransitSummary } from "./TransitSummary.tsx";
import type { TransitPlan, TransitStep } from "./lib/api.ts";

test("Go's map key says each level in plain words, no LTS code, and what a station dot is", async () => {
  const screen = await render(<GoMapKey stations stationColours={["#e51636", "#1574c4"]} />);
  const text = screen.text();
  for (const words of ["Map key", "Calm: comfortable for everyone", "Fine for most adults", "For experienced riders", "Busy, fast traffic", "Best avoided", "Metro station: its color is the line"]) {
    assert.ok(text.includes(words), words);
  }
  assert.doesNotMatch(text, /LTS \d/, "no codes in Go's key");
  assert.ok(screen.get("link", "How stress ratings work"), "the full story a tap away");
  const none = await render(<GoMapKey stations={false} stationColours={[]} />);
  assert.doesNotMatch(none.text(), /Metro station/, "no station row while stations are off");
  await none.unmount();
  const stationsOnly = await render(<GoMapKey levels={false} stations stationColours={["#e51636"]} />);
  assert.match(stationsOnly.text(), /Metro station/, "the station row with the stress layer off");
  assert.doesNotMatch(stationsOnly.text(), /Calm|How stress ratings work/, "no levels while their layer is off");
});

const step = (over: Partial<TransitStep>): TransitStep => ({ mode: "ride", text: "", seconds: 60, wait_s: 0, to: null, lines: [], with_bike: true, route_line: false, coordinates: [], ...over });

function plan(over: Partial<TransitPlan>): TransitPlan {
  return {
    mode: "bike-transit",
    key: "a",
    direct: false,
    options: [],
    total_s: 2760,
    minutes: 46,
    summary: "About 46 min door to door.",
    bike_only_s: 9540,
    comparison: "Riding the whole way: about 159 min. Transit saves about 112 min.",
    riding_quicker: false,
    steps: [
      step({ mode: "ride", text: "Ride 7 min to Dupont Circle." }),
      step({ mode: "metro", text: "Board the Red Line at 11:17 am from Dupont Circle.", live: { text: "Live: Red Line toward Shady Grove in 3 min, 11 min.", minutes: [3, 11], source: "live" } }),
      step({ mode: "ride", text: "Ride 6 min to Shady Grove." }),
    ],
    notes: [],
    day_type: "weekday",
    band: null,
    holiday: false,
    bike_blackout: false,
    scheduled: true,
    credits: [],
    ...over,
  } as TransitPlan;
}

test("Go: where riding the whole way is quicker, it is still said", async () => {
  const screen = await render(<TransitSummary plan={plan({ riding_quicker: true, comparison: "Riding the whole way is quicker: about 30 min." })} preset="bike-transit" go />);
  assert.match(screen.text(), /Riding the whole way is quicker/);
  await screen.unmount();
  const slower = await render(<TransitSummary plan={plan({})} preset="bike-transit" go />);
  assert.doesNotMatch(slower.text(), /Transit saves/, "the time above already says transit is quicker");
});

test("Go: the full steps and the other trips are folded shut, and the total is not said twice", async () => {
  const option = (key: string, chosen: boolean) => ({ key, chosen, label: key, total_s: 60, minutes: 1, direct: false, legs: [] });
  await render(<TransitSummary plan={plan({ options: [option("a", true), option("b", false)] } as unknown as Partial<TransitPlan>)} preset="bike-transit" go />);
  const folds = [...document.querySelectorAll<HTMLDetailsElement>(".transit-go > details")];
  assert.deepEqual(folds.map((fold) => [fold.querySelector("summary")?.textContent, fold.open]), [["Steps, in order", false], ["Trips, best first, counting busy roads", false]]);
  assert.equal(folds[0].querySelectorAll("ol.transit-steps > li").length, 3);
  assert.equal(document.querySelector(".transit-total"), null);
});

test("Plan keeps the comparison and every step as before", async () => {
  const screen = await render(<TransitSummary plan={plan({})} preset="bike-transit" />);
  assert.match(screen.text(), /Transit saves about 112 min/);
});

const noop = () => {};
function places(over: Partial<GoPlaces> = {}): GoPlaces {
  return {
    homeReady: false, home: null, onHomePlace: noop, onClearHome: noop, homePicking: false, onPickHome: noop, signedIn: false, onHome: noop,
    favorites: null, onFavoritesOpen: noop, onFavorite: noop, onAddFavorite: noop, onRemoveFavorite: noop, onMoveFavorite: () => false,
    onFood: noop, onWater: noop, onRestroom: noop, onMetro: noop, onRepair: noop, onSights: noop, onSavedRoutes: noop, onRoam: noop,
    ...over,
  };
}
function sheet(over: { places?: GoPlaces; route?: ReactNode; pointCount?: number } = {}) {
  return (
    <GoSheet
      size="half"
      onSize={noop}
      pointCount={over.pointCount ?? 0}
      geoGate={new GeoGate()}
      searchBias={() => undefined}
      searchOrigin={() => undefined}
      onPick={noop}
      places={over.places ?? places()}
      rides={null}
      notice={null}
      route={over.route ?? null}
      startLine="Start: your current location"
      startMissing={false}
      onLeave={() => {}} onStartPick={noop}
    />
  );
}

test("Go's first screen: Roam is behind More, not a button of its own; none where it is not offered", async () => {
  let roamed = 0;
  const screen = await render(sheet({ places: places({ onRoam: () => roamed++ }) }));
  assert.equal(screen.all("button", /^Roam/).length, 0, "not on the first screen");
  await click(screen.button(/^More/));
  await click(screen.button(/^Roam/));
  assert.equal(roamed, 1);
  await screen.unmount();
  const mass = await render(sheet({ places: places({ onRoam: null }) }));
  await click(mass.button(/^More/));
  assert.equal(mass.all("button", /^Roam/).length, 0, "no Roam on a Mass Ride");
});

