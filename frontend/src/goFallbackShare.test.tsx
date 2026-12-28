/** Go in fallback mode on Bikeshare and on the transit ride types: the docks and stations kept with the map, and what is said. Made-up places only. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { openApp, plannedRoute, type Page } from "./testSupport/openApp.ts";
import { cutSquares, filesOf, madeNetwork } from "./testSupport/squareMaps.ts";
import type { SquarePlaces } from "./lib/offlinePlaces.ts";

const FACTORS = [1, 1, 1, 1.1, 1.3, 1.8, 2.6, 4, 6, 8, 14];
const NETWORK = madeNetwork(24, 14);
const FILES = filesOf(cutSquares(NETWORK));
const crossing = (col: number, row: number) => [0, 1].map((i) => NETWORK.nodes[(row * 24 + col) * 2 + i] / 1e6) as [number, number];
const near = ([lon, lat]: [number, number], by = 0.001): [number, number] => [lon + by, lat];
const [FROM, TO] = [crossing(5, 4), crossing(9, 7)];
const hash = (preset: string, to = TO) => `#p=${[FROM, to].map((p) => p.map((v) => v.toFixed(5)).join(",")).join(";")}&preset=${preset}&v=2`;
const KEPT = {
  "routemaker.regionPacks": JSON.stringify([
    { id: "made", name: "Made up", buildId: "b", bytes: 1, sha256: "s", levelFactor: FACTORS, levelFactors: { bikeshare: FACTORS, "bike-transit": FACTORS, default: FACTORS }, key: "made", squares: Object.fromEntries(Object.entries(FILES).map(([id, f]) => [id, [f.byteLength, id]])) },
  ]),
};
const PLACES: SquarePlaces = {
  systems: [{ id: "made", name: "Made Bikeshare", ebikes: true, classic: true }],
  docks: [
    [0, "a", "Elm St dock", ...near(FROM)],
    [0, "b", "Oak St dock", ...near(FROM, 0.004)],
    [0, "z", "Mill St dock", ...near(TO)],
  ],
  stop_systems: ["Made Rail"],
  stops: [[0, "Mill Station", ...crossing(12, 7), "rail", "yes"]],
};
const squareOf = ([lon, lat]: [number, number]) => `${Math.floor(lon / 0.25)}_${Math.floor(lat / 0.25)}`;

const later = (request: { result?: unknown; onsuccess?: () => void }) => (setImmediate(() => request.onsuccess?.()), request);
/** The phone's databases: the map's squares, and in their own the places kept with them. */
const kept = (name: string, key: string) => (name === "routemaker-offline-places" ? (key === squareOf(FROM) ? PLACES : undefined) : FILES[key] && new Uint8Array(FILES[key]).buffer);
const db = (name: string) => ({ transaction: () => ({ objectStore: () => ({ get: (key: string) => later({ result: kept(name, key) }), put: () => later({}), getAll: () => later({ result: [] }), getAllKeys: () => later({ result: [] }) }) }), close: () => {}, objectStoreNames: { contains: () => true } });
Object.defineProperty(globalThis, "indexedDB", { configurable: true, value: { open: (name: string) => later({ result: db(name) }) } });

let routersUp = false;
const open = (preset: string, to?: [number, number]) =>
  openApp({ mode: "go", hash: hash(preset, to), stored: KEPT, answer: (path, body: any) => (path === "/api/route" ? routersUp ? plannedRoute(body.points, { preset }) : new Response("{}", { status: 502 }) : path === "/healthz" ? new Response("ok\n") : path === "/api/me" ? { signed_in: false } : null) });
const started = (p: Page) => p.all("button", "Start ride")[0];

test("Bikeshare in fallback mode: the phone's trip by the kept docks, its counts said to be unknown", async () => {
  const page = await open("bikeshare");
  await page.until(() => started(page));
  assert.match(page.text(), /Fallback mode/);
  assert.match(page.text(), /Elm St dock/);
  assert.match(page.text(), /Mill St dock/);
  assert.match(page.text(), /Bike counts unknown\./);
  assert.doesNotMatch(page.text(), /\b0 (bikes|classic|e-bikes|open docks)/);
});

test("own bike + transit in fallback mode: said that times need a connection, and a ride to a station is planned", async () => {
  const page = await open("bike-transit");
  await page.until(() => /Train and bus times need a connection\. You can plan a ride to a station\./.test(page.text()));
  assert.ok(!started(page));
  assert.ok(page.all("button", "Try again")[0], "still the rider's to ask again");
  routersUp = true;
  await act(async () => void window.dispatchEvent(new Event("online")));
  await page.until(() => started(page));
  routersUp = false;
  assert.doesNotMatch(page.text(), /Train and bus times need a connection/, "our server's trip, unasked");
});

test("own bike + transit to a kept station in fallback mode: the ride there, no times", async () => {
  const page = await open("bike-transit", crossing(12, 7));
  await page.until(() => started(page));
  assert.match(page.text(), /Train and bus times need a connection\. Planned on this phone/);
});

test("a trip on foot + transit offers no ride to a station", async () => {
  const page = await open("walk-transit");
  await page.until(() => /Train and bus times need a connection\./.test(page.text()));
  assert.doesNotMatch(page.text(), /You can plan a ride to a station/);
});
