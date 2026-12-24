/** Load route in the whole App (testSupport/openApp.ts): where Go keeps it, and an added file opened again as it was
 * chosen. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { openApp, openPoints, plannedRoute, type Answer, type Page } from "./testSupport/openApp.ts";
import { choose, click } from "./testSupport/render.ts";

const press = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));

const GPX = `<gpx version="1.1" creator="x" xmlns="http://www.topografix.com/GPX/1/1"><trk><name>Parade</name><trkseg>${Array.from({ length: 21 }, (_, i) => `<trkpt lat="38.9" lon="${(-77.05 + i * 0.001).toFixed(3)}"/>`).join("")}</trkseg></trk></gpx>`;

/** The site, signed in, keeping what is saved to it. */
function site(): { answer: Answer; saved: any[] } {
  const saved: any[] = [];
  const row = (r: any) => ({ id: r.id, name: r.name, source: r.source, distance_m: r.distance_m, preset: r.inputs.preset, created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z", tags: [], fixed: r.fixed === true, archived_at: null });
  const answer: Answer = (path, body: any) => {
    if (path === "/api/me") return { signed_in: true };
    if (path === "/api/closures/check") return { closures: [], unchecked: null };
    if (path === "/api/route") return plannedRoute(body.points, { preset: body.preset });
    if (path === "/api/me/routes" && body) {
      saved.push({ id: 40 + saved.length, answer: null, ...body });
      return row(saved[saved.length - 1]);
    }
    if (path === "/api/me/routes") return { routes: saved.map(row) };
    const one = saved.find((r) => path === `/api/me/routes/${r.id}`);
    return one ? { ...one, ...row(one) } : null;
  };
  return { answer, saved };
}

test("Go: Load route is on the first screen, once, and opens the same popup by the same name", async () => {
  const page = await openApp({ mode: "go", answer: site().answer });
  await press(page, /^More/);
  assert.equal(page.all("button", "Load route").length, 1);
  await press(page, "Load route");
  await page.until(() => page.all("dialog", "Load route")[0]);
});

for (const exact of [true, false])
  test(`a file added on Gravel, ${exact ? "exactly as drawn" : "snapped to roads"}, opens so again`, async () => {
    const { answer, saved } = site();
    const page = await openApp({ mode: "plan", answer });
    await press(page, /^Load route/);
    await page.until(() => page.all("button", "Add GPX")[0]);
    const input = page.dialog("Load route").querySelector<HTMLInputElement>('input[type="file"]')!;
    Object.defineProperty(input, "files", { value: [new File([GPX], "p.gpx")], configurable: true });
    await act(async () => void input.dispatchEvent(new Event("change", { bubbles: true })));
    await choose(await page.until(() => page.all("dialog", "Parade")[0]?.querySelector("select")), "gravel");
    if (exact) await click(page.get("radio", /^Exactly as drawn/));
    await press(page, "Save");
    await press(page, /^Parade.*mi/);
    const body = await page.until(() => page.asked.filter((r) => r.path === "/api/route").pop()?.body);
    assert.equal(saved.length, 1);
    assert.equal(body.preset, "gravel");
    assert.ok(body.follow, "it follows the file's line");
    assert.equal(body.follow_exact === true, exact);
  });

test("an added file saved again before any route is drawn for it still opens exactly as drawn", async () => {
  const { answer, saved } = site();
  const page = await openApp({ mode: "plan", answer: (path, body) => (path === "/api/route" ? null : answer(path, body)) });
  await press(page, /^Load route/);
  await page.until(() => page.all("button", "Add GPX")[0]);
  const input = page.dialog("Load route").querySelector<HTMLInputElement>('input[type="file"]')!;
  Object.defineProperty(input, "files", { value: [new File([GPX], "p.gpx")], configurable: true });
  await act(async () => void input.dispatchEvent(new Event("change", { bubbles: true })));
  await choose(await page.until(() => page.all("dialog", "Parade")[0]?.querySelector("select")), "gravel");
  await click(page.get("radio", /^Exactly as drawn/));
  await press(page, "Save");
  await press(page, /^Parade.*mi/);
  await page.until(() => page.asked.some((r) => r.path === "/api/route"));
  await press(page, "Save & load");
  await press(page, "Save route");
  await click(await page.until(() => page.container.querySelector<HTMLElement>(".save-route-form button[type=submit]")));
  const again = await page.until(() => saved[1]);
  assert.equal(again.answer, null);
  assert.match(again.inputs.hash, /&follow=exact$/);
});

test("Go: a file added there is asked its ride type alone, as Go keeps it to the roads", async () => {
  const { answer, saved } = site();
  const page = await openApp({ mode: "go", answer });
  await press(page, "Load route");
  await page.until(() => page.all("button", "Add GPX")[0]);
  const input = page.dialog("Load route").querySelector<HTMLInputElement>('input[type="file"]')!;
  Object.defineProperty(input, "files", { value: [new File([GPX], "p.gpx")], configurable: true });
  await act(async () => void input.dispatchEvent(new Event("change", { bubbles: true })));
  const ride = await page.until(() => page.all("dialog", "Parade")[0]?.querySelector("select"));
  assert.ok(ride);
  assert.equal(page.all("radio").length, 0);
  await press(page, "Save");
  await page.until(() => saved[0]);
  assert.match(saved[0].inputs.hash, /&follow=roads$/);
});

/** In Plan: From and To swapped, planned with Update route, then undone. */
const swappedAndBack = async (page: Page) => {
  await press(page, "Planner");
  await openPoints(page);
  await press(page, "Swap");
  const before = plansOf(page).length;
  await press(page, /^Update route/);
  await page.until(() => plansOf(page).length > before);
  await page.wait(500);
  await press(page, /^Undo/);
  await page.wait(300);
};
const plansOf = (page: Page) => page.asked.filter((r) => r.path === "/api/route" && !r.body.route_only);
const lineSaved = async (page: Page, saved: any[]) => {
  const had = saved.length;
  await press(page, "Save & load");
  await press(page, "Save route");
  await click(await page.until(() => page.container.querySelector<HTMLElement>(".save-route-form button[type=submit]")));
  return (await page.until(() => saved[had])).answer.geometry.coordinates;
};
/** What offers Follow the file exactly. */
const ONE_WAY = { against_traffic: [{ name: "B Street", distance_m: 80 }] };
/** Each plan a line of its own, so a line planned again is never the one before. */
const everNew = (answer: Answer): Answer => {
  let n = 0;
  return (path, body: any) => (path === "/api/route" ? plannedRoute([body.points[0], [-77.03, 38.92 + (n += 0.0001)], body.points.at(-1)], { ...ONE_WAY, preset: body.preset, ...(body.follow ? { follows_file: true, follows_exactly: body.follow_exact === true } : {}) }) : answer(path, body));
};

test("a route just saved as fixed has its line back after Swap, Update route and Undo", async () => {
  const { answer, saved } = site();
  const page = await openApp({ mode: "plan", hash: "#p=-77.04340,38.90960;-77.00630,38.89730&preset=default&v=2", answer: everNew(answer) });
  await page.until(() => page.all("button", "Save & load")[0]);
  await page.wait(500);
  await press(page, "Save & load");
  await press(page, "Save route");
  const form = await page.until(() => page.container.querySelector<HTMLElement>(".save-route-form"));
  await click(form.querySelector<HTMLElement>("input[type=checkbox]")!);
  await click(form.querySelector<HTMLElement>("button[type=submit]")!);
  const line = (await page.until(() => saved[0])).answer.geometry.coordinates;
  assert.equal(saved[0].fixed, true);
  await page.wait(300);
  await swappedAndBack(page);
  await press(page, "Update route");
  await page.wait(1000);
  assert.deepEqual(await lineSaved(page, saved), line);
});

test("a fixed file changed, planned and undone, then Follow the file exactly: planned so, not the saved line", async () => {
  const { answer, saved } = site();
  const at = [[-77.05, 38.9], [-77.03, 38.9]];
  const old = plannedRoute([at[0], [-77.04, 38.95], at[1]], { ...ONE_WAY, follows_file: true });
  saved.push({ id: 40, name: "Parade", source: "gpx", distance_m: 1700, line: old.geometry, inputs: { preset: "default", dials: {}, points: at, hash: "#p=-77.05000,38.90000;-77.03000,38.90000&preset=default&v=2" }, gpx: GPX, answer: old, fixed: true });
  const page = await openApp({ mode: "plan", answer: everNew(answer) });
  await press(page, /^Load route/);
  await press(page, /^Parade.*mi/);
  await page.wait(1000);
  await swappedAndBack(page);
  const before = plansOf(page).length;
  await press(page, "Save & load");
  await click(await page.until(() => page.all("checkbox", /^Follow the file exactly/)[0]));
  await page.until(() => plansOf(page).length > before);
  assert.equal(plansOf(page).at(-1)!.body.follow_exact, true);
});
