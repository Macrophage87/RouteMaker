// Turn by turn on foot (Stephen, 2026-11-02): a walk's turns, said as a ride's are, never "off route".
import { test } from "node:test";
import assert from "node:assert/strict";
import type { LonLat } from "./geo.ts";
import type { RideFix } from "./navigate.ts";
import { cueSpoken } from "./navigate.ts";
import { nextWalkTurn, walkAhead, walkCrossingWords, walkModel, walkStart, walkStep, walkTurnLine, walkTurnTexts } from "./walkCues.ts";

const M_PER_DEG = 111_195;
const LAT = 38.9;
const KX = M_PER_DEG * Math.cos((LAT * Math.PI) / 180);
function at(east: number, north: number): LonLat {
  return [-77.0 + east / KX, LAT + north / M_PER_DEG];
}
let clock = 0;
function fix(point: LonLat, accuracyM = 5): RideFix {
  clock += 3000;
  return { point, accuracyM, speedMs: 1.4, headingDeg: null, at: clock };
}

// North 200 m on 1st St, left (west) 200 m on F St, then right (north) 100 m on 3rd St.
const PATH = {
  coordinates: [at(0, 0), at(0, 200), at(-200, 200), at(-200, 300)],
  turns: [
    { movement: "left" as const, street: "F St NE", point: at(0, 200) },
    { movement: "right" as const, street: "3rd St NE", point: at(-200, 200) },
    // A turn off the line (an older API's straight walk): not said.
    { movement: "left" as const, street: "Nowhere St", point: at(500, 500) },
  ],
  to: "Union Station",
};

test("a walk's turns are cues along its line, in order, with its end; one off the line is dropped", () => {
  const model = walkModel(PATH)!;
  assert.deepEqual(
    model.cues.map((c) => [c.kind, Math.round(c.atM), c.text]),
    [
      ["turn", 200, "Left onto F St NE."],
      ["turn", 400, "Right onto 3rd St NE."],
      ["end", 500, ""],
    ],
  );
  assert.equal(walkModel({ coordinates: [at(0, 0)], turns: [], to: null }), null);
  assert.deepEqual(walkTurnTexts(PATH.turns.slice(0, 2)), ["Left onto F St NE.", "Right onto 3rd St NE."]);
});

test("walking, the next turn is said ahead and at the corner, and the screen's line counts down to it", () => {
  const model = walkModel(PATH)!;
  let state = walkStart();
  const said: string[] = [];
  for (const north of [0, 40, 80, 120, 160, 185, 195]) {
    const out = walkStep(model, state, fix(at(0, north)), "full");
    state = out.state;
    said.push(...out.events.map((e) => e.spoken));
  }
  assert.ok(said.some((s) => /Left/.test(s) && /F St NE/.test(s)), said.join(" | "));
  assert.equal(nextWalkTurn(model, state)?.cue.street, "F St NE");
  const line = walkTurnLine(model, { ...state, progressM: 120 });
  assert.equal(line, "In 260 ft (80 m), left onto F St NE.");
});

test("a walker off the line is never told so: the cues take up again where they rejoin it", () => {
  const model = walkModel(PATH)!;
  let state = walkStart();
  state = walkStep(model, state, fix(at(0, 0)), "full").state;
  state = walkStep(model, state, fix(at(0, 50)), "full").state;
  // Across the street and through a plaza, 120 m off the line.
  for (const p of [at(120, 100), at(120, 140), at(120, 160)]) {
    const out = walkStep(model, state, fix(p), "full");
    assert.equal(out.state.off, false);
    assert.ok(out.events.every((e) => e.kind === "cue"));
    state = out.state;
  }
  const back = walkStep(model, state, fix(at(-100, 200)), "full");
  assert.equal(back.state.off, false);
  assert.ok((back.state.progressM ?? 0) > 250);
});

test("no turns, no line on the screen; and none before the first fix", () => {
  const model = walkModel({ ...PATH, turns: [] })!;
  assert.equal(walkTurnLine(model, walkStart()), null);
  assert.equal(walkTurnLine(walkModel(PATH), walkStart()), null);
});

// Crossings on foot (Stephen, 2026-11-02: "Make sure to note crosswalks and perfer signalled crossings").
test("a walk's crossings are said with their control, a busy one with no signal as a ride's busy crossing", () => {
  assert.equal(walkCrossingWords({ street: "Pratt Street", control: "signal", busy: true, slip: false }), "Cross Pratt Street at the signal.");
  assert.equal(walkCrossingWords({ street: null, control: "signal", busy: true, slip: false }), "Cross at the signal.");
  assert.equal(walkCrossingWords({ street: "F St NE", control: "crosswalk", busy: false, slip: false }), "Cross F St NE at the crosswalk.");
  assert.equal(
    walkCrossingWords({ street: "Pratt Street", control: "crosswalk", busy: true, slip: false }),
    "Cross Pratt Street at the crosswalk. Busy road, no signal.",
  );
  assert.equal(walkCrossingWords({ street: "Pratt Street", control: "none", busy: true, slip: false }), "Busy crossing at Pratt Street, no signal.");
  assert.equal(walkCrossingWords({ street: null, control: "none", busy: false, slip: true }), "Cross the road. Slip lane: watch for turning cars.");
});

