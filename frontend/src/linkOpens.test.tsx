/** A plan link opened in the whole App, before and after the site has said which areas it serves. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { openApp, plannedRoute, type Page } from "./testSupport/openApp.ts";
import { click } from "./testSupport/render.ts";

type Box = [number, number, number, number];
const DC: Box = [-78.05, 38.2, -76.02, 39.72];
const PITTSBURGH: Box = [-80.6, 39.4, -78.05, 41];
const ring = ([w, s, e, n]: Box) => [[w, s], [e, s], [e, n], [w, n], [w, s]];
const serving = (...boxes: Box[]) => ({ type: "Feature", properties: {}, geometry: { type: "MultiPolygon", coordinates: boxes.map((box) => [ring(box)]) } });

const OUTSIDE = "point 0 is outside the area this map covers";
const inside = (boxes: Box[], [lon, lat]: [number, number]) => boxes.some(([w, s, e, n]) => lon >= w && lon <= e && lat >= s && lat <= n);

/** The site: its areas, slower than the page's first plan, and a refusal of a point outside them. */
const site = (...boxes: Box[]) => async (path: string, body: any) => {
  if (path === "/api/coverage") {
    await new Promise((resolve) => setTimeout(resolve, 300));
    return serving(...boxes);
  }
  if (path === "/api/route" && body.points.some((p: any) => !inside(boxes, Array.isArray(p) ? [p[0], p[1]] : [p.lon, p.lat])))
    return new Response(JSON.stringify({ error: OUTSIDE }), { status: 400 });
  return null;
};

const planned = (page: Page) => page.asked.filter((r) => r.path === "/api/route").map((r) => r.body.points.length);

const IN_PITTSBURGH = "#p=-79.99590,40.44060;-79.97000,40.45000;-79.95300,40.44400&via=1&preset=default&v=2";

for (const [who, stored] of [
  ["a first visit", {}],
  ["a visit after one that kept the areas", { "routemaker.mapAreas": JSON.stringify([ring(DC), ring(PITTSBURGH)]) }],
  ["a visit after one that kept other areas", { "routemaker.mapAreas": JSON.stringify([ring(DC)]) }],
] as const) {
  test(`${who}: a link into an area beyond the home one keeps its plan, on the page and in the address`, async () => {
    const page = await openApp({ hash: IN_PITTSBURGH, stored, answer: site(DC, PITTSBURGH) });
    const pansThere = () => {
      const [[west, south], [east, north]] = page.map.maxBounds;
      return west < -80 && south < 40.44 && east > -79.95 && north > 40.45;
    };
    assert.ok(pansThere(), "the map pans there before the areas are known");
    await page.wait(600);
    assert.equal(planned(page)[0], 3, "the whole plan is asked for");
    const kept = new URLSearchParams(window.location.hash.slice(1));
    assert.ok(kept.get("q"), "the address still has the points");
    assert.equal(kept.get("via"), "1");
    assert.ok(pansThere(), "and after");
  });
}

test("a link partly outside every area served is not planned as a shorter one: the rider is told", async () => {
  const page = await openApp({ hash: "#p=-90.00000,35.00000;-77.03000,38.90000;-77.00000,38.91000&preset=default&v=2", answer: site(DC) });
  await page.wait(600);
  assert.deepEqual([...new Set(planned(page))], [3]);
  assert.match(page.text(), /One of the points is outside the area this map covers\. Move it back inside\./);
});

test("a spot link opens its spot before the areas are known, and the usual map once it is known to be outside them", async () => {
  const there = await openApp({ hash: "#at=-79.99590,40.44060", answer: site(DC, PITTSBURGH) });
  assert.equal(there.map.center.lng, -79.9959);
  await there.wait(600);
  assert.equal(there.map.center.lng, -79.9959);
  await there.unmount();
  const off = await openApp({ hash: "#at=-90,35", answer: site(DC) });
  await off.wait(600);
  assert.equal(off.map.center.lng, -77.03);
});

test("a Reach link opens the sheet with its heading in focus, and the rings' choices once their code is in", async () => {
  const page = await openApp({ hash: "#p=-77.03000,38.90000&preset=default&v=2&reach=from", answer: site(DC) });
  assert.equal(document.activeElement?.id, "sheet-reach-title");
  await page.until(() => page.all("radio", "From the point")[0]);
  assert.equal(document.activeElement?.id, "sheet-reach-title", "the focus stays");
});

/** Runs `during` with the browser's location allowed, and the rider here. */
const RIDER = [-77.2, 39.05];
const located = async (during: () => Promise<void>, fix = () => ({ at: RIDER, accuracy: 10 })) => {
  const was = ([[navigator, "geolocation"], [window, "isSecureContext"]] as [object, string][]).map(([on, key]) => [on, key, Object.getOwnPropertyDescriptor(on, key)] as const);
  const at = (ok: (p: unknown) => void) => void setTimeout(() => ok({ coords: { longitude: fix().at[0], latitude: fix().at[1], accuracy: fix().accuracy }, timestamp: Date.now() }), 20);
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: { getCurrentPosition: at, watchPosition: () => 1, clearWatch: () => {} } });
  Object.defineProperty(window, "isSecureContext", { configurable: true, value: true });
  try {
    await during();
  } finally {
    for (const [on, key, own] of was) {
      if (own) Object.defineProperty(on, key, own);
      else Reflect.deleteProperty(on, key);
    }
  }
};
const onRider = (page: Page) => page.map.center.lng === RIDER[0] && page.map.center.lat === RIDER[1];
/** Accessibility mode, whose Locate is in the top bar: the map's own controls are not drawn here. */
const TOP_BAR = { "routemaker.accessMode": "on" };
const locate = async (page: Page) => {
  await click(await page.until(() => page.all("button", "Locate")[0]));
  await page.until(() => onRider(page));
};

