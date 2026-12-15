// The no-signal way back's colours (lib/offlineWayBack.ts offlineLeg; the owner's ride, 2026-12-14): a calm sidewalk path
// up to a busy crossing was drawn red, with a red "!", all the way, because the way back was one span at its worst level.
// Each stretch is now drawn at its own level, and a ridden sidewalk as grey concrete, as an online route draws them.
import { test } from "node:test";
import assert from "node:assert/strict";
import type { RouteResponse } from "./api.ts";
import type { LonLat } from "./geo.ts";
import {
  CORRIDOR_GRAPH_VERSION,
  EDGE_SIDEWALK,
  GRAPH_DEG,
  type CorridorGraph,
} from "./offlineRouter.ts";
import { offlineWayBackRoute, type OfflineNetwork } from "./offlineWayBack.ts";
import { planOn } from "./offlinePlan.ts";
import { spanClass } from "./routeColours.ts";

const LAT = 38.95;
const KX = 111_195 * Math.cos((LAT * Math.PI) / 180);
const at = (e: number, n: number): LonLat => [
  -77.1 + e / KX,
  LAT + n / 111_195,
];

/** A Street along the planned line; a signed sidewalk path (LTS 1) coming down to it across a busy road (LTS 4). */
function network(sidewalkFlag: number): CorridorGraph {
  const points = [at(0, 0), at(100, 0), at(1000, 0), at(100, 30), at(100, 800)];
  const nodes = points.flatMap((p) => [
    Math.round(p[0] / GRAPH_DEG),
    Math.round(p[1] / GRAPH_DEG),
  ]);
  const names = ["A Street", "Busy Road", "Little Falls Parkway"];
  const edges = [
    [0, 1, 100, 2, 0, 0],
    [1, 2, 900, 2, 0, 0],
    // The crossing of the busy road: 30 m at LTS 4.
    [1, 3, 30, 8, 0, 1],
    // The path: 770 m at LTS 1, a sidewalk signed for bikes.
    [3, 4, 770, 2, sidewalkFlag, 2],
  ].flat();
  return { v: CORRIDOR_GRAPH_VERSION, nodes, edges, names };
}

const FACTORS = [1, 1, 1, 1, 1, 1.5, 2, 3, 4, 6, 12];

function planned(): RouteResponse {
  return {
    preset: "default",
    variant: "standard",
    geometry: { type: "LineString", coordinates: [at(0, 0), at(1000, 0)] },
    distance_m: 1000,
    duration_s: 200,
    climb_m: 0,
    descent_m: 0,
    stress_m: {} as RouteResponse["stress_m"],
    attribution: [],
    leg_ends: [1],
    description: [
      {
        kind: "stretch",
        from_m: 0,
        to_m: 1000,
        from_mi: 0,
        to_mi: 0.62,
        street: "A Street",
        tier: 1,
        facility: null,
        turn: null,
        text: "A Street",
      },
    ],
    stress_spans: [{ from_m: 0, to_m: 1000, tier: 1, facility: null }],
  } as RouteResponse;
}

test("a calm sidewalk path then a busy crossing: the way back is not drawn all at LTS 4", () => {
  const net: OfflineNetwork = {
    graph: network(EDGE_SIDEWALK),
    levelFactor: FACTORS,
  };
  const route = offlineWayBackRoute(net, planned(), at(100, 600), 100, []);
  assert.ok(route);
  const spans = route.stress_spans ?? [];
  // The path, the crossing, then the planned route.
  assert.ok(spans.length >= 3, JSON.stringify(spans));
  const first = spans[0];
  assert.equal(first.tier, 1);
  assert.equal(first.sidewalk, true);
  assert.ok(first.to_m - first.from_m > 500, `${first.to_m - first.from_m}`);
  const busy = spans.filter((s) => s.tier === 4);
  assert.equal(busy.length, 1);
  assert.ok(busy[0].to_m - busy[0].from_m < 50, "only the crossing is LTS 4");
  assert.equal(busy[0].sidewalk, undefined);
  // The rider sees the path as concrete, the crossing in LTS 4's colour.
  assert.equal(spanClass(first).key, "sidewalk");
  assert.notEqual(spanClass(busy[0]).key, "sidewalk");
  // The cue for the path is at the path's level, not the crossing's: no red warning all the way to it.
  const cues = route.description ?? [];
  assert.equal(cues[0].street, "Little Falls Parkway");
  assert.equal(cues[0].tier, 1);
});

test("a network kept before the sidewalk flag still colours each stretch at its own level", () => {
  const net: OfflineNetwork = { graph: network(0), levelFactor: FACTORS };
  const route = offlineWayBackRoute(net, planned(), at(100, 600), 100, []);
  assert.ok(route);
  const spans = route.stress_spans ?? [];
  assert.equal(spans[0].tier, 1);
  assert.equal(spans[0].sidewalk, undefined);
  assert.ok(spans.some((s) => s.tier === 4));
  assert.ok(!spans.every((s) => s.tier === 4));
});

test("a route planned on the phone draws its sidewalk as concrete too", () => {
  const route = planOn(
    network(EDGE_SIDEWALK),
    FACTORS,
    [at(100, 600), at(1000, 0)],
    "default",
  );
  assert.ok(route);
  assert.equal(route.stress_spans?.[0].sidewalk, true);
  assert.ok(route.stress_spans?.some((s) => s.tier === 4 && !s.sidewalk));
});
