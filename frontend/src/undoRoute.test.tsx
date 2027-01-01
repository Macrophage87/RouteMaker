/** Undo, Redo and a route planned a while ago (lib/routeMemory.ts), in the whole App: shown at once, and checked for closures since. */
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { openApp, openPoints, plannedRoute, type Page } from "./testSupport/openApp.ts";
import { click, nameOf } from "./testSupport/render.ts";

const HASH = "#p=-77.04340,38.90960;-77.00630,38.89730&preset=default&v=2";
const NOTE = "Closures on this route now.";
const CLOSURE = { id: "c1", kind: "closed", road: "Main Street", from_m: 700, to_m: 900, end: null, source: "x", text: "Main Street, closed." };
const realNow = Date.now;
// A Tuesday, 11:00 in Washington, so no ride time or day turns during a test.
let clock = Date.parse("2026-12-15T16:00:00Z") - realNow();
const later = (minutes: number) => void (clock += minutes * 60_000);
Date.now = () => realNow() + clock;
afterEach(() => void Reflect.deleteProperty(navigator, "onLine"));

const tap = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));
const plans = (page: Page) => page.asked.filter((r) => r.path === "/api/route" && r.body.candidates !== false);
const checks = (page: Page) => page.asked.filter((r) => r.path === "/api/closures/check");
/** The line beside the route, with Update route (not the spoken one, which stays in its region). */
const noted = (page: Page) => page.container.querySelector(".saved-note")?.textContent?.includes(NOTE) ?? false;
/** The distance shown says which answer it is: the nth planned is n + 10 miles long. */
const shows = (page: Page, n: number) => new RegExp(`\\b${n + 10}(\\.0)? mi`).test(page.text());
const swap = async (page: Page) => {
  await tap(page, /^From /);
  await tap(page, "Swap");
  await click([...page.container.querySelectorAll("#sheet-points button")].find((b) => nameOf(b) === "Close")!);
};
/** An answer a moment later, as a full plan's is. */
const soon = <T,>(answer: T) => new Promise<T>((resolve) => setTimeout(resolve, 100, answer));
type Made = (body: any, n: number) => unknown;
async function open({ made = () => ({}), closures = () => [] as object[] | null, mode = "go" as "go" | "plan", stored = {} }: { made?: Made; closures?: () => object[] | null; mode?: "go" | "plan"; stored?: Record<string, string> } = {}) {
  let n = 0;
  const page = await openApp({
    mode,
    stored,
    hash: HASH,
    answer: async (path, body: any) => {
      if (path === "/api/me") return { signed_in: false };
      if (path === "/api/closures/check") {
        const found = closures();
        return found && { closures: found, unchecked: null };
      }
      if (path !== "/api/route") return null;
      n += 1;
      const extra = await made(body, n);
      return extra instanceof Response ? extra : plannedRoute(body.points, { distance_m: (n + 10) * 1609.344, ...(extra as object) });
    },
  });
  // Go's full plan may have taken its first route's place already.
  await page.until(() => shows(page, 1) || shows(page, 2));
  return page;
}

test("Undo and Redo after 3 minutes show their routes with nothing planned again", async () => {
  const page = await open();
  await swap(page);
  await page.until(() => shows(page, 2));
  later(3);
  await tap(page, "Undo");
  await page.wait(0);
  assert.ok(shows(page, 1), "at once, before the 0.3 s an edit waits");
  await tap(page, "Redo");
  await page.wait(0);
  assert.ok(shows(page, 2));
  await page.wait(600);
  assert.equal(plans(page).length, 2);
  assert.ok(!noted(page));
  // Past half an hour it is planned again.
  later(31);
  await tap(page, "Undo");
  await page.until(() => shows(page, 3));
  assert.equal(plans(page).length, 3);
});

test("the X, then Undo: the same route at once", async () => {
  const page = await open();
  later(3);
  await tap(page, "New destination");
  await page.until(() => !shows(page, 1));
  await tap(page, "Undo");
  await page.wait(0);
  assert.ok(shows(page, 1));
  await page.wait(600);
  assert.equal(plans(page).length, 1);
});

test("Undo while the change is still being planned does not wait for it", async () => {
  const page = await open({ made: (_body, n) => (n === 2 ? new Promise(() => {}) : {}) });
  await swap(page);
  await page.until(() => plans(page).length === 2);
  await tap(page, "Undo");
  await page.wait(0);
  assert.ok(shows(page, 1));
  assert.ok(page.all("button", "Start ride")[0]);
  await page.until(() => page.asked.some((r) => r.path === "/api/route/cancel"));
  // And the next edit is planned as ever.
  await swap(page);
  await page.until(() => shows(page, 3));
});

