/** A leader's Broadcast link opened on a phone, in the whole page: the ride starts by itself and asks about the dot. */
import { test, type TestContext } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute } from "./testSupport/openApp.ts";
import { click } from "./testSupport/render.ts";

const LINE = [[-77.0434, 38.9096], [-77.0063, 38.8973]];
const PLAN = "#p=-77.04340,38.90960;-77.00630,38.89730&preset=default&v=2";
const ID = "b".repeat(32);
const SHARED = { source: "plan", name: "A friend's ride", line: LINE, distance_m: 5000, inputs: { hash: PLAN, points: [] }, answer: plannedRoute(LINE), gpx: "" };

/** The link opened on a phone, its shared line answered slower than the page's first plan, as over a network. */
async function opened(t: TestContext, hash: string, shared: Record<string, unknown>, today: (body: any) => unknown = (body) => plannedRoute(body.points)) {
  const real = globalThis.matchMedia;
  t.mock.method(globalThis, "matchMedia", (query: string) => (query === "(pointer: coarse)" ? { matches: true, media: query, addEventListener() {}, removeEventListener() {} } : real.call(window, query)));
  // The rider at the start, so the ride names its street.
  const coords = { longitude: LINE[0][0], latitude: LINE[0][1], accuracy: 5, heading: null, speed: 0 };
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: { watchPosition: (ok: (fix: unknown) => void) => (setTimeout(() => ok({ coords, timestamp: Date.now() }), 0), 1), clearWatch() {}, getCurrentPosition() {} } });
  Object.assign(window, { isSecureContext: true });
  return openApp({
    hash,
    answer: async (path, body: any) => {
      if (path === `/api/shared-routes/${ID}`) {
        await new Promise((resolve) => setTimeout(resolve, 1000));
        return { id: ID, ...SHARED, ...shared };
      }
      return path === "/api/me" ? { signed_in: false } : path === "/api/route" ? today(body) : null;
    },
  });
}

/** The phone app's bridge, as the app puts it in the page before the site loads: a browser starts no ride over 30 miles. */
const APP = { isNativePlatform: () => true, getPlatform: () => "android", nativePromise: () => new Promise(() => {}), nativeCallback: () => "1" };

/** A ride of a loop, and one over the 124 miles a line can be followed for: neither is asked again for today's directions. */
const LOOP = [LINE[0], LINE[1], [-77.02, 38.93], LINE[0]];
const LOOP_PLAN = "#p=-77.04340,38.90960;-77.00630,38.89730;-77.02000,38.93000&preset=default&v=2&loop=1";
const LONG = [LINE[0], ...Array.from({ length: 80 }, (_, i) => [i % 2 ? -77.0434 : -77.0063, 38.9]), LINE[1]];
const KINDS: [string, string, Record<string, unknown>][] = [
  ["a route", PLAN, {}],
  ["a loop", LOOP_PLAN, { line: LOOP, answer: plannedRoute(LOOP), inputs: { hash: LOOP_PLAN, points: [] } }],
  ["a ride over 124 miles", PLAN, { line: LONG, distance_m: 257_000, answer: plannedRoute(LONG, { distance_m: 257_000 }) }],
];

for (const [kind, plan, shared] of KINDS) {
  test(`${kind}: a broadcast link opened on a phone starts the ride with no press, and asks Show me as a dot?`, async (t) => {
    const inApp = !!shared.distance_m;
    if (inApp) Object.assign(globalThis, { Capacitor: APP });
    t.after(() => Reflect.deleteProperty(globalThis, "Capacitor"));
    const page = await opened(t, `${plan}&route=${ID}&ride=1&lead=${"B".repeat(21)}A&k=${"C".repeat(21)}A`, shared);
    await page.until(() => page.container.querySelector(".ride-slide-range"));
    await page.until(() => /Show me as a dot to others on this ride\?/.test(document.body.textContent!));
    // The app hands no route file on, so its question carries no route.
    if (!inApp) await page.until(() => /Joined the ride "A friend's ride"/.test(page.all("dialog")[0].textContent!));
    assert.equal(page.all("dialog").length, 1, "one dialog");
    await page.unmount();
  });
}

test("a link shared as a ride is still one once today's directions arrive for it: Start asks Show me as a dot?", async (t) => {
  const street = (name: string) => ({ description: [{ kind: "stretch", from_m: 0, to_m: 5000, from_mi: 0, to_mi: 3.1, street: name, tier: 1, facility: "none", turn: null, severity: null, text: `${name}.` }] });
  const page = await opened(t, `${PLAN}&route=${ID}&ride=1`, { answer: plannedRoute(LINE, street("Old Street")) }, (body) => plannedRoute(body.points, { ...street("New Street"), follows_file: !!body.follow }));
  // Today's directions, then today's map, which is asked once they are shown.
  await page.until(() => page.asked.filter(({ path }) => path === "/api/route").map(({ body }) => !!body.follow).join() === "true,false");
  await click(await page.until(() => page.all("button", "Start ride")[0]));
  await page.until(() => page.container.querySelector(".ride-slide-range"));
  await page.until(() => /New Street/.test(page.container.textContent!));
  await page.until(() => /Show me as a dot to others on this ride\?/.test(document.body.textContent!));
  await page.unmount();
});
