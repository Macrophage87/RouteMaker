/** Plan asks about ice and snow before a long plan starts, in the whole App (IceFirstDialog.tsx). */
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, openPoints, plannedRoute, type Page } from "./testSupport/openApp.ts";
import { click, nameOf } from "./testSupport/render.ts";

const LONG = "#p=-77.00630,38.89730;-76.61580,39.30740&preset=default&v=2";
const SHORT = "#p=-77.04340,38.90960;-77.00630,38.89730&preset=default&v=2";
const HOUR = 3600;
const hours = (temp: number, snow: number) => {
  const start = Math.floor(Date.now() / 1000 / HOUR) * HOUR - 24 * HOUR;
  const time = Array.from({ length: 72 }, (_, i) => start + i * HOUR);
  const values = { temp_f: temp, dew_f: temp - 2, wind_mph: 5, gust_mph: 10, wind_from: 0, rain_in: 0, rain_pct: 0, snow_in: snow, code: 1, vis_mi: 10, wbgt_f: temp, thunder_pct: 0 };
  return { time, ...Object.fromEntries(Object.entries(values).map(([key, v]) => [key, time.map(() => v)])) };
};
/** `icy`: whether ask number n for the hours finds snow on the ground; null, the weather does not answer. */
const open = (hash: string, icy: (n: number) => boolean | "near" | null, mode: "go" | "plan" = "plan", more: (path: string) => unknown = () => null) => {
  let asks = 0;
  return openApp({
    mode,
    hash,
    answer: (path, body: any) => {
      const other = more(path);
      if (other) return other;
      if (path === "/api/weather/check") return { alerts: [], rain: null, storm: null, gale: null, unchecked: [] };
      if (path === "/api/weather/hours") {
        const now = icy(asks++);
        return now === null ? null : { cells: [now === "near" ? { ...hours(34, 0), rain_in: hours(0.1, 0).time.map((t) => (t < Date.now() / 1000 - HOUR ? 0.1 : 0)) } : now ? hours(28, 3) : hours(60, 0)], at: body.points.map(() => 0), checked: Date.now() / 1000, unchecked: [] };
      }
      return path === "/api/route" ? plannedRoute(body.points, body.ice ? { ice: { level: body.ice, spots: [] } } : {}) : null;
    },
  });
};
/** The plans asked for; not a saved line checked against today's map (`candidates` false). */
const plans = (page: Page) => page.asked.filter((r) => r.path === "/api/route" && !r.body.route_only && r.body.candidates !== false);
const popup = () => document.querySelector<HTMLDialogElement>("dialog.ice-first-dialog");
const choose = (name: string) => click([...popup()!.querySelectorAll("button")].find((b) => nameOf(b) === name)!);
const pressed = (page: Page) => page.all("group", "Adjust for ice and snow").flatMap((g) => [...g.querySelectorAll("button")]).find((b) => b.getAttribute("aria-pressed") === "true")?.textContent;

test("a long plan on an icy day is asked about first, then planned once at the choice", async () => {
  const page = await open(LONG, () => true);
  await page.until(popup);
  assert.match(popup()!.textContent!, /Possible ice or snow.*[Ss]now/);
  assert.equal(document.activeElement?.textContent, "Adjust the route");
  await page.wait(600);
  assert.equal(plans(page).length, 0, "nothing planned before the answer");
  await choose("Adjust the route");
  await page.until(() => pressed(page) === "Full");
  await page.wait(1000);
  assert.equal(popup(), null);
  assert.deepEqual(plans(page).map((p) => p.body.ice), ["likely"]);
});

test("Adjust less and Don't adjust: planned once, half as strong or not at all; the card still offers Full", async () => {
  const less = await open(LONG, () => true);
  await less.until(popup);
  await choose("Adjust less");
  await less.until(() => pressed(less) === "Reduced");
  await less.wait(1000);
  assert.deepEqual(plans(less).map((p) => p.body.ice), ["possible"]);
  await less.unmount();

  const page = await open(LONG, () => true);
  await page.until(popup);
  await choose("Don't adjust");
  await page.until(() => pressed(page) === "Off");
  await page.wait(1000);
  assert.deepEqual(plans(page).map((p) => p.body.ice), [undefined]);
  await click(page.button("Full"));
  await page.until(() => pressed(page) === "Full" && plans(page).length === 2);
  assert.equal(plans(page)[1].body.ice, "likely");
  await click(page.button("Off"));
  await page.until(() => pressed(page) === "Off" && plans(page).length === 3);
  await click(page.button("Full"));
  await page.until(() => pressed(page) === "Full" && plans(page).length === 4);
  await page.wait(1000);
  assert.deepEqual(plans(page).map((p) => p.body.ice), [undefined, "likely", undefined, "likely"]);
});