test("a spot link stays on its spot once the rider is found, also where the map loads late; Locate goes to the rider", async () => {
  for (const mapLate of [false, true]) {
    await located(async () => {
      const page = await openApp({ mode: "go", hash: "#at=-77.00900,38.88990", stored: TOP_BAR, mapLate, answer: site(DC) });
      await page.until(() => /Start: your current location/i.test(page.text()));
      if (mapLate) await page.loadMap();
      await page.wait(500);
      assert.deepEqual([page.map.center.lng, page.map.center.lat], [-77.009, 38.8899]);
      await locate(page);
      await page.unmount();
    });
  }
});

test("an ordinary open, and a spot link off the map, open on the rider, also where the map loads late", async () => {
  for (const [hash, mapLate] of [["", false], ["", true], ["#at=-90,35", false]] as const) {
    await located(async () => {
      const page = await openApp({ mode: "go", hash, mapLate, answer: site(DC) });
      await page.until(() => /Start: your current location/i.test(page.text()));
      if (mapLate) await page.loadMap();
      await page.wait(500);
      assert.ok(onRider(page), `${hash} ${mapLate} ${page.map.center}`);
      await page.unmount();
    });
  }
});

test("a short link whose route comes after the rider is found, and the map after both: the map is not moved to the rider", async () => {
  const id = "a".repeat(32);
  const line = [[-77.03, 38.9], [-77, 38.91]];
  await located(async () => {
    let send = () => {};
    const page = await openApp({
      mode: "go",
      hash: `?route=${id}`,
      stored: TOP_BAR,
      mapLate: true,
      answer: (path, body) =>
        path.startsWith("/api/shared-routes/")
          ? new Promise((resolve) => (send = () => resolve({ id, gpx: "", source: "plan", name: "A friend's route", line, distance_m: 5000, inputs: { hash: "#p=-77.03000,38.90000;-77.00000,38.91000&preset=default&v=2", points: line, preset: "default", dials: {} }, answer: plannedRoute(line) })))
          : site(DC)(path, body),
    });
    await page.wait(500);
    send();
    await page.until(() => page.all("button", "Start ride")[0]);
    await page.loadMap();
    await page.wait(300);
    assert.ok(!onRider(page), String(page.map.center));
    await locate(page);
  });
});

test("a spot link stays on its spot as surer fixes come, looked up again or back in the app; after Locate the map follows them", async () => {
  // The rough look-up's 20 s pass at once.
  const real = { now: Date.now, setInterval: window.setInterval };
  let later = 0;
  Date.now = () => real.now() + later;
  window.setInterval = ((run: () => void, ms: number) => real.setInterval(run, ms === 20_000 ? 100 : ms)) as typeof window.setInterval;
  // Near the spot, so the dot is on the map with it.
  let fix = { at: [-77.03, 38.9], accuracy: 3000 };
  const at = (page: Page) => [page.map.center.lng, page.map.center.lat];
  const back = async (page: Page) => {
    await act(async () => void document.dispatchEvent(new Event("visibilitychange")));
    await page.wait(400);
  };
  try {
    await located(async () => {
      const spot = [-77.009, 38.8899];
      const page = await openApp({ mode: "go", hash: "#at=-77.00900,38.88990", stored: TOP_BAR, answer: site(DC) });
      await page.until(() => /Start: .*(about|within|rough)/i.test(page.text()));
      fix = { at: [-77.031, 38.901], accuracy: 10 };
      later += 21_000;
      await page.until(() => /Start: your current location/i.test(page.text()));
      await page.wait(300);
      assert.deepEqual(at(page), spot, "a sure fix after a rough one");
      fix = { at: [-77.035, 38.905], accuracy: 10 };
      later += 3_600_000;
      await back(page);
      assert.deepEqual(at(page), spot, "back in the app");
      fix = { at: [-77.034, 38.904], accuracy: 3000 };
      await click(await page.until(() => page.all("button", "Locate")[0]));
      await page.until(() => at(page)[0] === fix.at[0]);
      fix = { at: [-77.031, 38.901], accuracy: 10 };
      later += 21_000;
      await page.until(() => at(page)[0] === fix.at[0]);
      fix = { at: [-77.04, 38.91], accuracy: 10 };
      later += 3_600_000;
      await back(page);
      assert.deepEqual(at(page), fix.at, "back in the app after Locate");
    }, () => fix);
  } finally {
    Date.now = real.now;
    window.setInterval = real.setInterval;
  }
});