test("a crossing is a cue on the walk's line, drawn straight on and said in its own words at the spot", () => {
  const model = walkModel({
    ...PATH,
    turns: [...PATH.turns, { movement: "cross" as const, street: "G St NE", point: at(0, 100), control: "signal" as const, busy: true, slip: false }],
  })!;
  const crossing = model.cues.find((c) => Math.round(c.atM) === 100)!;
  assert.equal(crossing.kind, "turn");
  assert.equal(crossing.movement, null);
  assert.equal(crossing.text, "Cross G St NE at the signal.");
  assert.equal(cueSpoken(crossing, "now", 5), "Cross G St NE at the signal.");
  assert.match(cueSpoken(crossing, "advance", 150), /^In .+, cross G St NE at the signal\.$/);
  assert.deepEqual(walkTurnTexts([{ movement: "cross", street: null, point: at(0, 0), control: "crosswalk", busy: false, slip: false }]), ["Cross at the crosswalk."]);
});

test("on foot, the cues come at walking distances, not a bike's (Stephen, 2026-11-08)", () => {
  const model = walkModel(PATH)!;
  assert.equal(model.onFoot, true);
  // Each fix 5 m on at walking pace: where each of the first turn's three cues is said, in metres before it.
  let state = walkStart();
  const heard: { phase: string; before: number }[] = [];
  for (let north = 0; north <= 200; north += 5) {
    const out = walkStep(model, state, fix(at(0, north)), "full");
    state = out.state;
    for (const e of out.events) if (e.cue && Math.round(e.cue.atM) === 200 && e.phase) heard.push({ phase: e.phase, before: 200 - north });
  }
  const before = Object.fromEntries(heard.map((h) => [h.phase, h.before]));
  // A bike's floors are 150, 45 and 15 m; on foot 60, 20 and 6 m.
  assert.ok(before.advance <= 60 && before.advance > 45, JSON.stringify(heard));
  assert.ok(before.prepare <= 20 && before.prepare > 10, JSON.stringify(heard));
  assert.ok(before.now <= 6, JSON.stringify(heard));
});

test("out of a station, a turn right at the walk's start is not said (Stephen, 2026-11-08: \"In 0 ft, left\")", () => {
  const path = { ...PATH, turns: [{ movement: "left" as const, street: null, point: at(0, 5) }, ...PATH.turns.slice(0, 2)] };
  const turnsAt = (model: ReturnType<typeof walkModel>) => model!.cues.filter((c) => c.kind === "turn").map((c) => Math.round(c.atM));
  assert.deepEqual(turnsAt(walkModel(path, "", true)), [200, 400]);
  // Any other walk (Walk's own line, a re-plan from the corner) keeps it.
  assert.deepEqual(turnsAt(walkModel(path)), [5, 200, 400]);
});

// A walk that doubles back beside itself, as from the end of a ride round to a memorial's steps: 45 m south, 8 m west,
// 33 m back north, then 40 m west and 15 m north. The return leg is 8 m from the way out.
const BACK = {
  coordinates: [at(0, 0), at(0, -15), at(0, -30), at(0, -45), at(-8, -45), at(-8, -30), at(-8, -12), at(-48, -12), at(-48, 3)],
  turns: [
    { movement: "right" as const, street: null, point: at(0, -45) },
    { movement: "left" as const, street: null, point: at(-8, -12) },
    { movement: "right" as const, street: "Lincoln Steps", point: at(-48, -12) },
  ],
  to: "your destination",
};

test("a walk that doubles back keeps its turns in order, each on its own leg (the wrong way at the end of a ride, 2026-12-24)", () => {
  const model = walkModel(BACK)!;
  assert.deepEqual(
    model.cues.map((c) => [c.kind === "end" ? "end" : c.movement, Math.round(c.atM)]),
    [["right", 45], ["left", 86], ["right", 126], ["end", 141]],
  );
  // Walked: the first turn shown and said is the right.
  let state = walkStart();
  const said: string[] = [];
  for (let south = 0; south <= 45; south += 3) {
    const out = walkStep(model, state, fix(at(0, -south)), "full");
    state = out.state;
    if (south === 0) assert.equal(nextWalkTurn(model, state)?.cue.movement, "right");
    said.push(...out.events.map((e) => e.spoken));
  }
  assert.equal(said[0], "Head south.");
  assert.match(said[1], /right/);
  assert.ok(said.slice(0, 3).every((s) => !/left/i.test(s)), said.join(" | "));
});

