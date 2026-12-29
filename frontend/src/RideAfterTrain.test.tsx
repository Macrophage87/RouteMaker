// Getting off a train with a ride still to go, as the rider sees and hears it (testSupport/trainRide.tsx).
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { leftCarriesOn } from "./lib/carryOn.ts";
import { buzzPattern } from "./lib/cueTone.ts";
import { VIA_MARKS } from "./lib/pointKinds.ts";
import { leftRide } from "./lib/rideResume.ts";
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
    // Not at the destination: the card says the ride still to go, over its button, never "Arrived".
    const card = r.screen.container.querySelector(".cue-card")?.textContent ?? "";
    assert.match(card, /Ride 10 min to your destination\./);
    // Why it did not start is shown as well as said, and End ride stays a slide miles from the end.
    assert.match(card, /Closed on the way: K Street\./);
    assert.doesNotMatch(card, /Done/);
    assert.match(card, /Slide to end/);
    assert.doesNotMatch(card, /Arrived/);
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

const pausedShown = (r: Awaited<ReturnType<typeof trainRide>>) => r.screen.all("button", "Resume").length > 0;

test("put away on the train and opened again on the street: no Resume, nothing stale said, and the ride from there begins", async () => {
  const r = await trainRide();
  try {
    await r.fix(spot(-2500), 25);
    const before = r.said.length;
    await r.hideFor(16);
    assert.equal(pausedShown(r), false);
    await r.go(spot(0, 60), spot(0, 90), 1.3);
    const said = r.said.slice(before);
    assert.ok(!said.some((line) => /get off|about now|next stop|paused|arrived/i.test(line)), said.join(" | "));
    assert.equal(r.rests.length, 1);
  } finally {
    await r.done();
  }
});

test("over an hour past the train's arrival, or off a bus, a long hide still asks", async () => {
  for (const [options, minutes] of [[{}, 70], [{ mode: "bus" as const }, 16], [{ mode: "bus" as const, after: {} }, 16]] as const) {
    const r = await trainRide(options);
    try {
      await r.fix(spot(0));
      await r.hideFor(minutes);
      assert.equal(pausedShown(r), true);
    } finally {
      await r.done();
    }
  }
});

test("on the ride from the station a long hide carries on too", async () => {
  const r = await trainRide({ after: {} });
  try {
    await r.fix(spot(0));
    await r.hideFor(20);
    assert.equal(pausedShown(r), false);
  } finally {
    await r.done();
  }
});

test("Start ride at the last station, its plan not in, and the rider rides off: the button and its retry stay, never a way back to the first station", async () => {
  const down = { said: "Can't reach the planner.", retry: true as const };
  for (const [answer, to] of [[down, spot(700)], [down, spot(-900)], ["Closed on the way: K Street.", spot(700)]] as const) {
    const r = await trainRide({ fresh: true, rest: [answer] });
    try {
      await r.fix(spot(0, 50));
      await r.settle();
      await r.go(spot(0, 50), to, 6);
      assert.equal(r.asked.length, 0);
      assert.deepEqual(offWords(r), []);
      assert.ok(r.screen.button("Ride the rest"));
      await act(async () => void window.dispatchEvent(new Event("online")));
      await r.fix(to, 0);
      await r.settle();
      if (answer !== down) {
        assert.equal(r.rests.length, 1, "a closure's answer waits for a press");
        await click(r.screen.button("Ride the rest"));
        await r.settle();
      }
      assert.equal(r.rests.length, 2);
      assert.ok(Math.abs(r.rests[1]![0] - to[0]) < 1e-6, "from where the rider is");
    } finally {
      await r.done();
    }
  }
});

test("a turn missed on a fast descent, or at one wrong GPS speed, after leaving the station is said and re-planned", async () => {
  for (const descent of [true, false]) {
    const r = await trainRide({ after: {} });
    try {
      await r.go(spot(0), spot(0, 600), 5);
      if (descent) await r.go(spot(0, 600), spot(0, 1000), 17);
      else await r.fix(spot(0, 605), 40);
      const north = descent ? 1000 : 605;
      await r.go(spot(0, north), spot(300, north), descent ? 17 : 6);
      await r.settle();
      assert.ok(offWords(r).length > 0, r.said.join(" | "));
      assert.ok(r.asked.length > 0);
    } finally {
      await r.done();
    }
  }
});

