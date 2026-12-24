// Getting off a train with a ride still to go, as the rider sees and hears it (testSupport/trainRide.tsx).
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { buzzPattern } from "./lib/cueTone.ts";
import { click } from "./testSupport/render.ts";
import { spot, trainRide } from "./testSupport/trainRide.tsx";

/** From the last stop before, into the rider's own, at 56 mph. */
const intoPenn = (r: Awaited<ReturnType<typeof trainRide>>) => r.go(spot(-2900), spot(0), 25);

test("the ride after the train starts once the rider is off it and walking, never from the moving train", async () => {
  const r = await trainRide();
  try {
    await intoPenn(r);
    assert.ok(r.said.includes("Get off here: Penn."), r.said.join(" | "));
    assert.deepEqual(r.rests, [], "still at train speed");
    await r.go(spot(0), spot(0, 20), 1.3);
    assert.equal(r.rests.length, 1);
    assert.ok(Math.abs(r.rests[0]![1] - spot(0, 10)[1]) < 1e-4, "from where the rider is");
  } finally {
    await r.done();
  }
});

test("no signal in the station: the plan is asked for again, once, as the signal returns, and only its first failure is said", async () => {
  const down = { said: "Can't reach the planner.", retry: true as const };
  const r = await trainRide({ rest: [down, down] });
  const online = () => act(async () => void window.dispatchEvent(new Event("online")));
  try {
    await intoPenn(r);
    await r.go(spot(0), spot(0, 30), 1.3);
    await r.settle();
    assert.equal(r.rests.length, 1);
    assert.ok(r.screen.button("Ride the rest"), "the button stays");
    await r.go(spot(0, 30), spot(0, 60), 1.3);
    assert.equal(r.rests.length, 1, "not before the signal is back");
    await online();
    await r.fix(spot(0, 61), 1.3);
    assert.equal(r.rests.length, 2);
    await online();
    await r.fix(spot(0, 62), 1.3);
    assert.equal(r.rests.length, 3);
    assert.equal(r.said.filter((s) => s === down.said).length, 1, r.said.join(" | "));
  } finally {
    await r.done();
  }
});

test("a closure's answer is never asked again by itself: only the rider's press rides it anyway", async () => {
  const r = await trainRide({ rest: ["Closed on the way: K Street. Press Ride the rest again to ride anyway."] });
  try {
    await intoPenn(r);
    await r.go(spot(0), spot(0, 30), 1.3);
    await act(async () => void window.dispatchEvent(new Event("online")));
    await r.go(spot(0, 30), spot(0, 60), 1.3);
    assert.equal(r.rests.length, 1);
  } finally {
    await r.done();
  }
});

/** What the rider was told or shown of being off the line, a new route or the search for one. */
const OFF_WORDS = /off the planned route|off route|new route|new way|re-?rout|re-?plan/i;
const offWords = (r: Awaited<ReturnType<typeof trainRide>>) => r.said.filter((line) => OFF_WORDS.test(line));

test("out of the station by another side: near it nothing is said and nothing re-planned, and past it one new route, unsaid", async () => {
  const r = await trainRide({ after: {} });
  try {
    await r.go(spot(0), spot(240), 1.3);
    assert.deepEqual(offWords(r), []);
    assert.equal(r.asked.length, 0);
    assert.equal(r.screen.all("button", /^Keep going/).length, 0, "no off-route card");
    assert.ok(!/off the planned route|new route/i.test(r.screen.text()), r.screen.text());
    assert.ok(r.screen.button("Reroute: plan again from here"), "the rider's own Reroute is there");
    await r.go(spot(240), spot(262), 1.3);
    await r.settle();
    assert.equal(r.asked.length, 1);
    assert.deepEqual(offWords(r), []);
    // From then on any ride: off the new line, the rider is told and re-routed.
    await r.go(spot(262), spot(600), 4);
    assert.ok(offWords(r).length > 0);
    assert.ok(r.asked.length > 1);
  } finally {
    await r.done();
  }
});

