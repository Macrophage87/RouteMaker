/** A place's name as the rider picked it stays through a reload, a resumed ride and a kept route: never sent, never in the address. */
import { rowsOf } from "./testSupport/browserStorage.ts";
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute, type Page } from "./testSupport/openApp.ts";
import { press as arrow, click, type } from "./testSupport/render.ts";

const STORE = { name: "Whole Foods Market", label: "Whole Foods Market, 1440 P Street NW", lon: -77.0331234, lat: 38.9094567 };
const MUSEUM = { name: "National Gallery of Art", label: "National Gallery of Art, Constitution Avenue NW", lon: -77.0199876, lat: 38.8913456 };
const site = (path: string, body: any) => {
  if (path === "/api/route") return plannedRoute(body.points.map((p: any) => (Array.isArray(p) ? p : [p.lon, p.lat])));
  if (path.startsWith("/api/geocode")) return { results: [path.includes("museum") ? MUSEUM : STORE], attribution: [] };
  if (path.startsWith("/api/reverse")) return { results: [{ name: "9th Street NW Cycletrack", label: "9th Street NW Cycletrack", lon: 0, lat: 0 }], attribution: [] };
  return path === "/api/me" ? { signed_in: false } : null;
};
const press = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));
const noSignal = () => {
  throw new TypeError("Failed to fetch");
};
/** Every request's path and body, as one text. */
const sent = (page: Page) => decodeURIComponent(JSON.stringify(page.asked));


const ENDS = /From Whole Foods Market\s*to National Gallery of Art/;

/** Go, with the ride picked from the search: the store to the museum. */
async function pickRide(): Promise<Page> {
  const page = await openApp({ mode: "go", answer: site });
  sessionStorage.setItem("routemaker.start-on-computer", "yes");
  for (const [words, name] of [["whole foods", /Whole Foods/], ["museum", /National Gallery/]] as const) {
    const boxes = [...page.container.querySelectorAll<HTMLInputElement>("input[role=combobox]")];
    const box = words === "museum" ? (boxes[1] ?? boxes[0]) : boxes[0];
    await click(box);
    await type(box, words);
    await click(await page.until(() => page.all("option", name)[0]));
    await page.wait(300);
  }
  await page.until(() => page.all("button", "Start ride")[0]);
  return page;
}

test("after a reload the ends keep the names they were picked by, and neither the address nor any request has them", async () => {
  const page = await pickRide();
  assert.match(page.text(), ENDS);
  await page.unmount();
  const again = await openApp({ reload: true, answer: site });
  await again.until(() => again.all("button", "Start ride")[0]);
  await again.wait(1000);
  assert.match(again.text(), ENDS);
  assert.doesNotMatch(window.location.hash + sent(again), /Whole|Gallery/);
});

test("a ride resumed in a new tab ends at the place it was going to, by name", async () => {
  const page = await pickRide();
  await press(page, "Start ride");
  await page.until(() => localStorage.getItem("routemaker.ride-left"));
  await page.unmount();
  sessionStorage.clear();
  window.history.replaceState(null, "", "/");
  const ride = await openApp({ reload: true, answer: site });
  await press(ride, "Resume ride");
  const slide = await ride.until(() => ride.container.querySelector<HTMLInputElement>(".ride-slide-range"));
  for (const to of ["25", "50", "75", "100"]) {
    await arrow(slide, "ArrowRight");
    await type(slide, to);
  }
  await ride.wait(1000);
  assert.match(ride.text(), /Ride ended\s*National Gallery of Art/);
});

test("a kept route opened with no signal names its points as when it was kept", async () => {
  const page = await pickRide();
  await press(page, "Save route");
  await page.until(() => rowsOf("routemaker-offline", "routes").length === 1);
  await page.unmount();
  sessionStorage.clear();
  window.history.replaceState(null, "", "/");
  const later = await openApp({ mode: "go", reload: true, answer: noSignal });
  await press(later, /^Load route/);
  await press(later, /On this device/);
  await later.until(() => later.all("button", "Start ride")[0]);
  assert.match(later.text(), ENDS);
});
