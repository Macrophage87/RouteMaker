/** Go's start row in the whole page: a saved route is two taps, and Load route's popup the same one as Plan's. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute, type Page } from "./testSupport/openApp.ts";
import { click, nameOf, press, type } from "./testSupport/render.ts";

const LINE = [[-77.0434, 38.9096], [-77.0063, 38.8973]];
const made = { created_at: "2026-12-01T12:00:00Z", updated_at: "2026-12-01T12:00:00Z" };
const SAVED = { id: 7, name: "To Union Station", source: "plan", distance_m: 5000, preset: "default", ...made };
const HASH = "#p=-77.04340,38.90960;-77.00630,38.89730&preset=default&v=2";
const site = async (path: string) => {
  if (path === "/api/me") return { signed_in: true, sign_in: true };
  if (path === "/api/me/routes") return { routes: [SAVED] };
  if (path === "/api/me/routes/7") return { ...SAVED, line: LINE, inputs: { hash: HASH }, answer: null, gpx: null };
  if (path === "/api/me/drafts") return { drafts: [] };
  if (path === "/api/route") return plannedRoute(LINE);
  return null;
};

/** The rider's location, found at once: at Dupont Circle. */
const located = () => {
  Object.defineProperty(window, "isSecureContext", { configurable: true, value: true });
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: { getCurrentPosition: (found: PositionCallback) => found({ coords: { latitude: 38.9096, longitude: -77.0434, accuracy: 10 }, timestamp: Date.now() } as GeolocationPosition), watchPosition: () => 0, clearWatch: () => {} },
  });
};

test("signed in, two ways to a route from Go's first screen: Load route's popup, and Start's own list", async (t) => {
  located();
  t.after(() => Reflect.deleteProperty(navigator, "geolocation"));
  for (const opener of ["Load route", /^Start: /] as const) {
    const page = await openApp({ mode: "go", answer: site });
    await page.until(() => page.all("button", "Favorites")[0] && page.all("button", /^Start: /)[0]);
    await click(page.button(opener));
    assert.equal(page.all("button", "Load route").length, 1);
    await click(await page.until(() => page.all("button", /^To Union Station/)[0]));
    await page.until(() => page.all("button", "New destination")[0]);
    assert.equal(page.all("combobox", "Start from").length, 0);
    assert.match(document.activeElement?.tagName ?? "", /^H\d$/, "the focus on its heading");
    await page.unmount();
  }
});

test("with the location off: the box and the two tiles, no list", async () => {
  const page = await openApp({ mode: "go", answer: site });
  await page.until(() => page.all("button", "Favorites")[0] && page.all("combobox", "Start from")[0]);
  assert.ok(page.button("Load route") && page.get("link", "Featured routes"));
  await page.wait(300);
  assert.equal(page.all("button", /^To Union Station/).length, 0);
});

const LOGAN = { name: "Logan Circle", label: "Logan Circle, Washington", kind: "place", lon: -77.0297, lat: 38.9096 };
const DUPONT = { name: "Dupont Circle", label: "Dupont Circle, Washington", kind: "place", lon: -77.0434, lat: 38.9096 };

test("Go: a route opened drops the destination that waited for a start", async () => {
  const page = await openApp({ mode: "go", answer: async (path) => (/^\/api\/(geocode|search)/.test(path) ? { results: [/logan/i.test(path) ? LOGAN : DUPONT], attribution: [] } : site(path)) });
  await page.until(() => page.all("button", "Favorites")[0]);
  const pick = async (box: string, words: string) => {
    const input = await page.until(() => page.all("combobox", box)[0]);
    await type(input, words);
    await page.until(() => input.closest(".place-search")?.querySelector('[role="option"]'));
    await press(input, "ArrowDown");
    await press(input, "Enter");
  };
  await pick("Where to?", "logan");
  await page.until(() => /To Logan Circle/.test(page.text()));
  await click(page.button("Load route"));
  await click(await page.until(() => page.all("button", /^To Union Station/)[0]));
  await click(await page.until(() => page.all("button", "New destination")[0]));
  await page.until(() => page.all("combobox", "Where to?")[0]);
  assert.doesNotMatch(page.text(), /To Logan Circle/);
  const before = page.asked.length;
  await pick("Start from", "dupont");
  await page.until(() => page.all("button", /^Start: Dupont Circle/)[0]);
  await page.wait(1000);
  assert.deepEqual(page.asked.slice(before).filter((r) => r.path === "/api/route"), []);
  assert.equal(page.all("button", "New destination").length, 0, "no route");
});

test("Load route: one popup of one name, from Go's start row and from Plan's bar", async () => {
  for (const mode of ["go", "plan"] as const) {
    const page = await openApp({ mode, answer: site });
    const row = page.all("button", /^Start: /)[0];
    if (row) await click(row);
    await click(await page.until(() => page.all("button", "Load route")[0]));
    await page.until(() => page.all("dialog", "Load route")[0]);
    assert.ok(page.button("Add GPX"));
    await page.unmount();
  }
});

