// DC's boundary stones: where they stand, what a press on one says, and when their code is asked for.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { STONES, STONE_PX, stoneIcon, stoneSpotRows, stoneWords } from "../lib/boundaryStones.ts";
import { haversineM } from "../lib/geo.ts";
import { ROUTE_HERE, type StopActionFor } from "../lib/stopCard.ts";
import { render } from "../testSupport/render.ts";
import { signsMap } from "../testSupport/signsMap.ts";
import { STONES_MIN_ZOOM, stonesLayer } from "./BoundaryStonesOverlay.ts";
import { closeStopCard } from "./mapOverlay.ts";
import { STONES_LAYER } from "./signPress.ts";
import { BoundaryStones, STONES_BOX, ghostRowsNear } from "./wildernessNear.ts";

afterEach(() => closeStopCard());

const stone = (id: string) => STONES.find((s) => s.id === id)!;
const actionFor: StopActionFor = () => ({ text: ROUTE_HERE, run: () => undefined });

async function pressed(id: string, riding = false) {
  const stand = signsMap(STONES_LAYER, 16, stone(id).at);
  await render(<BoundaryStones getMap={() => stand.map} riding={riding} actionFor={actionFor} />);
  await stand.settle();
  await stand.press(stone(id).at);
  const card = stand.popup()!;
  return {
    title: card.querySelector("strong")?.textContent,
    lines: [...card.querySelectorAll("p")].map((p) => p.textContent),
    links: [...card.querySelectorAll("a")].map((a) => a.href),
    button: card.querySelector("button:not(.maplibregl-popup-close-button)")?.textContent,
  };
}

test("all 40, clockwise from the south corner, each about a mile from the last", () => {
  assert.equal(new Set(STONES.map((s) => s.id)).size, 40);
  STONES.forEach((s, i) => {
    const miles = haversineM(s.at, STONES[(i + 1) % 40].at) / 1609.344;
    // SW 1, SW 2 and SE 9 were set again up to 0.35 mi away.
    assert.ok(miles > 0.6 && miles < 1.4, `${s.id}: ${miles} mi`);
  });
  const [w, south, e, n] = STONES_BOX;
  for (const { at, id } of STONES) assert.ok(at[0] - 0.0046 > w && at[0] + 0.0046 < e && at[1] - 0.0036 > south && at[1] + 0.0036 < n, `${id} and a quarter mile round it in the box`);
});

test("a press gives what stands there, where to look, Ride here and the stone's own page", async () => {
  assert.deepEqual(await pressed("SW4"), {
    title: "Boundary stone, SW 4",
    lines: ["Set in 1791 on DC's first border.", "By the King Street sidewalk, just northwest of S. Wakefield Street.", "Moved from its first spot."],
    links: ["https://dcstones.org/sw4"],
    button: ROUTE_HERE,
  });
  assert.deepEqual((await pressed("SW4", true)).links, [], "no link to read on the move");
});

test("one that is gone, replaced or on private ground says so; one nobody can reach has no Ride here", async () => {
  const first = (id: string) => stoneWords(stone(id)).lines[0];
  assert.equal(first("NE1"), "Stone gone. A plaque marks the spot.");
  assert.equal(first("SE7"), "Stone in storage since a 2024 crash.");
  assert.deepEqual(STONES.filter((s) => s.replaced).map((s) => [s.id, first(s.id)]), [
    ["SW2", "Replacement stone, set in 1920."],
    ["SE4", "Replacement stone, set in 2016."],
    ["SE8", "Replacement stone, set in 2016."],
  ]);
  assert.ok(stoneWords(stone("NW3")).lines.includes("In a private back yard. Ask first."));
  const shut = await pressed("NW5");
  assert.ok(shut.lines.includes("Inside a federal fence. No visitors."));
  assert.equal(shut.button, undefined);
  assert.equal(stoneSpotRows(stone("NW5").at)[0].noRide, true);
  assert.equal(stoneWords(stone("SOUTH")).title, "Boundary stone, South corner");
  assert.equal(stoneWords(stone("SOUTH")).website, "https://dcstones.org/south-cornerstone");
});

test("a tapped spot's list has the stone near it, for a screen reader and the keyboard", async () => {
  assert.deepEqual((await ghostRowsNear(stone("SW9").at)).filter((r) => r.kind === "stone").map((r) => r.name), ["Boundary stone, SW 9"]);
  assert.deepEqual(stoneSpotRows([-77.03, 38.89]), []);
});

test("not asked for further out, or away from DC", async () => {
  for (const stand of [signsMap(STONES_LAYER, STONES_MIN_ZOOM - 0.1, stone("SW9").at), signsMap(STONES_LAYER, 16, [-76.6, 39.3])]) {
    await render(<BoundaryStones getMap={() => stand.map} riding={false} actionFor={actionFor} />);
    await act(async () => void (await new Promise((done) => setTimeout(done, 60))));
    assert.ok(!stand.order().includes(STONES_LAYER));
  }
  assert.equal(stonesLayer().minzoom, STONES_MIN_ZOOM);
});

test("a stone's icon and a missing one's are drawn, and differ", () => {
  const [here, gone] = ["stone", "gone"].map((icon) => stoneIcon(icon, 1));
  assert.equal(here.width, STONE_PX);
  assert.notDeepEqual(here.data, gone.data);
  const middle = (STONE_PX * 15 + 15) * 4 + 3;
  assert.deepEqual([here.data[middle], gone.data[middle]], [255, 255], "a missing stone is an empty outline, not a hole");
});
