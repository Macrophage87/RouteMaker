// A made-up ride, fix by fix, as the rider sees and hears it (testSupport/render.ts): the card's words and the voice's.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { render } from "./testSupport/render.ts";

/** What the voice said, in order. Set before RideMode loads: its voice reads the page's speech once. */
const spoken: string[] = [];
Object.defineProperty(window, "speechSynthesis", {
  configurable: true,
  value: { speaking: false, pending: false, speak: (u: { text: string; onend?: () => void }) => void (spoken.push(u.text), setTimeout(() => u.onend?.())), cancel: () => {}, getVoices: () => [] },
});
(globalThis as Record<string, unknown>).SpeechSynthesisUtterance = class {
  text: string;
  constructor(text: string) {
    this.text = text;
  }
};
const { RideMode } = await import("./RideMode.tsx");
const { startDials } = await import("./lib/dials.ts");
const { walkPart } = await import("./lib/onward.ts");
const { DEFAULT_PREFS } = await import("./lib/rideOutput.ts");
type Props = Parameters<typeof RideMode>[0];
type LonLat = [number, number];

const M = 111_195;
const KX = M * Math.cos((38.9 * Math.PI) / 180);
const at = (east: number, north: number): LonLat => [-77.05 + east / KX, 38.9 + north / M];

/** A ride of `route`, its GPS sent by `go`: a second a fix. */
async function riding(route: unknown, over: Partial<Props> = {}) {
  spoken.length = 0;
  const line = (route as { geometry: { coordinates: LonLat[] } }).geometry.coordinates;
  let send: ((p: unknown) => void) | null = null;
  const geo = { isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => ((send = ok), 1), clearWatch: () => {}, getCurrentPosition: () => {} } };
  const realNow = Date.now;
  let now = realNow();
  Date.now = () => now;
  const screen = await render(
    <RideMode
      route={route as Props["route"]}
      points={[line[0], line[line.length - 1]]}
      loop={false}
      preset="default"
      dials={startDials("default")}
      prefs={{ ...DEFAULT_PREFS, chosen: true }}
      onPrefs={() => {}}
      follow
      onFollow={() => {}}
      headingUp={false}
      onHeadingUp={() => {}}
      textSize="normal"
      onTextSize={() => {}}
      onView={() => {}}
      onEnd={() => {}}
      geoEnv={geo as never}
      {...over}
    />,
  );
  return {
    screen,
    go: (point: LonLat, speed: number, heading: number | null, accuracy = 5) =>
      act(async () => {
        now += 1000;
        send!({ coords: { longitude: point[0], latitude: point[1], accuracy, speed, heading }, timestamp: now });
        await new Promise((r) => setTimeout(r, 2));
      }),
    /** Long enough for the sentence's tone to let it through before the next. */
    heard: () => act(async () => new Promise<void>((done) => setTimeout(done, 700))),
    /** The clock moves on with no fix. */
    wait: (ms: number) => void (now += ms),
    card: () => screen.container.querySelector(".cue-next")?.textContent ?? "",
    /** Ends the made-up clock, once the last sentence's tone (lib/cueTone.ts) has let it through. */
    done: async () => {
      await act(async () => new Promise<void>((r) => setTimeout(r, 700)));
      Date.now = realNow;
    },
  };
}

/** A route along `coordinates` with `turns` in its description. */
function routeOf(coordinates: LonLat[], description: unknown[] = []): Record<string, unknown> {
  let distance = 0;
  for (let i = 1; i < coordinates.length; i++) distance += Math.hypot((coordinates[i][0] - coordinates[i - 1][0]) * KX, (coordinates[i][1] - coordinates[i - 1][1]) * M);
  return { geometry: { type: "LineString", coordinates }, distance_m: distance, duration_s: distance / 4, preset: "default", stress_spans: [], description, steps: [] };
}

