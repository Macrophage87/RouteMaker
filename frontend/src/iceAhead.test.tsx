// Riders' snow and ice reports said ahead in a ride (lib/iceAhead.ts), as the rider sees and hears them: a made-up ride
// fix by fix (testSupport/render.ts), the server's reports made up too.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { click, render } from "./testSupport/render.ts";

/** What the voice said, in order. Set before RideMode loads: its voice reads the page's speech once. */
const spoken: string[] = [];
/** Each sentence takes `ms`, as a phone's voice does (0: none is ever waited for). */
const voice = {
  ms: 0,
  speaking: false,
  pending: false,
  ends: undefined as ReturnType<typeof setTimeout> | undefined,
  speak(u: { text: string; onend?: () => void }) {
    spoken.push(u.text);
    voice.speaking = voice.ms > 0;
    voice.ends = setTimeout(() => {
      voice.speaking = false;
      u.onend?.();
    }, voice.ms);
  },
  cancel() {
    clearTimeout(voice.ends);
    voice.speaking = false;
  },
  getVoices: () => [],
};
Object.defineProperty(window, "speechSynthesis", { configurable: true, value: voice });
(globalThis as Record<string, unknown>).SpeechSynthesisUtterance = class {
  text: string;
  constructor(text: string) {
    this.text = text;
  }
};
const { RideMode } = await import("./RideMode.tsx");
const { startDials } = await import("./lib/dials.ts");
const { DEFAULT_PREFS } = await import("./lib/rideOutput.ts");
const { WINTER_MARKS_EVERY_MS } = await import("./lib/winterLevels.ts");
type Props = Parameters<typeof RideMode>[0];
type LonLat = [number, number];
type Report = { lon: number; lat: number; level: number; days_ago: number };

const M = 111_195;
const KX = M * Math.cos((38.9 * Math.PI) / 180);
const at = (east: number, north = 0): LonLat => [-77.05 + east / KX, 38.9 + north / M];
/** A report `east` metres along the line and `north` metres off it, its spot rounded as the server sends it. */
const report = (east: number, north = 0, level = 2): Report => ({ lon: Number(at(east, north)[0].toFixed(4)), lat: Number(at(east, north)[1].toFixed(4)), level, days_ago: 0 });

const stretch = (from: number, to: number, street: string, turn: unknown = null) => ({ kind: "stretch", from_m: from, to_m: to, street, tier: 2, facility: null, text: `${street}.`, turn });
const LEFT = { movement: "left", onto: "Second Street", severity: null };
/** Due east 2,000 m, then north 500 m by a left onto Second Street. */
const ROUTE = {
  geometry: { type: "LineString", coordinates: [...Array.from({ length: 41 }, (_, i) => at(i * 50)), ...Array.from({ length: 10 }, (_, i) => at(2000, (i + 1) * 50))] },
  distance_m: 2500,
  duration_s: 500,
  preset: "default",
  stress_spans: [],
  description: [stretch(0, 2000, "First Street"), stretch(2000, 2500, "Second Street", LEFT)],
  steps: [],
};

