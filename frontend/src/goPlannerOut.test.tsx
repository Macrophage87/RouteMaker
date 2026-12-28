/** Go with the fallback map kept on the phone, as a failsafe (lib/plannerOut.ts): each way the planner can be out, and back. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { gzipSync } from "node:zlib";
import { act } from "react";
import { click } from "./testSupport/render.ts";
import { openApp, plannedRoute, type Page } from "./testSupport/openApp.ts";
import { madeNetwork } from "./testSupport/squareMaps.ts";

const FACTORS = [1, 1, 1, 1.1, 1.3, 1.8, 2.6, 4, 6, 8, 14];
const NETWORK = madeNetwork(24, 14);
/** A crossing of the network, so the plan's points are on its roads. */
const crossing = (col: number, row: number) => [0, 1].map((i) => (NETWORK.nodes[(row * 24 + col) * 2 + i] / 1e6).toFixed(5)).join(",");
const HASH = `#p=${crossing(5, 4)};${crossing(9, 7)}&preset=default&v=2`;
const KEPT = { "routemaker.regionPacks": JSON.stringify([{ id: "made", name: "Made up", buildId: "b", bytes: 1, sha256: "s", levelFactor: FACTORS, key: "made" }]) };
const bytes = new Uint8Array(gzipSync(JSON.stringify(NETWORK))).buffer;
const later = (request: { result?: unknown; onsuccess?: () => void }) => (setImmediate(() => request.onsuccess?.()), request);
const db = { transaction: () => ({ objectStore: () => ({ get: () => later({ result: bytes }), put: () => later({}), getAll: () => later({ result: [] }), getAllKeys: () => later({ result: [] }) }) }), close: () => {}, objectStoreNames: { contains: () => true } };
Object.defineProperty(globalThis, "indexedDB", { configurable: true, value: { open: () => later({ result: db }) } });

const OFFLINE = /^Fallback mode$/;
/** Whether the line is on the page, not only the last one said (the app's live region keeps that). */
const offlineShown = (p: Page) => [...p.container.querySelectorAll("*")].some((el) => !el.children.length && !el.parentElement?.matches(".app") && OFFLINE.test(el.textContent ?? ""));
const page = (status: number) => () => new Response("<html>Sign in</html>", { status });
const lost = () => { throw new TypeError("Failed to fetch"); };
const never = () => new Promise(() => {});
const busy = () => new Response("{}", { status: 503, headers: { "Retry-After": "1" } });
type Way = () => unknown;

async function go(route: Way, health: Way, stored: Record<string, string> = KEPT): Promise<{ page: Page; now: { route: Way; health: Way } }> {
  const now = { route, health };
  const answer = (path: string, body: any) =>
    path === "/api/route" ? (now.route === ok ? plannedRoute(body.points) : now.route()) : path === "/healthz" ? now.health() : path === "/api/me" ? { signed_in: false } : null;
  return { page: await openApp({ mode: "go", hash: HASH, stored, answer }), now };
}
const ok = () => null;
const healthy = () => new Response("ok\n");
const routes = (p: Page) => p.asked.filter((a) => a.path === "/api/route").length;

for (const [what, route, health] of [
  ["no connection", lost, lost],
  ["the routers down, the site up", () => new Response("{}", { status: 502 }), healthy],
  ["the server failing", () => new Response("{}", { status: 500 }), healthy],
  ["a Wi-Fi sign-in page for everything", page(200), page(200)],
  ["a firewall's refusal", page(403), page(403)],
  ["a stalled connection: nothing ever answers", never, lost],
] as const)
  test(`the phone plans the route: ${what}`, async () => {
    const { page } = await go(route, health);
    await page.until(() => offlineShown(page));
    assert.ok(page.all("button", "Start ride")[0]);
  });

test("a busy planner is waited out first, and the phone stands in only when it stays busy", async () => {
  const { page } = await go(busy, healthy);
  await page.until(() => routes(page) === 2);
  assert.ok(!offlineShown(page));
  await page.until(() => offlineShown(page));
  assert.equal(routes(page), 4, "asked as often as before");
});

