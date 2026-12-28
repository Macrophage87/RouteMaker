// A share bike's switches in Ride mode, ridden through the real screen: the walk to the dock, at the dock, and riding.
import { test } from "node:test";
import assert from "node:assert/strict";
import { startDials } from "./lib/dials.ts";
import { click } from "./testSupport/render.ts";
import { at, bikeshareRoute, DROPOFF, leftOnDevice, PICKUP, shareRide } from "./testSupport/shareRide.ts";

const WALK = [at(-40, 260), at(-40), at(0)];

test("the walk to the dock ends at the dock, round its corner; standing there is not off route and starts no undocked time", async () => {
  const r = await shareRide(bikeshareRoute());
  try {
    await r.fix(WALK[0]);
    await r.go([WALK[0], at(-40, 25)], 1.4);
    assert.doesNotMatch(r.heard(), /At 4th/, "42 m away round the corner is not there yet");
    assert.match(r.card(), /Walk to the dock at 4th & E St NW/);
    await r.go([at(-40, 25), at(-40), at(-3)], 1.4);
    assert.match(r.heard(), /At 4th & E St NW\. Take a classic bike\./);
    // Three minutes at the dock, the phone moved about in the hand.
    for (let i = 0; i < 180; i += 1) await r.fix(at(-3 + (i % 3)), 0);
    assert.equal(r.dockButton(), "Ride to the nearest dock.", "no time undocked yet");
    assert.doesNotMatch(r.heard(), /Off the planned route|New route|Docked at/);
    await r.go([at(0), at(120)], 5);
    assert.match(r.dockButton() ?? "", /Undocked about 0 minutes/);
    assert.match(r.card(), /To Union Station/);
  } finally {
    r.done();
  }
});

test("a bike taken at another dock is known by its pace held over several fixes, and the planned dock is not said", async () => {
  const r = await shareRide(bikeshareRoute());
  try {
    await r.fix(WALK[0]);
    // One fix's speed jumps: still walking.
    await r.fix(at(-40, 258), 9);
    await r.fix(at(-40, 257), 1);
    await r.fix(at(-40, 256), 9);
    assert.match(r.card(), /Walk to the dock at 4th & E St NW/);
    await r.go([at(-40, 256), at(60, 256)], 5);
    assert.doesNotMatch(r.card(), /Walk to/);
    assert.match(r.dockButton() ?? "", /Undocked about 0 minutes/);
    // On past the planned dock too.
    await r.go([at(60, 256), at(60), at(300)], 5);
    assert.doesNotMatch(r.heard(), /At 4th/);
  } finally {
    r.done();
  }
});

test("walked on past the dock along the route and back: no re-route, no U-turn, no undocked time; then the ride begins", async () => {
  const r = await shareRide(bikeshareRoute());
  try {
    await r.fix(WALK[0]);
    await r.go([...WALK, at(200), at(0)], 1.4);
    assert.doesNotMatch(r.heard(), /Off the planned route|U-turn/);
    assert.equal(r.dockButton(), "Ride to the nearest dock.");
    await r.go([at(0), at(150)], 5);
    assert.doesNotMatch(r.heard(), /Off the planned route|U-turn/);
    assert.match(r.dockButton() ?? "", /Undocked/);
  } finally {
    r.done();
  }
});

test("a slow ride off, with no speed from the phone: the undocked time starts once along the route", async () => {
  const r = await shareRide(bikeshareRoute());
  try {
    await r.fix(WALK[0], null);
    await r.fix(at(-5), null, 200);
    await r.fix(at(0), null, 30);
    for (let m = 5; m <= 100; m += 5) await r.fix(at(m), null, 2);
    assert.match(r.dockButton() ?? "", /Undocked about 0 minutes/);
  } finally {
    r.done();
  }
});

test("a slow ride off, held at a red light by the dock, or off the route's line: riding within 0.2 mi", async () => {
  const slow = 2.4;
  for (const [light, away] of [
    [70, [at(30), at(330)]],
    [0, [at(0, -30), at(0, -330)]],
  ] as const) {
    const r = await shareRide(bikeshareRoute());
    try {
      await r.fix(WALK[0]);
      await r.fix(at(0), 0, 200);
      await r.go([at(0), away[0]], light ? slow : 2.7);
      for (let i = 0; i < light; i += 1) await r.fix(away[0], 0);
      await r.go([...away], light ? slow : 2.7);
      assert.match(r.dockButton() ?? "", /Undocked about/, `light ${light} s`);
      assert.doesNotMatch(r.card(), /Take a bike/);
    } finally {
      await r.screen.unmount();
      r.done();
    }
  }
});

