// What a rated junction's card shows of what its rating rests on (the owner, 2026-12-09: "The junction dots should
// have the known input data similar to how we show data on roadways and should state where things are inferred";
// "show the intersection and have arrows for each movement with each color"; each movement drawn from every
// approach in its one colour, his pick). Rendered parts only: the card as the rider meets it.
import { test } from "node:test";
import assert from "node:assert/strict";
import "./testSupport/render.ts";
import { PALETTES } from "./stressStyle.js";
import { ratedMapCardBody, type RatedMapJunction } from "./lib/ratedMap.ts";
import { shortRoadName, attachJunctionFacts, junctionArrows, type JunctionFacts, type JunctionRoad } from "./lib/junctionFacts.ts";
import type { RoadFact } from "./lib/roadInfo.ts";
import { loadLanguage, setLanguageForTest } from "./lib/i18n.ts";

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

test("an unrated move a one-way rules out is drawn and said as not possible, from that way only", async () => {
  // 4th St one-way northbound: no riding in from its north arm, nor out along its south arm.
  const roads = [FACTS.roads[0], { ...FACTS.roads[1], no_entry: [0], no_exit: [180] }];
  const moves = J.moves.filter((m) => m.move !== "left");
  const card = ratedMapCardBody({ ...J, moves });
  await attachJunctionFacts(card, J, moves, null, undefined, answering({ ...FACTS, roads }));
  // The left in from the north, the left off Rhode Island into the south arm, and the rated crossing in from the north:
  // a grey dashed arrow with a cross.
  assert.equal(card.querySelectorAll(".junction-arrow-impossible").length, 3);
  const label = (heading: string) =>
    [...card.querySelectorAll("button.junction-way")].map((b) => b.getAttribute("aria-label") ?? "").find((l) => l.startsWith(heading)) ?? "";
  assert.match(label("Heading south"), /Left turn at Rhode Island Ave NE: not possible here/);
  // Northbound the left is legal, only unrated: not drawn, not called impossible.
  assert.doesNotMatch(label("Heading north"), /Left turn/);
  // Some lefts can be made, so the list does not say the left is impossible.
  assert.doesNotMatch(card.querySelector(".junction-card-moves")?.textContent ?? "", /not possible/);
});

test("an unrated move every way in rules out is said in the list", async () => {
  const roads = [{ ...FACTS.roads[0], no_entry: [90, 270], no_exit: [90, 270] }, FACTS.roads[1]];
  const moves = J.moves.filter((m) => m.move !== "left");
  const card = ratedMapCardBody({ ...J, moves });
  await attachJunctionFacts(card, J, moves, null, undefined, answering({ ...FACTS, roads }));
  assert.match(card.querySelector(".junction-card-moves")?.textContent ?? "", /Left turn at Rhode Island Ave NE: not possible here/);
});

test("an unrated left the roads allow both ways is not drawn and not called impossible", async () => {
  const moves = J.moves.filter((m) => m.move !== "left");
  const card = ratedMapCardBody({ ...J, moves });
  await attachJunctionFacts(card, J, moves, null, undefined, answering(FACTS));
  assert.equal(card.querySelectorAll(".junction-arrow-impossible").length, 0);
  assert.equal(card.querySelectorAll(".junction-arrow-left").length, 0);
  assert.doesNotMatch(card.textContent ?? "", /not possible/);
  const labels = [...card.querySelectorAll("button.junction-way")].map((b) => b.getAttribute("aria-label") ?? "").join(" ");
  assert.doesNotMatch(labels, /Left turn|not possible/);
});

