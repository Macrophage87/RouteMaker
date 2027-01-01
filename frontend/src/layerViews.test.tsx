/** The Layers sheet's map views in the whole App: a view picked, a switch changed, and the page opened again. */
import assert from "node:assert/strict";
import { test } from "node:test";
import { openApp as openPage, type Page } from "./testSupport/openApp.ts";
import { click, shown, type as typeIn } from "./testSupport/render.ts";

/** The App with the Layers sheet's code in (app/PopupSheets.tsx). */
async function openApp(how: Parameters<typeof openPage>[0]): Promise<Page> {
  const page = await openPage(how);
  await page.until(() => page.container.querySelector("#sheet-layers .map-view"));
  return page;
}

const chosen = (page: Page) => page.container.querySelector('#sheet-layers .map-view[aria-pressed="true"]')?.textContent;
const view = (page: Page, name: string) => [...page.container.querySelectorAll("#sheet-layers .map-view")].find((b) => b.textContent === name)!;
const layer = (page: Page, id: string) => page.container.querySelector(`#${id}`)!;
const isOn = (page: Page, id: string) => layer(page, id).getAttribute("aria-checked") === "true";
const count = (page: Page) => page.container.querySelector(".layers-fold-count")?.textContent;
const kept = () => Object.fromEntries(Object.keys(localStorage).map((key) => [key, localStorage.getItem(key)!]));
const RAIL = "rail-section-switch";
const CAMPSITES = "campsites-section-switch";
const TOPO = "topo-lines-switch";

test("a view picked, a switch changed, and both there after a reload, the station layer too", async () => {
  let page = await openApp({ mode: "go", answer: () => null });
  assert.equal(chosen(page), "Ride type Everyday");
  assert.equal(isOn(page, RAIL), true);
  await click(view(page, "Simple"));
  assert.equal(chosen(page), "Simple");
  assert.equal(isOn(page, RAIL), false);
  const simple = kept();
  await page.unmount();

  page = await openApp({ mode: "go", stored: simple, answer: () => null });
  assert.equal(chosen(page), "Simple");
  assert.equal(isOn(page, RAIL), false);
  await click(layer(page, CAMPSITES));
  assert.equal(chosen(page), "My layers");
  const mine = kept();
  await page.unmount();

  page = await openApp({ mode: "go", stored: mine, answer: () => null });
  assert.equal(chosen(page), "My layers");
  assert.deepEqual([isOn(page, CAMPSITES), isOn(page, RAIL)], [true, false]);
  assert.match(count(page) ?? "", /^\d on$/);
  await click(view(page, "Ride type Everyday"));
  assert.deepEqual([isOn(page, CAMPSITES), isOn(page, RAIL)], [false, true]);
  await page.unmount();
});

test("what a rider had on before the views stays as it was, as My layers", async () => {
  const page = await openApp({ mode: "plan", stored: { "routemaker.topoLines": "on", "routemaker.campsitesLayer": "on" }, answer: () => null });
  assert.equal(chosen(page), "My layers");
  assert.equal(isOn(page, TOPO), true);
  await page.unmount();
});

test("a new rider's Gravel link opens on the ride type's trails and topo lines, not kept as their own switches", async () => {
  const page = await openApp({ hash: "#p=-77.03000,38.90000;-77.00000,38.91000&preset=gravel&v=2", answer: () => null });
  assert.equal(chosen(page), "Ride type Gravel");
  assert.equal(isOn(page, TOPO), true);
  assert.equal(isOn(page, "mtb-trails-switch"), true);
  assert.equal(localStorage.getItem("routemaker.topoLines"), null);
  await page.unmount();
});

const signedIn = (settings: object) => (path: string, body: any) => {
  if (path === "/api/me" || path.startsWith("/api/me?")) return { signed_in: true, name: "Rider", can_change_lts: false };
  if (path === "/api/me/settings") return body ? { ok: true } : { settings };
  return null;
};
const saves = (page: Page) => page.asked.filter((r) => r.path === "/api/me/settings" && r.body);

test("signing in: a view keeps its layers and saves nothing back; the account's saved sets are listed", async () => {
  const maps = [{ id: "a1", name: "Camping", layers: { stress: true, campsites: true } }];
  const page = await openApp({ mode: "go", answer: signedIn({ v: 1, topo: true, climbs: true, water: { on: false, basic: true, untreated: true }, maps }) });
  await page.until(() => view(page, "Camping"));
  assert.equal(chosen(page), "Ride type Everyday");
  assert.deepEqual([isOn(page, TOPO), isOn(page, "water-section-switch")], [false, true]);
  // Past the save's settling (SAVE_SETTLE_MS): only what the account lacked, if anything, never its layers changed.
  await page.wait(2300);
  for (const save of saves(page)) assert.deepEqual([save.body.settings.topo, save.body.settings.climbs, save.body.settings.water.on, save.body.settings.maps], [true, true, false, maps]);
  assert.ok(saves(page).length <= 1);
  await page.unmount();
});