test("GPS lost five minutes at the dock: the undocked time counts from the last fix there; a bike from elsewhere, from its first fast fix", async () => {
  const r = await shareRide(bikeshareRoute());
  try {
    await r.fix(WALK[0]);
    await r.fix(at(0), 0, 200);
    await r.fix(at(100), 5, 300);
    await r.go([at(100), at(200)], 5);
    assert.match(r.dockButton() ?? "", /Undocked about 5 minutes/);
  } finally {
    await r.screen.unmount();
    r.done();
  }
  const other = await shareRide(bikeshareRoute(), { more: { keepLeft: true } });
  try {
    localStorage.setItem("routemaker.ride-left", JSON.stringify({ trip: true }));
    await other.fix(WALK[0]);
    await other.fix(at(-40, 255), 5);
    const from = other.now();
    await other.go([at(-40, 255), at(60, 255)], 5);
    assert.equal(leftOnDevice()?.bike.undockAt, from);
  } finally {
    localStorage.removeItem("routemaker.ride-left");
    other.done();
  }
});

test("still on a late train, fast between its stops and slow at them: not riding the bike", async () => {
  const r = await shareRide(bikeshareRoute());
  try {
    let north = 9000;
    const run = async (speed: number, seconds: number) => {
      for (let i = 0; i < seconds; i += 1) await r.fix(at(-40, (north -= speed)), speed);
    };
    for (let stop = 0; stop < 3; stop += 1) {
      await run(20, 40);
      for (const speed of [16, 12, 10, 8, 6, 4, 2]) await run(speed, 2);
      await run(0, 30);
      for (const speed of [2, 4, 6, 8, 10, 12, 16]) await run(speed, 2);
    }
    assert.match(r.card(), /Walk to the dock at 4th & E St NW/);
    assert.equal(r.dockButton(), "Ride to the nearest dock.");
  } finally {
    r.done();
  }
});

test("a late train passing the dock is not the bike ridden off", async () => {
  const r = await shareRide(bikeshareRoute());
  try {
    for (let north = 900; north > 0; north -= 15) await r.fix(at(0, north), 15);
    for (let north = 0; north > -900; north -= 15) await r.fix(at(0, north), 15);
    assert.equal(r.dockButton(), "Ride to the nearest dock.");
    assert.doesNotMatch(r.heard(), /Off the planned route/);
  } finally {
    r.done();
  }
});

test("one jump of GPS at a full drop-off: riding on to another dock is still riding, and the Dock button stays", async () => {
  const r = await shareRide(bikeshareRoute(), { docks: () => [{ name: DROPOFF, at: at(2000), docks: 0 }] });
  try {
    await toTheDropoff(r);
    await r.fix(at(2000, 14), 13);
    await r.go([at(2000), at(2000, 160)], 5);
    assert.ok(r.dockButton());
  } finally {
    r.done();
  }
});

test("an e-bike plan says to take an e-bike", async () => {
  const r = await shareRide(bikeshareRoute("ebike"));
  try {
    await r.fix(WALK[0]);
    await r.fix(at(0), 0, 200);
    assert.match(r.heard(), /At 4th & E St NW\. Take an e-bike\./);
  } finally {
    r.done();
  }
});

test("the pick-up dock is looked at as the walk starts, and the card shows that count, not the plan's", async () => {
  const r = await shareRide(bikeshareRoute(), { docks: () => [{ name: PICKUP, at: at(0), classic: 3 }] });
  try {
    await r.fix(WALK[0]);
    await r.fix(at(-40, 258));
    assert.equal(r.looks.length, 1, "looked at within seconds, not after a minute");
    assert.match(r.card(), /Walk to the dock at 4th & E St NW, .*\. 3 classic bikes available\./);
    assert.doesNotMatch(r.card(), /24 classic/);
    // Again 300 ft out.
    await r.fix(at(-40, 80), 1.4, 130);
    assert.ok(r.looks.length >= 2);
  } finally {
    r.done();
  }
});

test("the dock emptied as the rider arrives: told there, never to take a bike, and the trip asked for another dock", async () => {
  let classic = 4;
  const asked: string[] = [];
  const more = { onNewPickup: async (_here: unknown, was: { name: string }) => (asked.push(was.name), false) };
  const r = await shareRide(bikeshareRoute(), { docks: () => [{ name: PICKUP, at: at(0), classic }], more });
  try {
    await r.fix(at(-40, 80));
    await r.fix(at(-40, 78));
    classic = 0;
    await r.go([at(-40, 78), at(-40), at(0)], 1.4);
    for (let i = 0; i < 3; i += 1) await r.fix(at(0));
    assert.deepEqual(asked, [PICKUP]);
    assert.match(r.heard(), /No classic bikes at 4th & E St NW now\./);
  } finally {
    r.done();
  }
});

