/** Plan's ride card on a phone (app/RideCard.tsx; the owner, 2026-12-24), in the whole App (testSupport/openApp.ts). */
import { beforeEach, mock, test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { openApp, openPoints, plannedRoute, type Answer, type Page } from "./testSupport/openApp.ts";
import { choose, click, press as pressKey, shown } from "./testSupport/render.ts";

const TWO = "#p=-77.05000,38.90000;-77.04000,38.91000&sn=1:Bethesda&preset=default&v=2";
const THREE = "#p=-77.05000,38.90000;-77.04000,38.91000;-77.03000,38.90500&preset=default&v=2";
const LOOP = `${TWO}&loop=1`;

const setWidth = (width: number) => (window as any).happyDOM.setViewport({ width, height: 844 });
beforeEach(() => setWidth(390));

const site = (extra: Record<string, unknown> = {}): Answer => (path, body: any) =>
  path === "/api/me" ? { signed_in: false } : path === "/api/route" ? plannedRoute(body.points, extra) : null;
const press = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));
const row = (page: Page) => page.container.querySelector<HTMLElement>("#ride-card-points");
const body = (page: Page) => page.container.querySelector<HTMLElement>("#points-body")!;
const drawn = (page: Page) => page.until(() => page.container.querySelector<HTMLElement>(".plan-map-bar .plan-bar-start"));
const update = (page: Page) => page.until(() => page.container.querySelector<HTMLElement>(".plan-map-bar .plan-bar-route:not(.plan-bar-start)"));
const after = (a: Element, b: Element) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);

test("with a route drawn on a phone, the points and the ride are one folded card under the route's numbers", async () => {
  const page = await openApp({ mode: "plan", hash: LOOP, answer: site() });
  await drawn(page);
  const points = row(page)!;
  assert.equal(points.getAttribute("aria-expanded"), "false");
  assert.equal(points.getAttribute("aria-controls"), body(page).id);
  assert.equal(points.closest("h2")?.tagName, "H2", "in the list of headings");
  assert.match(points.textContent!, /loop|Loop from/i);
  assert.match(points.textContent!, /via Bethesda/);
  assert.ok(!shown(body(page)));
  // The numbers, the card, then GPX and the folds.
  const totals = page.container.querySelector(".route-section .totals")!;
  const gpx = page.all("button", /GPX/).at(-1)!;
  assert.ok(after(totals, points) && after(points, gpx));
  // The title says the loop; its choice is with the points.
  assert.equal(page.all("button", /^How the ride ends/).length, 0);
  assert.equal(page.all("radio").length, 0);
  assert.equal(page.button(/^Ride type: /).textContent, "Ride type: Everyday");
  assert.equal(page.button(/^Ride settings: /).firstChild!.textContent!.startsWith("Ride settings: Now, hills 8%"), true);
  await click(points);
  assert.equal(points.getAttribute("aria-expanded"), "true");
  assert.ok(shown(body(page)));
  assert.deepEqual(page.all("radio").map((r) => r.parentElement!.textContent), ["One way", "Loop", "Out and back"]);
  assert.ok(page.all("combobox", /^Add a stop/)[0]);
});

test("the head of the sheet has the ride's time, read once with its other figures", async () => {
  const page = await openApp({ mode: "plan", hash: TWO, answer: site() });
  await drawn(page);
  const head = await page.until(() => page.container.querySelector(".plan-handle-row .sheet-time"));
  assert.match(head.textContent!, /^20 min/);
  assert.equal(head.getAttribute("aria-hidden"), "true");
  assert.match(page.container.querySelector(".route-section .totals")!.textContent!, /20 min/);
  await press(page, "Layers");
  assert.equal(page.container.querySelector(".sheet-time"), null, "not over a sheet about something else");
});

test("Escape closes the open part of the card and gives the focus back to its button", async () => {
  const page = await openApp({ mode: "plan", hash: TWO, answer: site() });
  await drawn(page);
  await openPoints(page);
  const box = page.all("combobox", /^Add a stop/)[0];
  box.focus();
  await pressKey(box, "Escape");
  assert.equal(row(page)!.getAttribute("aria-expanded"), "false");
  assert.equal(document.activeElement, row(page));
  const ways = page.button("How the ride ends: One way");
  await click(ways);
  assert.equal(ways.getAttribute("aria-expanded"), "true");
  assert.ok(page.container.querySelector(`#${ways.getAttribute("aria-controls")}`));
  page.all("radio")[0].focus();
  await pressKey(page.all("radio")[0], "Escape");
  assert.equal(document.activeElement, ways);
  assert.equal(page.all("radio").length, 0);
});

