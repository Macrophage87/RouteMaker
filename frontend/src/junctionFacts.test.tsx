// What a rated junction's card shows of what its rating rests on (the owner, 2026-12-09: "The junction dots should
// have the known input data similar to how we show data on roadways and should state where things are inferred";
// "show the intersection and have arrows for each movement with each color"; each movement drawn from every
// approach in its one colour, his pick). Rendered parts only: the card as the rider meets it.
import { test } from "node:test";
import assert from "node:assert/strict";
import "./testSupport/render.ts";
import { PALETTES } from "./stressStyle.js";
import { ratedMapCardBody, type RatedMapJunction } from "./lib/ratedMap.ts";
import { attachJunctionFacts, junctionArrows, type JunctionFacts, type JunctionRoad } from "./lib/junctionFacts.ts";
import type { RoadFact } from "./lib/roadInfo.ts";

const J: RatedMapJunction = {
  lon: -77.03,
  lat: 38.9,
  level: 4,
  moves: [
    { move: "cross", level: 3, wait_s: 30 },
    { move: "left", level: 4, wait_s: 45 },
    { move: "along", level: 1, wait_s: 6 },
  ],
};

const fact = (id: string, label: string, value: string, kind: RoadFact["kind"], source: string): RoadFact => ({
  id,
  label,
  value,
  kind,
  source,
  date: null,
  detail: `About ${label.toLowerCase()}.`,
  input: true,
});

const road = (name: string, step: number, arms: number[], facts: RoadFact[] = []): JunctionRoad => ({
  name,
  level: `LTS ${step}`,
  step,
  path: false,
  facts,
  arms,
});

const FACTS: JunctionFacts = {
  found: true,
  control: fact("control", "Control", "Traffic signal", "record", "OpenStreetMap"),
  roads: [
    road("Rhode Island Avenue Northeast", 4, [90, 270], [
      fact("speed", "Speed limit", "30 mph (48 km/h), posted", "record", "DDOT street record"),
      fact("lanes", "Through lanes", "3 each way", "record", "OpenStreetMap"),
    ]),
    road("4th Street Northeast", 1.5, [0, 180], [fact("traffic", "Traffic", "Not counted", "estimated", "Read from the road's type")]),
  ],
  evidence: { records: 3, inputs: 4, strength: "strong", words: "Strong evidence: 3 of 4 from records" },
  assumed: "No map holds the signal timing, so the raters took the ordinary case.",
  rated: "November 2026",
};

const answering = (body: unknown) => async (url: string) => {
  assert.match(url, /^\/api\/junctions\/facts\?lon=-77\.030000&lat=38\.900000$/);
  return { ok: true, json: async () => body };
};

const count = (arrows: { move: string }[]) =>
  Object.fromEntries(["along", "cross", "left"].map((m) => [m, arrows.filter((a) => a.move === m).length]));

test("at a crossroads each movement is drawn from every way in: along both ways, across both ways, four lefts", () => {
  const arrows = junctionArrows(FACTS.roads, J.moves);
  assert.deepEqual(count(arrows), { along: 2, cross: 2, left: 4 });
  // Northbound (in from the south arm, 180) and southbound (in from the north arm, 0) both cross.
  assert.deepEqual(arrows.filter((a) => a.move === "cross").map((a) => [a.from, a.to]), [[0, 180], [180, 0]]);
  // A left in from the south turns west, onto the main road.
  assert.ok(arrows.some((a) => a.move === "left" && a.from === 180 && a.to === 270));
  assert.ok(arrows.every((a) => a.level === J.moves.find((m) => m.move === a.move)?.level), "one colour a movement");
});

test("at a T the side street has nowhere to cross to, and only the lefts with a road to turn into are drawn", () => {
  const roads = [road("Main", 4, [90, 270]), road("Side", 1, [180])];
  const arrows = junctionArrows(roads, J.moves);
  assert.deepEqual(count(arrows), { along: 2, cross: 0, left: 2 });
  // Eastbound on the main road has no road to its left: no left from the west arm.
  assert.ok(!arrows.some((a) => a.move === "left" && a.from === 270));
});