/** A ride on ROUTE whose server holds `reports` (null: no network), its GPS sent by `to`: 5 m/s, a fix every 15 m. */
async function riding(reports: Report[] | null, over: Partial<Props> = {}) {
  spoken.length = 0;
  const server = { reports };
  const asked: string[] = [];
  const real = { fetch: globalThis.fetch, now: Date.now, every: window.setInterval };
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    const path = String(url);
    if (/winter-reports\/near/.test(path)) return new Response(JSON.stringify({ level: null }));
    if (/winter-reports$/.test(path) && init?.method === "POST") {
      const { lon, lat, level } = JSON.parse(String(init.body)) as Report;
      server.reports = [...(server.reports ?? []), { lon: Number(lon.toFixed(4)), lat: Number(lat.toFixed(4)), level, days_ago: 0 }];
      return new Response("{}");
    }
    if (/winter-reports\?/.test(path)) {
      asked.push(path);
      if (!server.reports) throw new TypeError("Failed to fetch");
      return new Response(JSON.stringify({ reports: server.reports }));
    }
    return new Response("{}", { status: 404 });
  }) as typeof fetch;
  let now = real.now();
  Date.now = () => now;
  const timers: (() => void)[] = [];
  window.setInterval = ((fn: () => void, ms: number) => (ms === WINTER_MARKS_EVERY_MS ? timers.push(fn) : real.every.call(window, fn, ms))) as never;
  let send: ((p: unknown) => void) | null = null;
  const geo = { isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => ((send = ok), 1), clearWatch: () => {}, getCurrentPosition: () => {} } };
  const line = ROUTE.geometry.coordinates;
  const element = (more: Partial<Props> = {}) => (
    <RideMode
      route={ROUTE as unknown as Props["route"]}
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
      {...more}
    />
  );
  const screen = await render(element());
  const settle = () => act(async () => void (await new Promise((r) => setTimeout(r, 20))));
  await settle();
  const fix = (point: LonLat, heading = 90) =>
    act(async () => {
      now += 3000;
      send!({ coords: { longitude: point[0], latitude: point[1], accuracy: 5, speed: 5, heading }, timestamp: now });
      await new Promise((r) => setTimeout(r, 2));
    });
  return {
    screen,
    server,
    asked,
    settle,
    fix,
    /** East along the line, from and to these metres. */
    ride: async (from: number, to: number) => {
      for (let m = from; m <= to; m += 15) await fix(at(m));
    },
    /** The next regular asking. */
    later: async () => {
      await act(async () => timers.forEach((fn) => fn()));
      await settle();
    },
    ice: () => spoken.filter((s) => /snow|ice\b|impassable/i.test(s)),
    more: () => screen.container.querySelector(".cue-more")?.textContent ?? "",
    done: async () => {
      // The last turn's tone (lib/cueTone.ts) lets its words through.
      await act(async () => new Promise<void>((r) => setTimeout(r, 700)));
      globalThis.fetch = real.fetch;
      Date.now = real.now;
      window.setInterval = real.every;
      await screen.unmount();
    },
  };
}

/** Rides ROUTE from 600 m to `to` with these reports: what was said of ice. */
async function saidOf(reports: Report[] | null, to = 1200, over: Partial<Props> = {}) {
  const r = await riding(reports, over);
  try {
    await r.ride(600, to);
    return { ice: r.ice(), shown: ["cue-next", "ride-toast", "ride-notes"].map((part) => r.screen.container.querySelector(`.${part}`)?.textContent ?? "").join(" "), asked: r.asked };
  } finally {
    await r.done();
  }
}

test("a report on the route ahead is said once, 500 feet before, and shown under the turn, which keeps its place, until passed", async () => {
  const r = await riding([report(900)]);
  try {
    await r.ride(600, 735);
    assert.deepEqual(r.ice(), []);
    await r.ride(750, 780);
    assert.deepEqual(r.ice(), ["In 500 feet, snow or ice reported."]);
    assert.match(r.screen.container.querySelector(".cue-text")?.textContent ?? "", /Second St/);
    assert.match(r.more(), /^In \d+ ft, snow or ice reported\.$/);
    assert.match(r.screen.container.querySelector(".ride-toast")?.textContent ?? "", /^In \d+ ft \(\d+ m\), snow or ice reported\.$/);
    await r.ride(795, 1200);
    assert.equal(r.ice().length, 1);
    assert.equal(r.more(), "");
  } finally {
    await r.done();
  }
});

test("levels 4 and 5 say so: walk the bike, impassable; the other levels do not", async () => {
  assert.deepEqual((await saidOf([report(900, 0, 4)])).ice, ["In 500 feet, snow or ice reported. Walk the bike."]);
  assert.deepEqual((await saidOf([report(900, 0, 5)])).ice, ["In 500 feet, snow or ice reported. Impassable."]);
  assert.deepEqual((await saidOf([report(900, 0, 3)])).ice, ["In 500 feet, snow or ice reported."]);
});

