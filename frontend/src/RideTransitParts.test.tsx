// The trains of a transit trip as Ride mode follows them, before the line and after it, ridden through the component: its
// position watch fed fixes on a made-up clock, what it says read from the polite region ("neither" output), no server.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act, type ComponentProps } from "react";
import { click, render } from "./testSupport/render.ts";
import { RideMode } from "./RideMode.tsx";
import type { RouteResponse, TransitDeparture, TransitStep } from "./lib/api.ts";
import { startDials } from "./lib/dials.ts";
import type { LonLat } from "./lib/geo.ts";
import { CUE_SHEET_CHECK_MS } from "./lib/navigate.ts";
import type { OnwardState } from "./lib/onward.ts";
import { METRO_EXITS } from "./lib/railData.ts";
import { readRidePrefs } from "./lib/rideOutput.ts";
import { rideLegOf } from "./lib/rideTrip.ts";
import { exitAt } from "./lib/stationExit.ts";

const KX = 111_195 * Math.cos((38.9 * Math.PI) / 180);
/** `east` and `north` metres from a point downtown. */
const at = (east: number, north = 0): LonLat => [-77.05 + east / KX, 38.9 + north / 111_195];
const between = (a: LonLat, b: LonLat, n: number): LonLat[] => Array.from({ length: n + 1 }, (_, i) => [a[0] + ((b[0] - a[0]) * i) / n, a[1] + ((b[1] - a[1]) * i) / n]);

const step = (mode: string, text: string, extra: Partial<TransitStep> = {}): TransitStep =>
  ({ mode, text, seconds: 60, wait_s: 0, to: null, lines: [], system: null, with_bike: false, route_line: false, coordinates: [], turns: [], ...extra }) as unknown as TransitStep;
const train = (line: string, toward: string, names: string[], from: LonLat, to: LonLat, text: string, extra: Partial<TransitStep> = {}) =>
  step("metro", text, {
    lines: [line],
    system: "Metro",
    toward,
    to: names[names.length - 1],
    seconds: 240,
    wait_s: 120,
    every_min: 6,
    coordinates: between(from, to, names.length - 1),
    stops: between(from, to, names.length - 1).map((point, i) => ({ name: names[i], point, after_s: i * 120 })),
    ...extra,
  } as Partial<TransitStep>);

/** A trip whose line runs from `from` to `to`, with these steps. */
function tripRoute(mode: "bike-transit" | "bikeshare-transit", from: LonLat, to: LonLat, steps: TransitStep[], departure: TransitDeparture | null = null): RouteResponse {
  const metres = Math.hypot((to[0] - from[0]) * KX, (to[1] - from[1]) * 111_195);
  return {
    preset: mode,
    variant: "standard",
    geometry: { type: "LineString", coordinates: between(from, to, 10) },
    distance_m: metres,
    duration_s: metres / 4,
    climb_m: 0,
    descent_m: 0,
    stress_m: {},
    attribution: [],
    leg_ends: [10],
    description: [{ kind: "stretch", from_m: 0, to_m: metres, from_mi: 0, to_mi: metres / 1609.344, street: "A Street", tier: 1, facility: null, turn: null, text: "A Street" }],
    stress_spans: [{ from_m: 0, to_m: metres, tier: 1, facility: null }],
    steps: [],
    transit: { mode, key: "k", options: [], steps, departure, credits: [], notes: [], direct: false },
  } as unknown as RouteResponse;
}

async function rideTrip(route: RouteResponse, points: LonLat[], resumedPast: OnwardState | null = null, more: Partial<ComponentProps<typeof RideMode>> = {}) {
  const real = { fetch: globalThis.fetch, now: Date.now };
  const asked: string[] = [];
  globalThis.fetch = (async (url: string) => {
    asked.push(String(url));
    return new Response("{}", { status: 503 });
  }) as typeof fetch;
  let clock = Date.parse("2026-12-24T17:15:00Z");
  Date.now = () => clock;
  let send: ((position: unknown) => void) | null = null;
  const geo = { isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => ((send = ok), 1), clearWatch: () => {}, getCurrentPosition: () => {} } };
  const leg = rideLegOf(route, points, false);
  const screen = await render(
    <RideMode
      route={route}
      points={leg.points}
      loop={false}
      preset={leg.preset}
      dials={startDials("default")}
      trip={leg.trip}
      prefs={{ ...readRidePrefs(null), output: "neither" }}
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
      resumedPast={resumedPast}
      {...more}
    />,
  );
  const said: string[] = [];
  const hear = () => {
    const text = screen.all("status").map((s) => s.textContent?.trim()).filter(Boolean).join(" ");
    if (text && text !== said[said.length - 1]) said.push(text);
  };
  /** A fix `seconds` after the last. */
  const fix = async (point: LonLat, seconds = 10, accuracy = 8, speed: number | null = 3) => {
    clock += seconds * 1000;
    await act(async () => {
      send?.({ coords: { longitude: point[0], latitude: point[1], accuracy, heading: null, speed }, timestamp: clock });
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    hear();
  };
  /** `seconds` with no fix: the ride's own clock (each 5 s) looks once more. */
  const wait = async (seconds: number) => {
    clock += seconds * 1000;
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, CUE_SHEET_CHECK_MS + 100));
    });
    hear();
  };
  const card = () => screen.container.querySelector(".cue-card")?.textContent ?? "";
  const done = () => {
    globalThis.fetch = real.fetch;
    Date.now = real.now;
  };
  return { screen, fix, wait, card, said, asked, done, now: () => clock };
}

const times = (said: string[], words: RegExp) => said.filter((s) => words.test(s)).length;

const RED = "Change to the Red Line toward Shady Grove (every 6 min, scheduled; about 2 min wait); ride 4 min to Dupont Circle.";
/** A ride to a station, the Orange Line, a change to the Red Line, and the walk on. */
const CHANGE = tripRoute("bike-transit", at(0), at(400), [
  step("ride", "Ride 2 min to Eastern Market.", { route_line: true }),
  train("Orange Line", "Vienna", ["Eastern Market", "Capitol South", "Metro Center"], at(400), at(4400), "Board the Orange Line toward Vienna; ride 4 min to Metro Center."),
  train("Red Line", "Shady Grove", ["Metro Center", "Farragut North", "Dupont Circle"], at(4400), at(4400, 4000), RED),
  step("walk", "Walk 5 min to your destination.", { coordinates: [at(4400, 4000), at(4400, 4400)], seconds: 300 }),
]);