test("a ride from the station that has arrived is over: after a long hide, or opened again, it asks", async () => {
  const r = await trainRide({ kept: true, after: { goal: spot(0, 400) } });
  const reopened = () => leftCarriesOn(leftRide(VIA_MARKS, Date.now())!, [], Date.now());
  try {
    await r.go(spot(0), spot(0, 300), 4);
    assert.equal(reopened(), true, "on the way it carries on");
    await r.go(spot(0, 300), spot(0, 400), 4);
    assert.equal(reopened(), false);
    assert.ok(r.said.some((line) => /arrived/i.test(line)), r.said.join(" | "));
    await r.hideFor(20);
    assert.equal(pausedShown(r), true);
  } finally {
    await r.done();
  }
});

test("riding off at 18 mph from the first fix by the train's stop starts the ride, once clear of the track", async () => {
  const r = await trainRide({ track: true });
  try {
    await r.go(spot(-2900), spot(-100), 25);
    await r.go(spot(-100), spot(0), 8);
    assert.equal(r.rests.length, 0);
    await r.go(spot(0), spot(0, 300), 8);
    assert.equal(r.rests.length, 1);
  } finally {
    await r.done();
  }
});

test("a trip resumed at the last station, no train taken as far as it knows: the ride from there, never back to the first station", async () => {
  for (const rest of [[], [{ said: "Can't reach the planner.", retry: true as const }]]) {
    const r = await trainRide({ resumed: true, rest });
    try {
      await r.fix(spot(0, 80));
      await r.settle();
      assert.equal(r.rests.length, 1);
      await r.go(spot(0, 80), spot(0, 700), 6);
      assert.equal(r.asked.length, 0);
      assert.deepEqual(offWords(r), []);
    } finally {
      await r.done();
    }
  }
});

test("riding off at 18 mph from a bus or a ferry starts the ride once well past the stop, not while still by it", async () => {
  for (const mode of ["bus", "ferry"] as const) {
    const r = await trainRide({ mode });
    try {
      await r.go(spot(-2900), spot(0), 12);
      for (let s = 0; s < 8; s += 1) await r.fix(spot(0), 0);
      await r.go(spot(0), spot(0, 200), 8);
      assert.equal(r.rests.length, 0, mode);
      await r.go(spot(0, 200), spot(0, 400), 8);
      assert.equal(r.rests.length, 1, mode);
    } finally {
      await r.done();
    }
  }
});

test("a bus that stops at the rider's stop and goes on with them starts no ride", async () => {
  const r = await trainRide({ mode: "bus" });
  try {
    await r.go(spot(-2900), spot(0), 12);
    await r.fix(spot(0), 0);
    await r.fix(spot(0), 0);
    await r.go(spot(0), spot(1500), 11);
    assert.equal(r.rests.length, 0);
    assert.deepEqual(offWords(r), []);
  } finally {
    await r.done();
  }
});

test("a bus that goes by the rider's stop without a halt starts no ride, however slowly it then goes: told of the stop, then Ride the rest", async () => {
  for (const speedMs of [7.5, 11]) {
    const r = await trainRide({ mode: "bus" });
    const offered = () => r.screen.all("button", /Ride the rest/).length > 0;
    try {
      await r.go(spot(-2900), spot(300), speedMs);
      // A light, aboard.
      for (let s = 0; s < 30; s += 1) await r.fix(spot(300), 0);
      assert.ok(!offered(), `${speedMs}: aboard`);
      await r.go(spot(300), spot(800), speedMs);
      assert.ok(r.said.includes("You may have passed Penn. Get off and go back, or plan again."), r.said.join(" | "));
      assert.match(cardOf(r), /You may have passed Penn/);
      assert.doesNotMatch(cardOf(r), /Ride \d+ min to/);
      for (let s = 0; s < 70; s += 1) await r.fix(spot(800), 0);
      assert.equal(r.rests.length, 0, `${speedMs}`);
      assert.ok(offered(), `${speedMs}: off it`);
    } finally {
      await r.done();
    }
  }
});

