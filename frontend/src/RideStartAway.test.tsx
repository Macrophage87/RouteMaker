// Start ride pressed away from the start: what is asked, and what each answer does (StartFirstDialog.tsx), on a plain
// ride and on a trip whose first bus or train the rider may be on already (testSupport/trainRide.tsx).
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { click } from "./testSupport/render.ts";
import { spot, trainRide } from "./testSupport/trainRide.tsx";

type Ride = Awaited<ReturnType<typeof trainRide>>;
const ANSWERS = /^(Go to the start|I'm on the (bus|train|ferry)|Join from here)$/;
const answers = (r: Ride) => r.screen.all("button", ANSWERS).map((b) => b.textContent);
const card = (r: Ride) => r.screen.container.querySelector(".cue-card")?.textContent ?? "";
const heard = (r: Ride, words: RegExp) => r.said.filter((line) => words.test(line)).length;

async function riding(options: Parameters<typeof trainRide>[0], ride: (r: Ride) => Promise<void>) {
  const r = await trainRide({ fresh: true, ...options });
  try {
    await ride(r);
  } finally {
    await r.done();
  }
}

test("a plain ride started away from its start: asked once, said, and Join from here rides on", () =>
  riding({ mode: "bus", after: {} }, async (r) => {
    await r.fix(spot(900, 1500), 0);
    assert.deepEqual(answers(r), ["Go to the start", "Join from here"]);
    assert.equal(heard(r, /^Not near the start/), 1);
    assert.equal(document.activeElement?.textContent, "Go to the start");
    await click(r.screen.button("Join from here"));
    await r.go(spot(900, 1500), spot(880, 1500), 4);
    assert.deepEqual(answers(r), []);
    assert.equal(heard(r, /^Not near the start/), 1);
  }));

test("Escape is Go to the start: the way there is planned from the rider", () =>
  riding({ mode: "bus", after: {} }, async (r) => {
    await r.fix(spot(900, 1500), 0);
    const dialog = r.screen.button("Go to the start").closest("dialog")!;
    await act(async () => void dialog.dispatchEvent(new Event("cancel", { cancelable: true })));
    await r.settle();
    assert.deepEqual(answers(r), []);
    assert.equal(r.asked.length, 1);
    assert.deepEqual(r.asked[0], [spot(900, 1500), spot(0)]);
  }));

test("near the start, or on its line: nothing is asked", async () => {
  for (const place of [spot(100, 50), spot(10, 1500)])
    await riding({ mode: "bus", after: {} }, async (r) => {
      await r.fix(place, 0);
      assert.deepEqual(answers(r), []);
    });
});

for (const [mode, words, speed] of [["bus", "I'm on the bus", 11], ["rail", "I'm on the train", 22]] as const)
  test(`Start pressed on board: "${words}" follows it from there to the rider's stop, and the ride after it begins`, () =>
    riding({ mode }, async (r) => {
      await r.fix(spot(-5000, 12), speed);
      assert.deepEqual(answers(r), ["Go to the start", words, "Join from here"]);
      await r.go(spot(-5000), spot(-4600), speed);
      await click(r.screen.button(words));
      assert.deepEqual(answers(r), []);
      assert.match(card(r), /Get off at Penn/);
      await r.go(spot(-4600), spot(0), speed);
      assert.equal(heard(r, /^Get off here: Penn\./), 1, r.said.join(" | "));
      assert.equal(r.rests.length, 0);
      await r.go(spot(0), spot(0, 60), 1.3);
      assert.equal(r.rests.length, 1);
      assert.equal(r.asked.length, 0, "no way back to the first stop was planned");
    }));

test("a cyclist or a driver along the bus's street who answers nothing is never put on the bus; off its way it is not an answer", async () => {
  for (const speed of [5, 8, 13])
    await riding({ mode: "bus" }, async (r) => {
      await r.fix(spot(-5000, 8), speed);
      await r.go(spot(-5000, 8), spot(-3300, 8), speed);
      assert.deepEqual(answers(r), [], "gone by itself");
      assert.doesNotMatch(card(r), /Get off at/, `${speed} m/s`);
      assert.equal(heard(r, /^(Next stop|Get off)/), 0);
    });
  await riding({ mode: "bus" }, async (r) => {
    await r.fix(spot(-5000, 600), 5);
    assert.deepEqual(answers(r), ["Go to the start", "Join from here"]);
  });
});