test("one part of the card is open at a time, and how the ride ends stays in reach as it changes", async () => {
  const page = await openApp({ mode: "plan", hash: TWO, answer: site() });
  await drawn(page);
  await click(page.button("How the ride ends: One way"));
  await click(page.all("radio", "Loop")[0]);
  // The title says it now, but the part does not vanish from under the finger.
  assert.match(row(page)!.textContent!, /loop/i);
  assert.equal(page.button("How the ride ends: Loop").getAttribute("aria-expanded"), "true");
  await click(row(page)!);
  assert.equal(page.all("button", /^How the ride ends/).length, 0);
  assert.equal(page.all("radio").length, 3, "one choice of how it ends, with the points");
  await click(row(page)!);
  assert.equal(page.all("radio").length, 0);
});

test("a change dims the old figures and says so beside Reset; Update route folds the card and shows the numbers", async () => {
  const page = await openApp({ mode: "plan", hash: THREE, answer: site() });
  await drawn(page);
  await openPoints(page);
  await press(page, "Remove Stop 1");
  const button = await update(page);
  assert.equal(button.textContent, "Update route");
  assert.ok(page.container.querySelector(".totals-edited") && page.container.querySelector(".sheet-time.totals-old"));
  assert.ok(page.text().includes("These figures are from before your change."));
  assert.ok(page.button(/^Reset/));
  assert.equal(row(page)!.getAttribute("aria-expanded"), "true", "still open while its points change");
  const scroller = page.container.querySelector<HTMLElement>(".panel-scroll")!;
  scroller.scrollTop = 300;
  await click(button);
  await drawn(page);
  assert.equal(row(page)!.getAttribute("aria-expanded"), "false");
  assert.equal(scroller.scrollTop, 0);
  assert.equal(page.container.querySelector(".totals-edited, .sheet-time.totals-old"), null);
});

test("Reset brings the drawn plan back and its figures", async () => {
  const page = await openApp({ mode: "plan", hash: THREE, answer: site() });
  await drawn(page);
  await openPoints(page);
  await press(page, "Remove Stop 1");
  await update(page);
  await press(page, /^Reset/);
  await drawn(page);
  assert.ok(!page.text().includes("These figures are from before your change."));
  await openPoints(page);
  assert.ok(page.all("button", "Remove Stop 1")[0]);
});

test("a warning about a point shows with the points folded, not only on its row", async () => {
  // The Lincoln Memorial: federal land, where a Mass Ride needs a permit.
  const land = JSON.parse(readFileSync(new URL("./federal-data/federal-land.json", import.meta.url), "utf8"));
  const page = await openApp({
    mode: "plan",
    hash: "#p=-77.00640,38.89730;-77.05020,38.88930&preset=mass-ride&v=2",
    answer: (path, own) => (path.includes("federal-land") ? land : site()(path, own)),
  });
  await drawn(page);
  const notices = () => [...page.container.querySelectorAll<HTMLElement>(".ride-card .notice")].filter((p) => shown(p) && /^End: /.test(p.textContent!));
  await page.until(() => notices().length === 1);
  await openPoints(page);
  assert.equal(notices().length, 0, "on its own row instead");
});

test("the routes to choose from are listed open above the card", async () => {
  const page = await openApp({
    mode: "plan",
    hash: TWO,
    answer: site({ candidates: [1300, 1500].map((duration_s, i) => ({ ...plannedRoute([[-77.05, 38.9], [-77.045, 38.9 + i / 100], [-77.04, 38.91]]), duration_s, name: `Way ${i + 1}` })) }),
  });
  await drawn(page);
  const list = await page.until(() => page.container.querySelector("fieldset.candidates"));
  assert.ok(shown(list));
  assert.equal(list.closest("details"), null, "in no fold");
  assert.ok(after(list, row(page)!));
});

