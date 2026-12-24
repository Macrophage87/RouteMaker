/** A first visit whose map has not drawn yet: keeping the route, or starting a ride on it, keeps the app for offline too. */
import "./testSupport/browserStorage.ts";
import { test } from "node:test";
import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import { openApp, plannedRoute, type Page } from "./testSupport/openApp.ts";
import { click } from "./testSupport/render.ts";

// The worker is registered only in a production build: this one is.
registerHooks({
  load(url, context, next) {
    const loaded = next(url, context);
    if (!url.includes("/lib/appWorker.ts")) return loaded;
    return { ...loaded, source: new TextDecoder().decode(loaded.source as Uint8Array).replace(/import\.meta\.env\.PROD/, "true") };
  },
});

const press = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));

/** A plan's link opened for the first time; the map stays short of its first idle. How often the worker was registered. */
async function firstVisit(mode: "go" | "plan") {
  const seen = { registered: 0 };
  const registration = { waiting: null, installing: null, addEventListener() {}, update: async () => undefined };
  const register = async () => ((seen.registered += 1), registration);
  Object.defineProperty(navigator, "serviceWorker", { configurable: true, value: { controller: null, register, addEventListener() {}, removeEventListener() {} } });
  Object.assign(window, { isSecureContext: true });
  const answer = (path: string, body: any) => (path === "/api/route" ? plannedRoute(body.points) : null);
  const page = await openApp({ mode, hash: "#p=-77.05000,38.90000;-77.04000,38.91000&preset=default&v=2", answer });
  await page.until(() => page.all("button", mode === "go" ? "Start ride" : "Save route")[0]);
  await page.wait(300);
  assert.equal(seen.registered, 0, "the map comes first");
  return { page, seen };
}

test("Save route before the map has drawn keeps the app for offline too", async () => {
  const { page, seen } = await firstVisit("plan");
  await press(page, "Save route");
  await page.until(() => seen.registered === 1);
  await page.unmount();
});

test("a ride started before the map has drawn keeps the app for offline too", async () => {
  const { page, seen } = await firstVisit("go");
  await press(page, "Start ride");
  await press(page, "Start anyway");
  await page.until(() => seen.registered === 1);
  await page.unmount();
});
