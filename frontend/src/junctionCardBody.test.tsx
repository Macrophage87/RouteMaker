import { test } from "node:test";
import assert from "node:assert/strict";
import "./testSupport/render.ts";
import { junctionCardBody } from "./lib/junctionCard.ts";
import { junctionItems } from "./lib/intersectionMarkers.ts";
import { ratedMapCardBody } from "./lib/ratedMap.ts";
import type { JunctionWarning } from "./lib/api.ts";

// What a rider reads on a junction's card (OWNER-DECISIONS 172, 467; the owner, 2026-11-15:
// "The junction should be clickable" and "should tell us how stressful the junction is").

const base: JunctionWarning = {
  m: 1609,
  lon: -77.0,
  lat: 38.9,
  severity: "red",
  reason: "Crossing a 4-lane 40 mph (64 km/h) road, stop sign",
  crossed_tier: 4,
  movement: "straight",
  control: "stop",
  kind: "crossing",
  cost_ft: 4000,
  calm_mi: 0.76,
  calm_km: 1.22,
};

const lines = (junction: JunctionWarning, more: Record<string, unknown> = {}) => {
  const [item] = junctionItems({ intersections: [junction], ...more });
  return [...junctionCardBody(item).children].flatMap((child) => (child.tagName === "UL" ? [...child.children] : [child])).map((el) => el.textContent);
};

test("a junction's card says what it is, why, its cost and how to plan around it", () => {
  assert.deepEqual(lines(base), [
    "Very high stress",
    "Crossing a 4-lane 40 mph (64 km/h) road",
    "Stop sign",
    "At 1.0 mi (1.6 km)",
    "Street View",
    "Costs 0.76 calm mi (1.22 calm km)",
    "Drag the route away to avoid it.",
  ]);
});

test("a rated junction's card shows this route's own movement, the others and the cost behind a closed fold", () => {
  const rated: JunctionWarning = {
    ...base,
    // The title says the level, so the reason does not again.
    reason: `${base.reason} (rated LTS 4)`,
    rated: {
      move: "cross",
      level: 4,
      moves: [
        { move: "along", level: 1.5, wait_s: null },
        { move: "cross", level: 4, wait_s: 41 },
      ],
    },
  };
  assert.deepEqual(lines(rated), [
    "Rated LTS 4 crossing",
    "Crossing a 4-lane 40 mph (64 km/h) road",
    "Stop sign",
    "At 1.0 mi (1.6 km)",
    "Street View",
    "Your route Crossing LTS 4 about 40 s",
    "Other moves and costRiding along LTS 1.5Costs 0.76 calm mi (1.22 calm km)",
    "Drag the route away to avoid it.",
  ]);
  const [item] = junctionItems({ intersections: [rated] });
  const fold = junctionCardBody(item).querySelector("details");
  assert.equal(fold?.open, false);
  assert.equal(fold?.querySelector("summary")?.textContent, "Other moves and cost");
  // With no other movement there is nothing to fold: the cost stays in view.
  const [alone] = junctionItems({ intersections: [{ ...rated, rated: { ...rated.rated!, moves: rated.rated!.moves.slice(1) } }] });
  assert.equal(junctionCardBody(alone).querySelector("details"), null);
  assert.match(junctionCardBody(alone).textContent ?? "", /Costs 0\.76 calm mi/);
});

test("a Mass Ride's junction with nothing to say about corkers has no cost line", () => {
  assert.deepEqual(lines(base, { preset: "mass-ride" }), [
    "Very high stress",
    "Crossing a 4-lane 40 mph (64 km/h) road",
    "Stop sign",
    "At 1.0 mi (1.6 km)",
    "Street View",
    "Drag the route away to avoid it.",
  ]);
});

test("a junction's card, on the route or the map, has Street View at the junction, in a new tab, outside any fold", () => {
  const [item] = junctionItems({ intersections: [base] });
  for (const body of [junctionCardBody(item), ratedMapCardBody({ lon: -77.0, lat: 38.9, level: 4, moves: [{ move: "cross", level: 4, wait_s: 41 }] })]) {
    const links = [...body.querySelectorAll("a")].filter((a) => a.textContent === "Street View");
    assert.equal(links.length, 1);
    assert.equal(links[0].getAttribute("href"), "https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=38.900000,-77.000000");
    assert.equal(links[0].target, "_blank");
    assert.equal(links[0].rel, "noopener noreferrer");
    assert.equal(links[0].title, "Opens in a new tab. Google gets this spot only if you open it.");
    assert.equal(links[0].closest("details"), null);
  }
});