test("a corner passed twice: the turn is on the pass that bends its way, after the turn before it", () => {
  // Up 40 m, straight over the corner at 20 m, back down to it, then left (east when heading south).
  const path = {
    coordinates: [at(0, 0), at(0, 20), at(0, 40), at(0, 20), at(30, 20)],
    turns: [{ movement: "left" as const, street: "Side St", point: at(0, 20) }],
    to: null,
  };
  assert.deepEqual(walkModel(path)!.cues.filter((c) => c.kind === "turn").map((c) => Math.round(c.atM)), [60]);
});

test("a walk begun at riding speed says its first turn's warning once, not twice seconds apart (2026-12-24)", () => {
  const north = (m: number): [number, number] => [-77.05, 38.9 + m / 111_195];
  const model = walkModel({ coordinates: [north(0), north(40), [-77.049, north(40)[1]]], turns: [{ movement: "right", street: null, point: north(40) }] } as never)!;
  let state = walkStart();
  const said: string[] = [];
  // Off the end of the ride at 12 mph, stopping there.
  for (const [i, m] of [0, 0, 0, 0, 0, 0].entries()) {
    const out = walkStep(model, state, { point: north(m), accuracyM: 5, speedMs: i < 4 ? 5.36 : 0, headingDeg: 0, at: i * 1000 } as never, "full");
    state = out.state;
    said.push(...out.events.map((e) => e.spoken));
  }
  assert.deepEqual(said, ["Head north.", "In 130 feet, right."]);
});

// The simulated rides, 2026-12-24.
/** What is said walking through `points`, a fix every 3 s. */
function heard(points: LonLat[], level: "full" | "quiet" = "full", path = PATH): string[] {
  const model = walkModel(path)!;
  let state = walkStart();
  const said: string[] = [];
  for (const point of points) {
    const out = walkStep(model, state, fix(point), level);
    state = out.state;
    assert.equal(state.off, false);
    said.push(...out.events.map((e) => e.spoken));
  }
  return said;
}
const steps = (n: number, point: (m: number) => LonLat) => Array.from({ length: n }, (_, i) => point(i * 4));

test("a walk begins with the way to set off, once; not where its first turn is a few steps on", () => {
  assert.deepEqual(heard(steps(20, (m) => at(0, m))), ["Head north."]);
  assert.deepEqual(heard(steps(20, (m) => at(0, m)), "quiet"), []);
  const close = { ...PATH, turns: [{ movement: "left" as const, street: null, point: at(0, 4) }] };
  assert.ok(!heard([at(0, 0)], "full", close).some((s) => /^Head/.test(s)));
});

test("walking away from the walk's line for a minute, the way back to it is said once", () => {
  // South from a line that runs north, for four minutes.
  const said = heard(steps(80, (m) => at(0, -m)));
  const back = said.filter((s) => /^The planned route is/.test(s));
  assert.equal(back.length, 1, said.join(" | "));
  assert.match(back[0], /^The planned route is \d+ feet to the north\.$/);
  // Beside the line a street over, no farther from it: nothing said.
  assert.ok(!heard(steps(80, (m) => at(60, Math.min(m, 190)))).some((s) => /planned route/.test(s)));
});

test("a turn onto a way with no name says what it is; one of no known kind is the turn alone", () => {
  assert.deepEqual(walkTurnTexts([{ movement: "left", street: "path", point: at(0, 0) }, { movement: "right", street: "sidewalk", point: at(0, 0) }]), [
    "Left onto the path.",
    "Right onto the sidewalk.",
  ]);
});

test("a turn and a crossing within 10 m are one cue, on the card until the crossing is made", () => {
  const cross = (north: number) => ({ movement: "cross" as const, street: "M Street", point: at(0, north), control: "signal" as const, busy: true, slip: false });
  const path = (turns: object[]) => ({ coordinates: [at(0, 0), at(0, 200), at(-40, 200)], turns, to: null }) as never;
  const right = { movement: "right" as const, street: null, point: at(0, 92) };
  const model = walkModel(path([right, cross(100)]))!;
  assert.deepEqual(model.cues.map((c) => c.text), ["Right, then cross M Street at the signal.", ""]);
  let state = walkStart();
  const said: string[] = [];
  for (let north = 60; north <= 98; north += 2) {
    const out = walkStep(model, state, fix(at(0, north)), "full");
    state = out.state;
    said.push(...out.events.filter((e) => e.phase === "now").map((e) => e.spoken));
  }
  assert.deepEqual(said, ["Right now, then cross M Street at the signal."]);
  assert.equal(walkAhead(model, 95)?.crossing, true);
  assert.ok(nextWalkTurn(model, state));
  // The crossing first; and farther apart, two cues.
  assert.equal(walkModel(path([cross(84), right]))!.cues[0].text, "Cross M Street at the signal, then right.");
  assert.equal(walkModel(path([right, cross(110)]))!.cues.length, 3);
});
