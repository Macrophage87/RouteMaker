// The Planet Walk on the B&A Trail: where its planets are, what a press on one says, and when its code is asked for.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { haversineM } from "../lib/geo.ts";
import { PLANET_PX, WALK_STOPS, planetIcon, walkSpotRows } from "../lib/planetWalk.ts";
import { ROUTE_LINE_LAYER } from "../lib/routeTrailLayers.ts";
import { ROUTE_NAME_LAYER_ID } from "../lib/routeNames.ts";
import { setRideLabelOrder, type LabelHomes } from "../lib/rideLabelOrder.ts";
import { ROUTE_HERE, type StopActionFor } from "../lib/stopCard.ts";
import { render } from "../testSupport/render.ts";
import { signsMap } from "../testSupport/signsMap.ts";
import { closeStopCard } from "./mapOverlay.ts";
import { INNER_MIN_ZOOM, PLANETS_MIN_ZOOM, planetsLayer } from "./PlanetWalkOverlay.ts";
import { PLANETS_LAYER } from "./signPress.ts";
import { PLANET_WALK_BOX, PlanetWalk, ghostRowsNear } from "./wildernessNear.ts";

afterEach(() => closeStopCard());

const MARS = WALK_STOPS.find((s) => s.id === "mars")!;

const actionFor: StopActionFor = () => ({ text: ROUTE_HERE, run: () => undefined });

const standIn = (zoom: number, home = MARS.at) => signsMap(PLANETS_LAYER, zoom, home);

test("the Sun first, then each planet further out, in space and on the trail", () => {
  assert.equal(WALK_STOPS.length, 10);
  WALK_STOPS.slice(1).forEach((s, i) => {
    const before = WALK_STOPS[i];
    assert.ok(s.space > before.space && s.walk > before.walk, s.id);
    // The trail bends, so a straight line is never longer; the sculptures stand up to 70 ft (20 m) off it.
    const straight = haversineM(before.at, s.at);
    const along = (s.walk - before.walk) * 1609.344;
    assert.ok(straight <= along + 25 && straight > along * 0.85 - 25, `${s.id}: ${straight} of ${along} m`);
  });
  const [w, s, e, n] = PLANET_WALK_BOX;
  for (const { at, id } of WALK_STOPS) assert.ok(at[0] - 0.0046 > w && at[0] + 0.0046 < e && at[1] - 0.0036 > s && at[1] + 0.0036 < n, `${id} and a quarter mile round it in the box`);
});

test("a press on a planet, on the route too, gives both its distances and NASA's page; riding, no link", async () => {
  const stand = standIn(16);
  const screen = await render(<PlanetWalk getMap={() => stand.map} riding={false} actionFor={actionFor} />);
  await stand.settle();
  assert.deepEqual(stand.order(), ["roads", ROUTE_LINE_LAYER, ROUTE_NAME_LAYER_ID, PLANETS_LAYER, "pins"]);
  await stand.press(MARS.at);
  const lines = [...stand.popup()!.querySelectorAll("p")].map((p) => p.textContent);
  assert.equal(stand.popup()!.querySelector("strong")?.textContent, "Mars");
  assert.deepEqual(lines, ["Planet Walk, B&A Trail", "From the Sun: 142 million mi (229 million km)", "From the walk's start: 0.2 mi (0.3 km)", "Pin is approximate."]);
  assert.deepEqual([...stand.popup()!.querySelectorAll("a")].map((a) => [a.textContent, a.href]), [["NASA", "https://science.nasa.gov/mars/"]]);
  assert.equal(stand.popup()!.querySelector("button")?.textContent, ROUTE_HERE);
  await screen.rerender(<PlanetWalk getMap={() => stand.map} riding actionFor={() => null} />);
  await stand.press(MARS.at);
  assert.equal(stand.popup()!.querySelector("strong")?.textContent, "Mars");
  assert.equal(stand.popup()!.querySelector("a"), null);
});

test("a ride that starts and ends leaves the map's layers as they were", async () => {
  const stand = standIn(16);
  const overlay = (riding: boolean) => <PlanetWalk getMap={() => stand.map} riding={riding} actionFor={actionFor} />;
  const screen = await render(overlay(false));
  await stand.settle();
  const before = stand.order();
  const homes: LabelHomes = new Map();
  for (const riding of [true, false]) {
    setRideLabelOrder(stand.map as never, riding, homes);
    await screen.rerender(overlay(riding));
  }
  assert.deepEqual(stand.order(), before);
  assert.equal((planetsLayer().layout as Record<string, unknown>)["icon-ignore-placement"], true, "it takes no fountain's or name's place");
});

test("not asked for further out, or away from the trail", async () => {
  for (const stand of [standIn(PLANETS_MIN_ZOOM - 0.1), standIn(16, [-77.03, 38.89])]) {
    await render(<PlanetWalk getMap={() => stand.map} riding={false} actionFor={actionFor} />);
    await act(async () => void (await new Promise((done) => setTimeout(done, 60))));
    assert.ok(!stand.order().includes(PLANETS_LAYER));
  }
  assert.equal(planetsLayer().minzoom, PLANETS_MIN_ZOOM);
  assert.ok(INNER_MIN_ZOOM > PLANETS_MIN_ZOOM);
});

test("a tapped spot's list has the two nearest planets, for a screen reader and the keyboard", async () => {
  assert.deepEqual((await ghostRowsNear(MARS.at)).filter((r) => r.kind === "planet").map((r) => r.name), ["Mars", "Earth"]);
  assert.deepEqual(walkSpotRows([-77.03, 38.89]), []);
});

test("each planet's icon is drawn, and no two alike", () => {
  const seen = new Set(WALK_STOPS.map(({ id }) => {
    const icon = planetIcon(id, 1);
    assert.equal(icon.width, PLANET_PX);
    return Buffer.from(icon.data).toString("base64");
  }));
  assert.equal(seen.size, WALK_STOPS.length);
});
