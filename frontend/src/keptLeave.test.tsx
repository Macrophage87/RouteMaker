/** Go with no signal, on a route kept on this device: the X, and Undo after it. */
import { rowsOf } from "./testSupport/browserStorage.ts";
import { test } from "node:test";
import { openApp, plannedRoute, type Page } from "./testSupport/openApp.ts";
import { click } from "./testSupport/render.ts";

const LINK = "#p=-77.03000,38.91000;-77.02000,38.92000&preset=default&v=2";
const site = (path: string, body: any) => (path === "/api/me" ? { signed_in: false } : path === "/api/route" ? plannedRoute(body.points) : null);
const press = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));

test("a kept route still says it may be out of date after X and Undo", async () => {
  const page = await openApp({ mode: "go", hash: LINK, answer: site });
  await press(page, "Save route");
  await page.until(() => rowsOf("routemaker-offline", "routes").length === 1);
  await page.unmount();
  const later = await openApp({
    mode: "go",
    hash: LINK,
    answer: () => {
      throw new TypeError("Failed to fetch");
    },
  });
  const warned = () => /may be out of date/.test(later.text()) && later.all("button", "Start ride")[0];
  await later.until(warned);
  await press(later, "New destination");
  await later.until(() => !later.all("button", "Start ride")[0]);
  await press(later, "Undo");
  await later.until(warned);
});