test("let off a bus well short of its stop: the ride begins once the rider is some way past it, and with no signal it is asked again as that returns", async () => {
  const r = await trainRide({ mode: "bus", rest: [{ said: "Can't reach the planner.", retry: true }] });
  try {
    await r.go(spot(-2900), spot(-70), 11);
    for (let s = 0; s < 28; s += 1) await r.fix(spot(-70), 0);
    assert.equal(r.rests.length, 0, "it may be a light");
    await r.go(spot(-70), spot(100), 4.9);
    assert.equal(r.rests.length, 1);
    assert.ok(!r.said.some((text) => text.startsWith("You may have passed")), r.said.join(" | "));
    await r.settle();
    assert.ok(r.screen.button("Ride the rest"), "the button stays");
    await act(async () => void window.dispatchEvent(new Event("online")));
    await r.go(spot(100), spot(115), 4.9);
    assert.equal(r.rests.length, 2);
  } finally {
    await r.done();
  }
});

test("a bus held at a light short of the rider's stop: its own words and card till it has halted there, no ride begun on it", async () => {
  const r = await trainRide({ mode: "bus" });
  try {
    await r.go(spot(-2900), spot(-28), 11);
    for (let s = 0; s < 40; s += 1) await r.fix(spot(-28), 0);
    await r.go(spot(-28), spot(0), 4);
    assert.equal(r.rests.length, 0, "aboard");
    assert.match(r.screen.container.querySelector(".cue-card")?.textContent ?? "", /Get off here: Penn\./);
    await r.go(spot(0), spot(0, 6), 1);
    await r.go(spot(0, 6), spot(0, 90), 4.9);
    assert.equal(r.rests.length, 1, "off and away: at once");
  } finally {
    await r.done();
  }
});

test("a bus that goes by the rider's stop and round to it starts the ride once it has halted there", async () => {
  const r = await trainRide({ mode: "bus" });
  try {
    await r.go(spot(-2900), spot(60, 20), 11);
    await r.go(spot(60, 20), spot(110, -20), 4);
    await r.go(spot(110, -20), spot(0, -30), 4);
    await r.go(spot(0, -30), spot(0), 4);
    assert.equal(r.rests.length, 0, "aboard");
    for (let s = 0; s < 20; s += 1) await r.fix(spot(0), 0);
    await r.go(spot(0), spot(0, 45), 4.9);
    assert.equal(r.rests.length, 1);
  } finally {
    await r.done();
  }
});

test("held a minute at a light beside the stop: the next ride is planned and its first turn shown under Get off here, nothing said of it; it starts as the rider sets off", async () => {
  const r = await trainRide({ mode: "bus" });
  const card = () => r.screen.container.querySelector(".cue-card")?.textContent ?? "";
  try {
    await r.go(spot(-2900), spot(-14), 11);
    const said = r.said.length;
    for (let s = 0; s < 75; s += 1) await r.fix(spot(-14), 0);
    await r.settle();
    assert.deepEqual([r.readied.length, r.rests.length], [1, 0]);
    assert.match(card(), /Get off here: Penn\..*Ride 10 min to your destination\..*0\.2 mi \(0\.4 km\) · Left · Second St/);
    assert.ok(r.screen.button("Ride the rest"));
    await r.go(spot(-14), spot(4), 6);
    for (let s = 0; s < 40; s += 1) await r.fix(spot(4), 0);
    assert.equal(r.rests.length, 0);
    assert.match(card(), /Get off here: Penn\./, "however long ago it was said");
    assert.deepEqual(r.said.slice(said), []);
    await r.go(spot(4), spot(4, 25), 4.9);
    assert.equal(r.rests.length, 1);
    assert.ok(!r.said.some((text) => text.startsWith("Finding")), "planned already");
  } finally {
    await r.done();
  }
});