test("the ride's end is said before the walk's first turn, and that turn is the walk's first", async () => {
  const words = "The ride ends here. Walk your bike 600 feet to your destination.";
  const walk = walkPart({
    coordinates: [at(0, 200), at(0, 245), at(8, 245), at(8, 212), at(48, 212)],
    turns: [
      { movement: "right", street: null, point: at(0, 245) },
      { movement: "left", street: null, point: at(8, 212) },
    ],
    to: null,
  } as never)!;
  const r = await riding(routeOf([at(0, 0), at(0, 200)]), {
    trip: { approach: null, finish: { shown: words, spoken: words }, rest: null, onward: [walk] } as never,
  });
  for (let north = 0; north <= 195; north += 5) await r.go(at(0, north), 5, 0);
  await r.done();
  const end = spoken.indexOf(words);
  const turn = spoken.findIndex((s) => /right|left/i.test(s));
  assert.ok(end >= 0 && turn > end, spoken.join(" | "));
  assert.match(spoken[turn], /right/);
  assert.match(r.card(), /Right/);
});

test("a turn ridden past stays on the card with no distance, and the turn after it comes only once off route is out of the way", async () => {
  const turn = (movement: string, street: string) => ({ movement, onto: street, control: null, severity: null });
  const stretch = (from_m: number, to_m: number, street: string, t: unknown = null) => ({ kind: "stretch", from_m, to_m, from_mi: 0, to_mi: 0, street, tier: 1, facility: null, text: t ? `${(t as { movement: string }).movement === "left" ? "Left" : "Right"} onto ${street}.` : `${street}.`, turn: t });
  const route = routeOf(
    [at(0, 0), at(300, 0), at(300, 140), at(900, 140)],
    [stretch(0, 300, "A Street"), stretch(300, 440, "B Street", turn("left", "B Street")), stretch(440, 1040, "C Street", turn("right", "C Street"))],
  );
  // The turn made: the card goes on to the next.
  const made = await riding(route);
  for (let e = 200; e <= 300; e += 5) await made.go(at(e, 0), 5, 90);
  for (let n = 5; n <= 25; n += 5) await made.go(at(300, n), 5, 0);
  assert.match(made.card(), /C Street/);
  await made.done();
  await made.screen.unmount();
  // Ridden past.
  const missed = await riding(route);
  for (let e = 200; e <= 345; e += 5) {
    await missed.go(at(e, 0), 5, 90);
    assert.match(missed.card(), /B Street/, `${e} m: never the turn after it for a moment`);
  }
  assert.doesNotMatch(missed.card(), /\d ft|C Street/);
  assert.doesNotMatch(missed.screen.text(), /Off the planned route/, "not sooner than before: off route needs 8 s of sure fixes");
  await missed.done();
  // From this ride's own first sentence: on a busy machine the ride before's last one can come in late.
  const own = spoken.slice(spoken.findIndex((s) => /B Street/.test(s)));
  assert.ok(own.length > 0 && !own.some((s) => /C Street/.test(s)), spoken.join(" | "));
});

/** 300 m east on A Street, left on B Street for 200 m, right on C Street for 600 m, `extra` entries added. */
function twoTurns(extra: unknown[] = []): Record<string, unknown> {
  const stretch = (from_m: number, to_m: number, street: string, movement?: string) => ({ kind: "stretch", from_m, to_m, from_mi: 0, to_mi: 0, street, tier: 1, facility: null, text: `${movement === "left" ? "Left onto " : movement ? "Right onto " : ""}${street}.`, turn: movement ? { movement, onto: street, control: null, severity: null } : null });
  return routeOf([at(0, 0), at(300, 0), at(300, 200), at(900, 200)], [stretch(0, 300, "A Street"), stretch(300, 500, "B Street", "left"), stretch(500, 1100, "C Street", "right"), ...extra]);
}
const closed = (from_m: number, to_m: number, street: string | null, text: string) => ({ kind: "workzone", from_m, to_m, from_mi: 0, to_mi: 0, street, tier: null, facility: null, text, turn: null, severity: "red", citation: "Source: mpdc.dc.gov." });