test("a rated move whose way in or out a one-way closes is drawn as not possible from there, rated elsewhere", async () => {
  // 4th St one-way northbound: no riding in from its north arm, nor out along its south arm.
  const roads = [FACTS.roads[0], { ...FACTS.roads[1], no_entry: [0], no_exit: [180] }];
  const card = ratedMapCardBody(J);
  await attachJunctionFacts(card, J, J.moves, null, undefined, answering({ ...FACTS, roads }));
  // Across and the left in from the north, and the left off Rhode Island into the south arm.
  assert.equal(card.querySelectorAll(".junction-arrow-impossible").length, 3);
  const label = (heading: string) =>
    [...card.querySelectorAll("button.junction-way")].map((b) => b.getAttribute("aria-label") ?? "").find((l) => l.startsWith(heading)) ?? "";
  assert.match(label("Heading south"), /Across Rhode Island Ave NE: not possible here/);
  assert.doesNotMatch(label("Heading south"), /LTS/);
  assert.match(label("Heading north"), /Across Rhode Island Ave NE LTS 3/);
  // Each is made from some way in, so the list keeps its rated rows and says nothing is impossible.
  const list = card.querySelector(".junction-card-moves")?.textContent ?? "";
  assert.match(list, /Across Rhode Island Ave NE/);
  assert.doesNotMatch(list, /not possible/);
});

test("the drawing opens on the hardest movement's way in, a tap shows another way's; a compass rose and the road names", async () => {
  const card = ratedMapCardBody(J);
  document.body.append(card);
  await attachJunctionFacts(card, J, J.moves, null, undefined, answering(FACTS));
  const shown = () => [...card.querySelectorAll(".junction-arrow")].filter((g) => g.getAttribute("display") !== "none");
  // Never bare: the way in of the hardest rated movement is pressed, and only its arrows show.
  const opened = card.querySelector<HTMLButtonElement>('button.junction-way[aria-pressed="true"]');
  assert.ok(opened, "a way in is pressed as the card opens");
  assert.ok(shown().length > 0 && shown().every((g) => g.getAttribute("data-from") === opened.dataset.from));
  opened.click();
  assert.equal(shown().length, 0, "its second tap hides them");
  const ways = [...card.querySelectorAll<HTMLButtonElement>("button.junction-way")];
  assert.deepEqual(ways.map((b) => b.getAttribute("aria-label")?.split(",")[0]).sort(), ["Heading east", "Heading north", "Heading south", "Heading west"]);
  assert.equal(card.querySelector(".junction-ways")?.getAttribute("role"), "group");
  const north = ways.find((b) => b.getAttribute("aria-label")?.startsWith("Heading north"));
  assert.match(north?.getAttribute("aria-label") ?? "", /^Heading north, \S/, "named with its road");
  // The drawing is hidden from screen readers, so the button names the moves it shows.
  assert.match(north?.getAttribute("aria-label") ?? "", /: (Across|Left turn at|Along) Rhode Island Ave NE /);
  // The instruction once, on the card; why each is rated once, inside the facts.
  assert.match(card.querySelector(".junction-facts")?.textContent ?? "", /Each is rated once, for its hardest approach\./);
  assert.ok(north);
  north.click();
  assert.equal(north.getAttribute("aria-pressed"), "true");
  // In from the south arm: across, and a left onto the main road.
  assert.ok(shown().length > 0 && shown().every((g) => g.getAttribute("data-from") === "180"));
  north.click();
  assert.equal(shown().length, 0, "a second tap hides them again");
  assert.ok(card.querySelector(".junction-compass"));
  const names = [...card.querySelectorAll(".junction-road-name")].map((n) => n.textContent);
  assert.deepEqual(names, ["Rhode Island Ave NE", "4th St NE"]);
  card.remove();
});