test("on past the stop at a bus's speed from a light beside it: the next ride is let go, and the stop is said to be missed", async () => {
  const r = await trainRide({ mode: "bus" });
  const card = () => r.screen.container.querySelector(".cue-card")?.textContent ?? "";
  try {
    await r.go(spot(-2900), spot(-14), 11);
    for (let s = 0; s < 40; s += 1) await r.fix(spot(-14), 0);
    await r.settle();
    assert.match(card(), /Second St/);
    await r.go(spot(-14), spot(200), 11);
    assert.doesNotMatch(card(), /Second St/);
    assert.match(card(), /Get off here: Penn\./);
    await r.go(spot(200), spot(1200), 11);
    assert.equal(r.rests.length, 0);
    assert.ok(r.said.some((text) => text.startsWith("You may have passed Penn.")), r.said.join(" | "));
  } finally {
    await r.done();
  }
});

test("a bus crawling up to the rider's stop, or held at the light before it, starts no ride; the rider walking off it does", async () => {
  const r = await trainRide({ mode: "bus" });
  try {
    await r.go(spot(-2900), spot(-140), 12);
    assert.ok(r.said.some((text) => text.startsWith("Get off here: Penn.")), r.said.join(" | "));
    // 13 mph in traffic, 10 s at the light, then on to the stop.
    await r.go(spot(-140), spot(-60), 6);
    for (let s = 0; s < 10; s += 1) await r.fix(spot(-60), 0);
    await r.go(spot(-60), spot(-16), 5);
    assert.equal(r.rests.length, 0, "still on the bus");
    await r.go(spot(-10), spot(0), 2);
    assert.equal(r.rests.length, 0, "at the stop, its doors still to open");
    // Off, and back along the bus's street.
    await r.go(spot(0), spot(-42, 5), 1.3);
    assert.equal(r.rests.length, 1);
  } finally {
    await r.done();
  }
});

test("put away on the train and opened again well on from the station: the ride from there, not a missed stop", async () => {
  for (const north of [700, 1200]) {
    const r = await trainRide({ track: true });
    try {
      await r.fix(spot(-2500), 25);
      const before = r.said.length;
      await r.hideFor(16);
      await r.go(spot(0, north), spot(0, north + 30), 1.3);
      const said = r.said.slice(before);
      assert.ok(!said.some((line) => /passed|go back|get off/i.test(line)), said.join(" | "));
      assert.equal(r.rests.length, 1, String(north));
    } finally {
      await r.done();
    }
  }
});

test("resumed on the first ride where it passes near the last station: that ride goes on", async () => {
  const r = await trainRide({ resumed: true, via: spot(0, 120) });
  try {
    await r.fix(spot(0, 120));
    await r.settle();
    assert.equal(r.rests.length, 0);
  } finally {
    await r.done();
  }
});

test("off the last train underground, on rough fixes up the stairs: no word of weak GPS; up on the street with it still weak, there is", async () => {
  const r = await trainRide();
  try {
    // Into the station on a Wi-Fi fix, then a minute and a half of them on the way out.
    await r.go(spot(-2900), spot(0), 25, 120);
    assert.ok(r.said.includes("Get off here: Penn."), r.said.join(" | "));
    for (let s = 0; s < 90; s += 1) await r.fix(spot(20, 10), 1, 120);
    const weak = () => r.said.filter((text) => text.includes("GPS is weak"));
    assert.deepEqual(weak(), []);
    assert.ok(!r.screen.container.textContent?.includes("GPS is weak"));
    // Only so long: the way out does not take five minutes.
    for (let s = 0; s < 260; s += 2) await r.fix(spot(20, 10), 1, 120, 2);
    assert.equal(weak().length, 1);
  } finally {
    await r.done();
  }
});

test("Ride the rest is not offered on the train or bus, nor at the stop before the last, but once the rider is off it", async () => {
  for (const mode of ["rail", "bus"] as const) {
    const r = await trainRide({ mode, rest: ["Can't reach the planner."] });
    const offered = () => r.screen.all("button", /Ride the rest/).length > 0;
    try {
      // Rough fixes underground, then good ones all the way in.
      await r.go(spot(-2900), spot(-1500), 15, 120);
      assert.ok(!offered(), `${mode}: on the way`);
      await r.go(spot(-1500), spot(-20), 15);
      assert.ok(!offered(), `${mode}: coming in`);
      await r.go(spot(0), spot(0, 60), 1.3);
      await r.settle();
      assert.equal(r.rests.length, 1);
      assert.ok(offered(), `${mode}: off it`);
    } finally {
      await r.done();
    }
  }
});

