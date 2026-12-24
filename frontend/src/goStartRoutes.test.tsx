/** Go's start row in the whole page: a saved route is two taps, and Load route's popup the same one as Plan's. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute } from "./testSupport/openApp.ts";
import { click } from "./testSupport/render.ts";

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

test("Go: Start, then the route: it is on screen, with the focus on its heading", async () => {
  const page = await openApp({ mode: "go", answer: site });
  await page.until(() => page.all("button", "Favorites")[0]);
  // No location here: the row is open by itself. Else the first tap opens it.
  const row = page.all("button", /^Start: /)[0];
  if (row) await click(row);
  await click(await page.until(() => page.all("button", /^To Union Station/)[0]));
  await page.until(() => page.all("button", "New destination")[0]);
  assert.equal(page.all("combobox", "Start from").length, 0);
  assert.match(document.activeElement?.tagName ?? "", /^H\d$/);
  await page.unmount();
});

test("Load route: one popup of one name, from Go's start row and from Plan's bar", async () => {
  for (const mode of ["go", "plan"] as const) {
    const page = await openApp({ mode, answer: site });
    const row = page.all("button", /^Start: /)[0];
    if (row) await click(row);
    await click(await page.until(() => page.all("button", "Load route")[0]));
    await page.until(() => page.all("dialog", "Load route")[0]);
    assert.ok(page.button("Open GPX file"));
    await page.unmount();
  }
});
