/** A fixed saved route on an icy day, in the whole App: an edit and its Undo bring its line back, the ice card's Full does not. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { openApp, plannedRoute, type Page } from "./testSupport/openApp.ts";
import { click, nameOf } from "./testSupport/render.ts";

const LINE = [[-77.0434, 38.9096], [-77.0063, 38.8973]];
const VIA = [LINE[0], [-77.03, 38.92], LINE[1]];
const HASH = "#p=-77.04340,38.90960;-77.00630,38.89730&preset=default&v=2";
const made = { created_at: "2026-12-01T12:00:00Z", updated_at: "2026-12-01T12:00:00Z" };
const SAVED = { id: 7, name: "To Union Station", source: "plan", distance_m: 5000, preset: "default", fixed: true, ...made };
const HOUR = 3600;
const hours = () => {
  const start = Math.floor(Date.now() / 1000 / HOUR) * HOUR - 24 * HOUR;
  const time = Array.from({ length: 72 }, (_, i) => start + i * HOUR);
  const values = { temp_f: 30, dew_f: 28, wind_mph: 5, gust_mph: 10, wind_from: 0, rain_in: 0, rain_pct: 0, snow_in: 0, code: 1, vis_mi: 10, wbgt_f: 30, thunder_pct: 0 };
  return { time, ...Object.fromEntries(Object.entries(values).map(([key, v]) => [key, time.map(() => v)])) };
};
const tap = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));
const plans = (page: Page) => page.asked.filter((r) => r.path === "/api/route" && !r.body.route_only && !r.body.follow);
const swap = async (page: Page) => {
  await tap(page, /^From /);
  await tap(page, "Swap");
  await click([...page.container.querySelectorAll("#sheet-points button")].find((b) => nameOf(b) === "Close")!);
  await page.wait(1000);
};
const ridden = async (page: Page) => {
  await tap(page, "Start ride");
  return JSON.parse(await page.until(() => localStorage.getItem("routemaker.ride-left"))).route.geometry.coordinates;
};
const icy = (path: string, body: any) => {
  if (path === "/api/me") return { signed_in: true, sign_in: true };
  if (path === "/api/me/routes") return { routes: [SAVED] };
  if (path === "/api/me/routes/7") return { ...SAVED, line: VIA, inputs: { hash: HASH, points: LINE, preset: "default", dials: {} }, answer: plannedRoute(VIA, { winter_reports: "likely" }), gpx: "" };
  if (path === "/api/weather/check") return { alerts: [], rain: null, storm: null, gale: null, unchecked: [] };
  if (path === "/api/weather/hours") return { cells: [hours()], at: body.points.map(() => 0), checked: Date.now() / 1000, unchecked: [] };
  return path === "/api/route" ? plannedRoute(body.points, { winter_reports: "likely", ...(body.ice ? { ice: { level: body.ice, spots: [] } } : {}) }) : null;
};
const open = async () => {
  const page = await openApp({
    mode: "go",
    answer: icy,
  });
  sessionStorage.setItem("routemaker.start-on-computer", "yes");
  await tap(page, "Load route");
  await tap(page, /^To Union Station/);
  await page.until(() => page.all("group", "Adjust for ice and snow")[0]);
  return page;
};

test("changed, undone, then Full: planned for ice; Off brings the saved line back", async () => {
  const page = await open();
  await swap(page);
  await tap(page, "Undo");
  await page.wait(1000);
  const before = plans(page).length;
  await tap(page, "Full");
  await page.until(() => plans(page).length > before && plans(page).at(-1)!.body.ice);
  await page.wait(500);
  await tap(page, "Off");
  await page.wait(1000);
  assert.deepEqual(await ridden(page), VIA);
});

test("Full, then a change undone: still the plan for ice, not the saved line", async () => {
  const page = await open();
  await tap(page, "Full");
  await page.until(() => plans(page).at(-1)?.body.ice);
  await page.wait(500);
  await swap(page);
  await tap(page, "Undo");
  await page.wait(1000);
  assert.deepEqual(await ridden(page), LINE);
});

test("a route adjusted for ice, X and Undo, the signal lost, then Off: not the adjusted line, and planned again when the signal is back", async () => {
  let signal = true;
  const page = await openApp({
    mode: "go",
    hash: HASH,
    answer: (path, body: any) => {
      if (!signal) throw new TypeError("Failed to fetch");
      return icy(path, body);
    },
  });
  await page.until(() => page.all("group", "Adjust for ice and snow")[0]);
  await page.until(() => plans(page).at(-1)?.body.ice);
  await page.wait(500);
  await tap(page, "New destination");
  await tap(page, "Undo");
  await page.until(() => page.all("button", "Start ride")[0]);
  await page.wait(500);
  try {
    signal = false;
    Object.defineProperty(navigator, "onLine", { configurable: true, value: false });
    await act(async () => void window.dispatchEvent(new Event("offline")));
    await tap(page, "Off");
    await page.wait(1000);
    const before = plans(page).length;
    signal = true;
    Reflect.deleteProperty(navigator, "onLine");
    await act(async () => void window.dispatchEvent(new Event("online")));
    await page.until(() => plans(page).length > before);
    assert.equal(plans(page).at(-1)!.body.ice, undefined);
  } finally {
    Reflect.deleteProperty(navigator, "onLine");
  }
});

/** Go on an icy day with a route adjusted for ice, whose signal can go: `lose` and `back`. */
const iced = async (answer: (path: string, body: any) => unknown = icy) => {
  let signal = true;
  const page = await openApp({
    mode: "go",
    hash: HASH,
    answer: (path, body: any) => {
      if (!signal) throw new TypeError("Failed to fetch");
      return answer(path, body);
    },
  });
  const set = async (on: boolean) => {
    signal = on;
    if (on) Reflect.deleteProperty(navigator, "onLine");
    else Object.defineProperty(navigator, "onLine", { configurable: true, value: false });
    await act(async () => void window.dispatchEvent(new Event(on ? "online" : "offline")));
  };
  return { page, lose: () => set(false), back: () => set(true) };
};
const xThenUndo = async (page: Page) => {
  await tap(page, "New destination");
  await page.until(() => page.all("button", "Undo")[0]);
  await page.wait(300);
  await tap(page, "Undo");
  await page.wait(1000);
};