test("carried past the last stop, a ride after it: that it may have been passed is said, never to press Ride the rest", async () => {
  const r = await trainRide({ track: true });
  try {
    await r.go(spot(-2900), spot(3000), 20);
    assert.equal(r.said.filter((s) => s === "You may have passed Penn. Get off and go back, or plan again.").length, 1, r.said.join(" | "));
    assert.ok(!r.said.some((s) => s.includes("Ride the rest")), r.said.join(" | "));
    assert.equal(r.rests.length, 0);
  } finally {
    await r.done();
  }
});

test("at the first station, the train still to take: no Done, and no Ride the rest", async () => {
  const r = await trainRide({ fresh: true });
  try {
    await r.go(spot(-9500), spot(-9000), 5);
    await r.settle();
    assert.equal(r.rests.length, 0);
    assert.ok(r.screen.all("button", /^Done|Ride the rest/).length === 0);
  } finally {
    await r.done();
  }
});

test("a train rolling up to its platform at a rider's pace starts no ride; the rider walking off it does", async () => {
  const r = await trainRide({ track: true });
  try {
    await r.go(spot(-2900), spot(-140), 20);
    await r.go(spot(-140), spot(0), 4.5);
    assert.equal(r.rests.length, 0, "still on the train");
    await r.go(spot(0), spot(0, 30), 1.3);
    assert.equal(r.rests.length, 1);
  } finally {
    await r.done();
  }
});

test("no fix after the last stop: the way out first, and in the end Ride the rest is offered and said", async () => {
  const r = await trainRide();
  try {
    await intoPenn(r);
    const offered = () => r.screen.all("button", /Ride the rest/).length > 0;
    assert.ok(!offered());
    r.wait(310);
    // The page looks every few seconds.
    await act(async () => void (await new Promise((resolve) => setTimeout(resolve, 5300))));
    assert.ok(offered());
    assert.ok(r.said.some((s) => s.includes("Press Ride the rest")), r.said.join(" | "));
    // Nothing says where they are.
    assert.ok(!r.said.some((s) => s.startsWith("Near ")), r.said.join(" | "));
    assert.equal(r.rests.length, 0);
  } finally {
    await r.done();
  }
});

/** The card's text, less its line on sunrise, sunset and dusk, which is there or not by the hour the test runs. */
const cardOf = (r: Awaited<ReturnType<typeof trainRide>>) => {
  const card = r.screen.container.querySelector(".cue-card")?.cloneNode(true) as Element | undefined;
  card?.querySelector(".ride-light-below")?.remove();
  return card?.textContent ?? "";
};

test("Get off here is the card's first line from when it is said until the rider is off", async () => {
  for (const mode of ["rail", "bus"] as const) {
    const r = await trainRide({ mode });
    try {
      let shown = "";
      for (let east = -2900; east < 0 && !r.said.some((s) => s.startsWith("Get off here")); east += 25) await r.fix(spot(east), 25);
      shown = r.screen.container.querySelector(".ride-get-off")?.textContent ?? "";
      assert.match(shown, /^Get off here: Penn\./);
      assert.equal(/Take your bike off the rack\./.test(shown), mode === "bus", shown);
      // Till the doors open, on a train still moving.
      await r.go(spot(-100), spot(0), 10);
      assert.match(cardOf(r), /Get off here: Penn\./);
      // (The bus may be going round to its stop, so off it only once well along the ride's way.)
      await r.go(spot(0), spot(0, mode === "bus" ? 90 : 30), 1.3);
      assert.doesNotMatch(cardOf(r), /Get off here/);
    } finally {
      await r.done();
    }
  }
});

test("off the bus a stop early and riding on their own way: Ride the rest is there once far from any way the bus may go, not on the bus held in its street", async () => {
  const r = await trainRide({ mode: "bus", rest: ["Can't reach the planner."] });
  const offered = () => r.screen.all("button", /Ride the rest/).length > 0;
  try {
    await r.go(spot(-2900), spot(-1500), 12);
    for (let i = 0; i < 90; i += 1) await r.fix(spot(-1500), 0);
    assert.ok(!offered(), "held in traffic");
    await r.go(spot(-1500), spot(-1500, 1900), 4);
    assert.ok(offered());
    assert.ok(!r.said.some((s) => s.startsWith("Near ")), r.said.join(" | "));
  } finally {
    await r.done();
  }
});