test("each route to choose from is its name and one short line; the chosen one's full figures are in Details", async () => {
  const way = (i: number) => ({ ...plannedRoute([[-77.05, 38.9], [-77.045, 38.9 + i / 100], [-77.04, 38.91]]), distance_m: 13500 + i * 1000, duration_s: 3000 + i * 600, climb_m: 125 });
  const page = await openApp({
    mode: "plan",
    hash: TWO,
    answer: site({ ...way(0), stress_m: { "1": 13400, "3": 100 }, facility_m: { path: 9000 }, effort_m: 15000, candidates: [way(1), way(2)] }),
  });
  await drawn(page);
  await page.until(() => page.all("radio").length === 3);
  const first = page.all("radio")[0];
  const told = (el: Element, by: string) => document.getElementById(el.getAttribute(by)!)!.textContent;
  assert.deepEqual(page.all("radio").map((radio) => told(radio, "aria-labelledby")), ["Route 1 50\u00a0min", "Route 2 1\u00a0h 00\u00a0min", "Route 3 1\u00a0h 10\u00a0min"]);
  assert.equal(first.closest("label")!.querySelector(".candidate-line [aria-hidden]")!.textContent!.replaceAll("\u00a0", " "), "8.4 mi · ↑ 410 ft · 330 ft busy");
  assert.equal(told(first, "aria-describedby"), "8.4 mi (13.5 km), Climb 410 ft (125 m), 330 ft busy");
  assert.match(told(page.all("radio")[1], "aria-describedby")!, /All calm$/);
  const details = page.all("button", "Details")[0];
  const full = () => document.getElementById(details.getAttribute("aria-controls")!)!;
  assert.ok(!shown(full()));
  await click(details);
  assert.ok(shown(full()));
  assert.match(full().textContent!.replaceAll("\u00a0", " "), /Route 1: 8\.4 mi \(13\.5 km\)\. 330 ft \(100 m\) of busy roads, .*on paths and protected lanes.*effort equal to/);
  await click(page.all("radio")[2]);
  await page.until(() => /Route 3: 9\.6 mi \(15\.5 km\), 1\.2 mi \(2\.0 km\) more than Route 1/.test(full().textContent!.replaceAll("\u00a0", " ")));
});

test("the stress line is short, in miles and feet, and whole in Details and to a screen reader", async () => {
  const page = await openApp({
    mode: "plan",
    hash: TWO,
    answer: site({ stress_m: { "1": 4800, "3": 200 }, facility_m: { path: 3000 }, stress_spans: [{ from_m: 0, to_m: 4850, tier: 1, facility: null }, { from_m: 4850, to_m: 5000, tier: 1, facility: null, unpaved: true, rough: false }] }),
  });
  await drawn(page);
  const line = () => page.container.querySelector(".stress-plain [aria-hidden]")!.textContent!;
  assert.equal(line().replaceAll("\u00a0", " "), "Mostly calm · 0.1 mi busy · 490 ft gravel");
  assert.match(page.container.querySelector(".stress-plain .visually-hidden")!.textContent!, /on paths, busy road for 0\.1 mi \(0\.2 km\).*490 ft \(150 m\) gravel/);
  await click(page.all("button", "Details")[0]);
  assert.match(line(), /0\.1\u00a0mi \(0\.2\u00a0km\)/, "both units, neither broken over two lines");
  assert.match(page.container.querySelector(".totals")!.textContent!, /3\.1 mi \(5\.0 km\)/, "the distance keeps its metric");
});

test("the dawn and sunset line is under the card; a storm warning stays over it", async () => {
  // Shortly before sunset in Washington.
  mock.timers.enable({ apis: ["Date"], now: Date.parse("2026-06-15T20:20:00-04:00") });
  try {
    const alert = { id: "a", event: "Severe Thunderstorm Warning", severity: "Severe", onset: "2026-06-15T20:00:00-04:00", ends: "2026-06-15T21:00:00-04:00", area: "District of Columbia", instruction: "Move indoors.", url: "https://forecast.weather.gov/" };
    const page = await openApp({ mode: "plan", hash: TWO, answer: (path, own) => (path === "/api/weather/check" ? { alerts: [alert], rain: null, storm: null, gale: null, unchecked: [] } : site()(path, own)) });
    await drawn(page);
    const light = await page.until(() => page.container.querySelector(".light-times"));
    assert.match(light.textContent!, /^Sunset 8:3\d/);
    assert.equal(page.container.querySelectorAll(".light-times").length, 1);
    assert.ok(after(row(page)!, light));
    const storm = await page.until(() => page.container.querySelector<HTMLElement>(".weather-alert"));
    assert.ok(shown(storm) && after(storm, row(page)!));
  } finally {
    mock.timers.reset();
  }
});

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
  assert.match(document.getElementById(button.getAttribute("aria-describedby")!)!.textContent!, /quiet streets, hills up to 8%, now/);
  await click(button);
  const surface = await page.until(() => page.container.querySelector<HTMLSelectElement>("dialog.plan-ride-settings select"));
  await choose(surface, [...surface.options].find((o) => o.value !== surface.value)!.value);
  assert.match(button.textContent!, /\+1 more/);
});