test("the dock known to be empty on the way: at it, that is said in place of taking a bike, and the trip asked once more", async () => {
  const asked: string[] = [];
  const more = { onNewPickup: async (_here: unknown, was: { name: string }) => (asked.push(was.name), false) };
  const r = await shareRide(bikeshareRoute(), { docks: () => [{ name: PICKUP, at: at(0), classic: 0 }], more });
  try {
    await r.fix(at(-40, 80));
    await r.fix(at(-40, 78));
    assert.match(r.card(), /0 classic bikes available\./);
    assert.doesNotMatch(r.card(), /24 classic/);
    await r.go([at(-40, 78), at(-40), at(0)], 1.4);
    for (let i = 0; i < 3; i += 1) await r.fix(at(0));
    assert.doesNotMatch(r.heard(), /Take a classic bike/);
    assert.deepEqual(asked, [PICKUP, PICKUP]);
    // The Dock button there says so too, and plans no ride to the dock it is at.
    await click(r.screen.button(/^Ride to the nearest dock/));
    await click(r.screen.button(/^Closest dock/));
    await r.fix(at(0));
    assert.deepEqual(r.routed, []);
  } finally {
    r.done();
  }
});

test("a party of 3 with 2 bikes left: that is said, on the walk and at the dock", async () => {
  const more = { dials: { ...startDials("bikeshare"), party: 3 } };
  const r = await shareRide(bikeshareRoute(), { docks: () => [{ name: PICKUP, at: at(0), classic: 2 }], more });
  try {
    await r.fix(at(-40, 80));
    await r.fix(at(-40, 78));
    assert.match(r.heard(), /Only 2 classic bikes available at 4th & E St NW now\./);
    await r.go([at(-40, 78), at(-40), at(0)], 1.4);
    assert.match(r.card(), /Only 2 classic bikes available at 4th & E St NW now\./);
    assert.doesNotMatch(r.heard(), /Take a classic bike/);
  } finally {
    r.done();
  }
});

const NEXT = "2nd & E St NE";
/** The walk's 300 m, the bike taken and the line ridden to its end. */
async function toTheDropoff(r: Awaited<ReturnType<typeof shareRide>>, from = 0) {
  await r.fix(at(from));
  for (let m = from; m < 2000; m += 50) await r.fix(at(m), 5, 10);
  for (let i = 0; i < 3; i += 1) await r.fix(at(1998));
}

test("the drop-off is looked at once more a quarter mile out", async () => {
  const r = await shareRide(bikeshareRoute(), { docks: () => [{ name: DROPOFF, at: at(2000), docks: 5 }] });
  try {
    await toTheDropoff(r);
    // No minute passes on the test's own timers: only the look on the way in.
    assert.equal(r.looks.filter((n) => n > r.start + 200_000).length, 1);
  } finally {
    r.done();
  }
});

test("arrived at a full drop-off, the Dock button is still there and ends the ride at another, with its own walk", async () => {
  const r = await shareRide(bikeshareRoute(), {
    docks: () => [
      { name: DROPOFF, at: at(2000), docks: 5 },
      { name: NEXT, at: at(2000, 250), docks: 5 },
    ],
  });
  try {
    await toTheDropoff(r);
    assert.match(r.card(), /Dock at Union Station/);
    assert.match(r.dockButton() ?? "", /^Ride to the nearest dock/);
    await click(r.screen.button(/^Ride to the nearest dock/));
    assert.ok(!r.screen.all("button").some((b) => /^Shortest detour/.test(b.textContent ?? "")), "no ride left to add to");
    await click(r.screen.button(/^Closest dock/));
    for (let i = 0; i < 3; i += 1) await r.fix(at(1998));
    assert.match(r.heard(), /2nd & E St NE/);
    assert.deepEqual(r.routed.map((x) => x.preset).sort(), ["default", "walk"]);
    assert.match(r.card(), /To 2nd & E St NE/, "riding again");
    for (let m = 20; m <= 250; m += 40) await r.fix(at(2000, m), 5, 8);
    for (let i = 0; i < 3; i += 1) await r.fix(at(2000, 249));
    assert.match(r.card(), /Dock at 2nd & E St NE/);
  } finally {
    r.done();
  }
});