test("after a change of train, the card is the second train's, its boarding said once and its next train asked for", async () => {
  const r = await rideTrip(CHANGE, [at(0), at(4400, 4400)]);
  try {
    for (const m of [0, 100, 200, 300, 400]) await r.fix(at(m));
    assert.match(r.card(), /Orange/);
    assert.match(r.card(), /Get off\s*Metro Center/);
    assert.ok(r.asked.some((url) => /next-vehicle\?.*line=Orange/.test(url)));
    for (const m of [1200, 2400, 3400, 4350]) await r.fix(at(m), 60);
    // On the platform, waiting for the Red Line.
    for (let i = 0; i < 3; i += 1) await r.fix(at(4400));
    assert.match(r.card(), /Red/);
    assert.match(r.card(), /Get off\s*Dupont Circle/);
    assert.doesNotMatch(r.card(), /Orange/);
    assert.equal(times(r.said, /Get off here: Metro Center\. Red Line toward Shady Grove\. Get off at Dupont Circle\.$/), 1, r.said.join("\n"));
    assert.equal(times(r.said, /Get off here: Metro Center\./), 1);
    assert.ok(r.asked.some((url) => /next-vehicle\?.*line=Red/.test(url)));
  } finally {
    r.done();
  }
});

test("Start pressed at the station, or another entrance taken from off the route: the train's card, never off route", async () => {
  for (const fixes of [[at(400)], [at(0), at(150), at(300, 60), at(330, 60), at(360, 60), at(398, 22)]]) {
    const r = await rideTrip(CHANGE, [at(0), at(4400, 4400)]);
    try {
      for (const p of fixes) await r.fix(p, 30);
      assert.match(r.card(), /Get off\s*Metro Center/);
    } finally {
      await r.screen.unmount();
      r.done();
    }
  }
});

test("your own bike left at the station: told to lock it there and walk in, no bike to ride after", async () => {
  const parked = tripRoute("bike-transit", at(0), at(400), [
    step("bike", "Ride to Paoli.", { to: "Paoli", route_line: true, coordinates: [at(0), at(400)] }),
    step("enter", "Park your bike and go in: about 4 min.", { to: "the platform", parks_bike: true, seconds: 240 }),
    train("Red", "Shady Grove", ["Paoli", "Dupont Circle", "Van Ness"], at(400), at(4400), RED),
    step("walk", "Walk 200 m to your destination.", { to: "your destination", coordinates: [at(4400), at(4600)] }),
  ]);
  const r = await rideTrip(parked, [at(0), at(4600)]);
  try {
    for (const m of [0, 150, 300, 392, 398]) await r.fix(at(m), 30);
    assert.match(r.card(), /Lock your bike at Paoli, then walk in\./);
    assert.doesNotMatch(r.screen.text(), /Park your bike/);
  } finally {
    await r.screen.unmount();
    r.done();
  }
});

test("your own bike left at the station of a train before a share bike's ride: said there, and on its card", async () => {
  const [, , , take, ...rest] = BEFORE.transit!.steps;
  const parked = tripRoute("bike-transit", at(5000, 300), at(1000, 300), [
    step("ride", "Ride 2 min to Columbia Heights.", { to: "Columbia Heights", coordinates: [at(0, -400), at(0, 100)] }),
    step("enter", "Park your bike and go in: about 4 min.", { parks_bike: true, seconds: 240 }),
    BEFORE.transit!.steps.find((s) => s.mode === "metro")!,
    take,
    ...rest,
  ]);
  const r = await rideTrip(parked, [at(0, -400), at(1000, 300)]);
  try {
    for (const m of [-400, -200, 0, 95, 100]) await r.fix(at(0, m), 30);
    assert.match(r.card(), /Lock your bike at Columbia Heights, then walk in\./);
  } finally {
    await r.screen.unmount();
    r.done();
  }
});

test("GPS gone 330 ft from the station: the train's card once there was time to walk in, not in an underpass on the way", async () => {
  const r = await rideTrip(CHANGE, [at(0), at(4400, 4400)]);
  try {
    for (const m of [0, 100, 200, 300]) await r.fix(at(m), 30);
    await r.wait(70);
    assert.match(r.card(), /To the end/);
    assert.doesNotMatch(r.card(), /Get off/);
    // Out of the underpass, and in it again: counted from the last good fix.
    await r.fix(at(310), 2);
    await r.wait(70);
    assert.doesNotMatch(r.card(), /Get off/);
    await r.wait(70);
    assert.match(r.card(), /Get off\s*Metro Center/);
  } finally {
    r.done();
  }
});

test("GPS gone near the station: a rider last seen standing (a coffee) has not gone in; one walking the bike in has", async () => {
  for (const [speed, goneIn] of [[0, false], [1.3, true], [null, true]] as const) {
    const r = await rideTrip(CHANGE, [at(0), at(4400, 4400)]);
    try {
      for (const m of [0, 100, 200, 300]) await r.fix(at(m), 30);
      // `null`: at the way in, a last fix with no speed.
      for (let i = 0; i <= 6; i += 1) await r.fix(at(300 + 5 * i * (speed ?? 1.3)), 5, 8, speed);
      await r.wait(140);
      await r.wait(140);
      assert.equal(/Get off\s*Metro Center/.test(r.card()), goneIn, `${speed} m/s`);
    } finally {
      await r.screen.unmount();
      r.done();
    }
  }
});

test("Not near the start? left unanswered at the station's door, then in: the train is followed and the question gone", async () => {
  const r = await rideTrip(CHANGE, [at(0), at(4400, 4400)], null, { startFirst: true });
  try {
    for (let i = 0; i < 5; i += 1) await r.fix(at(400, 45));
    assert.ok(r.screen.all("button", /Go to the start/).length > 0);
    for (let i = 0; i < 3; i += 1) await r.wait(70);
    assert.match(r.card(), /Get off\s*Metro Center/);
    assert.equal(r.screen.all("button", /Go to the start/).length, 0);
  } finally {
    r.done();
  }
});

test("GPS gone after standing near the station: soon at the door (an elevator wait), and in the end farther out too", async () => {
  for (const [short, waits] of [[30, 2], [100, 4]] as const) {
    const r = await rideTrip(CHANGE, [at(0), at(4400, 4400)]);
    try {
      for (const m of [0, 100, 200, 300]) await r.fix(at(m), 30);
      for (let i = 0; i <= 6; i += 1) await r.fix(at(400 - short), 5, 8, 0);
      for (let i = 0; i < waits - 1; i += 1) await r.wait(short === 30 ? 60 : 130);
      assert.doesNotMatch(r.card(), /Get off/, `${short} m short, too soon`);
      await r.wait(130);
      assert.match(r.card(), /Get off\s*Metro Center/, `${short} m short`);
    } finally {
      await r.screen.unmount();
      r.done();
    }
  }
});

