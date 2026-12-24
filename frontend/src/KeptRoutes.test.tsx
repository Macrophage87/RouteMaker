/** The routes kept for offline, in the whole App: a ride's route kept by itself, and what My routes says of them. */
import "./testSupport/browserStorage.ts";
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute, type Answer, type Page } from "./testSupport/openApp.ts";
import { click } from "./testSupport/render.ts";

const PLAN = "#p=-77.05000,38.90000;-77.04000,38.91000&preset=default&v=2";
const site: Answer = (path, body: any) => (path === "/api/route" ? plannedRoute(body.points) : null);
const press = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));

/** Rides the plan, then opens the app again: what My routes says. */
async function myRoutesAfterARide(): Promise<string> {
  const page = await openApp({ mode: "go", hash: PLAN, answer: site });
  await press(page, "Start ride");
  await press(page, "Start anyway");
  await page.wait(500);
  await page.unmount();
  const again = await openApp({ mode: "plan", answer: site });
  await press(again, /^Save & load/);
  await press(again, /^My routes/);
  const list = await again.until(() => document.querySelector(".kept-routes"));
  await again.until(() => !list.textContent?.includes("Reading the routes"));
  return list.textContent ?? "";
}

test("a browser tab keeps no ride by itself, and is told of Safari's seven days", async () => {
  const said = await myRoutesAfterARide();
  assert.match(said, /No routes are kept/);
  assert.match(said, /Safari may clear them after seven days/);
});

// Its WebView is not a standalone display, so it was taken for a tab (backlog 2026-11-12, area 13 item 11).
test("the Android app keeps the last ride as the installed web app does, and is not told of Safari", async () => {
  const none = () => new Promise(() => undefined);
  (globalThis as any).Capacitor = { isNativePlatform: () => true, getPlatform: () => "android", isPluginAvailable: () => false, nativePromise: none, nativeCallback: () => "0" };
  try {
    const said = await myRoutesAfterARide();
    assert.match(said, /Last ride, kept/);
    assert.doesNotMatch(said, /Safari/);
  } finally {
    delete (globalThis as any).Capacitor;
  }
});