test("the ride begun by itself off a bus: Get off here stays first on its card, nothing said of the route, till the rider is clearly off", async () => {
  // Carried on by a bus that halted at a light past the stop: the ride has begun, and it is harmless.
  const r = await trainRide({ mode: "bus" });
  const card = () => r.screen.container.querySelector(".cue-card")?.textContent ?? "";
  try {
    await r.go(spot(-1500), spot(50), 11);
    for (let i = 0; i < 20; i += 1) await r.fix(spot(50), 0);
    await r.go(spot(50), spot(120), 5);
    assert.equal(r.rests.length, 1);
    assert.match(card(), /Get off here: Penn/);
    await r.go(spot(120), spot(142), 5);
    assert.match(card(), /Get off here: Penn/);
    assert.equal(r.asked.length, 0);
    assert.doesNotMatch(r.said.join("|"), /Off the planned route|New route/);
    await r.go(spot(142), spot(170), 5);
    assert.doesNotMatch(card(), /Get off here/);
  } finally {
    await r.done();
  }
});

test("off a bus and riding the ride's line: Get off here goes within 40 m of it", async () => {
  const r = await trainRide({ mode: "bus" });
  const card = () => r.screen.container.querySelector(".cue-card")?.textContent ?? "";
  try {
    await r.go(spot(-1500), spot(0), 11);
    for (let i = 0; i < 12; i += 1) await r.fix(spot(0), 0);
    await r.go(spot(0), spot(0, 50), 4.5);
    assert.equal(r.rests.length, 1);
    await r.go(spot(0, 50), spot(0, 100), 4.5);
    assert.doesNotMatch(card(), /Get off here/);
  } finally {
    await r.done();
  }
});

/** Off the bus at Penn with a halt, and `north` metres away from it: the ride after it has begun. */
async function offTheBus(r: Awaited<ReturnType<typeof trainRide>>, north = 45) {
  await r.go(spot(-1500), spot(0), 11);
  for (let i = 0; i < 12; i += 1) await r.fix(spot(0), 0);
  await r.go(spot(0), spot(0, north), 4.5);
}

/** The ride screen's own clock seen to run, with no fix. */
const clock = () => act(async () => void (await new Promise((resolve) => setTimeout(resolve, 5300))));

test("the bus stop a few yards from the door: in there at once, however soon and however fast, the last ride has begun and arrives, Get off here on the card for a minute more with no fix to end it", async () => {
  for (const [north, standS, speed] of [[10, 2, 3], [30, 1, 3], [30, 10, 1.3], [60, 1, 3]]) {
    const goal = spot(0, north);
    const r = await trainRide({ mode: "bus", goal });
    const how = `${north} m, ${standS} s, ${speed} m/s: ${r.said.join(" | ")}`;
    try {
      await r.go(spot(-1500), spot(0), 11);
      assert.equal(r.rests.length, 0, "not from the moving bus");
      for (let i = 0; i < standS; i += 1) await r.fix(spot(0), 0);
      await r.go(spot(0), goal, speed);
      await r.fix(goal, 0);
      assert.equal(r.rests.length, 1, how);
      assert.match(cardOf(r), /Get off here: Penn.*Arrived/, how);
      assert.ok(r.said.some((line) => /^You have arrived/.test(line)), how);
      if (north !== 60) continue;
      await clock();
      assert.match(cardOf(r), /Get off here: Penn/);
      r.wait(60);
      await clock();
      assert.match(cardOf(r), /Arrived/);
      assert.doesNotMatch(cardOf(r), /Get off here/);
    } finally {
      await r.done();
    }
  }
});

test("a door by the stop, the bus held at a light short of it: Get off here is the card's first line till it is at the stop", async () => {
  for (const [short, begun] of [[25, 1], [45, 0]]) {
    const r = await trainRide({ mode: "bus", goal: spot(0, 30) });
    try {
      await r.go(spot(-1500), spot(-short), 11);
      for (let i = 0; i < 40; i += 1) await r.fix(spot(-short), 0);
      assert.equal(r.rests.length, begun);
      await r.go(spot(-short), spot(0), 6);
      for (let i = 0; i < 5; i += 1) await r.fix(spot(0), 0);
      assert.match(cardOf(r), /Go roundGet off here: Penn\./);
      assert.equal(r.rests.length, 1);
    } finally {
      await r.done();
    }
  }
});