test("ways in whose dots would sit on top of each other show one dot each (the owner, 2026-12-13)", async () => {
  // L St split into two ways with different facts, a cycle track beside 20th St, and a road meeting at a sharp angle
  // near the top edge: each pair would draw two dots almost on one spot.
  const facts: JunctionFacts = {
    ...FACTS,
    roads: [
      road("L Street Northwest", 3, [88, 270]),
      road("L Street Northwest", 3, [92]),
      road("20th Street Northwest", 2, [2, 180]),
      { ...road("20th Street Northwest Cycletrack", 1, [176]), path: true },
      road("Connecticut Avenue Northwest", 3, [340]),
    ],
  };
  const card = ratedMapCardBody(J);
  document.body.append(card);
  await attachJunctionFacts(card, J, J.moves, null, undefined, answering(facts));
  const ways = [...card.querySelectorAll<HTMLButtonElement>("button.junction-way")];
  const headings = ways.map((b) => b.getAttribute("aria-label")?.split(",")[0]).sort();
  assert.deepEqual(headings, ["Heading east", "Heading north", "Heading south", "Heading west"], "one dot a way in");
  // No two dots close enough for their tap areas (44 px in a 300 px drawing) to overlap.
  const spots = ways.map((b) => [parseFloat(b.style.left) * 3, parseFloat(b.style.top) * 1.8]);
  for (const [i, a] of spots.entries())
    for (const b of spots.slice(i + 1)) assert.ok(Math.hypot(a[0] - b[0], a[1] - b[1]) >= 44, "dots stay apart");
  // The busier road keeps the dot: the south dot is 20th St's, not the cycle track's.
  assert.ok(ways.some((b) => b.dataset.from === "180"));
  // A shared dot shows the moves from every way in it: Connecticut Ave's are still there under 20th St's north dot.
  const north = ways.find((b) => b.dataset.from === "2");
  assert.ok(north);
  if (north.getAttribute("aria-pressed") !== "true") north.click();
  const shownFrom = new Set(
    [...card.querySelectorAll(".junction-arrow")].filter((g) => g.getAttribute("display") !== "none").map((g) => g.getAttribute("data-from")),
  );
  assert.deepEqual([...shownFrom].sort(), ["2", "340"]);
  // And says them way by way, each with its own heading and road (the 2026-12-13 review).
  const said = north.getAttribute("aria-label")?.split("; ") ?? [];
  assert.equal(said.length, 2, north.getAttribute("aria-label") ?? "");
  assert.match(said[0], /^Heading south, 20th Street Northwest: /);
  assert.match(said[1], /^Heading [a-z]+, Connecticut Avenue Northwest: /);
  card.remove();
});

test("a side road at a sharp angle keeps its left, and a route in from it opens on the dot it shares", async () => {
  // A Y: the side road joins 30 degrees off the main road's south arm, so the two share a dot.
  const facts: JunctionFacts = { ...FACTS, roads: [road("Main Street", 4, [0, 180]), road("Side Street", 1, [150])] };
  const card = ratedMapCardBody(J);
  document.body.append(card);
  await attachJunctionFacts(card, J, J.moves, null, undefined, answering(facts), { from: 150, to: 180 });
  const ways = [...card.querySelectorAll<HTMLButtonElement>("button.junction-way")];
  assert.equal(ways.length, 2, "one dot north, one shared dot south");
  const pressed = card.querySelector<HTMLButtonElement>('button.junction-way[aria-pressed="true"]');
  assert.equal(pressed?.dataset.from, "180", "the route's way in is the shared dot");
  assert.match(pressed?.getAttribute("aria-label") ?? "", /Left turn at/);
  // The side road's left is drawn and bold; the main road's straight on from the same dot is faded.
  const left = card.querySelector('.junction-arrow-left[data-from="150"]');
  assert.equal(left?.getAttribute("display"), "inline", "the side road's left shows");
  assert.equal(left?.getAttribute("opacity"), null, "the route's own move is not faded");
  const along = card.querySelector('.junction-arrow-along[data-from="180"]');
  assert.equal(along?.getAttribute("display"), "inline");
  assert.equal(along?.getAttribute("opacity"), "0.35", "the other moves from the shared dot are faded");
  card.remove();
});