test("signing in with My layers: the account's topo lines are taken into it", async () => {
  const page = await openApp({ mode: "go", stored: { "routemaker.campsitesLayer": "on" }, answer: signedIn({ v: 1, topo: true }) });
  await page.until(() => isOn(page, TOPO));
  assert.equal(chosen(page), "My layers");
  assert.equal(isOn(page, CAMPSITES), true);
  await page.unmount();
});

/** A signed-in Plan that saves the layers shown as Camping. */
async function saveCamping(answer: Parameters<typeof openPage>[0]["answer"]) {
  const page = await openApp({ mode: "plan", stored: { "routemaker.campsitesLayer": "on" }, answer });
  await page.until(() => page.asked.some((r) => r.path === "/api/me/settings"));
  await page.wait(200);
  await click(page.button("Layers"));
  await click(await page.until(() => page.all("button", "Save layer settings")[0]));
  const name = await page.until(() => page.container.querySelector<HTMLInputElement>(".map-name input"));
  assert.ok(shown(name));
  await typeIn(name, "Camping");
  await click(page.button("Save"));
  assert.equal(chosen(page), "Camping");
  return page;
}
const OTHER = { id: "b2", name: "Hills", layers: { stress: true, climbs: true } };

for (const how of ["the page closed at once", "the save failed"]) {
  test(`signed in, ${how}: the saved set is there at the next visit, and then in the account`, async () => {
    const account = signedIn({ v: 1, topo: false, maps: [] });
    let page = await saveCamping((path, body) => (how === "the save failed" && path === "/api/me/settings" && body ? null : account(path, body)));
    if (how === "the save failed") await page.until(() => saves(page).some((s) => s.body.settings.maps?.length === 1));
    else assert.equal(saves(page).filter((s) => s.body.settings.maps?.length === 1).length, 0, "not saved yet");
    let left = kept();
    await page.unmount();

    // Another device saved a map meanwhile: both are kept.
    page = await openApp({ mode: "plan", stored: left, answer: signedIn({ v: 1, topo: false, maps: [OTHER] }) });
    const saved = await page.until(() => saves(page).find((s) => s.body.settings.maps?.length === 2));
    assert.deepEqual(saved.body.settings.maps.map((m: { name: string }) => m.name), ["Hills", "Camping"]);
    assert.equal(chosen(page), "Camping");
    await page.wait(100);
    left = kept();
    await page.unmount();
    assert.ok(!JSON.parse(left["routemaker.mapsPending"] ?? "null"), "the account has it");
  });
}

test("a ride type's own default: the account's is on the map after signing in, and a reset the account missed reaches it", async () => {
  const doc = { v: 1, topo: false, rideLayers: { default: { stress: true, water: false, metro: false, marc: false, campsites: true } } };
  let page = await openApp({ mode: "plan", answer: signedIn(doc) });
  await page.until(() => isOn(page, CAMPSITES));
  assert.deepEqual([chosen(page), isOn(page, RAIL)], ["Ride type Everyday", false]);
  await click(page.button("Layers"));
  await click(await page.until(() => page.all("button", "Reset Everyday")[0]));
  assert.deepEqual([isOn(page, CAMPSITES), isOn(page, RAIL)], [false, true]);
  // Closed before the save.
  const left = kept();
  await page.unmount();

  page = await openApp({ mode: "plan", stored: left, answer: signedIn(doc) });
  const saved = await page.until(() => saves(page)[0]);
  assert.deepEqual(saved.body.settings.rideLayers, {});
  assert.deepEqual([chosen(page), isOn(page, CAMPSITES)], ["Ride type Everyday", false]);
  await page.unmount();
});

test("in the App, a ride type picked in Go leaves My layers for its own", async () => {
  const page = await openApp({ mode: "go", stored: { "routemaker.campsitesLayer": "on" }, answer: () => null });
  assert.equal(chosen(page), "My layers");
  await click(page.button(/^Ride type/));
  await click(await page.until(() => page.all("button", /^Walk\b(?! plus)/)[0]));
  await page.until(() => chosen(page) === "Ride type Walk");
  assert.equal(isOn(page, CAMPSITES), false);
  await page.unmount();
});
