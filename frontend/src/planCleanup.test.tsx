/** Plan's clean-up (2026-12-24), in the whole App (testSupport/openApp.ts): one Start, one Update route, the tips in Help. */
import { beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { openApp, openPoints, plannedRoute, type Answer, type Page } from "./testSupport/openApp.ts";
import { choose, click, press as pressKey } from "./testSupport/render.ts";

const TWO = "#p=-77.05000,38.90000;-77.04000,38.91000&preset=default&v=2";
const THREE = "#p=-77.05000,38.90000;-77.04000,38.91000;-77.03000,38.90500&preset=default&v=2";
const LOOP = `${TWO}&loop=1`;

const PHONE = 390;
const setWidth = (width: number) => (window as any).happyDOM.setViewport({ width, height: 844 });
beforeEach(() => setWidth(1366));

const site = (own: Answer = () => undefined): Answer => async (path, body: any) =>
  (await own(path, body)) ?? (path === "/api/me" ? { signed_in: true } : path === "/api/route" ? plannedRoute(body.points) : null);
const press = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));
const inBar = (page: Page, selector: string) => page.container.querySelector<HTMLElement>(`.plan-map-bar ${selector}`);
const start = (page: Page) => inBar(page, ".plan-bar-start");
const routesAsked = (page: Page) => page.asked.filter((r) => r.path === "/api/route").length;
const scroller = (page: Page) => page.container.querySelector<HTMLElement>(".panel-scroll")!;
/** The first of the ride settings' lists, Surface, put on another choice. */
const changeSurface = async (page: Page) => {
  const surface = await page.until(() => page.container.querySelector<HTMLSelectElement>("dialog.plan-ride-settings select"));
  const other = [...surface.options].find((o) => o.value !== surface.value)!;
  await choose(surface, other.value);
};
const done = (page: Page) => page.container.querySelector<HTMLButtonElement>(".ride-settings-done")!;

test("the map bar's Start shows while routes are offered and none is chosen, and goes once the plan is changed", async () => {
  const other = { ...plannedRoute([[-77.05, 38.9], [-77.045, 38.9], [-77.04, 38.91]]), distance_m: 5600, duration_s: 1300 };
  const page = await openApp({ mode: "plan", hash: TWO, answer: site((path, body: any) => (path === "/api/route" ? { ...plannedRoute(body.points), candidates: [other] } : undefined)) });
  await page.until(() => page.container.querySelector('.route-section input[type="radio"]'));
  assert.equal(page.container.querySelectorAll('.route-section input[type="radio"]:checked').length, 1, "the first is shown, none pressed");
  await page.until(() => start(page));
  assert.match(start(page)!.getAttribute("aria-label")!, /^Start ride$/);
  await press(page, "Remove End");
  assert.equal(start(page), null);
});

test("Swap in Plan: there when it can act; a loop with one stop has the reason read, no dead button", async () => {
  const page = await openApp({ mode: "plan", hash: TWO, answer: site() });
  await page.until(() => page.container.querySelector(".swap-points"));
  assert.equal(page.container.querySelector("#reverse-hint"), null);
  assert.equal(page.container.querySelector(".tips-toggle"), null, "Plan's tips are in the map's Help");
  await page.unmount();
  const loop = await openApp({ mode: "plan", hash: LOOP, answer: site() });
  const hint = await loop.until(() => loop.container.querySelector("#reverse-hint"));
  assert.match(hint.textContent!, /same either way around/);
  assert.ok(hint.classList.contains("visually-hidden"));
  assert.equal(loop.container.querySelector(".swap-points"), null);
});

test("Go's Edit route keeps its Swap, aria-disabled with its reason shown, and its Tips", async () => {
  setWidth(PHONE);
  const page = await openApp({ mode: "go", hash: LOOP, answer: site() });
  await press(page, /Edit route/);
  const swap = await page.until(() => page.container.querySelector(".swap-points"));
  assert.equal(swap.getAttribute("aria-disabled"), "true");
  assert.equal(swap.getAttribute("aria-describedby"), "reverse-hint");
  assert.equal(page.container.querySelector("#reverse-hint")!.className, "hint");
  assert.ok(page.container.querySelector(".tips-toggle"));
});

test("the ride settings' chips follow how the ride ends", async () => {
  const page = await openApp({ mode: "plan", hash: THREE, answer: site() });
  const chips = () => [...page.container.querySelectorAll(".ride-chip")].map((chip) => chip.textContent);
  const way = async (name: string) => click(await page.until(() => page.all("radio", name)[0]));
  await way("Loop");
  assert.ok(chips().includes("loop"));
  await way("Out and back");
  assert.ok(chips().includes("out and back") && !chips().includes("loop"), String(chips()));
  await way("One way");
  assert.ok(!chips().includes("out and back") && !chips().includes("loop"), String(chips()));
});

test("on a phone, a sheet closed from its Back returns the planner to where it was scrolled", async () => {
  setWidth(PHONE);
  const page = await openApp({ mode: "plan", hash: TWO, answer: site() });
  await page.until(() => start(page));
  for (const name of ["Layers", "Settings"]) {
    const box = scroller(page);
    box.scrollTop = 400;
    await press(page, name);
    box.scrollTop = 0; // the sheet's own, in the same box
    await click(await page.until(() => page.container.querySelector<HTMLElement>(".sheet:not([hidden]) .sheet-back")));
    await page.wait();
    assert.equal(scroller(page).scrollTop, 400, name);
  }
});

