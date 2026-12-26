/** Go and Plan: a planned route's map for no signal is offered above Start, and Start is there without it. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute } from "./testSupport/openApp.ts";
import { cutSquares, filesOf, listing, madeNetwork } from "./testSupport/squareMaps.ts";

const LINK = "#p=-77.03000,38.91000;-77.23000,38.92000&preset=default&v=2";
const FILES = filesOf(cutSquares(madeNetwork(60, 50)));
const sizes = Object.fromEntries(Object.keys(FILES).map((id) => [id, 6 * 1024 * 1024]));
const list = listing(FILES, [{ id: "west", name: "West", squares: Object.keys(FILES) }], undefined, sizes);

for (const mode of ["go", "plan"] as const) {
  test(`${mode}: the offer stands before Start, asked for once`, async () => {
    const page = await openApp({ mode, hash: LINK, answer: (path, body: any) => (path === "/api/me" ? { signed_in: false } : path === "/api/route" ? plannedRoute(body.points) : path.startsWith("/api/offline/packs") ? list : null) });
    await page.until(() => page.all("button", /^Start ride/)[0]);
    const add = await page.until(() => page.all("button", "Add")[0]);
    assert.match(page.text(), /Map for no signal along this route: \d+ MB/);
    // The panel's Start: Plan has another in its bar on the map.
    const start = page.all("button", /^Start ride/).at(-1)!;
    assert.ok(add.compareDocumentPosition(start) & Node.DOCUMENT_POSITION_FOLLOWING);
    // Settings' own line for the maps, in the page too, asks for the same list.
    await page.until(() => page.container.querySelector(".region-pack-row"));
    await page.wait();
    assert.equal(page.asked.filter((a) => a.path.startsWith("/api/offline/packs")).length, 1);
  });
}