test("Reroute pressed near the station plans at once", async () => {
  const r = await trainRide({ after: {} });
  try {
    await r.go(spot(0), spot(150), 1.3);
    await click(r.screen.button("Reroute: plan again from here"));
    await r.settle();
    assert.equal(r.asked.length, 1);
  } finally {
    await r.done();
  }
});

test("out by the planned side: the ride goes on along its line, no new route", async () => {
  const r = await trainRide({ after: {} });
  try {
    await r.go(spot(0), spot(0, 600), 4);
    assert.equal(r.asked.length, 0);
    assert.deepEqual(offWords(r), []);
  } finally {
    await r.done();
  }
});

test("off a bus, or resumed with the station left behind, off the line is said and re-planned as on any ride", async () => {
  for (const options of [{ mode: "bus" as const, after: {} }, { after: { left: true } }]) {
    const r = await trainRide(options);
    try {
      await r.go(spot(0), spot(200), 1.3);
      assert.ok(r.asked.length > 0);
      assert.ok(offWords(r).length > 0);
    } finally {
      await r.done();
    }
  }
});

test("carried past the stop on the train: nothing is said or re-planned till the rider is off it, then one new route", async () => {
  const r = await trainRide({ after: {} });
  try {
    await r.go(spot(0), spot(6000), 25);
    for (let i = 0; i < 60; i += 1) await r.fix(spot(6000), 0);
    assert.equal(r.asked.length, 0);
    assert.deepEqual(offWords(r), []);
    await r.go(spot(6000), spot(6060), 1.3);
    await r.settle();
    assert.equal(r.asked.length, 1);
    assert.deepEqual(offWords(r), []);
  } finally {
    await r.done();
  }
});

test("a destination inside the station's circle is still arrived at", async () => {
  const r = await trainRide({ after: { goal: spot(0, 200) } });
  try {
    await r.go(spot(0), spot(0, 200), 1.3);
    assert.ok(r.said.some((line) => /arrived/i.test(line)), r.said.join(" | "));
  } finally {
    await r.done();
  }
});

test("the next stop is the rider's: said, with one long buzz; none with the output Neither", async () => {
  for (const output of ["voice", "neither"] as const) {
    const r = await trainRide({ output });
    try {
      await r.go(spot(-2900), spot(-300), 25);
      assert.deepEqual(r.buzzed, output === "voice" ? [buzzPattern("left")] : []);
      if (output === "voice") assert.equal(r.said.filter((line) => line === "Next stop: Penn. Get off there.").length, 1, r.said.join(" | "));
    } finally {
      await r.done();
    }
  }
});

test("Start ride pressed at the last station plans the ride from there; pressed at home or on the way, the trip begins as planned", async () => {
  const last = await trainRide({ fresh: true });
  try {
    await last.fix(spot(0, 150));
    await last.settle();
    assert.deepEqual(last.rests, [spot(0, 150)]);
    assert.ok(!last.said.some((line) => /not near the start|start of the ride/i.test(line)), last.said.join(" | "));
  } finally {
    await last.done();
  }
  for (const east of [-9500, -5000]) {
    const r = await trainRide({ fresh: true });
    try {
      await r.fix(spot(east));
      await r.settle();
      assert.equal(r.rests.length, 0);
    } finally {
      await r.done();
    }
  }
});

test("Start ride at the last station with no signal: asked again as it returns, the button there meanwhile", async () => {
  const r = await trainRide({ fresh: true, rest: [{ said: "Can't reach the planner.", retry: true }] });
  try {
    await r.fix(spot(0, 50));
    await r.settle();
    assert.ok(r.screen.button("Ride the rest"));
    assert.equal(r.asked.length, 0, "no way back to the trip's start is looked for");
    await act(async () => void window.dispatchEvent(new Event("online")));
    await r.fix(spot(0, 52));
    await r.settle();
    assert.equal(r.rests.length, 2);
  } finally {
    await r.done();
  }
});