test("Escape plans nothing, and Route asks again", async () => {
  const page = await open(LONG, () => true);
  await page.until(popup);
  popup()!.dispatchEvent(new Event("cancel", { cancelable: true }));
  await page.until(() => !popup());
  await page.wait(600);
  assert.equal(plans(page).length, 0);
  await click(page.button("Route"));
  await page.until(popup);
});

test("no ice, or no weather: planned with no question, and ice found on the route itself is offered, not planned again", async () => {
  for (const first of [false, null]) {
    const page = await open(LONG, (n) => (n === 0 ? first : true));
    await page.until(() => pressed(page) === "Off");
    await page.wait(1000);
    assert.equal(popup(), null);
    assert.deepEqual(plans(page).map((p) => p.body.ice), [undefined]);
    await click(page.button("Full"));
    await page.until(() => pressed(page) === "Full" && plans(page).at(-1)!.body.ice === "likely");
    await click(page.button("Off"));
    await page.until(() => pressed(page) === "Off" && plans(page).length === 3);
    await page.wait(1000);
    assert.deepEqual(plans(page).map((p) => p.body.ice), [undefined, "likely", undefined]);
    await page.unmount();
  }
});

test("answered at one level, then colder on the route: never planned again but for the rider's own press", async () => {
  const page = await open(LONG, (n) => (n === 0 ? "near" : true));
  await page.until(popup);
  await choose("Adjust the route");
  await page.until(() => pressed(page) === "Full");
  await page.wait(800);
  assert.deepEqual(plans(page).map((p) => p.body.ice), ["possible"]);
  await click(page.button("Reduced"));
  await page.until(() => pressed(page) === "Reduced" && plans(page).length === 2);
  await page.wait(800);
  assert.deepEqual(plans(page).map((p) => p.body.ice), ["possible", "slight"]);
  // Changed and updated: answered already, so not asked, and planned once, at today's level reduced.
  await openPoints(page);
  await click(page.button(/Swap/));
  await click(page.all("button", "Update route")[0]);
  await page.until(() => plans(page).length === 3);
  await page.wait(1200);
  assert.equal(popup(), null);
  assert.deepEqual(plans(page).map((p) => p.body.ice), ["possible", "slight", "possible"]);
});

test("the plan's settings changed while the weather is read: asked and planned with the new ones", async () => {
  let answer = () => {};
  const held = new Promise<void>((done) => (answer = done));
  const page = await open(LONG.replace("default", "walk"), () => true, "plan", (path) => (path === "/api/weather/check" ? held.then(() => ({ alerts: [], unchecked: [] })) : null));
  await page.until(() => page.asked.some((r) => r.path === "/api/weather/check"));
  const { AVOID_STAIRS_EVENT } = await import("./lib/avoidStairs.ts");
  const { act } = await import("react");
  await act(async () => void window.dispatchEvent(new CustomEvent(AVOID_STAIRS_EVENT, { detail: true })));
  answer();
  await page.until(popup);
  await choose("Don't adjust");
  await page.until(() => plans(page).length === 1);
});

test("the loop turned off while the weather is read: now a short plan, sent once with no question", async () => {
  let answer = () => {};
  const held = new Promise<void>((done) => (answer = done));
  const page = await open("#p=-77.04340,38.90960;-76.93000,38.95000&preset=default&loop=1&v=2", () => true, "plan", (path) => (path === "/api/weather/check" ? held.then(() => ({ alerts: [], unchecked: [] })) : null));
  await page.until(() => page.asked.some((r) => r.path === "/api/weather/check"));
  assert.equal(plans(page).length, 0);
  await openPoints(page);
  await click(page.get("radio", "One way"));
  await page.until(() => plans(page).length === 1);
  answer();
  await page.wait(800);
  assert.equal(popup(), null);
  assert.ok(!plans(page).some((p) => p.body.loop));
});