test("a closure begun since: said with Update route, the route left as it is; Update route plans afresh", async () => {
  let closed: object[] = [];
  const page = await open({ closures: () => closed });
  await swap(page);
  await page.until(() => shows(page, 2));
  closed = [CLOSURE];
  later(1);
  await tap(page, "Undo");
  await page.until(() => noted(page));
  assert.ok(shows(page, 1), "not swapped under the rider");
  assert.equal(page.all("dialog").length, 0, "nothing in the way of the next edit");
  const sent = checks(page).at(-1)!.body;
  assert.deepEqual(sent.line, [[-77.0434, 38.9096], [-77.0063, 38.8973]]);
  await tap(page, "Update route");
  await page.until(() => shows(page, 3));
  assert.ok(!noted(page));
});

test("a route found closed is not shown from memory again", async () => {
  let closed: object[] = [];
  const page = await open({ closures: () => closed });
  await swap(page);
  await page.until(() => shows(page, 2));
  closed = [CLOSURE];
  await tap(page, "Undo");
  await page.until(() => noted(page));
  closed = [];
  await tap(page, "Redo");
  await page.until(() => shows(page, 2));
  assert.ok(!noted(page));
  await tap(page, "Undo");
  await page.until(() => shows(page, 3));
  assert.ok(!noted(page), "the note was the old route's");
});

test("a closure the plan already showed on its route is not news", async () => {
  const row = { id: "c1", kind: "closed", severity: "red", title: "Closed", source: "x", source_name: "x", url: null, road: null, when_text: "", start: null, end: null, effect: "on_route", delay_s: null, effect_text: "", can_bypass: false, bypassed: false, from_m: 700, to_m: 900, point: [-77.03, 38.9], line: [] };
  let closed: object[] = [];
  const page = await open({ made: () => ({ work_zones: { closures: [row], notices: [] } }), closures: () => closed });
  await swap(page);
  await page.until(() => shows(page, 2));
  const before = checks(page).length;
  closed = [CLOSURE];
  await tap(page, "Undo");
  await page.until(() => checks(page).length > before);
  await page.wait(200);
  assert.ok(shows(page, 1));
  assert.ok(!noted(page));
});

test("with no signal the route still comes back, and is checked once the signal returns", async () => {
  let signal = true;
  const page = await open({
    closures: () => {
      if (!signal) throw new TypeError("Failed to fetch");
      return checks(page).length > 1 ? [CLOSURE] : [];
    },
  });
  const set = async (on: boolean) => {
    signal = on;
    Object.defineProperty(navigator, "onLine", { configurable: true, value: on });
    await act(async () => void window.dispatchEvent(new Event(on ? "online" : "offline")));
  };
  await swap(page);
  await page.until(() => shows(page, 2));
  await set(false);
  await tap(page, "Undo");
  await page.wait(300);
  assert.ok(shows(page, 1));
  assert.ok(!noted(page));
  await set(true);
  await page.until(() => noted(page));
  assert.equal(plans(page).length, 2);
});

test("Go's first route is never the one remembered: its full plan is", async () => {
  const page = await open({ made: (body) => (body.quick ? { provisional: true } : soon({})) });
  await page.until(() => shows(page, 2));
  await swap(page);
  await page.until(() => shows(page, 4));
  await tap(page, "Undo");
  await page.wait(600);
  assert.ok(shows(page, 2));
  assert.equal(plans(page).length, 4, "no first route and no full plan asked for");
});

test("an answer cut short, and one refused, are planned again", async () => {
  const page = await open({
    made: (_body, n) => (n === 1 ? { calm_search: { rate: 0, rounds: 1, excluded: 0, limited: "time", later: "tok" } } : n === 2 ? new Response("{}", { status: 422 }) : {}),
  });
  await swap(page);
  await page.until(() => plans(page).length === 2);
  await page.wait(300);
  await tap(page, "Undo");
  await page.until(() => shows(page, 3));
  await tap(page, "Redo");
  await page.until(() => shows(page, 4));
});

test("a finished answer whose later look is over: shown again, asked about once, no calmer offer", async () => {
  const page = await open({ made: (_body, n) => (n === 1 ? { calm_search: { rate: 0, rounds: 1, excluded: 0, limited: "span", later: "tok" } } : {}) });
  await swap(page);
  await page.until(() => shows(page, 2));
  await tap(page, "Undo");
  await page.wait(300);
  assert.ok(shows(page, 1));
  await page.until(() => page.asked.some((r) => r.path === "/api/route/calmer/tok"));
  await page.wait(300);
  assert.equal(page.all("button", /^Use it/).length, 0);
  assert.equal(plans(page).length, 2);
});

test("Plan: Route pressed for a plan Undo brought back shows it at once", async () => {
  const page = await open({ mode: "plan" });
  await openPoints(page);
  await tap(page, "Swap");
  await tap(page, "Update route");
  await page.wait(0);
  assert.equal(plans(page).length, 2, "a press goes at once, with no wait for more edits");
  await page.until(() => shows(page, 2));
  later(4);
  await tap(page, "Undo");
  await tap(page, "Update route");
  await page.wait(0);
  assert.ok(shows(page, 1));
  await page.wait(500);
  assert.equal(plans(page).length, 2);
});
