// The Climbs layer's data from the map's squares, as the page uses it: what loads with the switch, the choice of
// category and the route.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import type { Map as MapLibreMap } from "maplibre-gl";
import { render } from "../testSupport/render.ts";
import { cellSite, viewMap, waitFor } from "../testSupport/cellSite.ts";
import { useClimbs } from "./useClimbs.ts";
import { climbsAlongRoute, climbShown, parseClimbs, type ClimbCategory } from "../lib/climbs.ts";
import { ClimbsAlongList, climbsStatusText } from "../lib/climbsLegend.ts";
import { climbNearSpot } from "../lib/climbCard.ts";
import type { LonLat } from "../lib/geo.ts";

// The squares first: cut while the whole file is held too, they do not fit in the tests' memory.
const { site } = cellSite("climbs", "climbs-5", "climbs-far");
const all = parseClimbs(JSON.parse(readFileSync(new URL("../climb-data/climbs.json", import.meta.url), "utf8")).climbs);
globalThis.fetch = site.fetch as typeof fetch;

const map = viewMap([-77.02, 38.9], 12);
const getMap = () => map as unknown as MapLibreMap;

function Climbs({ on, from, route = null, spot = null }: { on: boolean; from: ClimbCategory; route?: LonLat[] | null; spot?: LonLat | null }) {
  const climbs = useClimbs(getMap, on, from, route, spot);
  const near = spot && climbNearSpot(climbs.bySpot, spot, from);
  const twice = climbs.data && new Set(climbs.data.map((c) => c.id)).size < climbs.data.length;
  return (
    <div>
      <p role="status">{climbsStatusText(on, climbs.status) || (climbs.data ? `${climbs.data.length} near` : "none held")}</p>
      {twice && <p>One is there twice</p>}
      {route && climbs.byRoute && <ClimbsAlongList headingId="h" items={climbsAlongRoute(route, climbs.byRoute).filter((i) => climbShown(i.climb, from))} />}
      {near && <p>{`Spot: ${near.id}`}</p>}
    </div>
  );
}

test("climbs: nothing is fetched while off; on, the squares near the view, Category 5's only when asked for; off lets them go", async () => {
  const screen = await render(<Climbs on={false} from="4" />);
  assert.match(screen.text(), /none held/);
  assert.equal(site.asked.length, 0);
  await screen.rerender(<Climbs on={true} from="4" />);
  await waitFor(() => assert.match(screen.text(), /\d+ near/));
  assert.ok(site.asked.length > 0 && site.asked.length <= 4 && !site.asked.some((f) => f.startsWith("cell-climbs-5-")), site.asked.join());
  await screen.rerender(<Climbs on={true} from="5" />);
  await waitFor(() => assert.ok(site.asked.some((f) => f.startsWith("cell-climbs-5-"))));
  await screen.rerender(<Climbs on={false} from="5" />);
  assert.match(screen.text(), /none held/);
});

test("climbs: a route far from the view lists the climbs it rides, as from the whole file; a pressed spot finds its climb", async () => {
  // The longest climb shown by default, ridden end to end; it is not near the view.
  const [climb] = all.filter((c) => climbShown(c, "4") && c.name).sort((a, b) => b.lengthM - a.lengthM);
  const expected = climbsAlongRoute(climb.line, all).filter((i) => climbShown(i.climb, "4"));
  assert.ok(expected.length > 0);
  const spot = climb.line[Math.floor(climb.line.length / 2)];
  const screen = await render(<Climbs on={true} from="4" route={climb.line} spot={spot} />);
  await waitFor(() => assert.ok(screen.text().includes(climb.name!) && screen.text().includes(`Spot: ${climbNearSpot(all, spot, "4")!.id}`)));
  assert.match(screen.text(), new RegExp(`^.*${expected.length} climbs? on your route`));
});

test("climbs: zoomed out only the biggest are fetched, or said to be unavailable; nearer, each climb is there once", async () => {
  const biggest = all.filter((c) => c.category === "HC" || c.category === "1");
  const at: LonLat = [biggest[0].lon, biggest[0].lat];
  map.move(at, 7);
  site.down = "cell-climbs-far";
  const before = site.asked.length;
  const screen = await render(<Climbs on={true} from="4" />);
  await waitFor(() => assert.match(screen.text(), /Climbs are unavailable for now/));
  site.down = null;
  window.dispatchEvent(new Event("online"));
  // The biggest climbs in view: since the December 25 map they lie farther apart than one view.
  const near = () => Number(/^(\d+) near/.exec(screen.text())?.[1] ?? 0);
  await waitFor(() => assert.ok(near() > 0 && near() <= biggest.length, screen.text()));
  const far = near();
  const asked = site.asked.slice(before);
  assert.ok(asked.length > 0 && asked.length <= biggest.length && asked.every((f) => f.startsWith("cell-climbs-far-")), asked.join());
  map.move(at, 9);
  await waitFor(() => assert.ok(near() > far));
  assert.doesNotMatch(screen.text(), /twice/);
});

test("climbs: the status is that of the squares this zoom draws, whatever the other zoom's last said", async () => {
  // Far from the other tests' views: these squares are not in yet.
  const big = all.filter((c) => c.category === "HC" || c.category === "1")[0];
  const at: LonLat = [big.lon, big.lat - 1.2];
  map.move(at, 12);
  site.down = "";
  const screen = await render(<Climbs on={true} from="4" />);
  await waitFor(() => assert.match(screen.text(), /Climbs are unavailable for now/));
  // Zoomed out, the biggest are held from the test before: the near squares' failure is not said.
  map.move([big.lon, big.lat], 7);
  await waitFor(() => assert.match(screen.text(), /\d+ near/));
  assert.doesNotMatch(screen.text(), /unavailable/);
  map.move(at, 12);
  await waitFor(() => assert.match(screen.text(), /Climbs are unavailable for now/));
  site.down = null;
});

test("climbs: with no signal the list never says the route rides none, and the status says they are unavailable", async () => {
  site.down = "";
  const screen = await render(<Climbs on={true} from="4" route={[[-79.9, 40.4], [-79.8, 40.5]]} />);
  map.move([-79.9, 40.44], 12);
  await waitFor(() => assert.match(screen.text(), /Climbs are unavailable for now/));
  assert.doesNotMatch(screen.text(), /rides none/);
  site.down = null;
});

test("climbs: back online, the map's climbs and the route's list come with no move of the map", async () => {
  // A route by no other test's: its squares are not in yet.
  const [climb] = all.filter((c) => climbShown(c, "4") && c.name && c.line[0][1] < 38.2).sort((a, b) => b.lengthM - a.lengthM);
  map.move(climb.line[0], 12);
  site.down = "";
  const screen = await render(<Climbs on={true} from="4" route={climb.line} />);
  await waitFor(() => assert.match(screen.text(), /Climbs are unavailable for now/));
  assert.doesNotMatch(screen.text(), /on your route/);
  site.down = null;
  window.dispatchEvent(new Event("online"));
  await waitFor(() => assert.match(screen.text(), /\d+ near/));
  await waitFor(() => assert.ok(/climbs? on your route/.test(screen.text()) && screen.text().includes(climb.name!)));
});
