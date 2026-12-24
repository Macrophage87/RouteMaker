// A made-up ride, fix by fix, as the rider sees and hears it (testSupport/render.ts): the card's words and the voice's.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { render } from "./testSupport/render.ts";

/** What the voice said, in order. Set before RideMode loads: its voice reads the page's speech once. */
const spoken: string[] = [];
Object.defineProperty(window, "speechSynthesis", {
  configurable: true,
  value: { speaking: false, pending: false, speak: (u: { text: string }) => spoken.push(u.text), cancel: () => {}, getVoices: () => [] },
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
  for (let e = 200; e <= 345; e += 5) await missed.go(at(e, 0), 5, 90);
  assert.match(missed.card(), /B Street/);
  assert.doesNotMatch(missed.card(), /\d ft|C Street/);
  assert.doesNotMatch(missed.screen.text(), /Off the planned route/, "not sooner than before: off route needs 8 s of sure fixes");
  await missed.done();
  // From this ride's own first sentence: on a busy machine the ride before's last one can come in late.
  const own = spoken.slice(spoken.findIndex((s) => /B Street/.test(s)));
  assert.ok(own.length > 0 && !own.some((s) => /C Street/.test(s)), spoken.join(" | "));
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