test("a recent route that answers after another place was picked, or Load route opened, opens nothing", async (t) => {
  located();
  t.after(() => Reflect.deleteProperty(navigator, "geolocation"));
  for (const later of ["place", "popup"] as const) {
    let answer = () => {};
    const page = await openApp({
      mode: "go",
      answer: async (path) => (path === "/api/me/routes/7" ? new Promise((resolve) => (answer = () => resolve(site(path)))) : /^\/api\/(geocode|search)/.test(path) ? { results: [LOGAN], attribution: [] } : site(path)),
    });
    await page.until(() => page.all("button", "Favorites")[0]);
    await click(await page.until(() => page.all("button", /^Start: /)[0]));
    await click(await page.until(() => page.all("button", /^To Union Station/)[0]));
    if (later === "popup") await click(page.button("Load route"));
    else {
      // The place waits for the location, so the start row is still there as the route comes in.
      navigator.geolocation.getCurrentPosition = () => {};
      const box = await page.until(() => page.all("combobox", "Where to?")[0]);
      await type(box, "logan");
      await page.until(() => box.closest(".place-search")?.querySelector('[role="option"]'));
      await press(box, "ArrowDown");
      await press(box, "Enter");
    }
    answer();
    await page.wait(500);
    if (later === "popup") assert.equal(page.all("dialog", "Load route").length, 1, "still open");
    assert.doesNotMatch(location.hash, /-77\.00630/, `the late route, after the ${later}`);
    await page.unmount();
  }
});

const CLOSED = { closures: [{ id: 1, index: 0, reason: "Water main", source: "DDOT", starts_at: null, ends_at: null, location: { type: "Point", coordinates: [-77.03, 38.92] } }], index: [0], unchecked: null, notices: [] };
const VIA = [LINE[0], [-77.03, 38.92], LINE[1]];
for (const [kind, fixed, change, rides] of [
  ["a fixed route, changed then undone, is ridden on its saved line", true, "undone", VIA],
  ["an ordinary saved route, changed then undone, is planned again", false, "undone", LINE],
  ["a fixed route, changed and saved unfixed, then undone, is planned again", true, "saved", LINE],
  ["a fixed route rerouted round a closure, then changed and undone, is planned again", true, "rerouted", LINE],
  ["a fixed route with a change kept is ridden as planned for the change", true, "kept", [...LINE].reverse()],
] as const) {
  test(`Go: ${kind}`, async () => {
    const saved = { ...SAVED, fixed };
    const page: Page = await openApp({
      mode: "go",
      answer: async (path, body: any) => {
        if (path === "/api/me/routes") return body ? { ...saved, id: 8, name: body.name, fixed: false } : { routes: [saved] };
        // Asked once the saved line is on screen.
        if (path === "/api/closures/check" && change === "rerouted" && page.asked.filter((r) => r.path === path).length === 1) return new Promise((r) => setTimeout(() => r(CLOSED), 1000));
        if (path === "/api/me/routes/7") return { ...saved, line: VIA, inputs: { hash: HASH, points: LINE, preset: "default", dials: {} }, answer: plannedRoute(VIA), gpx: "" };
        return path === "/api/route" ? plannedRoute(body.points) : site(path);
      },
    });
    sessionStorage.setItem("routemaker.start-on-computer", "yes");
    await click(await page.until(() => page.all("button", "Load route")[0]));
    await click(await page.until(() => page.all("button", /^To Union Station/)[0]));
    if (change === "rerouted") {
      const around = await page.until(() => page.all("button", /^Reroute/)[0]);
      const asked = page.asked.filter((r) => r.path === "/api/route").length;
      await click(around);
      await page.until(() => page.asked.filter((r) => r.path === "/api/route").length > asked);
      await page.wait(300);
    }
    await click(await page.until(() => page.all("button", /^From /)[0]));
    await click(await page.until(() => page.all("button", "Swap")[0]));
    await click([...page.container.querySelectorAll("#sheet-points button")].find((b) => nameOf(b) === "Close")!);
    const swapped = (r: { path: string; body: any }) => r.path === "/api/route" && JSON.stringify(r.body.points).startsWith("[[-77.0063");
    await page.until(() => page.asked.some(swapped));
    await page.wait(500);
    if (change === "saved") {
      await click(page.button("Save route"));
      await click(await page.until(() => page.container.querySelector<HTMLElement>(".save-route-form button[type=submit]")));
      await page.wait(300);
    }
    if (change !== "kept") await click(page.button("Undo"));
    await page.wait(1000);
    await click(await page.until(() => page.all("button", "Start ride")[0]));
    const ridden = await page.until(() => localStorage.getItem("routemaker.ride-left"));
    assert.deepEqual(JSON.parse(ridden).route.geometry.coordinates, rides);
  });
}
