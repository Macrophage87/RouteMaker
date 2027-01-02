/** Trips over 124 mi in the whole App (testSupport/openApp.ts): nothing of them without the planner's `very_long`; Go
 * hands the trip to Plan; a link starts nothing; Load route lists them; and a finished one opens without planning. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute, type Answer, type Page } from "./testSupport/openApp.ts";
import { click } from "./testSupport/render.ts";

const HOME = [-77.04, 38.9];
const BOSTON = [-71.06, 42.36];
const HASH = "#p=-77.04000,38.90000;-71.06000,42.36000&preset=default";
const LINE = [HOME, [-75.1, 39.9], [-73, 41.2], BOSTON];
const planning = { id: "9f", state: "planning", names: ["Home", "Boston"], preset: "default", done: 2, of: 14, paused: false, waiting: false, minutes_left: 9, expires_at: null, error: null, picked: 0, nights: [], totals: {}, ways: [] };
const done = { ...planning, state: "done", done: 14, minutes_left: null, expires_at: new Date(Date.now() + 4.5 * 86_400_000).toISOString(), totals: { distance_m: 1_001_000, climb_m: 7000, busy_m: 19_000, plain: 0 } };
// As core.long_trips.route gives it, its link as _link writes one.
const finished: Record<string, any> = {
  name: "Home to Boston",
  source: "plan",
  fixed: true,
  distance_m: 1_001_000,
  line: LINE,
  inputs: { hash: `${HASH}&v=2&stress=70&hills=0`, points: [HOME, BOSTON], preset: "default", dials: { stress: 70, hills: 0 } },
  answer: plannedRoute(LINE, { distance_m: 1_001_000 }),
  gpx: "",
  tags: [],
};
const DRAFT = { id: "b".repeat(32), name: "Home to Boston", source: "plan", distance_m: 1_001_000, preset: "default", created_at: new Date().toISOString(), expires_at: done.expires_at };
const TOO_LONG = "the route is longer than 124 mi (200 km) in straight lines, which is too long to plan in one request; split it into shorter parts";

function site({ on = true, home = false, end = true, trips = [] as unknown[], drafts = [] as unknown[], out = false } = {}) {
  const saved: any[] = [];
  const answer: Answer = (path, body: any) => {
    if (path === "/api/coverage") return { type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [[[-83, 36], [-66, 36], [-66, 48], [-83, 48], [-83, 36]]] } };
    if (path === "/api/me") return { signed_in: true, sign_in: true, long_trips: on };
    if (path === "/api/me/go") return { open_in: "last", ride: null, home: home ? { lon: HOME[0], lat: HOME[1], label: "1 Main St" } : null };
    if (path === "/api/me/places") return { places: end ? [{ lon: BOSTON[0], lat: BOSTON[1], label: "Boston" }] : [] };
    if (path === "/api/closures/check") return { closures: [], unchecked: null };
    if (path === "/api/route") return new Response(JSON.stringify({ error: TOO_LONG, ...(on ? { code: "very_long" } : {}) }), { status: 400 });
    if (path === "/api/me/routes" && body) return saved.push(body), { id: 1, name: body.name, source: "plan", distance_m: body.distance_m, created_at: "2027-01-02T00:00:00Z", updated_at: "2027-01-02T00:00:00Z", tags: [], fixed: body.fixed };
    if (path === "/api/me/routes") return { routes: [] };
    if (path === "/api/me/drafts") return { drafts };
    if (path.startsWith("/api/shared-routes/")) return { ...finished, id: DRAFT.id, fixed: undefined, draft_until: done.expires_at };
    if (out && path.startsWith("/api/me/long-trips")) return new Response(JSON.stringify({ code: "signed_out" }), { status: 401 });
    if (!on) return path.startsWith("/api/me/long-trips") ? new Response("{}", { status: 404 }) : null;
    if (path === "/api/me/long-trips" && body) return { id: "9f", state: "finding" };
    if (path === "/api/me/long-trips") return trips;
    if (path === "/api/me/long-trips/9f") return { ...planning, ways: [{ n: 0, named_for: "own", name: "", distance_m: 1, climb_m: 1, busy_m: 1, ferries: 0, ferry_m: 0, line: "" }] };
    return path === "/api/me/long-trips/9f/route" ? finished : null;
  };
  return { answer, saved };
}
const press = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));
const started = (page: Page) => page.asked.filter((r) => r.path === "/api/me/long-trips" && r.body);
const planned = (page: Page) => page.asked.filter((r) => r.path === "/api/route").length;

test("where the server plans no long trips, the refusal is the planner's own and nothing else is asked", async () => {
  const page = await openApp({ mode: "plan", hash: HASH, answer: site({ on: false }).answer });
  await page.until(() => /Too long to plan\./.test(page.text()));
  assert.match(page.text(), /The route is longer than 124 mi/);
  assert.ok(!page.asked.some((r) => r.path.includes("long-trips")));
  assert.equal(page.all("button", "Plan this trip").length, 0);
});

test("nor does Load route ask for any, or a long route opened widen the map", async () => {
  const page = await openApp({ mode: "plan", answer: site({ on: false, drafts: [DRAFT] }).answer });
  const widest: number[] = [];
  page.map.setMinZoom = (zoom: number) => widest.push(zoom);
  await press(page, /^Load route/);
  await press(page, /^Home to Boston/);
  await page.until(() => page.all("dialog", "Load route").length === 0);
  await page.wait(300);
  assert.ok(!page.asked.some((r) => r.path.includes("long-trips")));
  assert.deepEqual(widest, []);
});

test("Go: one line and Open Plan, which keeps the trip", async () => {
  const page = await openApp({ mode: "go", hash: HASH, answer: site({ home: true }).answer });
  await page.until(() => /Over 124 mi is planned in Plan, from a start you pick\./.test(page.text()));
  assert.equal(page.all("button", "Try again").length, 0);
  await press(page, "Open Plan");
  // From Home to a favorite, which count as picked: one press away, and not pressed for the rider.
  await page.until(() => page.all("button", "Plan this trip")[0]);
  assert.match(page.text(), /Home to /);
  assert.equal(started(page).length, 0);
  assert.equal(planned(page), 1);
});

test("a link whose start or end the rider never picked starts nothing and says what to do", async () => {
  const page = await openApp({ mode: "plan", hash: HASH, answer: site().answer });
  await page.until(() => /Pick a start from search or the map\. Very long trips can't start from your location\./.test(page.text()));
  assert.equal(page.all("button", "Plan this trip").length, 0);
  assert.equal(started(page).length, 0);
  await page.unmount();
  const there = await openApp({ mode: "plan", hash: HASH, answer: site({ home: true, end: false }).answer });
  await there.until(() => /Pick an end from search or the map\. Very long trips can't end at your location\./.test(there.text()));
  assert.equal(there.all("button", "Plan this trip").length, 0);
});

test("Plan this trip sends the plan as Route would, and the card follows it; Route has nothing more to ask", async () => {
  const page = await openApp({ mode: "plan", hash: HASH, answer: site({ home: true, trips: [planning] }).answer });
  await press(page, "Plan this trip");
  const [{ body }] = await page.until(() => started(page).length > 0 && started(page));
  assert.deepEqual([body.plan.points, body.plan.preset, body.places, body.names[0]], [[HOME, BOSTON], "default", "picked", "Home"]);
  await page.until(() => /Stretch 3 of 14/.test(page.text()));
  assert.equal(page.all("button", "Route").length, 0);
  assert.equal(started(page).length, 1);
});

test("Load route lists a trip under way on top, and a tap shows its card in Plan, from Go too", async () => {
  const page = await openApp({ mode: "go", answer: site({ trips: [planning] }).answer });
  await press(page, /^More/);
  await press(page, "Load route");
  await press(page, /^Home to Boston ?Stretch 3 of 14$/);
  await page.until(() => /About 9 min left/.test(page.text()));
  assert.equal(document.activeElement?.textContent, "Home to Boston");
  assert.equal(planned(page), 0);
  assert.equal(started(page).length, 0);
});

test("a finished trip opens as a fixed route with no plan asked for, and Save offers it fixed", async () => {
  for (const mode of ["go", "plan"] as const) {
    const { answer, saved } = site({ trips: [done] });
    const page = await openApp({ mode, answer });
    if (mode === "go") await press(page, /^More/);
    await press(page, /^Load route/);
    await press(page, /^Home to Boston ?622 mi · ?5 days left$/);
    await page.until(() => page.asked.some((r) => r.path === "/api/me/long-trips/9f/route"));
    await page.until(() => /62[0-9]/.test(page.text()) && page.all("dialog", "Load route").length === 0);
    await page.wait(1500);
    assert.equal(planned(page), 0, mode);
    assert.ok(!page.asked.some((r) => r.path.startsWith("/api/route")), mode);
    if (mode === "plan") {
      await press(page, "Save & load");
      await press(page, "Save route");
      const form = await page.until(() => page.container.querySelector<HTMLElement>(".save-route-form"));
      assert.equal(form.querySelector<HTMLInputElement>("input[type=checkbox]")!.checked, true);
      await click(form.querySelector<HTMLElement>("button[type=submit]")!);
      assert.equal((await page.until(() => saved[0])).fixed, true);
    }
    await page.unmount();
  }
});

test("an assistant's finished trip is one row, its draft's, and opens fixed though its link does not say so", async () => {
  const page = await openApp({ mode: "plan", answer: site({ trips: [{ ...done, drafted: true }], drafts: [DRAFT] }).answer });
  await press(page, /^Load route/);
  await page.until(() => page.all("button", /^Home to Boston/)[0]);
  await page.wait(300);
  assert.deepEqual(page.all("button", /^Home to Boston/).map((b) => b.textContent!.replace(/\s+/g, " ")), ["Home to Boston622.0 mi · Draft, 5 days left"]);
  await press(page, /^Home to Boston/);
  await page.until(() => page.all("dialog", "Load route").length === 0 && /62[0-9]/.test(page.text()));
  await page.wait(1500);
  assert.ok(!page.asked.some((r) => r.path.startsWith("/api/route")), "never planned again");
  await press(page, "Save & load");
  await press(page, "Save route");
  const form = await page.until(() => page.container.querySelector<HTMLElement>(".save-route-form"));
  assert.equal(form.querySelector<HTMLInputElement>("input[type=checkbox]")!.checked, true);
});

test("Delete on a finished trip's row, with Undo in its place; gone once the popup closes", async () => {
  const page = await openApp({ mode: "plan", answer: site({ trips: [done, { ...planning, id: "7a" }] }).answer });
  await press(page, /^Load route/);
  await press(page, "Delete Home to Boston");
  const reads = () => page.asked.filter((r) => r.path === "/api/me/long-trips/9f").length;
  assert.equal(document.activeElement?.textContent, "Undo");
  await press(page, "Undo");
  assert.ok(page.all("button", "Delete Home to Boston")[0], "back; the one under way has no Delete of its own");
  assert.equal(reads(), 0);
  await press(page, "Delete Home to Boston");
  await press(page, "Close");
  await page.until(() => reads() === 1);
});

test("a trip whose sign-in ended keeps its place across the sign-in", async () => {
  const page = await openApp({ mode: "plan", tab: { "routemaker.trip-before-sign-in": "9f" }, answer: site({ out: true }).answer });
  await page.until(() => /Sign in to see this trip\./.test(page.text()));
  assert.equal(sessionStorage.getItem("routemaker.trip-before-sign-in"), null, "read once");
  const link = page.container.querySelector<HTMLElement>(".long-trip a")!;
  link.addEventListener("click", (e) => e.preventDefault());
  await click(link);
  assert.equal(sessionStorage.getItem("routemaker.trip-before-sign-in"), "9f");
  await page.unmount();
  const back = await openApp({ mode: "plan", tab: { "routemaker.trip-before-sign-in": "9f" }, answer: site({ trips: [planning] }).answer });
  await back.until(() => /Stretch 3 of 14/.test(back.text()));
});