test("a closure the route goes round, or just past a turn, is told with the turn: the card keeps the turn's name and distance", async () => {
  for (const zone of [
    closed(290, 290, "A Street", "Going around a closure on A Street."),
    closed(200, 200, null, "Going around a closed road."),
    closed(400, 480, "B Street", "B Street marked closed ahead."),
  ]) {
    const r = await riding(twoTurns([zone]));
    for (let e = 0; e <= 295; e += 5) {
      await r.go(at(e, 0), 5, 90);
      if (e % 50 === 0) await r.heard();
      if (e < 5) continue;
      assert.match(r.card(), /B Street/, `${e} m`);
      assert.ok(r.card().includes(zone.text), `${e} m: ${r.card()}`);
      if (e < 270) assert.match(r.card(), /\d (ft|mi)/, `${e} m`);
    }
    await r.done();
    assert.ok(spoken.some((s) => /^In \d+ feet, left onto B Street\./.test(s) && s.endsWith(zone.text)), spoken.join(" | "));
    assert.equal(spoken.filter((s) => s.includes(zone.text)).length, 1, spoken.join(" | "));
    await r.screen.unmount();
  }
});

test("a fixed route left: that it is off it and the way back, the way back again every 200 m", async () => {
  const r = await riding(twoTurns(), { fixed: true });
  for (let e = 200; e <= 800; e += 5) {
    await r.go(at(e, -0.1 * Math.max(0, e - 300)), 5, 95);
    if (e % 100 === 0) await r.heard();
  }
  await r.done();
  const back = spoken.filter((s) => /The planned route is .* to the /.test(s));
  assert.equal(spoken.filter((s) => s === "Off the planned route.").length, 1, spoken.join(" | "));
  assert.equal(spoken[spoken.indexOf(back[0]) - 1], "Off the planned route.");
  assert.ok(back.length === 2 || back.length === 3, spoken.join(" | "));
  assert.ok(back.every((s) => s.startsWith("The planned route is ")), spoken.join(" | "));
  await r.screen.unmount();
});

test("a fixed route ridden backwards: the voice and the card say it is the wrong way, and to turn round", async () => {
  const r = await riding(twoTurns(), { fixed: true });
  for (let n = 0; n <= 280; n += 5) await r.go(at(n, 0), 5, 90);
  for (let e = 275; e >= 20; e -= 5) await r.go(at(e, 0), 5, 270);
  assert.ok(r.screen.text().includes("Wrong way on this route. Make a U-turn."), r.screen.text());
  await r.done();
  assert.equal(spoken.filter((s) => s === "Wrong way on this route. Make a U-turn.").length, 1, spoken.join(" | "));
  await r.screen.unmount();
});

test("GPS that stops sending fixes while riding is said to be weak, then the turns are listed after the last good one; standing still, nothing", async () => {
  const real = window.setInterval;
  const ticks: (() => void)[] = [];
  window.setInterval = ((run: () => void, ms: number) => (ms === 3000 ? ticks.push(run) : 0, real(() => {}, 1e8))) as typeof window.setInterval;
  try {
    for (const speed of [5, 0]) {
      ticks.length = 0;
      const r = await riding(twoTurns());
      for (let e = 0; e <= 100; e += 5) await r.go(at(e, 0), speed, 90);
      for (let s = 0; s < 240; s += 3) {
        await act(async () => {
          r.wait(3000);
          for (const tick of ticks) tick();
        });
        if (s === 6) assert.ok(!spoken.some((w) => /GPS/.test(w)), "not after a few seconds");
      }
      await r.done();
      assert.equal(spoken.some((w) => /GPS is weak/.test(w)), speed > 0, `${speed}: ${spoken.join(" | ")}`);
      if (speed) assert.ok(r.screen.text().includes("Turns after your last good GPS:"), r.screen.text());
      await r.screen.unmount();
    }
  } finally {
    window.setInterval = real;
  }
});

/** Runs `run` with the ride's 3 s timer in its hands: `silent(r, seconds)` is that long with no fix. */
async function withTicks(run: (silent: (r: Awaited<ReturnType<typeof riding>>, seconds: number) => Promise<void>) => Promise<void>) {
  const real = window.setInterval;
  const ticks: (() => void)[] = [];
  window.setInterval = ((go: () => void, ms: number) => (ms === 3000 ? ticks.push(go) : 0, real(() => {}, 1e8))) as typeof window.setInterval;
  try {
    await run(async (r, seconds) => {
      for (let s = 0; s < seconds; s += 3)
        await act(async () => {
          r.wait(3000);
          for (const tick of ticks) tick();
        });
    });
  } finally {
    window.setInterval = real;
  }
}

