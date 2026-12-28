/** What the simulated ride's tests share (simulatedRide.test.tsx, simulatedRideStart.test.tsx): the device, a route with a turn, a ride begun. */
import "./browserStorage.ts";
import assert from "node:assert/strict";
import { openApp, plannedRoute, type Page } from "./openApp.ts";
import { click, onComputer, press as pressKey, type } from "./render.ts";
import type { SimRider } from "../sim/simRide.tsx";

export const START = [-77.05, 38.9];
export const CORNER = [-77.05, 38.91];
export const END = [-77.03, 38.91];
export const stretch = (from_m: number, to_m: number, street: string, movement: string | null) => ({ kind: "stretch", from_m, to_m, from_mi: from_m / 1609, to_mi: to_m / 1609, street, tier: 1, facility: "none", turn: movement && { movement, onto: street, control: null, severity: null }, severity: null, text: `${street}.` });
/** North, then right onto Second Street, with the turn 1,112 m along. */
export const turning = () =>
  plannedRoute([START, CORNER, END], {
    distance_m: 2843,
    stress_spans: [{ from_m: 0, to_m: 2843, tier: 1, facility: null }],
    stress_m: { "1": 2843 },
    facility_m: { none: 2843 },
    description: [stretch(0, 1112, "First Street", null), stretch(1112, 2843, "Second Street", "right")],
  });

export const dom = window as unknown as { open: typeof open; routemakerSim?: SimRider };
export let located = 0;
export const geolocation = { watchPosition: () => ++located, clearWatch() {}, getCurrentPosition: () => void ++located };

/** A computer or a phone, with a location of its own that is counted as it is read. */
export function device(computer: boolean) {
  onComputer(computer);
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: geolocation });
  Object.assign(window, { isSecureContext: true });
  located = 0;
}

export const press = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));
/** End ride slid to its end, as on a real ride: no button ends it before the arrival. */
export async function slideToEnd(page: Page) {
  assert.equal(page.all("button", /^(End ride|Done)/).length, 0, "nothing one tap ends");
  const slide = await page.until(() => page.container.querySelector<HTMLInputElement>("input[aria-label='End ride: slide to end']"));
  for (const to of ["25", "50", "75", "100"]) await type(slide, to);
  // The ride is over: the planner is back, and the page has its own location.
  await page.until(() => page.all("button", "Simulate ride")[0]);
  assert.equal(navigator.geolocation, geolocation);
}
export const kept = () => JSON.stringify(Object.entries({ ...localStorage }).sort());
export const key = (name: string) => pressKey(document.body, name);
export const says = (page: Page, words: RegExp) => page.until(() => words.test(page.container.textContent ?? ""));

export async function planned(mode: "go" | "plan", stored: Record<string, string> = {}, answer = (path: string): unknown => (path === "/api/route" ? turning() : null)) {
  const page = await openApp({ mode, stored, hash: `#p=${START.join(",")};${END.join(",")}&preset=default&v=2`, answer });
  await page.until(() => page.all("button", /^(Start|Simulate) ride/)[0]);
  await page.wait(300);
  return page;
}

/** Simulate ride pressed where the browser opens no window: the ride in this one. */
export async function simulated(answer?: (path: string) => unknown, stored?: Record<string, string>) {
  const ride = await simulating(() => planned("plan", stored, answer));
  await says(ride.page, /Second Street/);
  return ride;
}

/** Simulate ride pressed on the page `open` opens. */
export async function simulating(open: () => Promise<Page>) {
  device(true);
  dom.open = () => null;
  const page = await open();
  const before = kept();
  const asked = page.asked.length;
  located = 0;
  await press(page, "Simulate ride");
  await page.until(() => page.all("button", "Next step")[0]);
  return { page, before, sent: () => page.asked.slice(asked).map(({ path }) => path) };
}