test("the Dock button goes once the rider has walked off, never said to be docked before", async () => {
  const r = await shareRide(bikeshareRoute(), { docks: () => [{ name: DROPOFF, at: at(2000), docks: 5 }] });
  try {
    await toTheDropoff(r);
    for (let i = 0; i < 20; i += 1) await r.fix(at(1998), 0, 10);
    assert.doesNotMatch(r.dockButton() ?? "", /[Dd]ocked\.$/);
    await r.go([at(2000), at(2000, -70)], 1.4);
    assert.ok(r.dockButton());
    await r.go([at(2000, -70), at(2000, -110)], 1.4);
    assert.equal(r.dockButton(), null);
  } finally {
    r.done();
  }
});

test("a short walk from the dock over: no Dock button at the finish", async () => {
  const r = await shareRide(bikeshareRoute("classic", at(2000, -80)), { points: [at(-40, 260), at(2000, -80)] });
  try {
    await toTheDropoff(r);
    assert.ok(r.dockButton());
    await r.go([at(2000), at(2000, -78)], 1.4);
    assert.match(r.card(), /Arrived/);
    assert.equal(r.dockButton(), null);
  } finally {
    r.done();
  }
});

test("at the dock the card says to take a bike, where and how many, until it is ridden off", async () => {
  const r = await shareRide(bikeshareRoute("ebike"), { docks: () => [{ name: PICKUP, at: at(0), ebikes: 6 }] });
  try {
    await r.go([at(-40, 80), at(-40), at(0)], 1.4);
    for (let i = 0; i < 2; i += 1) await r.fix(at(0));
    assert.match(r.card(), /Take a bike\s*4th & E St NW\s*6 e-bikes available\./);
    assert.match(r.screen.container.querySelector(".cue-next .cue-more-side")?.textContent ?? "", /6 e-bikes available\./, "out of the one-line clamp, which cut it at 320 px");
    assert.doesNotMatch(r.card(), /To Union Station/, "the dock's buttons first");
    await r.go([at(0), at(120)], 5);
    assert.doesNotMatch(r.card(), /Take a bike/);
    assert.match(r.card(), /To Union Station/);
  } finally {
    r.done();
  }
});

test("walking on from the drop-off: the card says the way left, no more to dock", async () => {
  const r = await shareRide(bikeshareRoute());
  try {
    await toTheDropoff(r);
    assert.match(r.card(), /Dock at Union Station/);
    await r.go([at(2000), at(2000, -150)], 1.4);
    assert.doesNotMatch(r.card(), /Dock at/);
    assert.match(r.card(), /Walk \d+ ft \(\d+ m\) to the finish\./);
  } finally {
    r.done();
  }
});

test("a share bike's re-route and nearest search are a plain ride's, at the share bike's own pace, for now", async () => {
  const dials = { ...startDials("bikeshare"), bike: "classic" as const, pickupStation: "p", dropoffStation: "d", avoidStations: ["x"], when: "weekend" as const, closuresNow: true };
  const camp = { id: "a", kind: "water" as const, point: at(1500), title: "Lake Farm", details: [] };
  const r = await shareRide(bikeshareRoute(), { docks: () => [], more: { dials, water: async () => [], campsites: async () => [camp] } });
  try {
    await r.fix(WALK[0]);
    await r.fix(at(0), 0, 200);
    await r.go([at(0), at(400)], 5);
    await click(r.screen.button(/^Detour/));
    await click(r.screen.button("Campsite"));
    await r.go([at(400), at(410)], 5);
    await r.go([at(410), at(410, 300)], 5);
    for (const url of ["/api/nearest", "/api/route"]) {
      const asked = r.bodies.find((b) => b.url === url)?.body;
      assert.ok(asked, url);
      assert.deepEqual([asked.preset, asked.cycling_speed_kmh], ["default", 13], url);
      // A nearest search takes no weight.
      if (url === "/api/route") assert.equal(asked.system_weight_kg, 100);
      for (const field of ["bike", "pickup_station", "dropoff_station", "avoid_stations", "when"]) assert.equal(asked[field], undefined, `${url} ${field}`);
    }
  } finally {
    r.done();
  }
});

test("To the end counts the walk on from the drop-off dock", async () => {
  const r = await shareRide(bikeshareRoute());
  try {
    await r.fix(WALK[0]);
    await r.go([...WALK, at(400)], 5);
    // 1.6 km still to ride and 300 m to walk; the walk alone is 4 minutes.
    const [, miles, minutes] = /To the end([\d.]+) mi[^,]*, about (\d+) min/.exec(r.card()) ?? [];
    assert.equal(miles, "1.2", r.card());
    assert.ok(Number(minutes) >= 9, r.card());
  } finally {
    r.done();
  }
});