test("stopped at a red light just before a turn, the last fix still rolling at 3 m/s and none after it: no estimated turn, no weak GPS, no turn list", async () => {
  // Seen braking (5 m/s before it), and not (3 m/s all along).
  for (const before of [5, 3]) {
    await withTicks(async (silent) => {
      const r = await riding(twoTurns());
      for (let e = 200; e < 270; e += 5) await r.go(at(e, 0), before, 90);
      await r.go(at(270, 0), 3, 90);
      await r.heard();
      const heard = spoken.length;
      await silent(r, 150);
      await r.heard();
      assert.deepEqual(spoken.slice(heard), [], `${before} m/s before`);
      assert.ok(!r.screen.text().includes("Turns from where GPS was last good:"));
      // Longer than any light: the note, never a turn on a guess.
      await silent(r, 90);
      await r.done();
      assert.ok(spoken.some((s) => /GPS is weak/.test(s)), spoken.join(" | "));
      assert.ok(!spoken.some((s) => /^(In about|About here)/.test(s)), spoken.join(" | "));
      await r.screen.unmount();
    });
  }
});

test("a turn's first warning told with a closure is not dropped for a later note while another sentence is said", async () => {
  // The voice is still on a sentence as the warning comes; "Ride paused" and the like take the place of what waits.
  const synth = window.speechSynthesis as unknown as { speaking: boolean };
  const r = await riding(twoTurns([closed(400, 480, "B Street", "B Street marked closed ahead."), { ...closed(170, 170, null, "Uneven bricks."), kind: "hazard", severity: null }]));
  for (let e = 0; e <= 140; e += 5) await r.go(at(e, 0), 5, 90);
  synth.speaking = true;
  for (let e = 145; e <= 295; e += 5) await r.go(at(e, 0), 5, 90);
  synth.speaking = false;
  await r.done();
  assert.ok(spoken.some((s) => s.includes("B Street marked closed ahead.")), spoken.join(" | "));
  await r.screen.unmount();
});

test("a leg drawn by hand: said as having no directions, never off route beside it, and its stop is reached at the stop", async () => {
  const stretch = (from_m: number, to_m: number, street: string) => ({ kind: "stretch", from_m, to_m, from_mi: 0, to_mi: 0, street, tier: 1, facility: null, text: `${street}.`, turn: null });
  const route = { ...routeOf([at(0, 0), at(200, 0), at(600, 300)], [stretch(0, 200, "A Street")]), drawn_legs: [1], leg_ends: [1, 2] };
  const r = await riding(route);
  for (let e = 0; e <= 195; e += 5) await r.go(at(e, 0), 5, 90);
  assert.match(r.card(), /Follow the line on the map/);
  assert.match(r.card(), /No directions for the next 0\.3 mi/);
  // The streets go round two sides of it: up to 240 m from the straight line.
  for (let e = 205; e <= 600; e += 5) await r.go(at(e, 0), 5, 90);
  for (let n = 5; n <= 300; n += 5) await r.go(at(600, n), 5, 0);
  await r.done();
  assert.ok(spoken.some((s) => /No directions for the next 0\.3 miles\. Follow the line on the map\./i.test(s)), spoken.join(" | "));
  assert.ok(!spoken.some((s) => /Off the planned route/.test(s)), spoken.join(" | "));
  await r.screen.unmount();
});

test("Already done? left unanswered: once the rider is 200 m on, one stop skipped is named, more are counted", async () => {
  const route = twoTurns([{ kind: "via", from_m: 500, to_m: 500, from_mi: 0, to_mi: 0, street: null, tier: null, facility: null, text: "Stop 1.", turn: null, via: 1 }]);
  const r = await riding(route, { points: [at(0, 0), at(300, 200), at(900, 200)] });
  for (let e = 350; e <= 600; e += 5) await r.go(at(e, 200), 5, 90);
  await r.heard();
  await r.done();
  assert.ok(spoken.some((s) => /1 stop is marked done/.test(s)), spoken.join(" | "));
  assert.ok(spoken.some((s) => /^Skipped stop 1/.test(s)), spoken.join(" | "));
  await r.screen.unmount();
  const via = (m: number, n: number) => ({ kind: "via", from_m: m, to_m: m, from_mi: 0, to_mi: 0, street: null, tier: null, facility: null, text: `Stop ${n}.`, turn: null, via: n });
  const two = await riding(twoTurns([via(500, 1), via(530, 2)]), { points: [at(0, 0), at(300, 200), at(330, 200), at(900, 200)] });
  for (let e = 380; e <= 640; e += 5) await two.go(at(e, 200), 5, 90);
  await two.heard();
  await two.done();
  assert.deepEqual(spoken.filter((s) => /^Skipped/.test(s)), ["Skipped 2 stops."], spoken.join(" | "));
  await two.screen.unmount();
});