test("Get off here on a ride that begins with a walk to a dock goes after a minute, the rider still by the stop", async () => {
  const approach = { at: spot(0, 80), name: "Penn Dock", metres: 80, extra: "", first: "", reached: "At Penn Dock." };
  const r = await trainRide({ mode: "bus", after: {}, over: { trip: { approach, finish: null, departure: null, rest: null }, fromStation: { point: spot(0), at: Date.now(), getOff: ["Get off here: Penn."] } } });
  try {
    await r.fix(spot(0, 5), 0);
    assert.match(cardOf(r), /Get off here: Penn/);
    r.wait(60);
    await clock();
    assert.match(cardOf(r), /Penn Dock/);
    assert.doesNotMatch(cardOf(r), /Get off here/);
  } finally {
    await r.done();
  }
});

test("a stop left behind never takes the place of the next one to get off at", async () => {
  const r = await trainRide({ over: { fromStation: { point: spot(-9000), at: Date.now(), getOff: ["Get off here: Elm St."] } } });
  try {
    await r.go(spot(-2900), spot(-100), 20);
    assert.match(cardOf(r), /Get off here: Penn/);
    assert.doesNotMatch(cardOf(r), /Elm St/);
  } finally {
    await r.done();
  }
  // Nor underground with no fix at all, by the timetable.
  const under = await trainRide({ over: { fromStation: { point: spot(-9000), at: Date.now(), getOff: ["Get off here: Elm St."] } } });
  try {
    under.wait(150);
    await clock();
    assert.match(cardOf(under), /Penn/);
    assert.doesNotMatch(cardOf(under), /Elm St/);
  } finally {
    await under.done();
  }
});

test("round the block from the bus stop, still maybe on the bus: Get off here stays, and nothing is said of the route or the new one", async () => {
  const r = await trainRide({ mode: "bus" });
  try {
    await offTheBus(r);
    assert.equal(r.rests.length, 1);
    const from = r.said.length;
    await r.go(spot(0, 45), spot(100, 45), 5);
    await r.go(spot(100, 45), spot(100, -45), 5);
    await r.settle();
    assert.ok(r.asked.length > 0, "planned again meanwhile");
    // Along that new line, as a bus may go: no sign of being off it.
    const again = r.asked.at(-1)![0];
    await r.go(spot(100, -45), again, 5);
    await r.go(again, [again[0], again[1] + 55 / 111_195], 5);
    assert.match(cardOf(r), /Get off here: Penn/);
    assert.match(cardOf(r), /Get off here: Penn/);
    assert.doesNotMatch(r.said.slice(from).join(" | "), /Off the planned route|[Nn]ew (way|route)/);
  } finally {
    await r.done();
  }
});

test("no signal as the ride after the bus is asked for: begun when it is back, Get off here kept and the route hushed", async () => {
  const r = await trainRide({ mode: "bus", rest: [{ said: "Can't reach the planner.", retry: true }] });
  try {
    await offTheBus(r);
    assert.equal(r.rests.length, 1);
    assert.match(cardOf(r), /Get off here: Penn/);
    await act(async () => void window.dispatchEvent(new Event("online")));
    await r.fix(spot(0, 48), 2);
    await r.settle();
    assert.equal(r.rests.length, 2);
    assert.match(cardOf(r), /Get off here: Penn/);
    const from = r.said.length;
    await r.go(spot(0, 48), spot(100, 48), 5);
    await r.go(spot(100, 48), spot(100, -20), 5);
    assert.doesNotMatch(r.said.slice(from).join(" | "), /Off the planned route/);
    assert.match(cardOf(r), /Get off here: Penn/);
  } finally {
    await r.done();
  }
});

