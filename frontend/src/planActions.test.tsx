/** What Plan's buttons ask for and leave behind, in the whole App (testSupport/openApp.ts). */
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { openApp, openPoints, plannedRoute, type Answer, type Page } from "./testSupport/openApp.ts";
import { setWidth } from "./testSupport/rideCardPage.ts";
import { choose, click, nameOf, type as typeIn } from "./testSupport/render.ts";

const FOUR = "#p=-77.05000,38.90000;-77.04000,38.91000;-77.03000,38.90500;-77.02000,38.92000&preset=default&v=2";

/** The site, signed in, with a route for every plan; `own` answers first. */
const site = (own: Answer = () => undefined): Answer => async (path, body: any) =>
  (await own(path, body)) ?? (path === "/api/me" ? { signed_in: true } : path === "/api/route" ? plannedRoute(body.points) : null);

const bodies = (page: Page, path: string) => page.asked.filter((r) => r.path === path).map((r) => r.body);

/** A point's button, on the points opened from a phone's ride card. */
const inPoints = async (page: Page, name: string) =>
  page.until(async () => {
    await openPoints(page);
    return page.all("button", name)[0];
  });

/** Presses a button once it is there. */
const press = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));

type Line = [number, number][];

/** My routes holding one route, "Commute", as the site keeps it. */
const kept = (line: Line, more: Record<string, unknown> = {}): Answer => {
  const row = { id: 7, name: "Commute", source: "plan", distance_m: 5000, preset: "default", created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z", tags: ["Work"], fixed: false, archived_at: null, ...more };
  const hash = `#p=${line[0].join()};${line[line.length - 1].join()}&preset=default&v=2`;
  const whole = { gpx: "", line, inputs: { hash, points: [line[0], line[line.length - 1]], preset: "default", dials: {} }, answer: plannedRoute(line), ...row };
  return (path) => (path === "/api/me/routes" ? { routes: [row] } : path === "/api/me/routes/7" ? whole : undefined);
};

async function openCommute(page: Page) {
  await press(page, /^Load route/);

  await press(page, /^Commute/);
  await page.until(() => points());
}

/** Pastes a link with two stops into the tab. */
async function openLink(page: Page, hash: string) {
  await act(async () => {
    window.location.hash = hash;
  });
  await inPoints(page, "Remove Stop 2");
}

const points = () => new URLSearchParams(window.location.hash.slice(1)).get("q");

const EAST: Line = Array.from({ length: 21 }, (_, i) => [Number((-77.05 + i * 0.001).toFixed(3)), 38.9]);

test("a link opened after a saved route is not saved as that route", async () => {
  const page = await openApp({ mode: "plan", answer: site(kept(EAST)) });
  await openCommute(page);
  const name = async () => {
    await press(page, "Save route");
    const box = page.container.querySelector<HTMLInputElement>('input[maxlength="120"]');
    assert.ok(box);
    const offered = box.value;
    await click(page.button("Cancel"));
    return offered;
  };
  assert.equal(await name(), "Commute", "the saved route itself is offered its own name");
  await openLink(page, FOUR);
  assert.notEqual(await name(), "Commute");
});

test("a saved route ending at a station keeps its end, though another way in is quicker", async () => {
  // Spring Hill's two elevators.
  const line: Line = [[-77.25, 38.935], [-77.24101, 38.92916]];
  const quicker: Answer = (path) => (path === "/api/nearest" ? { by: "riding", places: [{ distance_m: 900, time_s: 400 }, { distance_m: 500, time_s: 100 }] } : undefined);
  const page = await openApp({ mode: "plan", answer: site((path, body) => quicker(path, body) ?? kept(line)(path, body)) });
  await openCommute(page);
  await inPoints(page, "Remove End");
  await page.wait(500);
  assert.ok(!page.text().includes("quicker to reach by bike"), "the end was moved");
});

test("a download is checked for closures at the plan's Leave at", async () => {
  const page = await openApp({ mode: "plan", hash: FOUR, answer: site() });
  await page.until(() => page.all("button", "Download GPX")[0]);
  await press(page, /^Ride settings/);
  const when = await page.until(() => page.all("combobox").find((el) => el.textContent?.includes("Leave at")));
  await choose(when, "start");
  // On a phone, as here, the settings' own button plans it.
  const update = page.container.querySelector<HTMLButtonElement>(".ride-settings-done")!;
  assert.equal(update.textContent, "Update route");
  await click(update);
  const planned = await page.until(() => bodies(page, "/api/route").at(-1)?.depart_at);
  await page.until(() => page.all("button", "Update route").length === 0);
  await press(page, "Download GPX");
  assert.equal((await page.until(() => bodies(page, "/api/closures/check").at(-1))).depart_at, planned);
});

const GPX = `<gpx version="1.1" creator="t" xmlns="http://www.topografix.com/GPX/1/1"><trk><name>Commute</name><trkseg>${EAST.map(([lon, lat]) => `<trkpt lat="${lat}" lon="${lon}"></trkpt>`).join("")}</trkseg></trk></gpx>`;

test("a GPX file opens with its route", async () => {
  const page = await openApp({ mode: "plan", answer: site(kept(EAST, { source: "gpx", gpx: GPX, answer: null })) });
  await openCommute(page);
  await page.until(() => page.all("button", "Download GPX")[0]);
});

test("a saved GPX file read late does not come onto a plan opened meanwhile", async () => {
  const page = await openApp({ mode: "plan", answer: site(kept(EAST, { source: "gpx", gpx: GPX, answer: null })) });
  const text = Blob.prototype.text;
  let read = () => {};
  const held = new Promise<void>((resolve) => (read = resolve));
  let reading = false;
  Blob.prototype.text = async function (this: Blob) {
    reading = true;
    await held;
    return text.call(this);
  };
  try {
    await press(page, /^Load route/);
    await press(page, /^Commute/);
    await page.until(() => reading);
    await openLink(page, FOUR);
    const opened = points();
    read();
    await page.wait(300);
    assert.equal(points(), opened);
    assert.ok(await inPoints(page, "Remove Stop 2"));
  } finally {
    Blob.prototype.text = text;
  }
});

/** A saved file whose line has a closure on it; the ways round come once `release` is called. */
async function reroutingFile() {
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  const closure = { id: "c", kind: "closed", road: "Main Street", from_m: 700, to_m: 900, end: null, source: "x", text: "Main Street, closed." };
  let holding = false;
  const page = await openApp({
    mode: "plan",
    answer: site(async (path, body: any) => {
      if (path === "/api/closures/check") return { closures: [closure], unchecked: null };
      if (path === "/api/route" && holding && body.points.length === 2 && body.points[0][0] > -77.05) {
        await held;
        return plannedRoute([body.points[0], [-77.04, 38.905], body.points[1]]);
      }
      return kept(EAST, { source: "gpx", gpx: GPX, answer: null })(path, body);
    }),
  });
  await openCommute(page);
  holding = true;
  await press(page, "Reroute around it");
  return { page, release };
}

test("the way round a closure goes into the opened file and is planned at once", async () => {
  const { page, release } = await reroutingFile();
  const followed = () => bodies(page, "/api/route").flatMap((body) => body.follow ?? []);
  await page.until(() => followed().length === 1);
  release();
  const [file, rerouted] = await page.until(() => followed().length === 2 && followed());
  assert.notEqual(rerouted, file, "the line with the way round is followed, with no Update route pressed");
});

test("the way round a closure does not come onto another plan opened meanwhile", async () => {
  const { page, release } = await reroutingFile();
  await openLink(page, FOUR);
  await page.until(() => page.all("button", "Save route")[0]);
  release();
  await page.wait(500);
  assert.equal(page.all("button", "Update route").length, 0, "the plan opened is as it was");
  assert.ok(!page.text().includes("Rerouted around"));
});

test("Best order asks at the rider's own speed", async () => {
  const page = await openApp({ mode: "plan", stored: { "routemaker.speed": "8" }, hash: FOUR, answer: site() });
  await click(await inPoints(page, "Best order"));
  await page.until(() => bodies(page, "/api/stop-order")[0] && bodies(page, "/api/route")[0]);
  assert.equal(bodies(page, "/api/stop-order")[0].cycling_speed_kmh, bodies(page, "/api/route")[0].cycling_speed_kmh);
  assert.ok(bodies(page, "/api/stop-order")[0].cycling_speed_kmh > 0);
});

test("a speed kept for one ride type plans that ride type only", async () => {
  const sent = async (type: string) => {
    const page = await openApp({ mode: "plan", stored: { "routemaker.speeds": '{"cargo":8}' }, hash: FOUR.replace(/preset=[a-z-]+/, `preset=${type}`), answer: site() });
    const body = await page.until(() => bodies(page, "/api/route")[0]);
    assert.equal(body.preset, type);
    return body.cycling_speed_kmh;
  };
  assert.equal(await sent("cargo"), 12.9);
  assert.equal(await sent("road-bike"), undefined);
});

/** Cargo, its default 8 mph, in the whole app at a computer's size: a phone folds the ride type's settings once a route is drawn. */
async function cargoSpeed(t: { after: (done: () => void) => void }, answer = site()) {
  const was = window.innerWidth;
  setWidth(1280);
  t.after(() => setWidth(was));
  const page = await openApp({ mode: "plan", stored: { "routemaker.speeds": '{"cargo":8}' }, hash: FOUR.replace("default", "cargo"), answer });
  const sent = () => bodies(page, "/api/route").at(-1)?.cycling_speed_kmh;
  await page.until(() => sent() === 12.9);
  const dial = () => page.container.querySelector<HTMLElement>('.ride-type-settings [data-dial="speed"]')!;
  return {
    page,
    sent,
    slider: () => dial().querySelector("input")!,
    make: () => dial().querySelector<HTMLButtonElement>(".dial-ends button"),
    move: async (mph: string) => {
      const slider = (await page.until(dial)).querySelector("input")!;
      await typeIn(slider, mph);
      await act(async () => void slider.dispatchEvent(new window.Event("pointerup", { bubbles: true }) as unknown as Event));
    },
    stored: () => JSON.parse(localStorage.getItem("routemaker.speeds") ?? "null"),
  };
}

test("a speed moved on the slider plans this trip and is kept only by Make default", async (t) => {
  const { page, sent, make, move, stored } = await cargoSpeed(t);
  await move("12");
  await press(page, "Update route");
  await page.until(() => sent() === 19.3);
  assert.deepEqual(stored(), { cargo: 8 });
  await openLink(page, FOUR.replace("default", "cargo").replace("38.92000", "38.93000"));
  await page.until(() => sent() === 12.9);
  await move("12");
  await click(await page.until(make));
  assert.deepEqual(stored(), { cargo: 12 });
  await press(page, "Update route");
  await page.until(() => sent() === 19.3);
});

test("clearing the plan goes back to the default speed, and Undo brings the trip's back", async (t) => {
  const { page, slider, move } = await cargoSpeed(t);
  await move("12");
  await press(page, /^Clear/);
  await page.until(() => slider().value === "8");
  await press(page, /^Undo/);
  await page.until(() => slider().value === "12");
});

test("signed out, a moved speed has no Make default", async (t) => {
  const { slider, make, move } = await cargoSpeed(t, site((path) => (path === "/api/me" ? { signed_in: false } : undefined)));
  await move("12");
  assert.equal(slider().value, "12");
  assert.equal(make(), null);
});

test("a RouteMaker file opened again has its stop's name and details; another app's description of a point is left out", async () => {
  const page = await openApp({ mode: "plan", answer: site() });
  const input = await page.until(() => page.container.querySelector<HTMLInputElement>('input[type="file"][accept*="gpx"]'));
  const open = async (type: string) => {
    const points = [["Start", ""], ["Market", "<desc>Milk\nEggs</desc>"], ["End", ""]].map(([name, desc], i) => `<rtept lat="38.9${i}" lon="-77.0${i}"><name>${name}</name>${desc}</rtept>`);
    const text = `<gpx version="1.1" creator="x" xmlns="http://www.topografix.com/GPX/1/1"><rte>${type}${points.join("")}</rte></gpx>`;
    Object.defineProperty(input, "files", { value: [new File([text], "a.gpx")], configurable: true });
    const before = window.location.hash;
    await act(async () => input.dispatchEvent(new Event("change", { bubbles: true })));
    await page.until(() => window.location.hash !== before);
    return new URLSearchParams(window.location.hash.slice(1)).get("sd");
  };
  assert.equal(await open("<type>routemaker:default</type>"), "1:Milk\nEggs");
  assert.equal(new URLSearchParams(window.location.hash.slice(1)).get("sn"), "1:Market", "and its name");
  assert.equal(await open(""), null);
});

test("a Group Ride changed after its link went out is asked about before it goes out again; a link opened since is not", async (t) => {
  const sent: string[] = [];
  Object.defineProperty(navigator, "share", { configurable: true, value: async ({ url }: { url: string }) => void sent.push(url) });
  t.after(() => delete (navigator as any).share);
  const page = await openApp({ mode: "plan", hash: FOUR.replace("default", "group-ride"), answer: site() });
  const asked = () => page.text().includes("Same ride or a new one?");
  const share = async () => {
    await press(page, "Share");
    await press(page, "Share route");
    await page.wait(200);
  };
  await share();
  assert.equal(sent.length, 1, "its first link goes out unasked");
  await click(await inPoints(page, "Remove Stop 2"));
  await press(page, "Update route");
  await share();
  assert.ok(asked(), "changed since");
  await act(async () => {
    page.container.querySelector(".same-ride-dialog")!.dispatchEvent(new Event("cancel", { cancelable: true }));
  });
  assert.ok(!asked());
  await openLink(page, "#p=-77.06000,38.90000;-77.05500,38.91000;-77.03500,38.90500;-77.02500,38.92000&preset=group-ride&v=2");
  await share();
  assert.ok(!asked(), "another plan, whose link has not gone out");
  assert.equal(sent.length, 2);
});

test("an empty plan has Use my location beside its start box, at the top of a phone's sheet: pressed, it is the start", async (t) => {
  const was = [Object.getOwnPropertyDescriptor(navigator, "geolocation"), Object.getOwnPropertyDescriptor(window, "isSecureContext")];
  t.after(() => {
    for (const [on, key, kept] of [[navigator, "geolocation", was[0]], [window, "isSecureContext", was[1]]] as const) {
      if (kept) Object.defineProperty(on, key, kept);
      else delete (on as any)[key];
    }
  });
  const fix = { coords: { latitude: 38.9, longitude: -77.04, accuracy: 10 }, timestamp: Date.now() };
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: { getCurrentPosition: (found: (at: unknown) => void) => found(fix) } });
  Object.defineProperty(window, "isSecureContext", { configurable: true, value: true });
  const page = await openApp({ mode: "plan", answer: site() });
  const beside = (await page.until(() => page.all("button", "Use my location")[0])).closest(".place-search-row")!;
  assert.match(nameOf(beside.querySelector("input")!), /^Start and finish/);
  await press(page, "Use my location");
  await page.until(points);
  assert.equal(page.all("button", "Start at current location").length, 0);
});
