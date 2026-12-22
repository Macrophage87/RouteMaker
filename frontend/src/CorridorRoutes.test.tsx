// A long trip's later look found a calmer route and other calm corridors through the trip's middle (core/
// calmer_later.py; Stephen, 2026-12-22: "Possibly show the different corridors if they exist"): Plan shows them as
// routes to choose from, each named for its way, its line on the map in the color beside it; Go takes the one route.
import { test } from "node:test";
import assert from "node:assert/strict";
import { click, render } from "./testSupport/render.ts";
import type { RouteResponse } from "./lib/api.ts";
import { CandidatePicker } from "./lib/candidatePicker.ts";
import { hasCorridors, withoutCorridors } from "./lib/candidates.ts";
import { choiceColours, choicesShownFor } from "./lib/routeChoice.ts";

function route(distanceM: number, busyM: number, corridor?: string | null): RouteResponse {
  return {
    geometry: { type: "LineString", coordinates: [[-77.0, 38.9], [-76.6, 39.3]] },
    distance_m: distanceM,
    duration_s: distanceM / 5,
    stress_spans: [],
    stress_m: { "1": distanceM - busyM, "3": busyM },
    facility_m: { none: distanceM },
    attribution: [],
    climb_m: 0,
    preset: "default",
    ...(corridor === undefined ? {} : { corridor: { name: corridor }, rank: 2 }),
  } as unknown as RouteResponse;
}

const MI = 1609.344;
const found = { ...route(40 * MI, 0.2 * MI), rank: 1, candidates: [route(43 * MI, 0.4 * MI, "W&OD Trail"), route(42 * MI, 0.3 * MI, null)] };

test("Plan lists the other corridors by the way each takes, and a press chooses one", async () => {
  const chosen: number[] = [];
  const screen = await render(<CandidatePicker answer={found} choice={0} onChoose={(i) => chosen.push(i)} colours={choicesShownFor(false, found) ? choiceColours(found) : null} />);
  const radios = screen.all("radio");
  assert.equal(radios.length, 3);
  const via = screen.get("radio", /^Route 2, via W&OD Trail: 43\.0 mi/);
  assert.ok(screen.text().includes("0.4 mi (0.6 km) of busy roads"), screen.text());
  // An unnamed corridor is its rank alone.
  assert.ok(screen.get("radio", /^Route 3: 42\.0 mi/));
  await click(via);
  assert.deepEqual(chosen, [1]);
  // Each row carries its line's color on the map (the swatch is beside the name, not read out).
  assert.equal(document.querySelectorAll(".candidate-swatch").length, 3);
  // Plan draws the lines only for corridors; its other routes to choose from stay off the map, as before.
  assert.equal(choicesShownFor(false, { ...found, candidates: [route(41 * MI, 0)] }), false);
});

test("Go takes the one route found, without the other corridors", () => {
  const go = withoutCorridors(found);
  assert.equal(go.candidates, null);
  assert.equal(hasCorridors(go), false);
  // A route with none is the same route.
  const alone = route(40 * MI, 0);
  assert.equal(withoutCorridors(alone), alone);
});
