// Campsites in a ride's Detour and Roam's Nearby (lib/detourSearch.ts), rendered: the button and the typed word list the
// nearest, each with what a tired rider chooses by.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { click, render, type, type Screen } from "./testSupport/render.ts";
import type { RouteResponse } from "./lib/api.ts";
import { startDials } from "./lib/dials.ts";
import type { LonLat } from "./lib/geo.ts";
import type { NearestPlace } from "./lib/nearest.ts";
import { readRidePrefs } from "./lib/rideOutput.ts";
import { RideMode } from "./RideMode.tsx";
import { RoamMode } from "./RoamMode.tsx";

const LINE: LonLat[] = Array.from({ length: 50 }, (_, i) => [-77.05 + i * 0.0005, 38.9]);
const ROUTE = {
  geometry: { type: "LineString", coordinates: LINE },
  distance_m: 2150,
  duration_s: 500,
  preset: "default",
  stress_spans: [{ from_m: 0, to_m: 2150, tier: 2, facility: null }],
  description: [],
  steps: [],
} as unknown as RouteResponse;
const fix = { coords: { longitude: LINE[0][0], latitude: LINE[0][1], accuracy: 5, heading: 90, speed: 4 }, timestamp: Date.now() };
const geoEnv = { isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => (setTimeout(() => ok(fix), 0), 1), clearWatch: () => {}, getCurrentPosition: () => {} } } as never;
const CAMPS: NearestPlace[] = [
  { id: "a", kind: "water", point: LINE[40], title: "Swains Lock", details: ["Hiker-biker. Free. First come.", "Water off until mid-April."] },
  { id: "b", kind: "water", point: LINE[20], title: "Lake Farm", details: ["Paid. Reservation required.", "Drinking water."], notTonight: "Reservation required." },
];

const realFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = realFetch;
});

const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 50)));

async function searchCampsite(screen: Screen, menu: RegExp) {
  await settle();
  await click(screen.button(menu));
  await type(screen.get("searchbox", "Search"), "campsite");
  await click(screen.button("Find"));
  await settle();
  return [...screen.container.querySelectorAll(".nearest-list li")];
}

const answerNearest = () => {
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (url !== "/api/nearest") return new Response("{}", { status: 404 });
    const { points } = JSON.parse(String(init?.body)) as { points: LonLat[] };
    return new Response(JSON.stringify({ by: "riding", places: points.slice(1).map((p) => ({ distance_m: (p[0] - LINE[0][0]) * 86_700, time_s: 300 })) }));
  }) as typeof fetch;
};

const shared = { prefs: readRidePrefs(null), follow: true, onFollow: () => {}, headingUp: false, onHeadingUp: () => {}, preset: "default" as const, dials: startDials("default"), geoEnv, water: async () => [], food: async () => [], onEnd: () => {}, textSize: "normal" as const, onTextSize: () => {}, onView: () => {} };

test("a ride's Detour: 'campsite' lists the nearest with their kind and water, one to book saying so, each a detour", async () => {
  answerNearest();
  const screen = await render(<RideMode {...shared} route={ROUTE} points={[LINE[0], LINE[49]]} loop={false} onPrefs={() => {}} campsites={async () => CAMPS} />);
  const rows = await searchCampsite(screen, /^Detour/);
  assert.match(screen.text(), /Nearest campsites/);
  assert.match(rows[0].textContent ?? "", /A\. Lake Farm · .* aheadPaid\. Reservation required\. Drinking water\./);
  assert.match(rows[1].textContent ?? "", /B\. Swains Lock · .* aheadHiker-biker\. Free\. First come\. Water off until mid-April\./);
  assert.ok(screen.button("Detour here: Swains Lock"));
  // The rows say it all on screen; the status line does not say them again.
  assert.equal(screen.container.querySelector(".ride-detour .nearest-status")?.textContent, "");
});