test("Get off here gone while there was no signal, or by the rider's own press, does not come back with the ride", async () => {
  for (const press of [false, true]) {
    const r = await trainRide({ mode: "bus", rest: [{ said: "Can't reach the planner.", retry: true }] });
    try {
      await offTheBus(r);
      if (press) await click(r.screen.button("Ride the rest"));
      else {
        await r.go(spot(0, 45), spot(0, 260), 4.5);
        assert.doesNotMatch(cardOf(r), /Get off here/);
        await act(async () => void window.dispatchEvent(new Event("online")));
        await r.fix(spot(0, 264), 4);
      }
      await r.settle();
      assert.equal(r.rests.length, 2);
      assert.doesNotMatch(cardOf(r), /Get off here/);
    } finally {
      await r.done();
    }
  }
});

test("no signal as the ride after the bus is asked for, back a block on: how near the rider had come to the stop still counts, and Get off here goes 150 m from it", async () => {
  const r = await trainRide({ mode: "bus", rest: [{ said: "Can't reach the planner.", retry: true }] });
  try {
    await offTheBus(r);
    await r.go(spot(0, 45), spot(0, 135), 4.5);
    await act(async () => void window.dispatchEvent(new Event("online")));
    await r.fix(spot(0, 138), 3);
    await r.settle();
    assert.equal(r.rests.length, 2);
    assert.match(cardOf(r), /Get off here: Penn/);
    await r.go(spot(0, 138), spot(0, 160), 4.5);
    assert.doesNotMatch(cardOf(r), /Get off here/);
  } finally {
    await r.done();
  }
});

test("no GPS at the bus stop till Ride the rest is offered: Get off here does not come back with the fixes", async () => {
  const r = await trainRide({ mode: "bus" });
  try {
    await r.go(spot(-1500), spot(0), 11);
    assert.match(cardOf(r), /Get off here: Penn/);
    r.wait(100);
    await act(async () => void (await new Promise((resolve) => setTimeout(resolve, 5300))));
    assert.ok(r.screen.all("button", "Ride the rest").length > 0);
    assert.doesNotMatch(cardOf(r), /Get off here/);
    for (let i = 0; i < 15; i += 1) await r.fix(spot(20, 60), 0);
    for (let m = 60; m < 240; m += 4) {
      await r.fix(spot(20, m), 4);
      assert.doesNotMatch(cardOf(r), /Get off here/, `${m} m`);
    }
    assert.equal(r.rests.length, 1);
  } finally {
    await r.done();
  }
});

test("off a train by a door on its track, the trip's end a few yards on: standing there, the last ride begins within a minute or so and arrives", async () => {
  const goal = spot(-75);
  const r = await trainRide({ track: true, goal });
  try {
    await r.go(spot(-2900), spot(0), 20);
    await r.go(spot(-30), goal, 4);
    for (let i = 0; i < 65 && r.rests.length === 0; i += 1) await r.fix(goal, 0);
    await r.fix(goal, 0);
    await r.fix(goal, 0);
    assert.equal(r.rests.length, 1);
    assert.match(cardOf(r), /Arrived/);
  } finally {
    await r.done();
  }
});

for (const [where, goal, ms] of [["on the bus's road", spot(60), 11], ["to its side", spot(0, 60), 11], ["on its road, a slow bus,", spot(60), 8], ["to its side, a slow bus,", spot(0, 60), 8]] as const)
  test(`a door 60 m ${where} from the stop, the rider staying on the bus: told once they may have passed it, on the card too, and never off route; back near it, no more`, async () => {
    const r = await trainRide({ mode: "bus", goal });
    try {
      await r.go(spot(-1500), spot(0), 11);
      for (let i = 0; i < 8; i += 1) await r.fix(spot(0), 0);
      assert.equal(r.rests.length, 1);
      await r.go(spot(0), spot(1200), ms);
      for (let i = 0; i < 70; i += 1) await r.fix(spot(1200), 0);
      assert.equal(r.said.filter((words) => words.startsWith("You may have passed Penn.")).length, 1);
      assert.match(cardOf(r), /You may have passed Penn/);
      assert.doesNotMatch(r.said.join(" "), /Off the planned route|New route found/);
      await r.go(spot(1200), goal, 5);
      for (let i = 0; i < 5; i += 1) await r.fix(goal, 0);
      assert.doesNotMatch(cardOf(r), /You may have passed/);
    } finally {
      await r.done();
    }
  });
