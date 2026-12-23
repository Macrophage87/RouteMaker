/** A plan link opened in the whole App, before and after the site has said which areas it serves. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, type Page } from "./testSupport/openApp.ts";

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
