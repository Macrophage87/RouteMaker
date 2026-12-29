// Start ride pressed away from the start: what is asked, and what each answer does (StartFirstDialog.tsx), on a plain
// ride and on a trip whose first bus or train the rider may be on already (testSupport/trainRide.tsx).
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { click, onComputer } from "./testSupport/render.ts";
import { REPLAN_FAILED } from "./lib/navigate.ts";
import { openApp } from "./testSupport/openApp.ts";
import { startDials } from "./lib/dials.ts";
import { VIA_MARKS } from "./lib/pointKinds.ts";
import { keepLeftRide, RIDE_RESUME_KEY } from "./lib/rideResume.ts";
import { statsStart } from "./lib/rideStats.ts";
import { spot, straight, trainRide } from "./testSupport/trainRide.tsx";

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
      assert.equal(heard(r, new RegExp(`^Not near the start\\. Go to the start first, or join the route from here\\? Are you on the ${mode === "bus" ? "bus" : "train"}\\?$`)), 1, r.said.join(" | "));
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

test("Are you on the bus? left unanswered by a rider who comes to its first stop: closed as No there, and the bus followed; on the bus it stays", async () => {
  await riding({ mode: "bus" }, async (r) => {
    await r.fix(spot(-8400, 8), 5);
    assert.equal(answers(r).length, 3);
    await r.go(spot(-8400, 8), spot(-8750, 8), 5);
    assert.equal(answers(r).length, 3);
    await r.go(spot(-8750, 8), spot(-9000), 5);
    assert.deepEqual(answers(r), []);
    assert.equal(heard(r, /going there first/), 0);
    for (let i = 0; i < 30; i += 1) await r.fix(spot(-9000), 0);
    await r.go(spot(-9000), spot(0), 11);
    assert.equal(heard(r, /^Get off here: Penn\./), 1, r.said.join(" | "));
  });
  await riding({ mode: "bus" }, async (r) => {
    // 150 m from the stop as it is asked: near it, and not come to it.
    await r.fix(spot(-8850, 8), 11);
    await r.go(spot(-8850, 8), spot(-8100), 11);
    assert.equal(answers(r).length, 3, "750 m on");
  });
  // Or to the trip's start, round that stop.
  await riding({ mode: "bus" }, async (r) => {
    await r.fix(spot(-8600, 8), 5);
    await r.go(spot(-8600, 8), spot(-8700, 300), 5);
    await r.go(spot(-8700, 300), spot(-9200, 300), 5);
    assert.equal(answers(r).length, 3);
    await r.go(spot(-9200, 300), spot(-9320, 30), 5);
    assert.deepEqual(answers(r), []);
  });
});

test("left unanswered 200 m on, it closes by itself: to the start if ridden toward it, else joined from there", async () => {
  // The ride goes north from the start.
  for (const [to, first] of [[spot(1200, 200), true], [spot(1800, 200), false]] as const)
    await riding({ mode: "bus", after: {} }, async (r) => {
      const from = spot(1500, 200);
      const along = (part: number): [number, number] => [from[0] + (to[0] - from[0]) * part, from[1]];
      await r.fix(from, 0);
      await r.go(from, along(0.6), 5);
      assert.equal(answers(r).length, 2, "180 m on, still asked");
      await r.go(along(0.6), to, 5);
      await r.settle();
      assert.deepEqual(answers(r), []);
      assert.equal(heard(r, /^Not near the start: going there first\./), first ? 1 : 0, r.said.join(" | "));
      if (first) assert.deepEqual(r.asked[0][1], spot(0));
    });
});

test("Go to the start with no way found, or no signal to ask: said, and the ride goes on", async () => {
  for (const planner of ["no way", "no signal"] as const)
    await riding({ mode: "bus", after: {}, planner }, async (r) => {
      await r.fix(spot(900, 1500), 0);
      const before = r.said.length;
      await click(r.screen.button("Go to the start"));
      await r.settle();
      const now = r.said.slice(before).join(" | ");
      assert.equal(r.asked.length, 1);
      if (planner === "no way") assert.ok(now.includes(REPLAN_FAILED), now);
      else assert.match(now, /No connection/);
      assert.equal(heard(r, /going there first/), 0);
      assert.deepEqual(answers(r), []);
    });
});

test("only a ride begun with Start ride asks: not one resumed, on foot, or the ride after a train", async () => {
  const over = [{ startFirst: false }, { resumeStats: statsStart(Date.now()) }, { trip: { approach: null, finish: null, departure: null, rest: null, onFoot: { turns: [] } } }];
  for (const more of over)
    await riding({ mode: "bus", after: {}, over: more }, async (r) => {
      await r.fix(spot(900, 1500), 0);
      assert.deepEqual(answers(r), [], Object.keys(more)[0]);
      assert.equal(heard(r, /^Not near the start/), 0);
    });
});

test("Resume ride, through the whole page: nothing is asked far from the ride's start", async () => {
  onComputer(false);
  const real = Object.getOwnPropertyDescriptor(navigator, "geolocation");
  let send: ((position: unknown) => void) | null = null;
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: { watchPosition: (ok: typeof send) => ((send = ok), 1), clearWatch() {}, getCurrentPosition() {} } });
  Object.assign(window, { isSecureContext: true });
  const kept = new Map<string, string>();
  const store = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v), removeItem: (k: string) => void kept.delete(k) };
  const points = [spot(0), spot(0, 3000)];
  keepLeftRide({ route: straight(points), points, loop: false, preset: "default", dials: startDials("default"), fixed: false }, VIA_MARKS, Date.now(), store);
  const page = await openApp({ stored: { [RIDE_RESUME_KEY]: kept.get(RIDE_RESUME_KEY)! }, answer: () => null });
  try {
    await click(await page.until(() => page.all("button", "Resume ride")[0]));
    await page.until(() => page.container.querySelector(".cue-card") && send);
    await act(async () => {
      send!({ coords: { longitude: spot(900)[0], latitude: spot(0, 1500)[1], accuracy: 6, heading: null, speed: 3 }, timestamp: Date.now() });
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    assert.deepEqual(page.all("button", ANSWERS).map((b) => b.textContent), []);
  } finally {
    await page.unmount();
    if (real) Object.defineProperty(navigator, "geolocation", real);
  }
});