test("the card's small line says what to do first; the voice and the note over the map keep the whole sentence", async () => {
  for (const [level, line, said] of [
    [4, /^Walk the bike in \d+ ft: snow or ice\.$/, "Walk the bike."],
    [5, /^Impassable in \d+ ft: snow or ice\.$/, "Impassable."],
  ] as const) {
    const r = await riding([report(900, 0, level)]);
    try {
      await r.ride(600, 780);
      assert.match(r.more(), line);
      assert.deepEqual(r.ice(), [`In 500 feet, snow or ice reported. ${said}`]);
      assert.ok(r.screen.container.querySelector(".ride-toast")?.textContent?.endsWith(`snow or ice reported. ${said}`));
    } finally {
      await r.done();
    }
  }
});

test("a report over 130 ft off the line, or behind the rider, is not said; one just off the line is", async () => {
  assert.deepEqual((await saidOf([report(900, 60)])).ice, []);
  assert.equal((await saidOf([report(900, 25)])).ice.length, 1);
  const r = await riding([report(300)]);
  try {
    await r.ride(400, 900);
    assert.deepEqual(r.ice(), []);
  } finally {
    await r.done();
  }
});

test("reports close together are one warning, by the worst of them; one farther on is its own", async () => {
  assert.deepEqual((await saidOf([report(900), report(930), report(960, 5, 4), report(1080)], 1500)).ice, ["In 500 feet, snow or ice reported. Walk the bike."]);
  assert.equal((await saidOf([report(700), report(1300)], 1500)).ice.length, 2);
});

test("no report, on a ride started with ice possible: nothing is said or shown of the cold", async () => {
  const { ice, shown, asked } = await saidOf([], 1200, { winter: true });
  assert.deepEqual(ice, []);
  assert.match(shown, /Second St/);
  assert.doesNotMatch(shown, /snow|ice\b|freezing|cold/i);
  assert.ok(asked.length > 0);
});

test("no network: silent; the answer once it comes is used, and kept when the next asking fails", async () => {
  const r = await riding(null);
  try {
    await r.ride(0, 300);
    assert.deepEqual(r.ice(), []);
    assert.doesNotMatch(r.screen.text(), /failed|error/i);
    r.server.reports = [report(900)];
    await r.later();
    r.server.reports = null;
    await r.later();
    await r.ride(315, 900);
    assert.equal(r.ice().length, 1);
  } finally {
    await r.done();
  }
});

test("a report made after the ride started is said; asked by the whole route's box, the same wherever the rider is", async () => {
  const r = await riding([]);
  try {
    await r.ride(0, 600);
    r.server.reports = [report(1200)];
    await r.later();
    await r.ride(615, 1200);
    assert.equal(r.ice().length, 1);
    assert.ok(r.asked.length >= 2);
    assert.equal(new Set(r.asked).size, 1);
    const box = new URL(r.asked[0], "http://x").searchParams;
    for (const side of ["west", "south", "east", "north"]) assert.match(box.get(side) ?? "", /^-?\d+\.\d\d0$/);
  } finally {
    await r.done();
  }
});

test("the rider's own report is not said back to them; another rider's farther on still is", async () => {
  const r = await riding([], { winter: true });
  try {
    await r.ride(0, 600);
    await click(r.screen.get("button", /Report snow or ice/));
    r.server.reports = [report(1200)];
    await click(r.screen.get("button", /Snow or ice, needs care/));
    await r.settle();
    assert.equal(r.server.reports.length, 2);
    // Back a little and on over the spot again.
    await r.fix(at(585));
    await r.ride(590, 1000);
    assert.deepEqual(r.ice().filter((s) => /^In /.test(s)).length, 0);
    await r.ride(1005, 1200);
    assert.deepEqual(r.ice().filter((s) => /^In /.test(s)), ["In 450 feet, snow or ice reported."]);
  } finally {
    await r.done();
  }
});