test("a movement that cannot be made there is not drawn", () => {
  const arrows = junctionArrows(FACTS.roads, J.moves.filter((m) => m.move !== "left"));
  assert.equal(arrows.filter((a) => a.move === "left").length, 0);
});

test("the card gets the drawing in each movement's colour and the facts, records and estimates told apart", async () => {
  const card = ratedMapCardBody(J);
  document.body.append(card);
  assert.equal(await attachJunctionFacts(card, J, J.moves, null, undefined, answering(FACTS)), true);
  const svg = card.querySelector("svg.junction-diagram");
  assert.ok(svg, "drawn under the title");
  assert.equal(svg.getAttribute("aria-hidden"), "true", "the list says it in words");
  assert.equal(card.querySelector("strong")?.nextElementSibling?.className, "junction-diagram-box");
  assert.equal(svg.querySelectorAll(".junction-arrow").length, 8);
  assert.ok(svg.innerHTML.includes(PALETTES.twotone[4].color), "the left in LTS 4's colour");
  assert.ok(svg.innerHTML.includes(PALETTES.twotone[1].color), "riding along in LTS 1's colour");
  assert.match(card.textContent ?? "", /rated once, for its hardest approach/);
  const details = card.querySelector("details");
  assert.ok(details && !details.open, "the facts start folded");
  assert.match(details.querySelector("summary")?.textContent ?? "", /What the rating rests on.*Strong evidence: 3 of 4 from records/);
  const rows = [...details.querySelectorAll(".road-facts-row")].map((row) => row.textContent ?? "");
  assert.equal(rows.length, 4);
  assert.match(rows[0], /Control: Traffic signal, from a record.*OpenStreetMap/);
  assert.match(rows[3], /Traffic: Not counted estimated/);
  assert.equal(details.querySelectorAll(".road-facts-row-estimated").length, 1);
  const names = [...details.querySelectorAll(".junction-facts-road-name")].map((p) => p.textContent);
  assert.deepEqual(names, ["Rhode Island Avenue Northeast · LTS 4", "4th Street Northeast · LTS 1.5"]);
  assert.match(details.textContent ?? "", /took the ordinary case/);
  // Each fact's (i) opens its note in place.
  const info = details.querySelector<HTMLButtonElement>(".road-facts-info");
  assert.ok(info);
  assert.equal(info.getAttribute("aria-label"), "About Control");
  info.click();
  assert.equal(info.getAttribute("aria-expanded"), "true");
  card.remove();
});

test("the route's own movement is drawn bold and the others faded", async () => {
  const card = ratedMapCardBody(J);
  await attachJunctionFacts(card, J, J.moves, "left", undefined, answering(FACTS));
  const groups = [...card.querySelectorAll(".junction-arrow")];
  assert.ok(groups.filter((g) => g.classList.contains("junction-arrow-left")).every((g) => !g.getAttribute("opacity")));
  assert.ok(groups.filter((g) => !g.classList.contains("junction-arrow-left")).every((g) => g.getAttribute("opacity") === "0.35"));
});

test("a card closed before the answer comes is left as it was", async () => {
  const card = ratedMapCardBody(J);
  const before = card.innerHTML;
  const ask = new AbortController();
  const slow = async () => {
    ask.abort();
    return { ok: true, json: async () => FACTS };
  };
  assert.equal(await attachJunctionFacts(card, J, J.moves, null, ask.signal, slow), false);
  assert.equal(card.innerHTML, before);
});

test("nothing found or no answer leaves the card as it was", async () => {
  for (const fetcher of [
    answering({ found: false, control: null, roads: [], evidence: null, assumed: "" }),
    async () => ({ ok: false, json: async () => ({}) }),
    async () => {
      throw new Error("offline");
    },
  ]) {
    const card = ratedMapCardBody(J);
    const before = card.innerHTML;
    assert.equal(await attachJunctionFacts(card, J, J.moves, null, undefined, fetcher), false);
    assert.equal(card.innerHTML, before);
  }
});