test("a shared route's own line, arriving after the page, is shown with no question over it", async () => {
  const id = "a".repeat(32);
  const line = [[-77.0063, 38.8973], [-76.6158, 39.3074]];
  let send = () => {};
  const page = await open(`${LONG}&route=${id}`, () => true, "plan", (path) =>
    path.startsWith("/api/shared-routes/")
      ? new Promise((done) => (send = () => done({ id, gpx: "", source: "plan", name: "A friend's route", line, distance_m: 60_000, inputs: { hash: LONG, points: line, preset: "default", dials: {} }, answer: plannedRoute(line) })))
      : null,
  );
  await page.wait(1000);
  assert.equal(popup(), null, "nothing asked while the shared route is on its way");
  send();
  await page.until(() => pressed(page) === "Off");
  await page.wait(800);
  assert.equal(popup(), null);
  assert.equal(plans(page).length, 0, "the line as shared, not planned");
  await click(page.button("Full"));
  await page.until(() => plans(page).at(-1)?.body.ice === "likely");
});

test("a short plan, and Go, ask nothing first", async () => {
  for (const [hash, mode] of [[SHORT, "plan"], [LONG, "go"]] as const) {
    const page = await open(hash, () => true, mode);
    await page.until(() => plans(page).at(-1)?.body.ice === "likely");
    assert.equal(popup(), null);
    await page.unmount();
  }
});

const press = async (page: Page, name: string) => click(await page.until(() => page.all("button", name)[0]));
for (const before of ["warm", "down"] as const)
  test(`a route planned while the weather was ${before} is asked about when Undo brings it back on an icy day`, async () => {
    let icy = false;
    const page = await open(LONG, () => (icy ? true : before === "warm" ? false : null));
    await page.until(() => plans(page).length === 1);
    await page.wait(800);
    await openPoints(page);
    await press(page, "Swap");
    await press(page, "Update route");
    await page.until(() => plans(page).length === 2);
    await page.wait(800);
    icy = true;
    await press(page, "Undo");
    await press(page, "Update route");
    await page.until(popup);
    assert.equal(plans(page).length, 2);
  });

test("a changed plan's question escaped, then Undo: the card still offers to adjust the route shown", async () => {
  const page = await open(LONG, (n) => n > 0);
  await page.until(() => pressed(page) === "Off");
  await page.wait(800);
  await openPoints(page);
  await click(page.button(/Swap/));
  await click(page.all("button", "Update route")[0]);
  await page.until(popup);
  popup()!.dispatchEvent(new Event("cancel", { cancelable: true }));
  await page.until(() => !popup());
  await click(page.container.querySelector<HTMLElement>(".plan-map-bar [data-history=undo]")!);
  await page.wait(1000);
  assert.equal(pressed(page), "Off", "the route shown was not planned for ice");
  await click(page.button("Full"));
  await page.until(() => plans(page).at(-1)!.body.ice === "likely");
});

test("the question closed, by Escape or an answer: the focus goes on to the map bar's Route, then Save route", async (t) => {
  // As in a browser, and not in happy-dom: nothing behind an open modal dialog takes the focus.
  const focus = HTMLElement.prototype.focus;
  HTMLElement.prototype.focus = function (options) {
    const modal = document.querySelector("dialog[open]");
    if (!modal || modal.contains(this)) focus.call(this, options);
  };
  t.after(() => void (HTMLElement.prototype.focus = focus));
  const page = await open(LONG, () => true);
  const at = () => nameOf(document.activeElement!);
  await page.until(popup);
  popup()!.dispatchEvent(new Event("cancel", { cancelable: true }));
  await page.until(() => !popup());
  await page.wait(300);
  assert.equal(at(), "Route", "asked as the link opened, with the focus nowhere yet");
  const route = page.button("Route");
  route.focus();
  await click(route);
  await page.until(popup);
  popup()!.dispatchEvent(new Event("cancel", { cancelable: true }));
  await page.until(() => !popup());
  await page.wait(300);
  assert.equal(at(), "Route");
  await click(page.button("Route"));
  await page.until(popup);
  await choose("Adjust less");
  await page.until(() => pressed(page) === "Reduced");
  await page.wait(300);
  assert.equal(at(), "Save route");
});
