/** Plan's ride card on a phone as the plan changes: a first route, points removed, a turned phone (more in rideCard.test.tsx). */
import { beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import { openApp, openPoints, plannedRoute, type Answer, type Page } from "./testSupport/openApp.ts";
import { choose, click, press as pressKey, shown, type } from "./testSupport/render.ts";
import { LOOP, THREE, TWO, after, body, drawn, press, row, setWidth, site } from "./testSupport/rideCardPage.ts";

beforeEach(() => setWidth(390));

test("before a route, and on a computer, nothing folds", async () => {
  const phone = await openApp({ mode: "plan", hash: "#p=-77.05000,38.90000&preset=default&v=2", answer: site() });
  assert.equal(row(phone), null);
  assert.ok(phone.all("button", "Remove Start")[0]);
  assert.ok(phone.get("heading", "Points").tagName === "H2");
  setWidth(1366);
  const page = await openApp({ mode: "plan", hash: THREE, answer: site() });
  await drawn(page);
  assert.equal(row(page), null);
  assert.equal(page.container.querySelector(".sheet-time"), null);
  assert.ok(page.all("button", "Remove Stop 1")[0]);
  assert.equal(page.all("radio").length, 3);
  assert.equal(page.get("heading", "Points").tagName, "H2");
});

test("the planning line reads as English for a ride type that starts with a vowel", async () => {
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  const page = await openApp({ mode: "plan", hash: TWO, answer: async (path, body: any) => (path === "/api/route" ? (await held, plannedRoute(body.points)) : null) });
  await page.until(() => page.text().includes("Planning an Everyday route"));
  release();
});

test("Ride settings opened from the card come back to its button", async () => {
  const page = await openApp({ mode: "plan", hash: TWO, answer: site() });
  await drawn(page);
  const button = page.button(/^Ride settings: /);
  assert.match(document.getElementById(button.getAttribute("aria-describedby")!)!.textContent!, /quiet streets, hills up to 6%, now/);
  await click(button);
  const surface = await page.until(() => page.container.querySelector<HTMLSelectElement>("dialog.plan-ride-settings select"));
  await choose(surface, [...surface.options].find((o) => o.value !== surface.value)!.value);
  assert.match(button.textContent!, /\+1 more/);
});

/** A route that waits: `release` answers it. */
function held(extra: Record<string, unknown> = {}): { answer: Answer; release: () => void } {
  let release = () => {};
  const wait = new Promise<void>((resolve) => (release = resolve));
  return { answer: async (path, body: any) => (path === "/api/route" ? (await wait, plannedRoute(body.points, extra)) : site()(path, body)), release };
}
const addBox = (page: Page) => page.all("combobox", /^Add a stop/)[0] as HTMLInputElement;

test("a first route arriving while the rider types leaves the points open, with the box, its words and the focus", async () => {
  for (const erased of [false, true]) {
    const { answer, release } = held();
    const page = await openApp({ mode: "plan", hash: TWO, answer });
    const box = await page.until(() => addBox(page));
    box.focus();
    await type(box, "National Arb");
    if (erased) await type(box, "");
    release();
    await drawn(page);
    assert.equal(row(page)!.getAttribute("aria-expanded"), "true");
    assert.ok(shown(body(page)));
    assert.equal(document.activeElement, box);
    assert.equal(box.value, erased ? "" : "National Arb");
  }
});

test("a first route folds the points where nothing is typed in them, and the focus goes to its heading", async () => {
  const { answer, release } = held();
  const page = await openApp({ mode: "plan", hash: TWO, answer });
  const box = await page.until(() => addBox(page));
  box.focus();
  release();
  await drawn(page);
  assert.equal(row(page)!.getAttribute("aria-expanded"), "false");
  assert.equal(document.activeElement?.id, "route-heading");
});

test("Plan's keys for the next and the previous point open the folded points first", async (t) => {
  // happy-dom lays nothing out: what shows has an offsetParent, and a closed dialog (Settings') no boxes.
  Object.defineProperty(HTMLElement.prototype, "offsetParent", { configurable: true, get(this: HTMLElement) { return this.closest("[hidden]") ? null : this.parentElement; } });
  t.after(() => delete (HTMLElement.prototype as { offsetParent?: unknown }).offsetParent);
  const page = await openApp({ mode: "plan", hash: THREE, answer: site() });
  await drawn(page);
  for (const dialog of page.container.querySelectorAll("[aria-modal=true]")) dialog.getClientRects = () => [] as unknown as DOMRectList;
  const key = async (name: string) => {
    await pressKey(document.activeElement as HTMLElement, name);
    await page.wait(20);
    return document.activeElement?.getAttribute("aria-label");
  };
  assert.equal(await key("]"), "Remove Start");
  assert.equal(row(page)!.getAttribute("aria-expanded"), "true");
  assert.equal(await key("]"), "Remove Stop 1");
  assert.equal(await key("["), "Remove Start");
});

test("Clear, and removing down to one point, leave the form open and whole; the next route folds it", async () => {
  const page = await openApp({ mode: "plan", hash: THREE, answer: site() });
  await drawn(page);
  await openPoints(page);
  await press(page, "Remove Stop 1");
  await press(page, /^Remove (End|Stop 1)$/);
  await page.until(() => row(page) === null);
  assert.ok(shown(body(page)));
  assert.equal(page.all("radio").length, 3, "how the ride ends is back by the points");
  await click(page.container.querySelector<HTMLElement>(".plan-map-bar [data-history=undo]")!);
  await press(page, /^(Update route|Route)$/);
  await drawn(page);
  assert.equal(row(page)!.getAttribute("aria-expanded"), "false");
  await openPoints(page);
  await press(page, /^Clear/);
  await page.until(() => row(page) === null);
  assert.ok(shown(body(page)));
  assert.equal(page.all("button", /^Remove (Start|Stop)/).length, 0);
});

test("another link opened shows its route with the card folded", async () => {
  const page = await openApp({ mode: "plan", hash: THREE, answer: site() });
  await drawn(page);
  await openPoints(page);
  window.location.hash = LOOP;
  window.dispatchEvent(new Event("hashchange"));
  await page.until(() => /loop/i.test(row(page)?.textContent ?? ""));
  assert.equal(row(page)!.getAttribute("aria-expanded"), "false");
  assert.ok(!shown(body(page)));
});

test("turning the phone keeps an open fold open, and the focus in it; a focus on the card goes to its section's heading", async () => {
  const page = await openApp({ mode: "plan", hash: TWO, answer: site() });
  await drawn(page);
  setWidth(391); // happy-dom tells of a query's first change to true only
  const fold = page.container.querySelector<HTMLDetailsElement>("details.facilities-fold")!;
  fold.open = true;
  fold.querySelector("summary")!.focus();
  for (const width of [844, 390]) {
    setWidth(width);
    await page.until(() => (row(page) === null) === (width === 844));
    assert.equal(page.container.querySelector("details.facilities-fold"), fold);
    assert.ok(fold.open);
    assert.equal(document.activeElement, fold.querySelector("summary"));
  }
  row(page)!.focus();
  setWidth(844);
  await page.until(() => row(page) === null);
  assert.equal(document.activeElement?.id, "points-heading");
  setWidth(390);
  await page.until(() => row(page));
  page.all("button", "Details")[0].focus();
  setWidth(844);
  await page.until(() => row(page) === null);
  assert.equal(document.activeElement?.id, "route-heading");
});

test("why the calm search stopped short shows over the card", async () => {
  const search = { rate: 0, rounds: 1, excluded: 0, limited: "no_route" };
  const page = await openApp({ mode: "plan", hash: TWO, answer: site({ calm_search: search }) });
  await drawn(page);
  const note = await page.until(() => page.container.querySelector(".calm-search"));
  assert.ok(shown(note) && after(note, row(page)!));
});

test("a trip by train: its legs over the card, the rest of it closed", async () => {
  const step = { text: "", seconds: 60, wait_s: 0, to: null, lines: [], with_bike: false, route_line: false, coordinates: [] };
  const at = { point: [-77.05, 38.9], after_s: 0 };
  const steps = [
    { ...step, mode: "ride", route_line: true, text: "Ride 1 min to Union Station." },
    { ...step, mode: "metro", system: "Metro", to: "Bethesda", lines: ["Red Line"], text: "Board the Red Line.", stops: [{ ...at, name: "Union Station" }, { ...at, name: "Bethesda" }] },
  ];
  const transit = { mode: "bike-transit", key: "a", direct: false, options: [], total_s: 2400, minutes: 40, summary: "", bike_only_s: null, comparison: null, riding_quicker: false, steps, notes: [], day_type: "weekday", band: null, holiday: false, bike_blackout: false, scheduled: true, credits: [] };
  const page = await openApp({ mode: "plan", hash: TWO.replace("default", "bike-transit"), answer: site({ preset: "bike-transit", transit }) });
  await drawn(page);
  const line = await page.until(() => page.container.querySelector(".leg-rows"));
  assert.match(line.textContent ?? "", /Red Line to Bethesda/);
  assert.ok(after(line, row(page)!));
  assert.equal(page.container.querySelectorAll(".plan-trip details[open]").length, 0);
});

test("a Mass Ride says it covers DC only with its points folded too, once", async () => {
  const page = await openApp({ mode: "plan", hash: TWO.replace("default", "mass-ride"), answer: site({ preset: "mass-ride" }) });
  await drawn(page);
  const lines = () => [...page.container.querySelectorAll(".mass-dc-only")].filter(shown).length;
  assert.equal(lines(), 1);
  assert.equal(page.all("button", /^How the ride ends/).length, 0, "a Mass Ride has no such choice");
  await openPoints(page);
  assert.equal(lines(), 1);
});

for (const width of [390, 1280]) {
  test(`Use this, after a setting was moved on the ride type's (i), plans the route again once (${width} px)`, async () => {
    setWidth(width);
    const page = await openApp({ hash: TWO, mode: "plan", answer: site() });
    await page.until(() => page.container.querySelector(".plan-map-bar .plan-bar-start, .plan-map-bar .save-route-open"));
    await page.wait(400);
    const plans = () => page.asked.filter(({ path }) => path === "/api/route");
    const before = plans().length;
    await click(page.container.querySelector<HTMLElement>(".ride-type-current button")!);
    await press(page, "About Everyday");
    await press(page, "About Waiting at lights and stops");
    const slider = await page.until(() => page.container.querySelector<HTMLInputElement>('.ride-setting input[type="range"]'));
    await type(slider, "3");
    await page.wait(400);
    assert.equal(plans().length, before, "not while it moves");
    await press(page, "Use this");
    await page.until(() => plans().length > before);
    await page.wait(600);
    assert.equal(plans().length, before + 1);
    assert.equal(plans().at(-1)!.body.wait_weight, 3);
    assert.equal(page.container.querySelector("dialog.ride-types[open]"), null);
    assert.ok(!page.all("button", "Update route").length, "the route is up to date");
    await page.unmount();
  });
}

test("Use this plans nothing where the points are too few, and keeps what the ride type said about the points", async () => {
  const page = await openApp({ hash: TWO, mode: "plan", answer: site() });
  await drawn(page);
  const plans = () => page.asked.filter(({ path }) => path === "/api/route").length;
  const live = () => [...page.container.querySelectorAll('[aria-live], [role="status"]')].map((el) => el.textContent).join(" ");
  const useIt = async (tile: string) => {
    await click(page.container.querySelector<HTMLElement>(".ride-type-current button")!);
    if (!page.all("button", `About ${tile}`)[0]) await press(page, "More rides");
    await press(page, `About ${tile}`);
    await press(page, "Use this");
  };
  const before = plans();
  await useIt("Rebalance Ride");
  assert.match(live(), /no destination.*Planning route/s);
  await page.until(() => plans() > before);
  await page.wait(600);
  const from = plans();
  await useIt("Gravel");
  await page.wait(800);
  assert.equal(plans(), from, "one point: nothing to plan");
});
