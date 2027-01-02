// The (i) on each setting of Plan's ride type card, and Compare, as the rider sees them (testSupport/render.ts).
import { afterEach, before, test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { choose, click, press, render, type, type Screen } from "./testSupport/render.ts";
import { adjustable } from "./RideTypeGraph.tsx";
import { TripSpeedInUse } from "./app/tripSpeed.ts";
import { RideTypePicker, RideTypeTiles } from "./RideTypePicker.tsx";
import { rideStart, startDials, type Dials } from "./lib/dials.ts";
import { removeOwn, saveOwn } from "./lib/ownRideTypes.ts";
import type { PresetId } from "./lib/presets.ts";
import { sources } from "./lib/rideFigures.ts";
import { rideFactors } from "./lib/ridePriorities.ts";
import { setUnitsForTest } from "./lib/units.ts";
import { setAccessibility } from "./stressStyle.js";

const EVERYDAY = {
  mph: 11.2, road: [1, 1.05, 1.1, 2.72, 4.33, 9.34, 14.34, 20, 20], junction: [0, 0, 0, 0.15, 0.3, 0.53, 4.16, 4.78, 5.4], avoid_entry: 2.54, entry_from: 5, junction_times: [1, 1], red_minutes: 18,
  climb_time: [1, 1, 1.2, 1.5, 1.9, 2.2, 2.25, 2.25, 2.25, 2.25, 2.25, 2.25, 2.25], climb: [1, 1, 1.2, 1.5, 1.9, 2.2, 2.47, 2.7, 2.96, 3.5, 4.5, 6.2, 8.8],
  surface: [1, 1.29, 1.98, 7], loose_gravel: false, turn: [15, 30, 30, 46], bend_shown: [0.5, 0.1, 0, 0], bend: [0, 0, 0, 0], wait_shown: [8, 29, 45], wait: [8, 29, 90],
};
const ROAD_BIKE = { ...EVERYDAY, road: [1, 1.02, 1.04, 1.72, 2.39, 4.1, 5.82, 11.48, 11.48], loose_gravel: true, wait: [30, 87, 225] };

const asked: Array<Record<string, unknown>> = [];
let online = true;
before(async () => {
  await RideTypeTiles.load();
  globalThis.fetch = (async (_url: string, init: RequestInit) => {
    if (!online) throw new TypeError("offline");
    const body = JSON.parse(String(init.body));
    asked.push(body);
    return new Response(JSON.stringify(body.preset === "road-bike" ? ROAD_BIKE : EVERYDAY));
  }) as typeof fetch;
});
afterEach(() => {
  asked.length = 0;
  online = true;
});

async function card(about: string, preset: PresetId = "default", dials: Dials = startDials(preset)) {
  const chosen: Array<{ preset: PresetId; dials: Dials }> = [];
  const screen = await render(<RideTypePicker preset={preset} dials={dials} onChoose={(p, d) => chosen.push({ preset: p, dials: d })} />);
  await click(screen.button(/Change$/));
  await click(screen.button(`About ${about}`));
  return { screen, chosen };
}
const said = (screen: Screen) => screen.container.querySelector(".ride-graph-said")?.textContent;

test("the graph is asked at the speed moved to for this trip, which is not kept", async () => {
  const screen = await render(
    <TripSpeedInUse.Provider value={{ ride: "default", mph: 20 }}>
      <RideTypePicker preset="default" dials={startDials("default")} onChoose={() => {}} />
    </TripSpeedInUse.Provider>,
  );
  await click(screen.button(/Change$/));
  await click(screen.button("About Everyday"));
  await click(screen.button("About Avoiding traffic"));
  assert.equal(asked.at(-1)?.cycling_speed_kmh, 32.2);
});

test("a setting's (i) opens its graph, the keys and a tap choose a level, and Back gives the focus back", async () => {
  const { screen } = await card("Everyday");
  await click(screen.button("About Avoiding traffic"));
  assert.ok(screen.dialog("Avoiding traffic"));
  assert.equal(said(screen), "LTS 4: a mile of road counts as 14 calm miles. A junction counts as 4.2 calm mi.");
  const graph = screen.get("slider");
  await press(graph, "End");
  assert.equal(said(screen), "Avoid: a mile of road counts as 20 calm miles. A junction counts as 5.4 calm mi. Each time you enter the road adds 2.5 calm mi.");
  assert.equal(graph.getAttribute("aria-valuetext"), said(screen));
  await press(graph, "Home");
  assert.match(said(screen)!, /^LTS 1: .* Its junctions are free\.$/);
  await act(async () => void graph.querySelectorAll(".ride-graph-hit")[4].dispatchEvent(new Event("click", { bubbles: true })));
  assert.match(said(screen)!, /^LTS 3: .* 4\.3 calm miles/);
  assert.match(screen.text(), /How we got these.*Our choice.*LTS 4\.5\. 5\.7 more per mile than LTS 4/s);
  await click(screen.button("Back to Everyday"));
  assert.equal(document.activeElement, screen.button("About Avoiding traffic"));
});

test("every setting has a graph and its sources; a climb seeker's hills and a Mass Ride's traffic do not", async () => {
  const { screen } = await card("Everyday");
  for (const { name } of rideFactors("default", startDials("default"))) {
    await click(screen.button(`About ${name}`));
    assert.ok(screen.get("slider"), name);
    assert.ok(screen.container.querySelectorAll(".ride-graph-sources li").length >= 3, name);
    assert.ok(!/NaN|undefined|\*\*|\{/.test(screen.text()), name);
    await click(screen.button("Back to Everyday"));
  }
  const without = (preset: PresetId) => rideFactors(preset, startDials(preset)).filter((factor) => !factor.graph).map((factor) => factor.id);
  assert.deepEqual([without("mountain-goat"), without("mass-ride"), without("run")], [["hills"], ["traffic"], ["trails", "waits"]]);
});

test("the graph is asked for at the rider's own settings, and Use this keeps them", async () => {
  const { screen, chosen } = await card("Everyday", "default", { ...startDials("default"), stress: 35, hills: 40, waitWeight: 3 });
  await click(screen.button("About Avoiding traffic"));
  assert.ok(range(screen));
  assert.deepEqual([asked[0].preset, asked[0].stress, asked[0].hills, asked[0].wait_weight], ["default", 35, 40, 3]);
  await click(screen.button("Back to Everyday"));
  await click(screen.button("About Waiting at lights and stops"));
  assert.match(screen.text(), /Starts at 1×\. Yours is 3×\./);
  await click(screen.button("Back to Everyday"));
  await click(screen.button("Use this"));
  assert.equal(chosen.length, 0);
  assert.equal(screen.all("dialog").length, 0);
});

const range = (screen: Screen) => screen.container.querySelector<HTMLInputElement>('.ride-setting input[type="range"]')!;
const rest = () => act(async () => void (await new Promise((done) => setTimeout(done, 200))));

test("moving climb tolerance asks for the graph again, the card follows, and Use this plans with it", async () => {
  const { screen, chosen } = await card("Gravel");
  await click(screen.button("About Climb tolerance"));
  const first = asked.length;
  assert.equal(range(screen).getAttribute("aria-valuetext"), "Up to 8%");
  const easy = () => Number(screen.container.querySelector(".ride-graph-easy")!.getAttribute("width"));
  const before = easy();
  await type(range(screen), "10");
  await type(range(screen), "12");
  assert.ok(easy() > before, "the comfortable part follows at once");
  assert.ok(screen.get("slider"), "the graph stays while the next is on its way");
  await rest();
  assert.equal(asked.length, first + 1, "asked once the slider rests");
  const sent = asked.at(-1)!.hills;
  assert.equal(chosen.length, 0);
  assert.match(screen.text(), /Yours is 12%\./);
  assert.match(screen.text(), /Never slower than 5 mph \(8 km\/h\)\. Steeper costs effort, not time\./);
  await click(screen.button("Back to Gravel"));
  assert.match(screen.text(), /Climb toleranceUp to 12%/);
  await click(screen.button("About Climb tolerance"));
  await click(screen.button("Use this"));
  assert.deepEqual([chosen.length, chosen[0].preset, chosen[0].dials.hills], [1, "gravel", sent]);
  assert.equal(screen.all("dialog").length, 0);
});

test("a setting moved on the ride type in use is used; Back to the tiles drops it", async () => {
  const { screen, chosen } = await card("Everyday");
  await click(screen.button("About Waiting at lights and stops"));
  await type(range(screen), "3");
  await click(screen.button("Back to Everyday"));
  assert.match(screen.text(), /Waiting at lights and stops3×/);
  await click(screen.button("Back"));
  await click(screen.button("About Everyday"));
  assert.match(screen.text(), /Waiting at lights and stops1×/);
  await click(screen.button("About Turns at junctions"));
  await type(range(screen), "45");
  await click(screen.button("Use this"));
  assert.deepEqual([chosen.length, chosen[0].dials.turnSeconds, chosen[0].dials.waitWeight], [1, 45, undefined]);
});

test("Sharp bends says each bend's lost seconds and what they count, and Use this keeps the move", async () => {
  const { screen, chosen } = await card("Everyday");
  assert.match(screen.text(), /Sharp bendsOffBends cost nothing extra\./);
  await click(screen.button("About Sharp bends"));
  assert.equal(said(screen), "A bend of 15 ft (5 m) radius: 0.5 seconds lost count as 0.");
  assert.match(screen.text(), /Radius of the bend/);
  await press(screen.get("slider", /^Graph/), "ArrowRight");
  assert.match(said(screen)!, /^A bend of 30 ft \(9 m\) radius: 0\.1 seconds/);
  await type(range(screen), "2");
  await click(screen.button("Use this"));
  assert.deepEqual([chosen.length, chosen[0].dials.bendWeight], [1, 2]);
});

test("offline after a move, the slider stays and Try again brings the graph; Change settings takes the move", async () => {
  const { screen, chosen } = await card("Gravel");
  await click(screen.button("About Avoiding traffic"));
  online = false;
  await type(range(screen), "0");
  assert.match(screen.text(), /this route may use busy, fast roads/);
  await rest();
  assert.match(screen.text(), /It needs a connection\./);
  assert.equal(range(screen).value, "0");
  online = true;
  await click(screen.button("Try again"));
  assert.ok(screen.get("slider", /^Graph: Avoiding traffic, Gravel/));
  await click(screen.button("Back to Gravel"));
  await click(screen.button("Change settings"));
  assert.deepEqual([chosen[0].preset, chosen[0].dials.stress], ["gravel", 0]);
});

test("passengers and the rider's own ride type keep their own moves", async () => {
  const mine = saveOwn("Slow Sunday", "gravel", { ...startDials("gravel"), stress: 90 })!;
  for (const name of ["Slow Sunday", /passengers/i]) {
    const screen = await render(<RideTypePicker preset="default" dials={startDials("default")} onChoose={(p, d) => took.push({ preset: p, dials: d })} />);
    await click(screen.button(/Change$/));
    await click(screen.button("More rides"));
    await click(screen.button(typeof name === "string" ? `About ${name}` : /^About .*passengers/i));
    await click(screen.button("About Avoiding traffic"));
    await type(range(screen), "35");
    await click(screen.button("Use this"));
    await screen.unmount();
  }
  assert.deepEqual(took.map(({ preset, dials }) => [preset, dials.stress, dials.carrying]), [["gravel", 35, null], ["cargo", 35, "people"]]);
  removeOwn(mine.id);
});
const took: Array<{ preset: PresetId; dials: Dials }> = [];

test("Mountain Goat's climb tolerance stops where seeking climbs starts; pavement and a share bike's waits have nothing to move", async () => {
  const goat = await card("Mountain Goat", "mountain-goat", { ...startDials("mountain-goat"), hills: -20 });
  await click(goat.screen.button("About Climb tolerance"));
  await type(range(goat.screen), range(goat.screen).max);
  assert.ok(goat.screen.get("slider"));
  await goat.screen.unmount();
  const { screen } = await card("Everyday");
  await click(screen.button("About Smooth pavement"));
  assert.ok(screen.dialog("Smooth pavement: 25 of 100"));
  assert.equal(range(screen), null);
  assert.equal(adjustable("waits", "bikeshare", startDials("bikeshare")), false);
});

test("offline, the graph says it needs a connection, and Try again asks again", async () => {
  online = false;
  const { screen } = await card("Everyday");
  await click(screen.button("About Turns at junctions"));
  assert.match(screen.text(), /Couldn't load the graph\. It needs a connection\./);
  online = true;
  await click(screen.button("Try again"));
  assert.ok(screen.get("slider"));
});

test("an e-bike as it comes is not said to be changed, and Novice has no LTS 4.5 price of its own", async () => {
  const lines = (graph: "hills" | "traffic", preset: PresetId, dials: Dials) => sources(graph, { ...EVERYDAY, entry_from: preset === "novice" ? 4 : 5 }, preset, dials, 0.5).map(({ name, line }) => `${name}: ${line}`).join("\n");
  assert.ok(!lines("hills", "bikeshare", rideStart("bikeshare:ebike")).includes("Yours is"));
  assert.ok(!lines("traffic", "novice", { ...startDials("novice"), stress: 70 }).includes("LTS 4.5:"));
  assert.ok(lines("traffic", "default", startDials("default")).includes("LTS 4.5:"));
});

test("Compare shows two ride types' graphs on one scale, the same bar chosen in both, and uses either", async () => {
  const { screen, chosen } = await card("Road Bike");
  await click(screen.button("Compare"));
  assert.ok(screen.dialog("Compare ride types"));
  const picks = screen.all("combobox") as HTMLSelectElement[];
  assert.deepEqual(picks.map((pick) => pick.selectedOptions[0].textContent), ["Road Bike", "Everyday"]);
  assert.ok(![...picks[0].options].some((option) => /^(Walk|Run)/.test(option.textContent!)), "they have other settings");
  const graphs = screen.all("slider");
  assert.equal(graphs.length, 2);
  const axis = (graph: Element) => [...graph.querySelectorAll('text[text-anchor="end"]')].map((el) => el.textContent).filter((text) => text!.endsWith("×"));
  assert.deepEqual(axis(graphs[0]), axis(graphs[1]));
  await press(graphs[0], "ArrowRight");
  assert.deepEqual(graphs.map((graph) => graph.getAttribute("aria-valuenow")), ["7", "7"]);
  await click(screen.all("button", "Show graphs").at(-1)!);
  assert.deepEqual([...screen.container.querySelectorAll(".ride-graph-said")].map((el) => el.textContent), ["City light: a wait of 29 seconds counts as 87.", "City light: a wait of 29 seconds counts as 29."]);
  await choose(picks[1], "gravel");
  await click(screen.button("Use Gravel"));
  assert.equal(chosen[0].preset, "gravel");
});

test("Compare has the rider's own ride types, and the one in use with its sliders as moved", async () => {
  const mine = saveOwn("Slow Sunday", "gravel", { ...startDials("gravel"), stress: 90 })!;
  const { screen } = await card("Road Bike", "default", { ...startDials("default"), stress: 20 });
  await click(screen.button("Compare"));
  assert.ok(asked.some((body) => body.preset === "default" && body.stress === 20));
  await choose(screen.all("combobox")[0], `own:${mine.id}`);
  assert.ok(asked.some((body) => body.preset === "gravel" && body.stress === 90));
  assert.ok(screen.button("Use Slow Sunday"));
  removeOwn(mine.id);
});

test("the levels take the accessibility colors: stripes for a half step, an edge on Avoid", async () => {
  setAccessibility(true);
  try {
    const { screen } = await card("Everyday");
    await click(screen.button("About Avoiding traffic"));
    const bars = [...screen.container.querySelectorAll<SVGRectElement>(".ride-graph-level")];
    assert.match(bars[7].style.fill, /^url/);
    assert.equal(screen.container.querySelectorAll("linearGradient").length, 4);
    assert.equal(bars[8].style.stroke, "#f0e442");
  } finally {
    setAccessibility(false);
  }
});

test("a metric rider's junctions are in calm km, on the axis and in the words", async () => {
  setUnitsForTest("metric");
  try {
    const { screen } = await card("Everyday");
    await click(screen.button("About Avoiding traffic"));
    assert.match(said(screen)!, /A junction counts as 6\.7 calm km\./);
    assert.match(screen.text(), /Per junction, calm km/);
    assert.match(screen.text(), /LTS 3 junction\. 0\.48 calm km:/);
  } finally {
    setUnitsForTest("us");
  }
});

test("Plan's button shows the ride type's picture", async () => {
  const screen = await render(<RideTypePicker preset="gravel" dials={startDials("gravel")} onChoose={() => {}} />);
  await new Promise((done) => setTimeout(done, 50));
  await screen.rerender(<RideTypePicker preset="gravel" dials={startDials("gravel")} onChoose={() => {}} />);
  assert.ok(screen.button(/Change$/).querySelector(".ride-art svg"));
});

test("Seeking climbs has an (i) that moves how much distance it may add, with no planner figures asked for", async () => {
  const { screen, chosen } = await card("Mountain Goat");
  await click(screen.button("About Seeking climbs"));
  assert.ok(screen.dialog("Seeking climbs"));
  assert.equal(range(screen).getAttribute("aria-valuetext"), "Up to 50%");
  assert.match(screen.text(), /20 mi \(32 km\) can become 30 mi \(48 km\)\./);
  await type(range(screen), "20");
  assert.match(screen.text(), /can become 24 mi \(39 km\)\..*Starts at 50%\. Yours is 20%\./s);
  assert.equal(asked.length, 0);
  await type(range(screen), "0");
  assert.match(screen.text(), /Adds no distance to find climbs\./);
  await type(range(screen), "20");
  await click(screen.button("Back to Mountain Goat"));
  assert.match(screen.text(), /Will add up to 20% more distance/);
  assert.equal(document.activeElement, screen.button("About Seeking climbs"));
  await click(screen.button("Use this"));
  assert.deepEqual([chosen.length, chosen[0].preset, chosen[0].dials.hills], [1, "mountain-goat", 40]);
});

test("at the top of the traffic setting, Seeking climbs says climbs only break ties", async () => {
  const { screen } = await card("Mountain Goat", "mountain-goat", { ...startDials("mountain-goat"), stress: 100 });
  await click(screen.button("About Seeking climbs"));
  assert.match(screen.text(), /Climbs only choose between equally calm routes\./);
  assert.doesNotMatch(screen.text(), /can become/);
  assert.equal(range(screen), null);
});

test("with a route planned, Use this plans it again once, and only for a change; moving a slider does not", async () => {
  const did: string[] = [];
  const screen = await render(<RideTypePicker preset="default" dials={startDials("default")} onChoose={() => did.push("choose")} onReroute={() => did.push("reroute")} />);
  await click(screen.button(/Change$/));
  await click(screen.button("About Everyday"));
  await click(screen.button("Use this"));
  assert.deepEqual(did, [], "nothing changed");
  await click(screen.button(/Change$/));
  await click(screen.button("About Everyday"));
  await click(screen.button("About Waiting at lights and stops"));
  await type(range(screen), "3");
  await rest();
  assert.deepEqual(did, [], "not while it moves");
  await click(screen.button("Use this"));
  assert.deepEqual(did, ["choose", "reroute"]);
  assert.equal(screen.all("dialog").length, 0);
  assert.equal(document.activeElement, screen.button(/Change$/));
});

test("a line that cites a study links to it, in a new tab", async () => {
  const { screen } = await card("Everyday");
  await click(screen.button("About Climb tolerance"));
  const links = screen.all("link").map((link) => [link.textContent, link.getAttribute("href"), link.getAttribute("target"), link.getAttribute("rel")]);
  assert.deepEqual(links, [
    ["Martin 1998 (opens in a new tab)", "https://doi.org/10.1123/jab.14.3.276", "_blank", "noopener noreferrer"],
    ["Allen, Coggan 2019 (opens in a new tab)", "https://books.google.com/books?vid=ISBN9781948006101", "_blank", "noopener noreferrer"],
  ]);
});
