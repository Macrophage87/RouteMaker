/** Go: a new destination picked with a route on screen. Start ride never starts a ride to the old place. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute, type Answer, type Page } from "./testSupport/openApp.ts";
import { click } from "./testSupport/render.ts";

const OLD = [-77.02, 38.92];
const HOME = [-77.05, 38.93];
const PLAN = `#p=-77.03000,38.91000;${OLD.map((n) => n.toFixed(5)).join()}&preset=default&v=2`;
const STORED = { "routemaker.my-go": JSON.stringify({ openIn: "", ride: null, home: { lon: HOME[0], lat: HOME[1], label: "Home" } }) };

const press = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));
const endOf = (body: any) => { const p = body.points.at(-1); return Array.isArray(p) ? p : [p.lon, p.lat]; };
const toHome = (body: any) => Math.abs(endOf(body)[0] - HOME[0]) < 1e-4;

/** Where the ride started goes: the end of the line kept to resume it; null while no ride has started. */
const riddenTo = (): number[] | null => JSON.parse(localStorage.getItem("routemaker.ride-left") ?? "null")?.route.geometry.coordinates.at(-1) ?? null;

/** Go with a route to the old place on screen; `plan` answers each request for a route. */
async function openGo(plan: (body: any) => unknown): Promise<Page> {
  const page = await openApp({
    mode: "go",
    hash: PLAN,
    stored: STORED,
    answer: (path, body) => (path === "/api/me" ? { signed_in: false } : path === "/api/route" ? plan(body) : null),
  });
  sessionStorage.setItem("routemaker.start-on-computer", "yes");
  await page.until(() => page.all("button", "Start ride")[0]);
  return page;
}

/** The same, then Home picked: its plan answered by `second`. */
async function pickHome(second: Answer): Promise<Page> {
  const page = await openGo((body) => (toHome(body) ? second("", body) : plannedRoute(body.points)));
  await press(page, "New destination");
  await press(page, "Home");
  await page.until(() => page.asked.some((r) => r.path === "/api/route" && toHome(r.body)));
  return page;
}

/** Every way to start on the sheet pressed, then time for a ride to open. */
async function pressStarts(page: Page) {
  for (const button of page.container.querySelectorAll(".go-start .start-button, .neighbour-start")) await click(button);
  await page.wait(600);
}
const start = (page: Page) => page.container.querySelector<HTMLElement>(".go-start .start-button")!;
const never: Answer = () => new Promise(() => {});

test("while the new place is planned, no press starts a ride to the old one; then Start ride goes to the new one", async () => {
  let answer = () => {};
  const page = await pickHome((_, body: any) => new Promise((resolve) => (answer = () => resolve(plannedRoute(body.points)))));
  const button = start(page);
  button.focus();
  assert.equal(button.textContent, "Planning the route…");
  assert.equal(button.getAttribute("aria-disabled"), "true");
  await pressStarts(page);
  assert.equal(riddenTo(), null, "a ride started");
  answer();
  await page.until(() => page.all("button", "Start ride")[0]);
  assert.equal(document.activeElement, start(page), "the focus stays on it");
  await press(page, "Start ride");
  assert.deepEqual(await page.until(riddenTo), HOME);
});

test("a busy planner: said, and Start ride waits", async () => {
  const page = await pickHome(() => new Response(JSON.stringify({ error: "busy" }), { status: 503, headers: { "Retry-After": "30" } }));
  await page.until(() => /planner is busy/i.test(page.text()));
  await pressStarts(page);
  assert.equal(riddenTo(), null);
});

test("Share live sends nothing and starts nothing while the new place is planned", async () => {
  const page = await pickHome(never);
  await press(page, "Share");
  await press(page, /^Share live/);
  await page.wait(300);
  assert.match(page.text(), /Share ride needs the route ready/);
  assert.equal(riddenTo(), null);
});

test("another ride type waits for its own route too", async () => {
  const page = await openGo((body) => (body.preset === "default" ? plannedRoute(body.points) : never("", null)));
  await press(page, "Ride type Everyday");
  await press(page, "Calm");
  await page.until(() => start(page).textContent === "Planning the route…");
  await pressStarts(page);
  assert.equal(riddenTo(), null);
});