test("on a route the route's own way in is picked and its maneuver drawn bold", async () => {
  const card = ratedMapCardBody(J);
  // In from the south, out to the west: a left onto the main road.
  await attachJunctionFacts(card, J, J.moves, "left", undefined, answering(FACTS), { from: 182, to: 268 });
  const pressed = card.querySelector('button.junction-way[aria-pressed="true"]');
  assert.match(pressed?.getAttribute("aria-label") ?? "", /^Heading north/);
  const shown = [...card.querySelectorAll(".junction-arrow")].filter((g) => g.getAttribute("display") !== "none");
  const bold = shown.filter((g) => !g.getAttribute("opacity"));
  assert.equal(bold.length, 1);
  assert.ok(bold[0].classList.contains("junction-arrow-left"));
});

test("the card gets the drawing in each movement's colour and the facts, records and estimates told apart", async () => {
  const card = ratedMapCardBody(J);
  document.body.append(card);
  assert.equal(await attachJunctionFacts(card, J, J.moves, null, undefined, answering(FACTS)), true);
  const svg = card.querySelector("svg.junction-diagram");
  assert.ok(svg, "drawn under the title");
  assert.equal(svg.getAttribute("aria-hidden"), "true", "the list says it in words");
  assert.equal(card.querySelector(".junction-card-street-view")?.nextElementSibling?.className, "junction-diagram-box");
  assert.equal(svg.querySelectorAll(".junction-arrow").length, 8);
  assert.ok(svg.innerHTML.includes(PALETTES.twotone[4].color), "the left in LTS 4's colour");
  assert.ok(svg.innerHTML.includes(PALETTES.twotone[1].color), "riding along in LTS 1's colour");
  assert.match(card.textContent ?? "", /Tap a dot.*rated once, for its hardest approach/);
  const details = card.querySelector("details");
  assert.ok(details && !details.open, "the facts start folded");
  assert.match(details.querySelector("summary")?.textContent ?? "", /What the rating rests on.*Strong evidence: 3 of 4 from records/);
  const rows = [...details.querySelectorAll(".road-facts-row")].map((row) => row.textContent ?? "");
  assert.equal(rows.length, 4);
  const moveRows = [...card.querySelectorAll(".junction-card-moves li")].map((li) => li.textContent);
  assert.deepEqual(moveRows.map((r) => r?.split(" LTS")[0]), [
    "Across Rhode Island Ave NE",
    "Left turn at Rhode Island Ave NE",
    "Along Rhode Island Ave NE",
  ], "each movement named by the road it is rated against");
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

test("with no route line, the route's own movement is drawn bold and the others faded", async () => {
  const card = ratedMapCardBody(J);
  await attachJunctionFacts(card, J, J.moves, "left", undefined, answering(FACTS));
  const groups = [...card.querySelectorAll(".junction-arrow")];
  assert.ok(groups.filter((g) => g.classList.contains("junction-arrow-left")).every((g) => !g.getAttribute("opacity")));
  assert.ok(groups.filter((g) => !g.classList.contains("junction-arrow-left")).every((g) => g.getAttribute("opacity") === "0.35"));
  // Shown from the first way in a left is made from, so the bold arrow is on screen.
  const shown = groups.filter((g) => g.getAttribute("display") !== "none");
  assert.ok(shown.some((g) => g.classList.contains("junction-arrow-left") && !g.getAttribute("opacity")));
  assert.equal(card.querySelectorAll('button.junction-way[aria-pressed="true"]').length, 1);
});

test("a road name shortens only its street type and quadrant at the end", () => {
  assert.equal(shortRoadName("Rhode Island Avenue Northeast"), "Rhode Island Ave NE");
  assert.equal(shortRoadName("West Virginia Avenue Northeast"), "West Virginia Ave NE");
  assert.equal(shortRoadName("Avenue Road"), "Avenue Rd");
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

test("the card says its control in one line right under its title, before the facts come (the owner, 2026-12-11)", async () => {
  const lines = async (control: RatedMapJunction["control"]) => {
    const j = { ...J, control };
    const card = ratedMapCardBody(j);
    document.body.append(card);
    // The facts never come: the line is the map row's own.
    const waiting = attachJunctionFacts(card, j, j.moves, null, undefined, () => new Promise(() => {}));
    void waiting;
    const said = [...card.children].map((el) => el.textContent ?? "");
    card.remove();
    return said;
  };
  assert.deepEqual((await lines("signal")).slice(0, 2), ["Junction rated LTS 4", "Traffic signal"]);
  assert.equal((await lines("stop"))[1], "Stop sign");
  assert.equal((await lines("yield"))[1], "Yield sign");
  assert.equal((await lines("crosswalk"))[1], "Crosswalk, no signal or sign");
  // Nothing mapped: the raters took it as having none, so the line says it is an estimate.
  assert.equal((await lines("none"))[1], "No signal or sign estimated");
  // An older server's rows carry no control: no line, Street View then the movements under the title.
  assert.equal((await lines(undefined))[1], "Street View");
  assert.ok((await lines(undefined))[2].startsWith("Crossing"));
});

test("the control line stays under the title, above the drawing, and the facts tell an all-way stop apart", async () => {
  const stop: RatedMapJunction = { ...J, control: "stop" };
  const card = ratedMapCardBody(stop);
  document.body.append(card);
  const allWay = { ...FACTS, control: fact("control", "Control", "All-way stop", "record", "OpenStreetMap"), control_key: "all_way_stop" as const };
  assert.equal(await attachJunctionFacts(card, stop, stop.moves, null, undefined, answering(allWay)), true);
  const said = [...card.children].slice(0, 4).map((el) => el.className || el.tagName);
  assert.deepEqual(said, ["STRONG", "junction-control", "junction-card-street-view", "junction-diagram-box"]);
  assert.equal(card.querySelectorAll(".junction-control").length, 1, "one line, replaced");
  assert.equal(card.querySelector(".junction-control")?.textContent, "All-way stop");
  card.remove();
});

test("the control line is in the page's language", async () => {
  await loadLanguage("fr");
  setLanguageForTest("fr");
  try {
    const j: RatedMapJunction = { ...J, control: "signal" };
    const card = ratedMapCardBody(j);
    void attachJunctionFacts(card, j, j.moves, null, undefined, () => new Promise(() => {}));
    assert.equal(card.querySelector(".junction-control")?.textContent, "Feu de circulation");
  } finally {
    setLanguageForTest("en");
  }
});

test("a route's junction card gets the control line from the facts", async () => {
  const { junctionCardBody } = await import("./lib/junctionCard.ts");
  const { junctionItems } = await import("./lib/intersectionMarkers.ts");
  const [item] = junctionItems({
    intersections: [
      {
        m: 1609, lon: -77.03, lat: 38.9, severity: "red", reason: "Crossing", crossed_tier: 4, movement: "left",
        control: "signal", kind: "crossing", cost_ft: 4000, calm_mi: 0.76, calm_km: 1.22,
        rated: { move: "left", level: 4, moves: J.moves },
      },
    ],
  } as never);
  const card = junctionCardBody(item);
  await attachJunctionFacts(card, J, J.moves, "left", undefined, answering({ ...FACTS, control_key: "signal" }));
  assert.equal(card.querySelector("strong")?.nextElementSibling?.textContent, "Traffic signal");
});

test("a route's junction card says its control once, in this route's words", async () => {
  const { junctionCardBody } = await import("./lib/junctionCard.ts");
  const { junctionItems } = await import("./lib/intersectionMarkers.ts");
  const said = async (control: string, control_key: string) => {
    const junction = { m: 1609, lon: -77.03, lat: 38.9, severity: "red", reason: `Crossing a 4-lane road, ${control} (rated LTS 4)`, crossed_tier: 4, movement: "straight", control: "stop", kind: "crossing", cost_ft: 4000 };
    const [item] = junctionItems({ intersections: [{ ...junction, rated: { move: "cross", level: 4, moves: J.moves } }] } as never);
    const card = junctionCardBody(item);
    await attachJunctionFacts(card, J, J.moves, "cross", undefined, answering({ ...FACTS, control_key } as never));
    return [...card.querySelectorAll(".junction-control, .junction-card-control")].map((p) => p.textContent);
  };
  assert.deepEqual(await said("stop sign on your side", "stop"), ["Stop sign on your side"]);
  assert.deepEqual(await said("no signal mapped", "none"), ["No signal mapped"]);
  assert.deepEqual(await said("cross traffic stops", "stop"), ["Stop sign", "Cross traffic stops"]);
});

test("on a route's junction card the rows take the road's name and keep this route's mark", async () => {
  const { junctionCardBody } = await import("./lib/junctionCard.ts");
  const { junctionItems } = await import("./lib/intersectionMarkers.ts");
  const [item] = junctionItems({
    intersections: [
      {
        m: 1609, lon: -77.03, lat: 38.9, severity: "red", reason: "Crossing", crossed_tier: 4, movement: "left",
        control: "signal", kind: "crossing", cost_ft: 4000, calm_mi: 0.76, calm_km: 1.22,
        rated: { move: "left", level: 4, moves: J.moves },
      },
    ],
  } as never);
  const card = junctionCardBody(item);
  await attachJunctionFacts(card, J, J.moves, "left", undefined, answering(FACTS));
  const rows = [...card.querySelectorAll(".junction-card-moves li")].map((li) => li.textContent ?? "");
  assert.ok(rows.slice(0, 1).some((r) => r.startsWith("Your route Left turn at Rhode Island Ave NE LTS 4")), rows.join(" | "));
  const ways = [...card.querySelectorAll("button.junction-way")].map((b) => b.getAttribute("aria-label") ?? "");
  assert.ok(ways.some((w) => w.includes("Across Rhode Island Ave NE")), "the way-in buttons say it the same way");
});

test("on a route's own junction both lists name the road, and a move not possible goes behind the fold with the others", async () => {
  const { junctionCardBody } = await import("./lib/junctionCard.ts");
  const { junctionItems } = await import("./lib/intersectionMarkers.ts");
  const moves = J.moves.filter((m) => m.move !== "left");
  const [item] = junctionItems({ intersections: [{ m: 0, lon: J.lon, lat: J.lat, severity: "red", reason: "Crossing a road", crossed_tier: 4, movement: "straight", control: "stop", kind: "crossing", cost_ft: 4000, calm_mi: 0.76, calm_km: 1.22, rated: { move: "cross", level: 4, moves } } as never] });
  const card = junctionCardBody(item);
  const roads = [{ ...FACTS.roads[0], no_entry: [90, 270], no_exit: [90, 270] }, FACTS.roads[1]];
  await attachJunctionFacts(card, J, moves, "cross", undefined, answering({ ...FACTS, roads }));
  const [mine, others] = [...card.querySelectorAll(".junction-card-moves")].map((list) => list.textContent ?? "");
  assert.match(mine, /Rhode Island Ave NE/);
  assert.doesNotMatch(mine, /not possible/);
  assert.match(others, /Rhode Island Ave NE.*Left turn at Rhode Island Ave NE: not possible here/);
  // Its own movement the only one rated: what is not possible is left to the drawing, not listed in view.
  const one = moves.filter((m) => m.move === "cross");
  const [lone] = junctionItems({ intersections: [{ ...item, m: 0, lon: J.lon, lat: J.lat, severity: "red", reason: "Crossing a road", movement: "straight", control: "stop", kind: "crossing", rated: { move: "cross", level: 4, moves: one } } as never] });
  const only = junctionCardBody(lone);
  await attachJunctionFacts(only, J, one, "cross", undefined, answering({ ...FACTS, roads }));
  assert.doesNotMatch(only.querySelector(".junction-card-moves")?.textContent ?? "", /not possible/);
});