test("on a phone, a sheet closed onto another plan's route shows it from the top", async () => {
  setWidth(PHONE);
  const page = await openApp({ mode: "plan", hash: TWO, answer: site() });
  await page.until(() => start(page));
  scroller(page).scrollTop = 400;
  await press(page, "Layers");
  const before = routesAsked(page);
  await act(async () => {
    window.location.hash = THREE;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
  await page.until(() => routesAsked(page) > before);
  await page.wait();
  scroller(page).scrollTop = 200; // the sheet's own
  await click(await page.until(() => page.container.querySelector<HTMLElement>(".sheet:not([hidden]) .sheet-back")));
  await page.wait();
  assert.equal(scroller(page).scrollTop, 0);
});

test("on a phone, Ride settings' Done is Update route once a setting changed; Escape leaves the change unrouted", async () => {
  setWidth(PHONE);
  const page = await openApp({ mode: "plan", hash: TWO, answer: site() });
  await page.until(() => start(page));
  await press(page, /^Ride settings/);
  assert.equal(done(page).textContent, "Done");
  await changeSurface(page);
  assert.equal(done(page).textContent, "Update route");
  const before = routesAsked(page);
  await act(async () => {
    page.container.querySelector("dialog.plan-ride-settings")!.dispatchEvent(new Event("close"));
  });
  await page.wait(300);
  assert.equal(routesAsked(page), before, "closed without it: not routed");
  await press(page, /^Ride settings/);
  assert.equal(done(page).textContent, "Update route", "the change still waits");
  scroller(page).scrollTop = 300;
  await click(done(page));
  await page.until(() => routesAsked(page) > before);
  assert.equal(scroller(page).scrollTop, 0, "the sheet shows the route's numbers");
  await page.until(() => start(page));
  assert.equal(document.activeElement?.id, "route-heading", "the focus goes with them");
});

/** Enter in the empty Add a stop box, once the plan has changed; the box. */
const enterInAddStop = async (page: Page) => {
  await page.until(() => start(page));
  await openPoints(page);
  await press(page, "Remove Stop 1");
  const box = await page.until(() => page.all("combobox", /^Add a stop/)[0] as HTMLInputElement | undefined);
  box.focus();
  scroller(page).scrollTop = 300;
  const before = routesAsked(page);
  await pressKey(box, "Enter");
  await page.until(() => routesAsked(page) > before);
  return box;
};

test("on a phone, Enter in Add a stop routes, and the focus goes with the sheet to the route's heading; from the map bar it stays", async () => {
  setWidth(PHONE);
  const page = await openApp({ mode: "plan", hash: THREE, answer: site() });
  await enterInAddStop(page);
  assert.equal(scroller(page).scrollTop, 0);
  assert.equal(document.activeElement?.id, "route-heading");
  await page.until(() => start(page));
  await press(page, "Undo");
  const update = await page.until(() => inBar(page, ".plan-bar-route:not(.plan-bar-start)"));
  assert.equal(update.textContent, "Update route");
  update.focus();
  await click(update);
  assert.ok(document.activeElement?.closest(".plan-map-bar"));
});

test("on a computer, Enter in Add a stop leaves the focus in the box", async () => {
  const page = await openApp({ mode: "plan", hash: THREE, answer: site() });
  const box = await enterInAddStop(page);
  assert.equal(document.activeElement, box);
});

test("on a computer Done stays Done: the bar's Update route is beside it", async () => {
  const page = await openApp({ mode: "plan", hash: TWO, answer: site() });
  await page.until(() => start(page));
  await press(page, /^Ride settings/);
  await changeSurface(page);
  assert.equal(done(page).textContent, "Done");
});

test("Compare keeps the route and moves the focus on; the table comes after the route's own numbers", async () => {
  let asked = 0;
  const page = await openApp({ mode: "plan", hash: THREE, answer: site((path, body: any) => (path === "/api/route" ? { ...plannedRoute(body.points), duration_s: 1200 + 300 * asked++ } : undefined)) });
  const keep = await page.until(() => page.all("button", "Keep to compare")[0]);
  assert.equal(keep.textContent, "Compare");
  assert.ok(keep.closest(".route-actions-row"), "with GPX and Share");
  keep.focus();
  await click(keep);
  await page.wait();
  assert.equal(document.activeElement?.textContent, "Stop comparing");
  await press(page, "Remove Stop 1");
  await click(await page.until(() => page.container.querySelector<HTMLElement>(".plan-map-bar .plan-bar-route:not(.plan-bar-start)")));
  const table = await page.until(() => page.container.querySelector(".plan-compare-table"));
  const totals = page.container.querySelector(".route-section .totals")!;
  assert.ok(totals.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING);
  assert.equal(page.get("region", "Kept route and the route now").tabIndex, 0, "it scrolls sideways by the keyboard");
  const stop = page.button("Stop comparing");
  stop.focus();
  await click(stop);
  await page.wait();
  assert.equal(document.activeElement?.getAttribute("aria-label"), "Keep to compare");
});