test("a route adjusted for ice, X and Undo: asked for at its own level at once, and shown with no signal", async () => {
  const { page, lose, back } = await iced();
  try {
    await page.until(() => plans(page).at(-1)?.body.ice);
    await page.wait(500);
    const before = plans(page).length;
    await xThenUndo(page);
    assert.deepEqual(plans(page).slice(before).map((r) => r.body.ice), ["likely"], "planned once, as it was");
    await lose();
    for (let i = 0; i < 2; i += 1) {
      await xThenUndo(page);
      assert.ok(page.all("button", "Start ride")[0], "the route is back");
      assert.equal(page.container.querySelector('[role="group"][aria-label="Adjust for ice and snow"] [aria-pressed="true"]')?.textContent, "Full");
    }
  } finally {
    await back();
  }
});

test("the signal lost before the plan for ice came: X and Undo bring back the route shown, planned for ice when the signal is back", async () => {
  // The planner cannot be reached for the plan for ice: the route as first planned stays on the screen.
  let reached = false;
  const { page, lose, back } = await iced((path, body) => {
    if (path === "/api/route" && body.ice && !reached) return new Promise(() => {});
    return icy(path, body);
  });
  try {
    await page.until(() => plans(page).at(-1)?.body.ice);
    await lose();
    await xThenUndo(page);
    assert.ok(page.all("button", "Start ride")[0], "the route is back");
    reached = true;
    const before = plans(page).length;
    await back();
    await page.until(() => plans(page).length > before);
    assert.equal(plans(page).at(-1)!.body.ice, "likely");
  } finally {
    await back();
  }
});

test("the ice setting changed with no signal, then X and Undo: the route of the old setting is not shown for it", async () => {
  const { page, lose, back } = await iced();
  try {
    await page.until(() => plans(page).at(-1)?.body.ice);
    await page.wait(500);
    await lose();
    await tap(page, "Off");
    await page.wait(500);
    await xThenUndo(page);
    assert.equal(page.all("button", "Start ride").length, 0);
    const before = plans(page).length;
    await back();
    await page.until(() => plans(page).length > before);
    assert.equal(plans(page).at(-1)!.body.ice, undefined);
  } finally {
    await back();
  }
});

test("a long trip planned on Plan it, the signal lost before its plan for ice: X and Undo bring it back", async () => {
  const long = () => new Response(JSON.stringify({ error: "confirm_long", code: "confirm_long", span_km: 160 }), { status: 409 });
  // Asked twice: the second Plan it sends its own request alone, as nothing else has changed.
  let asks = 2;
  const { page, lose, back } = await iced((path, body) => {
    if (path === "/api/route" && asks > 0) {
      asks -= 1;
      return long();
    }
    if (path === "/api/route" && body.ice) return new Promise(() => {});
    return icy(path, body);
  });
  try {
    await tap(page, "Plan it");
    await page.until(() => asks === 0);
    await page.wait(300);
    await tap(page, "Plan it");
    await page.until(() => plans(page).at(-1)?.body.ice);
    await page.wait(300);
    await lose();
    await xThenUndo(page);
    assert.ok(page.all("button", "Start ride")[0], "the route is back");
  } finally {
    await back();
  }
});