test("past the turn that keeps off a closure and back: the turn is still said, and only a rider who takes the way through the closure is followed on it", async () => {
  const stretch = (from_m: number, to_m: number, street: string, movement?: string) => ({ kind: "stretch", from_m, to_m, from_mi: 0, to_mi: 0, street, tier: 1, facility: null, text: `${movement ? "Left onto " : ""}${street}.`, turn: movement ? { movement, onto: street, control: null, severity: null } : null });
  // East on A Street, left on B Street, left on C Street; the way through the closure stays on B Street.
  const through = routeOf([at(0, 0), at(300, 0), at(300, 1000)], [stretch(0, 300, "A Street"), stretch(300, 1300, "B Street", "left")]);
  const route = {
    ...routeOf([at(0, 0), at(300, 0), at(300, 500), at(0, 500)], [stretch(0, 300, "A Street"), stretch(300, 800, "B Street", "left"), stretch(800, 1100, "C Street", "left")]),
    closure_through: through,
  };
  const pastAndBack = async (over: Partial<Props>) => {
    const r = await riding(route, over);
    for (let e = 200; e <= 370; e += 5) await r.go(at(e, 0), 5, 90);
    for (let e = 365; e >= 300; e -= 5) await r.go(at(e, 0), 5, 270);
    return r;
  };
  const STANDARD = /standard route through the marked closure/;
  for (const fixed of [false, true]) {
    const r = await pastAndBack({ fixed });
    for (let n = 5; n <= 495; n += 5) await r.go(at(300, n), 5, 0);
    for (let e = 295; e >= 200; e -= 5) await r.go(at(e, 500), 5, 270);
    await r.done();
    assert.ok(!spoken.some((s) => STANDARD.test(s)), spoken.join(" | "));
    assert.ok(spoken.some((s) => /Left now onto C Street/.test(s)), spoken.join(" | "));
    await r.screen.unmount();
  }
  for (const fixed of [false, true]) {
    const r = await riding(route, { fixed });
    for (let e = 200; e <= 300; e += 5) await r.go(at(e, 0), 5, 90);
    for (let n = 5; n <= 640; n += 5) await r.go(at(300, n), 5, 0);
    await r.done();
    assert.equal(spoken.some((s) => STANDARD.test(s)), !fixed, spoken.join(" | "));
    await r.screen.unmount();
  }
});

test("a ride to a dock before a train: the dock is shown, said once on the way to it, and at it, never the end of the route", async () => {
  const dock = "Dock at Eastern Market Metro.";
  const there = `${dock} Board the Orange Line toward Vienna.`;
  const r = await riding(routeOf([at(0, 0), at(600, 0)]), {
    trip: { approach: null, finish: { shown: there, spoken: there }, ends: dock, departure: null, rest: null, shareBike: true, shareDocks: null, onward: [] } as never,
  });
  for (let e = 0; e <= 520; e += 5) await r.go(at(e, 0), 5, 90);
  assert.match(r.card(), /Dock at Eastern Market Metro\./);
  await r.heard();
  for (let e = 525; e <= 595; e += 5) await r.go(at(e, 0), 5, 90);
  await r.done();
  assert.deepEqual(spoken.filter((s) => /dock at/i.test(s)), ["In 500 feet, dock at Eastern Market Metro.", there], spoken.join(" | "));
  assert.ok(!spoken.some((s) => /end of the route/.test(s)), spoken.join(" | "));
});

