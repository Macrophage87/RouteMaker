/** What the route summary's notices say of the hills slider, as the rider reads them. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { FacilityBreakdown } from "./FacilityBreakdown.tsx";
import type { RouteResponse } from "./lib/api.ts";
import { ROUTE_AVOID_MARK, routeClasses, routeMarkDash, routeMarkWidth } from "./lib/routeColours.ts";

function route(over: Partial<RouteResponse>): RouteResponse {
  return {
    geometry: { type: "LineString", coordinates: [[-77.05, 38.9], [-77.0, 38.9]] },
    distance_m: 4000,
    duration_s: 900,
    stress_spans: [{ from_m: 0, to_m: 4000, tier: 1, facility: null }],
    stress_m: { "1": 4000 },
    facility_m: { none: 4000 },
    attribution: [],
    ...over,
  } as RouteResponse;
}

const held = { candidates: 1, chosen: 0, extra_climb_m: 0, extra_distance_m: 0, climbs: [] };

test("Mountain Goat on a plain loop says it is a loop, not that the ride has stops", async () => {
  const seek = { ...held, limited: "loop" } as unknown as RouteResponse["hills_seek"];
  const screen = await render(<FacilityBreakdown route={route({ hills_seek: seek })} part="notices" />);
  assert.match(screen.text(), /No climb search on a loop\. This is the fastest route/);
  assert.doesNotMatch(screen.text(), /has stops/);
});

test("Fine with hills on a loop says it is a loop", async () => {
  const tolerate = { ...held, weight: 1, discount_s: 0, limited: "loop" } as unknown as RouteResponse["hills_tolerate"];
  const screen = await render(<FacilityBreakdown route={route({ hills_tolerate: tolerate })} part="notices" />);
  assert.match(screen.text(), /No hill comparison on a loop\. This is the usual route/);
  assert.doesNotMatch(screen.text(), /has stops/);
});

test("A route with legs the router would not read says so, and a fully read one says nothing", async () => {
  const unread = await render(<FacilityBreakdown route={route({ unrated_m: 160934 })} part="notices" />);
  assert.match(unread.text(), /100\.0 mi \(160\.9 km\) not rated: its traffic stress could not be read/);
  await unread.unmount();
  const read = await render(<FacilityBreakdown route={route({ unrated_m: 0 })} part="notices" />);
  assert.doesNotMatch(read.text(), /could not be read/);
});

// The owner, 2026-12-10: "Maybe make it grey with dashes, so it looks like concrete?"
test("A route on a sidewalk lists it in the route legend as a sidewalk, its swatch dashed like the line", async () => {
  const screen = await render(
    <FacilityBreakdown
      route={route({
        stress_spans: [
          { from_m: 0, to_m: 3000, tier: 1, facility: null },
          { from_m: 3000, to_m: 4000, tier: 4, facility: null, sidewalk: true },
        ],
      })}
    />,
  );
  const legend = screen.container.querySelector<HTMLElement>('[aria-label="Route color legend"]');
  assert.ok(legend, "the route legend is shown");
  assert.match(legend.textContent ?? "", /Sidewalk/);
  assert.doesNotMatch(legend.textContent ?? "", /LTS 4/, "not listed as a stressful road");
  const row = [...legend.querySelectorAll("li")].find((li) => /Sidewalk/.test(li.textContent ?? ""));
  assert.ok(row?.querySelector("line[stroke-dasharray]"), "its swatch is dashed");
});

test("A route on an Avoid road draws Avoid's dash-dot in its legend swatch, as the map does", async () => {
  const screen = await render(
    <FacilityBreakdown route={route({ stress_spans: [{ from_m: 0, to_m: 4000, tier: 5, facility: null }], stress_m: { "5": 4000 } })} />,
  );
  const legend = screen.container.querySelector<HTMLElement>('[aria-label="Route color legend"]');
  assert.ok(legend);
  const width = routeClasses().find((c) => c.key === "5")!.width;
  const mark = legend.querySelector("line.route-avoid-mark");
  assert.ok(mark, "the swatch draws the mark");
  assert.equal(mark.getAttribute("stroke"), ROUTE_AVOID_MARK);
  assert.equal(Number(mark.getAttribute("stroke-width")), routeMarkWidth(width));
  assert.equal(mark.getAttribute("stroke-dasharray"), routeMarkDash(width));
});