test("a slow answer from a server that is there is waited for", async () => {
  const { page } = await go(() => new Promise((resolve) => setTimeout(() => resolve(plannedRoute([[-77.4, 38.8], [-77.3, 38.85]])), 7000)), healthy);
  await page.until(() => page.all("button", "Start ride")[0]);
  assert.ok(!offlineShown(page));
});

test("with no map kept, a stalled request is still waited for, and a failure said as before", async () => {
  const { page } = await go(() => new Promise((resolve) => setTimeout(() => resolve(new Response("{}", { status: 502 })), 6500)), lost, {});
  await page.until(() => /Router unavailable/.test(page.text()));
});

test("the planner's own route comes back only once it plans again, quietly till then", async () => {
  const { page, now } = await go(() => new Response("{}", { status: 502 }), healthy);
  await page.until(() => offlineShown(page));
  const back = () => act(async () => void window.dispatchEvent(new Event("online")));
  const before = routes(page);
  await back();
  await page.until(() => routes(page) > before);
  await page.wait(300);
  assert.ok(offlineShown(page));
  assert.equal(routes(page), before + 1, "asked once, the route left as it is");
  now.route = ok;
  await back();
  await page.until(() => page.all("button", "Start ride")[0] && !offlineShown(page));
  assert.match(page.text(), /Fallback mode is off\./);
});

test("a crowded network: the phone's route once a check does not get through, and the planner's, come late, replaces it unasked", async () => {
  let checks = 0;
  const late = () => new Promise((resolve) => setTimeout(() => resolve(plannedRoute([[-77.4, 38.8], [-77.3, 38.85]])), 14_000));
  const { page } = await go(late, () => (++checks === 1 ? healthy() : lost()));
  await page.wait(5500);
  assert.ok(!offlineShown(page), "one check got through");
  await page.until(() => offlineShown(page));
  await page.until(() => page.all("button", "Start ride")[0] && !offlineShown(page));
  assert.equal(routes(page), 1);
});

test("a server that is there but never plans: the phone's route after 20 seconds in all, not a wait without end", { timeout: 40_000 }, async () => {
  const { page } = await go(never, healthy);
  await page.wait(15_000);
  assert.ok(!offlineShown(page), "waited for");
  await page.until(() => offlineShown(page));
});

test("asked to wait longer than a rider would: the phone stands in at once", async () => {
  const { page } = await go(() => new Response("{}", { status: 503, headers: { "Retry-After": "30" } }), healthy);
  await page.until(() => offlineShown(page));
  assert.equal(routes(page), 1);
});

test("a quiet answer for the plan before is never shown for the one asked since", async () => {
  const { page, now } = await go(() => new Response("{}", { status: 502 }), healthy);
  await page.until(() => offlineShown(page));
  // The quiet ask for the first plan is slow; the rider changes the destination meanwhile, with the routers still down.
  let answerFirst = () => {};
  now.route = () => new Promise((resolve) => (answerFirst = () => resolve(plannedRoute([[-77.4, 38.8], [-77.3, 38.85]]))));
  const before = routes(page);
  await act(async () => void window.dispatchEvent(new Event("online")));
  await page.until(() => routes(page) > before);
  now.route = () => new Response("{}", { status: 502 });
  await act(async () => {
    location.hash = `#p=${crossing(5, 4)};${crossing(9, 9)}&preset=default&v=2`;
    window.dispatchEvent(new Event("hashchange"));
  });
  await page.until(() => routes(page) > before + 1);
  await page.until(() => offlineShown(page));
  await act(async () => answerFirst());
  await page.wait(500);
  assert.ok(offlineShown(page), "still the second plan's own route");
});

test("Plan names Fallback mode too, and back in Go the planner is still asked again", async () => {
  const { page, now } = await go(() => new Response("{}", { status: 502 }), healthy);
  await page.until(() => offlineShown(page));
  const mode = async (name: string) => {
    await click([...page.container.querySelectorAll("button")].find((b) => b.textContent?.trim() === name) as HTMLElement);
    await page.wait(200);
  };
  await mode("Plan");
  assert.ok(offlineShown(page), "in Plan");
  await mode("Go");
  assert.ok(offlineShown(page), "in Go");
  now.route = ok;
  await act(async () => void window.dispatchEvent(new Event("online")));
  await page.until(() => page.all("button", "Start ride")[0] && !offlineShown(page));
});
