/** Go: the X on the route's sheet, Undo after it, words shared over a route, and Route where nothing plans by itself. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute, type Page } from "./testSupport/openApp.ts";
import { click, nameOf, press, type } from "./testSupport/render.ts";

const LINK = "#p=-77.03000,38.91000;-77.02000,38.92000&preset=default&v=2";
const PLACES = [
  { name: "Dupont Circle", label: "Dupont Circle, Washington", kind: "place", lon: -77.0434, lat: 38.9096 },
  { name: "Logan Circle", label: "Logan Circle, Washington", kind: "place", lon: -77.0297, lat: 38.9096 },
];
const site = (path: string, body: any) =>
  path === "/api/me" ? { signed_in: false } : path === "/api/route" ? plannedRoute(body.points) : /^\/api\/(geocode|search)/.test(path) ? { results: PLACES.filter((p) => decodeURIComponent(path).toLowerCase().includes(p.name.slice(0, 5).toLowerCase())), attribution: [] } : null;
const tap = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));
const whereTo = (page: Page) => page.all("combobox", "Where to?")[0] as HTMLInputElement | undefined;
const pick = async (page: Page, box: string, words: string) => {
  const input = await page.until(() => page.all("combobox", box)[0]);
  await type(input, words);
  await page.until(() => input.closest(".place-search")?.querySelector('[role="option"]'));
  await press(input, "ArrowDown");
  await press(input, "Enter");
};

test("the X leaves a link's route, start and all, for Where to?; Undo brings it back, once", async () => {
  const page = await openApp({ mode: "go", hash: LINK, answer: site });
  await page.until(() => page.all("button", "Start ride")[0]);
  assert.equal(page.button("Save route").textContent, "Save", "its short word beside Start ride");
  assert.equal(page.all("button", /^(Undo|Redo)$/).length, 0, "nothing to undo yet");
  await tap(page, "New destination");
  assert.equal(document.activeElement, await page.until(() => whereTo(page)));
  assert.equal(page.all("button", "Start ride").length, 0);
  assert.ok(page.button(/^Start: none yet/));
  await tap(page, "Undo");
  await page.until(() => page.all("button", "Start ride")[0]);
  assert.match(document.activeElement?.tagName ?? "", /^H\d$/, "on the route");
  assert.equal(page.all("button", "Undo").length, 0);
});

test("the X keeps a start the rider typed", async () => {
  const page = await openApp({ mode: "go", answer: site });
  // With no location the row is open by itself.
  await page.wait(300);
  const row = page.all("button", /^Start: /)[0];
  if (row) await click(row);
  await pick(page, "Start from", "dupont");
  await page.until(() => page.all("button", /^Start: Dupont Circle/)[0]);
  await pick(page, "Where to?", "logan");
  await page.until(() => page.all("button", "Start ride")[0]);
  await tap(page, "New destination");
  assert.ok(await page.until(() => page.all("button", /^Start: Dupont Circle/)[0]));
  assert.equal(document.activeElement, whereTo(page));
});

test("words shared over a route: it is left as the X does, and Where to? has them", async () => {
  const page = await openApp({ mode: "go", hash: `?geo=${encodeURIComponent("geo:0,0?q=Logan Circle")}${LINK}`, answer: site });
  const box = await page.until(() => whereTo(page)?.value === "Logan Circle" && whereTo(page));
  assert.ok(box);
  await tap(page, "Undo");
  await page.until(() => page.all("button", "Start ride")[0]);
});

test("a long trip not planned: Route in Start ride's place asks for it", async () => {
  const long = () => new Response(JSON.stringify({ error: "confirm_long", code: "confirm_long", span_km: 160 }), { status: 409 });
  const page = await openApp({ mode: "go", hash: LINK, answer: (path, body: any) => (path === "/api/route" && !body.confirm_long ? long() : site(path, body)) });
  await tap(page, "Cancel");
  assert.equal(page.all("button", "Start ride").length, 0);
  const route = await page.until(() => page.container.querySelector<HTMLElement>(".go-start .start-button"));
  assert.equal(route.textContent, "Route");
  await click(route);
  await tap(page, "Plan it");
  await page.until(() => page.all("button", "Start ride")[0]);
});

test("in accessibility mode Locate is in the top bar, whose Map tools are under the zoom buttons", async () => {
  const page = await openApp({ mode: "go", stored: { "routemaker.accessMode": "on" }, answer: site });
  assert.ok((await page.until(() => page.all("button", "Locate")[0])).closest("nav"));
});

test("a place picked never flashes the unplanned trip's Route before its own request", async () => {
  const seen = new Set<string>();
  const watch = new MutationObserver(() => {
    for (const b of document.querySelectorAll(".go-start .start-button")) seen.add(b.textContent!);
  });
  const page = await openApp({ mode: "go", answer: site });
  await page.wait(500);
  const row = page.all("button", /^Start: /)[0];
  if (row) await click(row);
  await pick(page, "Start from", "dupont");
  await page.wait(500);
  watch.observe(document.body, { childList: true, subtree: true });
  await pick(page, "Where to?", "logan");
  await page.until(() => page.all("button", "Start ride")[0]);
  watch.disconnect();
  assert.ok(!seen.has("Route"), [...seen].join());
});

test("a change in Edit route shows the route's sheet from its top; closed with none, it stays where it was", async () => {
  const page = await openApp({ mode: "go", hash: LINK, answer: site });
  await page.until(() => page.all("button", "Start ride")[0]);
  const scroller = page.container.querySelector<HTMLElement>(".panel-scroll")!;
  const close = () => click([...page.container.querySelectorAll("#sheet-points button")].find((b) => nameOf(b) === "Close")!);
  for (const [change, top] of [[false, 40], [true, 0]] as const) {
    await tap(page, /^From /);
    if (change) await tap(page, "Swap");
    scroller.scrollTop = 40;
    await close();
    await page.wait();
    assert.equal(scroller.scrollTop, top);
    assert.equal(document.activeElement, page.button(/^From /));
  }
});

test("Done after a ride clears Go; the Undo it speaks of is there and brings the route back", async () => {
  const page = await openApp({ mode: "go", hash: LINK, answer: site });
  sessionStorage.setItem("routemaker.start-on-computer", "yes");
  await tap(page, "Start ride");
  const slide = await page.until(() => page.container.querySelector<HTMLInputElement>(".ride-slide-range"));
  for (const to of ["25", "50", "75", "100"]) {
    await press(slide, "ArrowRight");
    if (slide.isConnected) await type(slide, to);
  }
  await tap(page, "Done");
  await page.until(() => whereTo(page));
  // Not in Where to?, which would open on the last places.
  const row = page.button(/^Start: /);
  await page.until(() => document.activeElement === row);
  await tap(page, "Undo");
  await page.until(() => page.all("button", "Start ride")[0]);
});

test("with no signal, X then Undo brings the route back, though it was not kept", async () => {
  let signal = true;
  const page = await openApp({
    mode: "go",
    hash: LINK,
    answer: (path, body) => {
      if (!signal) throw new TypeError("Failed to fetch");
      return site(path, body);
    },
  });
  await page.until(() => page.all("button", "Start ride")[0]);
  signal = false;
  Object.defineProperty(navigator, "onLine", { configurable: true, value: false });
  try {
    for (let i = 0; i < 2; i += 1) {
      await tap(page, "New destination");
      await page.until(() => whereTo(page));
      await tap(page, "Undo");
      await page.until(() => page.all("button", "Start ride")[0]);
    }
  } finally {
    Reflect.deleteProperty(navigator, "onLine");
  }
});

test("a closure check that answers once its route is left asks nothing over the first screen, and does after Undo", async () => {
  const CLOSED = { closures: [{ id: 1, index: 0, reason: "Water main", source: "DDOT", starts_at: null, ends_at: null, location: { type: "Point", coordinates: [-77.025, 38.915] } }], index: [0], unchecked: null, notices: [] };
  for (const undone of [false, true]) {
    let release = () => {};
    const page = await openApp({
      mode: "go",
      hash: LINK,
      answer: (path, body) => (path.startsWith("/api/closures/check") ? new Promise((resolve) => (release = () => resolve(CLOSED))) : site(path, body)),
    });
    await page.until(() => page.all("button", "Start ride")[0]);
    await page.until(() => page.asked.some((r) => r.path.startsWith("/api/closures/check")));
    await tap(page, "New destination");
    await page.until(() => whereTo(page));
    if (undone) {
      await tap(page, "Undo");
      await page.until(() => page.all("button", "Start ride")[0]);
    }
    release();
    await page.wait(300);
    assert.equal(page.all("dialog", /closure/i).length + page.all("alertdialog", /closure/i).length, undone ? 1 : 0, undone ? "back on the route" : "left");
    await page.unmount();
  }
});
