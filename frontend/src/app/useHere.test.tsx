// Where the map opens (#1870; Stephen 2026-12-22: "The map always opens in dc and pans away"): the rider's location
// is kept, rounded to about 1 km, on this device only, the next visit opens there, and the first move to the rider
// is a jump rather than a flight from DC.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { click, render } from "../testSupport/render.ts";
import { useHere } from "./useHere.ts";
import { COVERAGE_BBOX, SOUTHWEST_FLORIDA_BBOX, setCoverageAreas, type LonLat } from "../lib/geo.ts";
import { DC_CENTRE, moveMap, openingCentre, readLastSpot } from "../lib/openingView.ts";
import { LAST_SPOT_KEY } from "../lib/lastSpot.ts";

afterEach(() => {
  localStorage.clear();
  setCoverageAreas([COVERAGE_BBOX, SOUTHWEST_FLORIDA_BBOX]);
});

const BALTIMORE: LonLat = [-76.61219, 39.29038];
const ANNAPOLIS: LonLat = [-76.49215, 38.97845];

/** A rider's location as the planner holds it, with buttons for each fix the browser could give. */
function Located({ fixes }: { fixes: Array<{ label: string; point: LonLat; accuracyM: number }> }) {
  const [here, setHere] = useHere();
  return (
    <div>
      <p>{here ? `Located to ${here.accuracyM} m` : "Not located"}</p>
      {fixes.map((fix) => (
        <button key={fix.label} type="button" onClick={() => setHere({ point: fix.point, accuracyM: fix.accuracyM })}>
          {fix.label}
        </button>
      ))}
    </div>
  );
}

test("a location is kept on this device to about 1 km, and the next visit's map opens there", async () => {
  setCoverageAreas([COVERAGE_BBOX]);
  assert.deepEqual(openingCentre(null, readLastSpot()), DC_CENTRE, "a first visit opens on DC");
  const screen = await render(<Located fixes={[{ label: "Baltimore", point: BALTIMORE, accuracyM: 30 }]} />);
  assert.equal(localStorage.getItem(LAST_SPOT_KEY), null, "nothing is kept before a location is found");
  await click(screen.button("Baltimore"));
  assert.match(screen.text(), /Located to 30 m/);
  assert.equal(localStorage.getItem(LAST_SPOT_KEY), "-76.61,39.29", "the point alone, rounded; no accuracy");
  assert.deepEqual(openingCentre(null, readLastSpot()), [-76.61, 39.29]);
  // A spot link (`#at=`) still opens where it says.
  assert.deepEqual(openingCentre(ANNAPOLIS, readLastSpot()), ANNAPOLIS);
});

test("a sharper fix of the same spot keeps it; a move replaces it", async () => {
  setCoverageAreas([COVERAGE_BBOX]);
  const screen = await render(
    <Located
      fixes={[
        { label: "Rough", point: [...BALTIMORE], accuracyM: 900 },
        { label: "Sharper", point: [BALTIMORE[0] + 0.001, BALTIMORE[1]], accuracyM: 20 },
        { label: "Moved", point: [...ANNAPOLIS], accuracyM: 20 },
      ]}
    />,
  );
  await click(screen.button("Rough"));
  await click(screen.button("Sharper"));
  assert.match(screen.text(), /Located to 20 m/);
  assert.equal(localStorage.getItem(LAST_SPOT_KEY), "-76.61,39.29");
  await click(screen.button("Moved"));
  assert.equal(localStorage.getItem(LAST_SPOT_KEY), "-76.49,38.98");
});

test("a jump (the first move to the rider) is there at once, with no flight; other moves fly", () => {
  const moves: string[] = [];
  const map = {
    flyTo: () => void moves.push("fly"),
    easeTo: (to: { animate: boolean }) => void moves.push(to.animate ? "ease" : "jump"),
  };
  moveMap(map, { center: BALTIMORE, zoom: 15 }, true);
  moveMap(map, { center: ANNAPOLIS, zoom: 15 }, false);
  assert.deepEqual(moves, ["jump", "fly"]);
});