test("Campsite is a button in a ride's Detour and Roam's Nearby: one press lists the nearest", async () => {
  answerNearest();
  const ride = await render(<RideMode {...shared} route={ROUTE} points={[LINE[0], LINE[49]]} loop={false} onPrefs={() => {}} campsites={async () => CAMPS} />);
  const roam = await render(<RoamMode {...shared} getMap={() => null} onDetour={async () => null} onLocationOff={() => {}} campsites={async () => CAMPS} />);
  for (const [screen, menu] of [[ride, /^Detour/], [roam, /^Nearby/]] as const) {
    await settle();
    await click(screen.button(menu));
    await click(screen.button("Campsite"));
    await settle();
    assert.match(screen.text(), /Nearest campsites/);
    assert.equal(screen.container.querySelectorAll(".nearest-list li").length, 2);
  }
});

test("a ride's Detour has six tiles, the last Go round by its full name, which closes the menu; Roam's Nearby has the five", async () => {
  answerNearest();
  const tiles = (screen: Screen) => [...screen.container.querySelectorAll(".ride-detour .nearest-kinds button")].map((b) => b.textContent);
  const ride = await render(<RideMode {...shared} route={ROUTE} points={[LINE[0], LINE[49]]} loop={false} onPrefs={() => {}} />);
  const roam = await render(<RoamMode {...shared} getMap={() => null} onDetour={async () => null} onLocationOff={() => {}} />);
  await settle();
  const five = ["Water", "Restroom", "Eat", "Repair", "Campsite"];
  await click(ride.button(/^Detour/));
  assert.deepEqual(tiles(ride), [...five, "Go round"]);
  const tile = ride.container.querySelector<HTMLButtonElement>(".detour-road-closed");
  assert.ok(tile);
  assert.equal(tile.getAttribute("aria-label"), "Go round: road closed ahead");
  // The planner not yet answered, so what is said on the press is still there: a toast, not words in the hidden menu.
  globalThis.fetch = (() => new Promise(() => {})) as typeof fetch;
  await click(tile);
  assert.equal(ride.button(/^Detour/).getAttribute("aria-expanded"), "false");
  assert.match(ride.container.querySelector(".ride-toast")?.textContent ?? "", /Road closed\. Finding a way round\./);
  assert.equal(document.activeElement?.getAttribute("aria-label"), "Where am I?");
  await click(roam.button(/^Nearby/));
  assert.deepEqual(tiles(roam), five);
});

test("starting a ride or Roam fetches the campsites, before any search, so they are kept for no signal", async () => {
  answerNearest();
  let asked = 0;
  const campsites = async () => (asked++, CAMPS);
  await render(<RideMode {...shared} route={ROUTE} points={[LINE[0], LINE[49]]} loop={false} onPrefs={() => {}} campsites={campsites} />);
  assert.equal(asked, 1);
  await render(<RoamMode {...shared} getMap={() => null} onDetour={async () => null} onLocationOff={() => {}} campsites={campsites} />);
  assert.equal(asked, 2);
});

test("Roam's Nearby lists them the same", async () => {
  answerNearest();
  const screen = await render(<RoamMode {...shared} getMap={() => null} onDetour={async () => null} onLocationOff={() => {}} campsites={async () => CAMPS} />);
  const rows = await searchCampsite(screen, /^Nearby/);
  assert.match(rows[0].textContent ?? "", /A\. Lake Farm: .*Paid\. Reservation required\. Drinking water\./);
  assert.match(rows[1].textContent ?? "", /B\. Swains Lock: .*Hiker-biker\. Free\. First come\. Water off until mid-April\./);
  // Each Ride here is described by its row, so the nearest is told apart; the map pin's letter is shown only (review S6).
  const described = screen.button("Ride here: Swains Lock").getAttribute("aria-describedby");
  assert.equal(document.getElementById(described ?? ""), rows[1].querySelector("span"));
  assert.equal(rows[1].querySelector("strong")?.getAttribute("aria-hidden"), "true");
  assert.equal(screen.container.querySelector(".nearest-status")?.textContent, "");
});