test("undone back to the route on screen: it starts at once, though it is being planned again", async () => {
  let asked = 0;
  const page = await openGo((body) => (toHome(body) || asked++ > 0 ? never("", null) : plannedRoute(body.points)));
  await press(page, "New destination");
  await press(page, "Home");
  await page.until(() => start(page).textContent === "Planning the route…");
  await press(page, "Undo");
  await press(page, "Start ride");
  assert.deepEqual(await page.until(riddenTo), OLD);
});

test("a new place that cannot be planned: the error with Try again, and no Start", async () => {
  const page = await pickHome(() => new Response("{}", { status: 500 }));
  await page.until(() => page.all("button", "Try again")[0]);
  assert.equal(start(page), null);
});

test("no signal: the last route can still be started on another ride type, not for another place", async (t) => {
  let signal = true;
  const page = await openGo((body) => {
    if (!signal) throw new TypeError("Failed to fetch");
    return plannedRoute(body.points);
  });
  signal = false;
  t.mock.getter(navigator, "onLine", () => signal);
  await press(page, "New destination");
  await press(page, "Home");
  await page.wait(1500);
  assert.equal(start(page).textContent, "Start ride", "nothing is being planned");
  assert.equal(start(page).getAttribute("aria-disabled"), "true");
  await pressStarts(page);
  assert.equal(riddenTo(), null, "a ride to the old place");
  await press(page, "Undo");
  await press(page, "Ride type Everyday");
  await press(page, "Calm");
  await page.wait(1500);
  await press(page, "Start ride");
  assert.deepEqual(await page.until(riddenTo), OLD);
});

test("the line while planning reads right before a vowel", async () => {
  const page = await pickHome(never);
  assert.match(page.text(), /Planning an Everyday route…/);
});

test("a fixed saved route loaded over another plan starts once it is the one shown", async () => {
  const line = [[-77.05, 38.9], [-77.04, 38.91], [-77.06, 38.94]];
  const row = { id: 7, name: "Commute", source: "plan", distance_m: 5000, preset: "default", created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z", tags: [], fixed: true, archived_at: null };
  const inputs = { hash: "#p=-77.05,38.9;-77.06,38.94&preset=default&v=2", points: [line[0], line[2]], preset: "default", dials: {} };
  const page = await openApp({
    mode: "go",
    hash: PLAN,
    answer: (path, body: any) =>
      path === "/api/me" ? { signed_in: true } : path === "/api/me/routes" ? { routes: [row] } : path === "/api/me/routes/7" ? { gpx: "", line, inputs, answer: plannedRoute(line), ...row } : path === "/api/route" ? plannedRoute(body.points) : null,
  });
  sessionStorage.setItem("routemaker.start-on-computer", "yes");
  await page.until(() => page.all("button", "Start ride")[0]);
  await press(page, "New destination");
  await press(page, "More");
  await press(page, /^Load route/);
  await press(page, /^Commute/);
  await page.wait(1000);
  await press(page, "Start ride");
  assert.deepEqual(await page.until(riddenTo), line[2]);
});

for (const [ends, second] of [
  ["arrives", (body: any) => plannedRoute(body.points)],
  ["fails", () => new Response("{}", { status: 500 })],
] as const) {
  test(`Start pressed, then another place picked whose route ${ends} before the closure check: no ride to the old one`, async () => {
    let settle = () => {};
    const page = await openApp({
      mode: "go",
      hash: PLAN,
      stored: STORED,
      answer: (path, body: any) =>
        path === "/api/me"
          ? { signed_in: false }
          : path === "/api/closures/check"
            ? new Promise((resolve) => (settle = () => resolve({ closures: [] })))
            : path === "/api/route"
              ? toHome(body) ? second(body) : plannedRoute(body.points)
              : null,
    });
    sessionStorage.setItem("routemaker.start-on-computer", "yes");
    await page.until(() => page.all("button", "Start ride")[0]);
    // Ride mode's code in already, as it is a few seconds after opening: nothing else holds the press up.
    page.map.fire("idle");
    await page.wait(4500);
    await press(page, "Start ride");
    await page.until(() => page.asked.some((r) => r.path === "/api/closures/check"));
    await press(page, "New destination");
    await press(page, "Home");
    await page.until(() => (ends === "fails" ? page.all("button", "Try again")[0] : page.asked.some((r) => r.path === "/api/route" && toHome(r.body)) && start(page)?.textContent !== "Planning the route…"));
    settle();
    await page.wait(600);
    assert.equal(riddenTo(), null, "a ride to the old place");
  });
}
