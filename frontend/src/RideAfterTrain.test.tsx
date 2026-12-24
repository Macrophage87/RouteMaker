// Getting off a train with a ride still to go, as the rider sees and hears it (testSupport/trainRide.tsx).
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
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
