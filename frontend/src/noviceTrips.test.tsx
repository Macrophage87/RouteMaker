/** Calm where a busy road is kept: its two transit trips, found in the background from a planner that may be busy. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute, type Answer, type Page } from "./testSupport/openApp.ts";

const ENDS = "#p=-77.03000,38.91000;-77.02000,38.92000&preset=novice&v=2";
const NOVICE = { busy_m: 640, busiest: { name: "16th Street Northwest", metres: 640, level: 3 }, over_ceiling: false, transit: true };
const TRIPS = ["bike-transit", "bikeshare-transit"];

const busy = (retryAfter = "1") => new Response(JSON.stringify({ error: "The planner is busy; try again in a few seconds." }), { status: 503, headers: { "Retry-After": retryAfter } });
const trip = (body: any, minutes: number) => plannedRoute(body.points, { preset: body.preset, transit: { minutes } });

/** The site, `answer` planning each transit trip; what each says, most at once, and what was asked. */
const open = async (answer: (body: any, n: number) => unknown) => {
  const seen = { now: 0, most: 0, asked: [] as string[] };
  const site: Answer = async (path, body: any) => {
    if (path !== "/api/route") return null;
    if (!TRIPS.includes(body.preset)) return plannedRoute(body.points, { preset: body.preset, novice: NOVICE });
    seen.asked.push(body.preset);
    seen.now += 1;
    seen.most = Math.max(seen.most, seen.now);
    await new Promise((resolve) => setTimeout(resolve, 60));
    seen.now -= 1;
    return answer(body, seen.asked.filter((p) => p === body.preset).length);
  };
  const page = await openApp({ mode: "go", hash: ENDS, answer: site });
  return { page, seen };
};
const notes = () => [...document.querySelectorAll(".novice-trip-note")].map((n) => n.textContent);
const settled = (page: Page) => page.until(() => notes().length === 2 && notes().every((n) => n !== "Finding…") && notes());

test("a busy planner is asked once more after its Retry-After, one trip at a time, and the trip found is shown", async () => {
  const { page, seen } = await open((body, n) => (body.preset === "bikeshare-transit" && n === 1 ? busy() : trip(body, body.preset === "bike-transit" ? 34 : 41)));
  assert.deepEqual(await settled(page), ["About 34 min", "About 41 min"]);
  assert.equal(seen.most, 1, "one at a time");
  assert.deepEqual(seen.asked, ["bike-transit", "bikeshare-transit", "bikeshare-transit"]);
  await page.unmount();
});

test("still busy, or no answer: not said as no trip; a trip the planner looked for and did not find is", async () => {
  const { page, seen } = await open((body) => (body.preset === "bikeshare-transit" ? busy() : new Response(JSON.stringify({ error: "No trip.", code: "no_transit" }), { status: 422 })));
  assert.deepEqual(await settled(page), ["None now", "Not checked"]);
  assert.match(page.text(), /Not checked just now; it would avoid 16th Street Northwest/);
  assert.equal(seen.asked.length, 3, "asked once more, not again and again");
  await page.unmount();
});

test("the page left, or another ride type, while a busy planner is waited out: it is not asked again", async () => {
  const { page, seen } = await open(() => busy());
  await page.until(() => seen.asked.length > 0);
  await page.unmount();
  const asked = seen.asked.length;
  assert.ok(asked < 4, "left before both trips were asked for twice");
  await new Promise((resolve) => setTimeout(resolve, 1500));
  assert.equal(seen.asked.length, asked);
});