test("Arrivals only says none; the stoker's level says it, as a road hazard", async () => {
  assert.deepEqual((await saidOf([report(900)], 1200, { prefs: { ...DEFAULT_PREFS, chosen: true, verbosity: "quiet" } })).ice, []);
  assert.equal((await saidOf([report(900)], 1200, { prefs: { ...DEFAULT_PREFS, chosen: true, verbosity: "stoker" } })).ice.length, 1);
});

test("a re-route onto a new line does not say a spot again, and says one only the new line passes", async () => {
  const r = await riding([report(900), report(850, 400)]);
  try {
    await r.ride(0, 780);
    assert.equal(r.ice().length, 1);
    // The planner's new way: north a block at 800 m, east past the second report, still past the first on the way.
    const line = [at(795, 0), at(870, 0), at(900, 0), ...Array.from({ length: 12 }, (_, i) => at(900, (i + 1) * 50)), at(850, 600), at(850, 100)];
    const answer = { ...ROUTE, variant: "standard", climb_m: 0, descent_m: 0, stress_m: {}, attribution: [], stress_spans: [{ from_m: 0, to_m: 1255, tier: 2, facility: null }], geometry: { type: "LineString", coordinates: line }, distance_m: 1255, description: [stretch(0, 1255, "Third Street")], leg_ends: [line.length - 1] };
    const served = globalThis.fetch;
    globalThis.fetch = (async (url: string, init?: RequestInit) => (String(url) === "/api/route" ? new Response(JSON.stringify(answer), { headers: { "Content-Type": "application/json" } }) : served(url, init))) as typeof fetch;
    for (let n = 15; n <= 240 && !/New route found/.test(r.screen.text()); n += 15) await r.fix(at(795, -n), 180);
    await r.settle();
    for (const m of [795, 795]) await r.fix(at(m));
    assert.match(r.screen.text(), /Third Street|Third St/, "on the new route");
    for (const m of [795, 810, 825, 840, 855, 870, 885]) await r.fix(at(m));
    assert.equal(r.ice().length, 1, "the first spot is not said twice");
    for (let n = 0; n <= 600; n += 15) await r.fix(at(900, n), 0);
    for (let e = 900; e >= 850; e -= 15) await r.fix(at(e, 600), 270);
    for (let n = 600; n >= 400; n -= 15) await r.fix(at(850, n), 180);
    assert.equal(r.ice().length, 2);
  } finally {
    await r.done();
  }
});

test("beside a turn, the turn's words come at the same places as with no report, and the ice after them", async () => {
  /** The last 180 m to the turn at a phone's pace: each sentence with where the rider was. */
  const toTurn = async (reports: Report[]) => {
    const r = await riding(reports);
    try {
      await r.ride(1695, 1800);
      await act(async () => new Promise<void>((done) => setTimeout(done, 700)));
      spoken.length = 0;
      voice.ms = 100;
      const heard: { text: string; at: number }[] = [];
      for (let m = 1815; m <= 1995; m += 15) {
        await r.fix(at(m));
        assert.match(r.screen.container.querySelector(".cue-text")?.textContent ?? "", /Second St/);
        await act(async () => new Promise<void>((done) => setTimeout(done, 750)));
        for (const text of spoken.splice(0)) heard.push({ text, at: m });
      }
      return heard;
    } finally {
      voice.ms = 0;
      await r.done();
    }
  };
  const plain = await toTurn([]);
  const [lng, lat] = at(2000, 10);
  const iced = await toTurn([{ lon: Number(lng.toFixed(4)), lat: Number(lat.toFixed(4)), level: 2, days_ago: 0 }]);
  assert.ok(plain.some((s) => /^Left now onto Second Street/.test(s.text)), JSON.stringify(plain));
  const isIce = (s: { text: string }) => /snow or ice/.test(s.text);
  assert.deepEqual(iced.filter((s) => !isIce(s)), plain);
  assert.equal(iced.filter(isIce).length, 1);
  assert.ok(iced.findIndex(isIce) > 0, JSON.stringify(iced));
});