test("on foot, which way to set off and the way back to the line are shown as well as said", async () => {
  const r = await riding(routeOf([at(0, 0), at(600, 0)]), {
    preset: "walk",
    trip: { approach: null, finish: null, ends: null, departure: null, rest: null, shareBike: false, shareDocks: null, onFoot: { turns: [] }, onward: [] } as never,
  });
  const note = () => r.screen.container.querySelector(".ride-toast")?.textContent ?? "";
  // Past the gap after the ride's own first note (the screen may sleep).
  r.wait(10_000);
  for (let e = 0; e <= 3; e += 1) await r.go(at(e, 0), 1.3, 90);
  assert.equal(note(), "Head east.");
  await r.heard();
  for (let n = 0; n <= 130; n += 1.3) await r.go(at(4, n), 1.3, 0);
  assert.match(note(), /^The planned route is \d+ feet to the south\.$/);
  await r.done();
  assert.deepEqual(spoken.filter((s) => /^Head|planned route/.test(s)), ["Head east.", note()], spoken.join(" | "));
  await r.screen.unmount();
});

test("off a re-route just made, 'finding a new way' is said only when one is asked for", async () => {
  const real = globalThis.fetch;
  let asked = 0;
  let from: LonLat = [0, 0];
  // Each new route goes on west from the rider, who keeps riding north.
  globalThis.fetch = (async (url: string) => {
    if (String(url) !== "/api/route") return new Response("{}", { status: 503 });
    asked += 1;
    // Answered once the words before it were heard.
    await new Promise((done) => setTimeout(done, 900));
    return Response.json({ ...routeOf([from, [from[0] - 900 / KX, from[1]]]), leg_ends: [1], stress_m: {}, attribution: [], climb_m: 0, descent_m: 0 });
  }) as typeof fetch;
  const r = await riding(routeOf([at(0, 0), at(900, 0)]));
  try {
    for (let e = 0; e <= 300; e += 5) await r.go(at(e, 0), 5, 90);
    const offs: { asked: number; finding: boolean }[] = [];
    for (let n = 5, off = false; n <= 400 && asked < 2; n += 5) {
      const before = spoken.length;
      from = at(300, n);
      await r.go(from, 5, 0);
      const was = off;
      off = /Off the planned route/.test(r.screen.text());
      if (off && !was) await r.heard();
      if (off && !was) await r.heard();
      for (const s of spoken.slice(before)) if (/^Off the planned route/.test(s)) offs.push({ asked, finding: /Finding/.test(s) });
    }
    assert.equal(asked, 2, "asked again, no sooner than before");
    assert.deepEqual(offs, [{ asked: 1, finding: true }, { asked: 1, finding: false }], spoken.join(" | "));
  } finally {
    await r.done();
    globalThis.fetch = real;
  }
});

test("walk your bike: with the turn on the card, then till its end", async () => {
  const walk = { kind: "walk", from_m: 300, to_m: 400, from_mi: 0, to_mi: 0, street: null, tier: null, facility: null, text: "Walk your bike here.", turn: null };
  const r = await riding(twoTurns([walk]));
  for (let e = 200; e <= 295; e += 5) await r.go(at(e, 0), 5, 90);
  assert.match(r.card(), /B Street.*Walk your bike for 330 ft/);
  for (let n = 0; n <= 85; n += 5) await r.go(at(300, n), 5, 0);
  assert.match(r.card(), /C Street.*Walk your bike for \d+ ft/);
  for (let n = 90; n <= 120; n += 5) await r.go(at(300, n), 5, 0);
  assert.doesNotMatch(r.card(), /Walk your bike/);
  await r.done();
  await r.screen.unmount();
});