test("a trip that walks to a dock or stop first is never asked Not near the start?", async () => {
  const r = await rideTrip(ACROSS, [at(0), at(2400)], null, { startFirst: true });
  try {
    for (let i = 0; i < 3; i += 1) await r.fix(at(0, 900));
    assert.equal(r.screen.all("button", /Go to the start/).length, 0);
  } finally {
    r.done();
  }
});

/** A walk to a bus stop across a road, its near curb 15 m short of the stop. */
const ACROSS = tripRoute("bikeshare-transit", at(0), at(400), [
  step("walk", "Walk 5 min to the stop at 16th St.", { route_line: true, turns: [{ movement: "cross", street: "16th Street", control: "signal", busy: false, slip: false, point: at(385) }] as never }),
  train("D80", "Friendship Heights", ["16th St", "18th St", "31st St"], at(400), at(2400), "Board bus D80 toward Friendship Heights; ride 4 min to 31st St.", { mode: "bus", system: "Metrobus" } as never),
]);

test("a trip that walks to its bus first, started where the rider may be on it: only that is asked, On the bus or No", async () => {
  for (const answer of ["I'm on the bus", "No", "Escape"]) {
    const r = await rideTrip(ACROSS, [at(0), at(2400)], null, { startFirst: true });
    try {
      await r.fix(at(1100), 1, 8, 9);
      const buttons = r.screen.all("button", /^(Go to the start|Join from here|I'm on the bus|No)$/);
      assert.deepEqual(buttons.map((b) => b.textContent), ["I'm on the bus", "No"]);
      assert.equal(document.activeElement, buttons[0]);
      const dialog = buttons[0].closest("dialog")!;
      assert.equal(dialog.querySelector("h2")?.textContent, "Are you on the bus?");
      assert.equal(times(r.said, /^Are you on the bus\?$/), 1, r.said.join(" | "));
      assert.equal(times(r.said, /Not near the start/), 0);
      if (answer === "Escape") await act(async () => void dialog.dispatchEvent(new Event("cancel", { cancelable: true })));
      else await click(r.screen.button(answer));
      assert.equal(r.screen.all("button", /^(I'm on the bus|No)$/).length, 0);
      await r.fix(at(1150), 5, 8, 9);
      assert.equal(/Get off/.test(r.card()), answer === "I'm on the bus", `${answer}: ${r.card()}`);
    } finally {
      await r.screen.unmount();
      r.done();
    }
  }
});

test("a bus stop across the road: the bus's card once over it, not from the near curb or with GPS gone", async () => {
  const r = await rideTrip(ACROSS, [at(0), at(2400)]);
  try {
    for (let m = 0; m <= 380; m += 20) await r.fix(at(m), 14);
    for (let i = 0; i < 3; i += 1) await r.fix(at(384), 10);
    assert.doesNotMatch(r.card(), /Get off/);
    await r.wait(100);
    assert.doesNotMatch(r.card(), /Get off/);
    await r.fix(at(398), 5);
    assert.match(r.card(), /D80/);
    assert.match(r.card(), /Get off\s*31st St/);
  } finally {
    r.done();
  }
});

const DEPARTURE = { step: 1, system: "Metro", vehicle: "the Green Line", board_at: "Columbia Heights", departs: "12:18 pm", departs_at: "2026-12-24T12:18:00-05:00", arrive_at: "2026-12-24T12:16:00-05:00", next: "12:34 pm", next_at: "2026-12-24T12:34:00-05:00", spare_s: 120, close: true, planned_at: "2026-12-24T12:15:00-05:00", point: at(0, 100), label: "", source: "scheduled" } as unknown as TransitDeparture;
/** A walk to a station, the Green Line, a walk to a dock, and the line: the share bike's ride. */
const BEFORE = tripRoute(
  "bikeshare-transit",
  at(4000, 300),
  at(5500, 300),
  [
    step("walk", "Walk 2 min to Columbia Heights.", { to: "Columbia Heights", coordinates: [at(0, -100), at(0, 0), at(0, 100)], turns: [{ movement: "cross", street: "14th Street", control: "signal", busy: false, slip: false, point: at(0, 0) }] as never, seconds: 150 }),
    train("Green Line", "Branch Ave", ["Columbia Heights", "U Street", "Archives"], at(0, 100), at(4000, 100), "Board the Green Line toward Branch Ave at 12:18 pm scheduled from Columbia Heights: you arrive 12:16 pm, 2 min spare; next train after that: 12:34 pm scheduled. Ride 4 min to Archives.", { departs: "12:18 pm", every_min: null } as never),
    step("exit", "About 2 min out of the station."),
    step("take", "Walk 3 min to the bikeshare dock at 7th & F St NW and take a classic bike.", { to: "7th & F St NW", coordinates: [at(4000, 100), at(4000, 300)], seconds: 180 }),
    step("bikeshare", "Ride the bikeshare bike 6 min and dock it at 4th St.", { to: "4th St", route_line: true }),
  ],
  DEPARTURE,
);
const ENDS = [at(0, -100), at(5500, 300)];

test("a train before the line is followed: its walk's turns, boarding card, stops and way off, then the bike to take at the dock", async () => {
  const r = await rideTrip(BEFORE, ENDS);
  try {
    for (let m = -100; m < 60; m += 20) await r.fix(at(0, m));
    assert.match(r.card(), /Green/);
    // The walk first, then which train and when; the rest of it at the station.
    assert.match(r.card(), /Walk \d min to .*Green.*Next train/);
    assert.doesNotMatch(r.card(), /Get off/);
    await r.fix(at(0, 100));
    assert.match(r.card(), /Get off\s*Archives/);
    await r.fix(at(0, 100));
    // On the train, only rough fixes: the stops are followed and no GPS note is given.
    for (const m of [600, 1200, 1700, 2000]) await r.fix(at(m, 100), 30, 120);
    assert.match(r.card(), /Get off at Archives/);
    assert.match(r.card(), /1 stop left/);
    for (const m of [2600, 3200, 3900]) await r.fix(at(m, 100), 30, 120);
    await r.fix(at(4000, 100), 30, 120);
    assert.match(r.card(), /Walk 3 min to the bikeshare dock at 7th & F St NW and take a classic bike\./);
    const looks = () => r.asked.filter((url) => url.startsWith("/api/bikeshare/docks")).length;
    assert.equal(looks(), 0, "no look at the dock from the train");
    for (const m of [120, 160, 200]) await r.fix(at(4000, m));
    assert.ok(looks() >= 1, "its bikes looked at on the walk off the train");
    for (const m of [280, 300]) await r.fix(at(4000, m));
    const all = r.said.join("\n");
    assert.equal(times(r.said, /^Green Line toward Branch Ave\. Get off at Archives\. Departs 12:18\sPM scheduled\.$/), 1, all);
    assert.equal(times(r.said, /Next stop: Archives\. Get off there\./), 1, all);
    assert.equal(times(r.said, /Get off here: Archives\./), 1, all);
    assert.equal(times(r.said, /At 7th & F St NW\. Take a classic bike\./), 1, all);
    assert.doesNotMatch(all, /GPS|spare|You have arrived/);
    // On the bike, the line's own card.
    for (const m of [4030, 4100, 4200]) await r.fix(at(m, 300));
    assert.doesNotMatch(r.card(), /Archives|Take|classic bike/);
    assert.match(r.card(), /To 4th St/);
  } finally {
    r.done();
  }
});

test("off the train and at the dock, a few steps about for a bike: no Reroute and no new route, by the station or out of its circle", async () => {
  const r = await rideTrip(BEFORE, ENDS);
  try {
    for (const m of [-100, 0, 100]) await r.fix(at(0, m));
    for (const m of [1200, 2000, 3200, 4000]) await r.fix(at(m, 100), 60, 120);
    for (const m of [160, 240, 300]) await r.fix(at(4000, m), 30);
    assert.match(r.said.join("\n"), /At 7th & F St NW\. Take a classic bike\./);
    // The dock is 200 m from the station; the last of these are over 250 m from it, and 60 m off the line.
    for (const m of [310, 320, 330, 340, 345, 350, 355, 360, 362, 364]) {
      await r.fix(at(4000, m));
      assert.equal(r.screen.all("button", /^Reroute/).length, 0, `${m - 300} m off the line`);
    }
    assert.ok(!r.asked.includes("/api/route"), "no new route from the dock");
    assert.doesNotMatch(r.said.join("\n"), /Off the planned route|New route/);
  } finally {
    r.done();
  }
});

/** BEFORE with its dock and line beside the track: the last station seen only from its far exit. */
const BESIDE = tripRoute("bikeshare-transit", at(3600, 300), at(1000, 300), [
  ...BEFORE.transit!.steps.slice(0, 3),
  step("take", "Walk 3 min to the bikeshare dock at 7th & F St NW and take a classic bike.", { to: "7th & F St NW", coordinates: [at(4000, 100), at(3600, 300)], seconds: 180 }),
  step("bikeshare", "Ride the bikeshare bike 10 min and dock it at 4th St.", { to: "4th St", route_line: true }),
]);

for (const { how, fixes } of [
  { how: "waiting at the dock", fixes: Array.from({ length: 4 }, () => 3600) },
  { how: "riding the line from another dock", fixes: Array.from({ length: 30 }, (_, i) => 3400 - 40 * i) },
]) {
  test(`off the train with its last stop never seen, ${how}: the bike's ride takes over, though the track is near`, async () => {
    const r = await rideTrip(BESIDE, [at(0, -100), at(1000, 300)]);
    try {
      for (const m of [-100, 0, 100]) await r.fix(at(0, m));
      for (const m of [900, 1900, 2000, 3000]) await r.fix(at(m, 100), 40);
      assert.match(r.card(), /Archives/);
      for (const m of fixes) await r.fix(at(m, 300));
      assert.match(r.card(), /To 4th St|Take a bike/);
      assert.doesNotMatch(r.card(), /Archives/);
    } finally {
      r.done();
    }
  });
}

test("a train passing over the line and the dock does not start the bike's ride", async () => {
  const r = await rideTrip(BESIDE, [at(0, -100), at(1000, 300)]);
  try {
    for (const m of [-100, 0, 100]) await r.fix(at(0, m));
    for (let m = 400; m <= 3600; m += 120) await r.fix(at(m, 280), 10);
    assert.doesNotMatch(r.said.join("\n"), /Take a classic bike/);
    assert.match(r.card(), /Archives/);
  } finally {
    r.done();
  }
});

test("Ride started at the station: the boarding is said, not the walk to it", async () => {
  const r = await rideTrip(BEFORE, ENDS);
  try {
    for (let i = 0; i < 3; i += 1) await r.fix(at(0, 100));
    const all = r.said.join("\n");
    assert.match(all, /^Green Line toward Branch Ave\. Get off at Archives\./m);
    assert.doesNotMatch(all, /Walk 2 min to Columbia Heights/);
  } finally {
    r.done();
  }
});

test("the walk to a train before the line keeps its last turn, though the station is near", async () => {
  const r = await rideTrip(BEFORE, ENDS);
  try {
    await r.fix(at(0, -100));
    await r.fix(at(0, -40));
    assert.match(r.card(), /Cross 14th Street at the signal/);
    assert.match(r.card(), /Walk 2 min to Columbia Heights\./);
  } finally {
    r.done();
  }
});

test("a trip resumed on the train before the line carries on there, not past the line", async () => {
  const now = Date.parse("2026-12-24T17:15:00Z");
  const r = await rideTrip(BEFORE, ENDS, { index: 1, since: now - 300_000, walk: null, board: { since: now - 300_000, boardedAt: now - 60_000, at: 0, fixAt: now, saidNext: false, saidOff: false, done: false }, before: true });
  try {
    await r.fix(at(1000, 100));
    assert.match(r.card(), /Green Line toward Branch Ave/);
    assert.doesNotMatch(r.said.join("\n"), /Walk 2 min/);
  } finally {
    r.done();
  }
});

/** A ride that takes longer than the plan's spare time, then a train that leaves at 12:24. */
const TIMED = { ...DEPARTURE, step: 1, system: "MARC", departs: "12:24 pm", departs_at: "2026-12-24T12:24:00-05:00", next_at: "2026-12-24T13:25:00-05:00", next: "1:25 pm", spare_s: 240 } as TransitDeparture;
const MARC = tripRoute(
  "bike-transit",
  at(0),
  at(1000),
  [
    step("ride", "Ride 5 min to Union Station.", { route_line: true }),
    train("MARC Penn Line", "Perryville", ["Union Station", "New Carrollton", "Penn"], at(1000), at(9000), "Board the MARC Penn Line toward Perryville at 12:24 pm scheduled from Union Station; ride 45 min to Penn.", { system: "MARC", mode: "rail", departs: "12:24 pm", every_min: null } as never),
  ],
  TIMED,
);

test("at the station on time, no missed train and nothing being planned; two minutes past it, that it may have left", async () => {
  const r = await rideTrip(MARC, [at(0), at(9000)]);
  try {
    // 5 minutes' ride, longer than the 4 minutes to spare: on time all the same, 4 minutes early.
    for (let m = 0; m <= 1000; m += 100) await r.fix(at(m), 30);
    await r.fix(at(1000), 10);
    assert.match(r.card(), /Next train\s*4 min/);
    assert.doesNotMatch(r.card() + r.said.join("\n"), /miss|Planning|Cutting it close|left/);
    while (r.now() < Date.parse("2026-12-24T17:26:05Z")) {
      await r.fix(at(1000), 20);
      await act(() => new Promise((resolve) => setTimeout(resolve, 60)));
    }
    await act(() => new Promise((resolve) => setTimeout(resolve, 1100)));
    await r.fix(at(1000), 1);
    // Never the next train any more: the one after it is.
    assert.match(r.card(), /May have left\s*12:24\sPM\s*Next train\s*(59 min|1:25\sPM)/);
    assert.ok(r.said.some((line) => /The MARC 12:24\sPM scheduled may have left\./.test(line)), r.said.join("\n"));
    assert.doesNotMatch(r.card() + r.said.join("\n"), /You may miss|Planning/);
  } finally {
    r.done();
  }
});

test("a trip resumed past its line starts there: on the train it was on, not on the line", async () => {
  const now = Date.parse("2026-12-24T17:15:00Z");
  const r = await rideTrip(CHANGE, [at(0), at(4400, 4400)], { index: 0, since: now - 300_000, walk: null, board: { since: now - 300_000, boardedAt: now - 60_000, at: 0, fixAt: now, saidNext: false, saidOff: false, done: false } });
  try {
    assert.match(r.card(), /Orange Line toward Vienna/);
    assert.match(r.card(), /Get off at Metro Center/);
  } finally {
    r.done();
  }
});

test("Start the next leg waits for the whole trip: not on the walk or train before the line, nor on the train after it", async () => {
  const next = { onNextLeg: async () => null };
  const before = await rideTrip(BEFORE, ENDS, null, next);
  try {
    await before.fix(at(0, -100));
    assert.equal(before.screen.all("button", "Start the next leg").length, 0);
  } finally {
    before.done();
  }
  const r = await rideTrip(CHANGE, [at(0), at(4400, 4400)], null, next);
  try {
    for (const m of [0, 200, 400, 2400, 4350]) await r.fix(at(m), 60);
    assert.equal(r.screen.all("button", "Start the next leg").length, 0);
    for (const m of [2000, 4000, 4100, 4200, 4300, 4400]) await r.fix(at(4400, m), 60);
    assert.equal(r.screen.all("button", "Start the next leg").length, 1);
  } finally {
    r.done();
  }
});

test("a ride still to come after the train and a walk: the walk's end is not said to be the arrival", async () => {
  const steps = [...CHANGE.transit!.steps.slice(0, 2), step("walk", "Walk 3 min to the dock.", { coordinates: [at(4400), at(4400, 300)], seconds: 180 }), step("ride", "Ride 5 min to your destination.", { coordinates: [at(4400, 300), at(4400, 2000)] })];
  const r = await rideTrip(tripRoute("bike-transit", at(0), at(400), steps), [at(0), at(4400, 2000)], null, { onRideRest: async () => null });
  try {
    for (const m of [0, 200, 400, 2400, 4350]) await r.fix(at(m), 60);
    for (const m of [0, 100, 200, 300]) await r.fix(at(4400, m), 30);
    assert.equal(times(r.said, /Get off here: Metro Center\./), 1);
    assert.doesNotMatch(r.said.join("\n"), /You have arrived/);
  } finally {
    r.done();
  }
});

test("off a train, the way out of the station is said once, and shown till the walk is under way", async () => {
  const far = (p: LonLat) => Math.hypot((p[0] - at(4400)[0]) * KX, (p[1] - at(4400)[1]) * 111_195);
  const out = METRO_EXITS.map((e) => e.point).filter((p) => exitAt(METRO_EXITS, p) !== null).sort((a, b) => far(a) - far(b))[0];
  const words = exitAt(METRO_EXITS, out)!;
  const north = (m: number): LonLat => [out[0], out[1] + m / 111_195];
  const steps = [CHANGE.transit!.steps[0], train("Orange Line", "Vienna", ["Eastern Market", "Capitol South", "Metro Center"], at(400), out, "Board the Orange Line toward Vienna; ride 4 min to Metro Center."), step("walk", "Walk 5 min to your destination.", { coordinates: [out, north(400)], seconds: 300 })];
  const r = await rideTrip(tripRoute("bike-transit", at(0), at(400), steps), [at(0), north(400)]);
  try {
    for (const m of [0, 200, 400]) await r.fix(at(m), 60);
    for (const point of between(at(400), out, 4).slice(1)) await r.fix(point, 60);
    assert.ok(r.card().includes(words), r.card());
    for (const m of [40, 80, 120, 160, 200]) await r.fix(north(m), 30);
    assert.ok(!r.card().includes(words), r.card());
    assert.equal(r.said.filter((line) => line.includes(words)).length, 1, r.said.join("\n"));
  } finally {
    r.done();
  }
});

/** A walk to a station, the Red Line and a last walk with one turn; no exit is known there. */
const WALKED = {
  ...tripRoute("bike-transit", at(0), at(400), [
    step("walk", "Walk 5 min to Eastern Market.", { to: "Eastern Market", route_line: true }),
    train("Red Line", "Shady Grove", ["Eastern Market", "Capitol South", "Metro Center"], at(400), at(4400), "Board the Red Line."),
    step("walk", "Walk 5 min to your destination.", { coordinates: [at(4400), at(4400, 100), at(4400, 400)], turns: [{ movement: "cross", street: "G Street", control: "signal", busy: false, slip: false, point: at(4400, 100) }] as never, seconds: 300 }),
  ]),
  preset: "walk-transit",
} as RouteResponse;
WALKED.transit!.mode = "walk-transit" as never;

test("the card names the station walked or ridden to; there, the train and the stop to get off, not the station they are in", async () => {
  for (const [route, words] of [[WALKED, /Walk to Eastern Market/], [tripRoute("bike-transit", at(0), at(400), [step("ride", "Ride 2 min to Eastern Market.", { to: "Eastern Market", route_line: true }), ...CHANGE.transit!.steps.slice(1)]), /Ride to Eastern Market/]] as const) {
    const r = await rideTrip(route, [at(0), at(4400, 400)]);
    try {
      for (const m of [0, 100, 200]) await r.fix(at(m));
      assert.match(r.card(), words);
      assert.doesNotMatch(r.card(), /The end of the route/);
      for (const m of [300, 400]) await r.fix(at(m));
      assert.match(r.card(), /Get off\s*Metro Center/);
      assert.doesNotMatch(r.card(), /Eastern Market/);
    } finally {
      r.done();
    }
  }
});

test("the walk after a train is never a blank card, and at a stop in the middle the next leg is the next step, not Done", async () => {
  const r = await rideTrip(WALKED, [at(0), at(4400, 400)], null, { onNextLeg: async () => null });
  try {
    for (const m of [0, 200, 400, 2400, 4350]) await r.fix(at(m), 60);
    assert.match(r.card(), /Walk 0\.2 mi \(0\.4 km\) to the finish\.|Cross G Street/);
    for (const m of [60, 130, 200]) await r.fix(at(4400, m), 30);
    assert.match(r.card(), /Walk 0\.1 mi \(0\.2 km\) to the finish\./);
    for (const m of [300, 390]) await r.fix(at(4400, m), 30);
    const all = r.said.join("\n");
    assert.equal(times(r.said, /You have reached your stop\. Press Start the next leg when you are ready\./), 1, all);
    assert.doesNotMatch(all, /You have arrived/);
    assert.equal(r.screen.all("button", "Start the next leg").length, 1);
    assert.equal(r.screen.all("button", /^Done/).length, 0);
  } finally {
    r.done();
  }
});

test("a ride kept to the drop-off dock chosen before ends at that dock, by name", async () => {
  const more = { trip: { approach: null, finish: null, departure: null, rest: null, docked: "14th & V St NW" } as never };
  const r = await rideTrip(CHANGE, [at(0), at(400)], null, more);
  try {
    for (const m of [0, 100, 200, 300, 350, 385]) await r.fix(at(m), 15);
    assert.match(r.said.join("\n") + r.card(), /Dock at 14th & V St NW/);
    assert.doesNotMatch(r.said.join("\n") + r.card(), /end of the route/);
  } finally {
    r.done();
  }
});

test("with no stop to come, the last walk's end is Done", async () => {
  const r = await rideTrip(WALKED, [at(0), at(4400, 400)]);
  try {
    for (const m of [0, 200, 400, 2400, 4350]) await r.fix(at(m), 60);
    assert.equal(r.screen.all("button", /^Done/).length, 0);
    for (const m of [60, 130, 200, 300, 390]) await r.fix(at(4400, m), 30);
    assert.match(r.said.join("\n"), /You have arrived/);
    assert.equal(r.screen.all("button", /^Done/).length, 1);
  } finally {
    r.done();
  }
});

test("off the train with your own bike, the way out of the station is said and shown: the plan's words and the elevator's street", async () => {
  const out = METRO_EXITS.map((e) => e.point).find((p) => exitAt(METRO_EXITS, p) !== null)!;
  const words = `About 4 min out of the station by the elevator. ${exitAt(METRO_EXITS, out)}`;
  const steps = [...CHANGE.transit!.steps.slice(0, 2), step("exit", "About 4 min out of the station by the elevator."), step("ride", "Ride 5 min to your destination.", { coordinates: [out, at(4400, 2000)] })];
  const r = await rideTrip(tripRoute("bike-transit", at(0), at(400), steps), [at(0), at(4400, 2000)], null, { onRideRest: () => new Promise<string | null>(() => {}) });
  try {
    // Below ground, rough fixes: the ride waits for the street.
    for (const m of [0, 200, 400]) await r.fix(at(m), 60);
    for (const m of [2400, 4300, 4400, 4400]) await r.fix(at(m), 60, 120);
    assert.ok(r.card().includes(words), r.card());
    assert.equal(r.said.filter((s) => s.includes(words)).length, 1, r.said.join("\n"));
  } finally {
    r.done();
  }
});

test("a missed stop is said once and stays the card's first line till the rider is back at it, and no route is asked for", async () => {
  const r = await rideTrip(WALKED, [at(0), at(4400, 400)]);
  try {
    for (const m of [0, 200, 400, 2400, 4350]) await r.fix(at(m), 60);
    const first = () => r.screen.container.querySelector(".ride-get-off")?.textContent?.trim() ?? "";
    for (let m = 4600; m <= 6000; m += 200) await r.fix(at(m), 10);
    const missed = "You may have passed Metro Center. Get off and go back, or plan again.";
    assert.equal(times(r.said, new RegExp(missed)), 1, r.said.join("\n"));
    for (let i = 0; i < 12; i += 1) await r.fix(at(6000), 10);
    assert.equal(first(), missed);
    assert.doesNotMatch(r.card(), /Cross G Street/, "the walk from the stop is not theirs yet");
    // On the way back, till near the stop: the way out of it again.
    for (let m = 5800; m >= 5000; m -= 200) await r.fix(at(m), 10);
    assert.equal(first(), missed);
    for (let m = 4700; m >= 4400; m -= 100) await r.fix(at(m), 10);
    assert.equal(first(), "");
    assert.equal(times(r.said, new RegExp(missed)), 1);
    assert.ok(!r.asked.some((url) => url.startsWith("/api/route")));
  } finally {
    r.done();
  }
});

test("a missed stop, then ten minutes in one place: the ride pauses to save battery, and resumed it still has the stop missed", async () => {
  const r = await rideTrip(WALKED, [at(0), at(4400, 400)]);
  try {
    for (const m of [0, 200, 400, 2400, 4350]) await r.fix(at(m), 60);
    for (let m = 4600; m <= 6000; m += 200) await r.fix(at(m), 10);
    const first = () => r.screen.container.querySelector(".ride-get-off")?.textContent?.trim() ?? "";
    const missed = "You may have passed Metro Center. Get off and go back, or plan again.";
    assert.equal(first(), missed);
    for (let i = 0; i < 9; i += 1) await r.fix(at(6000), 60, 8, 0);
    await r.wait(5);
    assert.doesNotMatch(r.screen.text(), /Ride paused/, "not before ten minutes");
    await r.fix(at(6000), 60, 8, 0);
    await r.wait(5);
    assert.match(r.screen.text(), /Ride paused to save battery/);
    await act(async () => r.screen.button("Resume").click());
    await r.fix(at(5950), 10);
    assert.equal(r.screen.all("button", /^Resume$/).length, 0);
    assert.equal(first(), missed);
  } finally {
    r.done();
  }
});

test("carried past a change of trains, ten minutes on the platform for the one back is no pause; half an hour is", async () => {
  const r = await rideTrip(CHANGE, [at(0), at(4400, 4400)]);
  try {
    for (const m of [0, 200, 400, 2400, 4350]) await r.fix(at(m), 60);
    for (let m = 4600; m <= 6000; m += 200) await r.fix(at(m), 10);
    assert.match(r.screen.container.querySelector(".ride-get-off")?.textContent ?? "", /^You may have passed Metro Center\./);
    for (let i = 0; i < 15; i += 1) await r.fix(at(6000), 60, 8, 0);
    await r.wait(5);
    assert.equal(r.screen.all("button", /^Resume$/).length, 0, "still waiting for the train back");
    for (let i = 0; i < 15; i += 1) await r.fix(at(6000), 60, 8, 0);
    await r.wait(5);
    assert.match(r.screen.text(), /Ride paused to save battery/);
  } finally {
    r.done();
  }
});

test("resumed on the platform with the train late: still waiting to board, till no fix has come for a while", async () => {
  const now = Date.parse("2026-12-24T17:15:00Z");
  const r = await rideTrip(CHANGE, [at(0), at(4400, 4400)], { index: 0, since: now - 250_000, walk: null, board: { since: now - 250_000, boardedAt: null, at: 0, fixAt: now - 240_000, saidNext: false, saidOff: false, done: false } });
  try {
    // Fixes too rough to place anyone, as below ground.
    for (let i = 0; i < 6; i += 1) await r.fix(at(400), 10, 900);
    assert.match(r.card(), /Get off\s*Metro Center/);
    assert.doesNotMatch(r.card(), /stops? left/);
    for (let i = 0; i < 4; i += 1) await r.fix(at(400), 10, 900);
    assert.match(r.card(), /1 stop left/);
  } finally {
    r.done();
  }
});

test("on the way to a timed train, its line and time are on the card from the start, and that none follows soon", async () => {
  const route = (next_at: string | null) => tripRoute("bike-transit", at(0), at(400), CHANGE.transit!.steps, { step: 1, system: "Metro", vehicle: "the Red Line", board_at: "Eastern Market", departs: "11:47 pm", departs_at: "2026-12-24T23:47:00-05:00", arrive_at: "2026-12-24T23:40:00-05:00", next: null, next_at, spare_s: 400, close: false, planned_at: "2026-12-24T17:15:00Z", point: at(400), label: "" });
  for (const next of [null, "2026-12-24T23:59:00-05:00"]) {
    const r = await rideTrip(route(next), [at(0), at(4400, 4400)]);
    try {
      for (const m of [0, 50]) await r.fix(at(m));
      assert.match(r.card(), /Red Line 11:47\sPM/);
      const none = [...r.screen.container.querySelectorAll<HTMLElement>(".ride-togo span")].find((el) => el.textContent === "No later one within the hour.");
      assert.equal(!!none, next === null);
      // Whole, on a line of its own where it does not fit.
      for (let el: HTMLElement | null | undefined = none; el && !el.classList.contains("ride-togo"); el = el.parentElement) assert.doesNotMatch(el.getAttribute("style") ?? "", /nowrap|hidden|ellipsis/);
    } finally {
      r.done();
      await r.screen.unmount();
    }
  }
});

test("bike racks are offered where the bike ride ends the trip, not at a station with a train to take or a walk after it", async () => {
  const racks = async () => [400, 500].map((m) => ({ id: `r${m}`, lon: at(m)[0], lat: at(m)[1] }));
  const [ride, train] = CHANGE.transit!.steps;
  // Its train followed stop by stop; and one with no stops to follow, the ride after it for a press.
  const unfollowed = { ...train, stops: undefined, coordinates: [at(400), at(4400)] } as unknown as TransitStep;
  const on = step("ride", "Ride 5 min to your destination.", { coordinates: [at(4400), at(4400, 2000)] });
  const plain = { ...tripRoute("bike-transit", at(0), at(400), []), preset: "default", transit: undefined } as unknown as RouteResponse;
  for (const [route, offered] of [[plain, true], [CHANGE, false], [tripRoute("bike-transit", at(0), at(400), [ride, train, on]), false], [tripRoute("bike-transit", at(0), at(400), [ride, unfollowed, on]), false]] as const) {
    const r = await rideTrip(route, offered ? [at(0), at(400)] : [at(0), at(4400, 2000)], null, { racks, onRideRest: async () => null });
    try {
      for (const m of [0, 100, 200, 300, 390, 400]) await r.fix(at(m));
      assert.equal(/Rack full\? Next one/.test(r.screen.text()), offered, r.screen.text());
    } finally {
      r.done();
      await r.screen.unmount();
    }
  }
});

test("the phone away for two trains, awake on the street by the walk's end: followed on from there, no missed stop or train said", async () => {
  const now = Date.parse("2026-12-24T17:15:00Z");
  const r = await rideTrip(CHANGE, [at(0), at(4400, 4400)], { index: 0, since: now - 300_000, walk: null, board: { since: now - 300_000, boardedAt: now - 60_000, at: 0, fixAt: now, saidNext: false, saidOff: false, done: false } });
  try {
    await r.fix(at(1000), 5, 8, 15);
    let state = "hidden";
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
    await act(async () => void document.dispatchEvent(new Event("visibilitychange")));
    state = "visible";
    await act(async () => void document.dispatchEvent(new Event("visibilitychange")));
    Reflect.deleteProperty(document, "visibilityState");
    for (let i = 0; i < 30; i += 1) await r.fix(at(4500, 4700 + i), i === 0 ? 1_500 : 1, 8, 1);
    assert.ok(!r.said.some((line) => /may have/.test(line)), r.said.join(" | "));
    assert.doesNotMatch(r.card(), /may have|Red Line|Orange Line/);
  } finally {
    r.done();
  }
});

test("location blocked, then allowed: the ride follows again as the page comes back, or at Where am I?", async () => {
  for (const how of ["back", "asked"] as const) {
    let ok: ((p: unknown) => void) | null = null;
    let no: ((e: unknown) => void) | null = null;
    let watches = 0;
    const geo = { isSecureContext: true, geolocation: { watchPosition: (a: (p: unknown) => void, b: (e: unknown) => void) => ((watches += 1), (ok = a), (no = b), watches), clearWatch: () => {}, getCurrentPosition: () => {} } };
    const r = await rideTrip(CHANGE, [at(0), at(4400, 4400)], null, { geoEnv: geo as never });
    try {
      assert.equal(watches, 1);
      await act(async () => no?.({ code: 1, message: "denied" }));
      if (how === "asked") await click(r.screen.all("button", "Where am I?").at(-1)!);
      else await act(async () => void document.dispatchEvent(new Event("visibilitychange")));
      assert.equal(watches, 2, how);
      await act(async () => ok?.({ coords: { longitude: at(40)[0], latitude: at(40)[1], accuracy: 5, heading: 90, speed: 4 }, timestamp: Date.now() }));
      assert.doesNotMatch(r.card(), /Waiting for a GPS fix/);
    } finally {
      r.done();
    }
  }
});

test("waiting with the sound off, the system's rule for a bike is on the card; heard, it is not", async () => {
  const rule = "Metro: bikes ride in any car, two to a car.";
  const steps = CHANGE.transit!.steps.map((s) => (s.mode === "metro" ? { ...s, with_bike: true } : s));
  steps.splice(1, 0, step("enter", "Take the elevator to the platform.", { seconds: 120 }));
  const route = tripRoute("bike-transit", at(0), at(400), steps);
  Object.assign(route.transit!, { notes: [rule], note_kinds: ["rule"] });
  for (const output of ["neither", "voice"] as const) {
    const r = await rideTrip(route, [at(0), at(4400, 4400)], null, { prefs: { ...readRidePrefs(null), output } });
    try {
      assert.doesNotMatch(r.card(), /two to a car/, "not on the way there");
      for (const m of [0, 100, 200, 300, 400, 400]) await r.fix(at(m));
      assert.match(r.card(), /Orange/);
      assert.equal(/two to a car\./.test(r.card()), output === "neither", r.card());
    } finally {
      await r.screen.unmount();
      r.done();
    }
  }
});

test("opened again at a stop in the middle of the trip: Start the next leg is there", async () => {
  const { transit: _, ...ride } = tripRoute("bike-transit", at(0), at(400), []);
  const r = await rideTrip({ ...ride, preset: "default" } as RouteResponse, [at(0), at(400)], null, { onNextLeg: async () => null });
  try {
    for (let i = 0; i < 5; i += 1) await r.fix(at(398, i % 2), 3, 8, 0);
    assert.equal(r.screen.all("button", "Start the next leg").length, 1);
  } finally {
    r.done();
  }
});

test("given up on the first of two trains and riding away from it: Ride the rest is there, not the train's card alone", async () => {
  const [ride, orange, red] = CHANGE.transit!.steps;
  const steps = [ride, { ...orange, coordinates: between(at(400), at(4400), 8) }, { ...red, coordinates: between(at(4400), at(4400, 4000), 8) }, step("ride", "Ride 5 min to your destination.", { coordinates: [at(4400, 4000), at(4400, 6000)] })];
  const now = Date.parse("2026-12-24T17:15:00Z");
  const r = await rideTrip(tripRoute("bike-transit", at(0), at(400), steps), [at(0), at(4400, 6000)], { index: 0, since: now - 300_000, walk: null, board: { since: now - 300_000, boardedAt: now - 30_000, at: 0, fixAt: now, saidNext: false, saidOff: false, done: false } }, { onRideRest: async () => null });
  try {
    for (let i = 0; i < 150; i += 1) await r.fix(at(500, 100 + i * 4), 1, 8, 4);
    assert.equal(r.screen.all("button", /Ride the rest/).length, 1);
  } finally {
    r.done();
  }
});

test("off the bus early, a street over from it: Ride the rest is there, and no ride starts by itself", async () => {
  const bus = train("C51", "Eastville", ["First", "Second", "Third", "Fourth"], at(400), at(1600), "Board bus C51 toward Eastville; ride 6 min to Fourth.", { mode: "bus", system: "Metrobus" });
  const steps = [step("ride", "Ride 2 min to First.", { route_line: true }), bus, step("ride", "Ride 5 min to your destination.", { coordinates: [at(1600), at(1600, 2000)] })];
  const now = Date.parse("2026-12-24T17:15:00Z");
  let asked = 0;
  const onRideRest = async () => {
    asked += 1;
    return null;
  };
  const r = await rideTrip(tripRoute("bike-transit", at(0), at(400), steps), [at(0), at(1600, 2000)], { index: 0, since: now - 100_000, walk: null, board: { since: now - 100_000, boardedAt: now - 60_000, at: 1, fixAt: now, saidNext: false, saidOff: false, done: false } }, { onRideRest });
  const button = () => r.screen.all("button", /Ride the rest/).length;
  try {
    for (let i = 0; i < 30; i += 1) await r.fix(at(800 + i * 4, 150), 1, 8, 4);
    assert.equal(button(), 0);
    for (let i = 30; i < 70; i += 1) await r.fix(at(800 + i * 4, 150), 1, 8, 4);
    assert.equal(button(), 1);
    // Faster than a rider, on the bus after all.
    for (let i = 0; i < 3; i += 1) await r.fix(at(1080 + i * 10, 150), 1, 8, 10);
    assert.equal(button(), 0);
    assert.equal(asked, 0);
  } finally {
    r.done();
  }
});

test("a share bike's trip begun at the station's door: the train is followed, and the walk to the dock is over", async () => {
  const steps = [
    step("walk", "Walk 2 min to the bikeshare dock at 7th & F St NW.", { to: "7th & F St NW", coordinates: [at(-2100), at(-2000)] }),
    step("bikeshare", "Ride the bikeshare bike 10 min and dock it at 4th St.", { to: "4th St", route_line: true }),
    step("walk", "Walk 2 min to Eastern Market.", { to: "Eastern Market", coordinates: [at(300), at(400)] }),
    ...CHANGE.transit!.steps.slice(1),
  ];
  const r = await rideTrip(tripRoute("bikeshare-transit", at(-2000), at(300), steps), [at(-2100), at(4400, 4400)]);
  try {
    for (let i = 0; i < 4; i += 1) await r.fix(at(400, 20), 10, 8, 0);
    assert.match(r.card(), /the bikeshare dock/);
    for (let i = 0; i < 4; i += 1) await r.wait(100);
    assert.match(r.card(), /Metro Center/);
    await r.fix(at(4400, 4000), 1200);
    assert.doesNotMatch(r.card(), /bikeshare dock/);
  } finally {
    r.done();
  }
});