test("a steep downhill is said and on the small line near it, never in the next turn's place", async () => {
  const m = Array.from({ length: 21 }, (_, i) => i * 30);
  const profile = { interval_m: 30, m, elevation_m: m.map((at) => 100 - 0.12 * Math.min(Math.max(at - 210, 0), 120)), grade_pct: m.map(() => 0), climbs: [] };
  const r = await riding({ ...routeOf([at(0, 0), at(600, 0)]), profile } as never);
  await r.go(at(5, 0), 5, 90);
  assert.doesNotMatch(r.card(), /steep/i);
  for (let e = 10; e <= 100; e += 5) await r.go(at(e, 0), 5, 90);
  assert.match(r.card(), /In \d+ ft.*steep downhill\./);
  await r.heard();
  assert.equal(spoken.filter((s) => /steep downhill/.test(s)).length, 1, spoken.join(" | "));
  for (let e = 105; e <= 350; e += 5) await r.go(at(e, 0), 5, 90);
  assert.doesNotMatch(r.card(), /steep/i);
  await r.done();
  await r.screen.unmount();
});

/** 300 m on A Street, then left onto B Street for the last 12 m. */
function shortLastTurn(): Record<string, unknown> {
  const left = { movement: "left", onto: "B Street", control: null, severity: null };
  const stretch = (from_m: number, to_m: number, street: string, turn: unknown, text: string) => ({ kind: "stretch", from_m, to_m, from_mi: 0, to_mi: 0, street, tier: 1, facility: null, text, turn });
  return routeOf([at(0, 0), at(300, 0), at(300, 12)], [stretch(0, 300, "A Street", null, "A Street."), stretch(300, 312, "B Street", left, "Left onto B Street.")]);
}

test("stopped just short of a last turn with no fix since (the app sends none standing still): the ride still arrives, a walk from the dock after it or not", async () => {
  const [{ bikeshareRoute }, { rideLegOf }] = [await import("./testSupport/shareRide.ts"), await import("./lib/rideTrip.ts")];
  const end = at(300, 12);
  const walk_end = { geometry: { type: "LineString", coordinates: [end, at(300, 200)] }, distance_m: 188, duration_s: 150, to: "the finish" };
  const shared = { ...shortLastTurn(), preset: "bikeshare", bikeshare: { ...bikeshareRoute().bikeshare!, walk_start: null, walk_end } };
  const leg = rideLegOf(shared as never, [at(0, 0), at(300, 200)], false);
  assert.ok(leg.trip?.onward?.length, "a walk follows the dock");
  for (const [route, over] of [[shortLastTurn(), {}], [shared, { trip: leg.trip, points: leg.points, preset: leg.preset }]] as const) {
    await withTicks(async (silent) => {
      const r = await riding(route, over as Partial<Props>);
      for (let e = 0; e < 299; e += 5) await r.go(at(e, 0), 5, 90);
      await r.go(at(299, 0), 0, 90);
      await silent(r, 90);
      await r.done();
      const card = r.card();
      await r.screen.unmount();
      assert.doesNotMatch(card, /B Street/, spoken.join(" | "));
    });
  }
});

test("the dock's sentence is not cut off by the walk's first turn", async () => {
  const synth = window.speechSynthesis as unknown as { speaking: boolean; speak: (u: { text: string }) => void; cancel: () => void };
  const real = { speak: synth.speak, cancel: synth.cancel };
  const words = "Dock at M Street. Walk 250 feet to the finish.";
  const walk = walkPart({ coordinates: [at(200, 0), at(200, 80)], turns: [{ movement: "left", street: null, point: at(200, 3) }], to: null } as never)!;
  const r = await riding(routeOf([at(0, 0), at(200, 0)]), { trip: { approach: null, finish: { shown: words, spoken: words }, rest: null, onward: [walk] } as never });
  let cut = false;
  // The dock's sentence goes on being said until the test ends it.
  let end = () => {};
  synth.speak = (u) => {
    if (u.text !== words) return real.speak(u);
    spoken.push(u.text);
    synth.speaking = true;
    end = () => ((synth.speaking = false), (u as { onend?: () => void }).onend?.());
  };
  synth.cancel = () => void (cut ||= synth.speaking);
  try {
    for (let e = 100; e <= 195; e += 5) await r.go(at(e, 0), 5, 90);
    await r.go(at(200, 1), 1.3, 0);
    await r.heard();
    assert.equal(spoken.at(-1), words, spoken.join(" | "));
    assert.equal(cut, false);
    end();
    await r.heard();
    assert.equal(spoken.at(-1), "Left now.");
  } finally {
    Object.assign(synth, real, { speaking: false });
    await r.done();
    await r.screen.unmount();
  }
});
