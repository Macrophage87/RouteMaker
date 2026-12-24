/** A leader's Broadcast link opened on a phone, in the whole page: the ride starts by itself and asks about the dot. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute } from "./testSupport/openApp.ts";

const LINE = [[-77.0434, 38.9096], [-77.0063, 38.8973]];
const PLAN = "#p=-77.04340,38.90960;-77.00630,38.89730&preset=default&v=2";
const ID = "b".repeat(32);
const LINK = `${PLAN}&route=${ID}&ride=1&lead=${"B".repeat(21)}A&k=${"C".repeat(21)}A`;
const SHARED = { source: "plan", name: "A friend's ride", line: LINE, distance_m: 5000, inputs: { hash: PLAN, points: [] }, answer: plannedRoute(LINE), gpx: "" };

test("a broadcast link opened on a phone starts the ride with no press, and asks Show me as a dot?", async (t) => {
  const real = globalThis.matchMedia;
  t.mock.method(globalThis, "matchMedia", (query: string) => (query === "(pointer: coarse)" ? { matches: true, media: query, addEventListener() {}, removeEventListener() {} } : real.call(window, query)));
  const page = await openApp({
    hash: LINK,
    answer: async (path, body: any) => {
      if (path === `/api/shared-routes/${ID}`) {
        // Slower than the page's first plan, as over a network.
        await new Promise((resolve) => setTimeout(resolve, 1000));
        return { id: ID, ...SHARED };
      }
      return path === "/api/me" ? { signed_in: false } : path === "/api/route" ? plannedRoute(body.points) : null;
    },
  });
  await page.until(() => page.container.querySelector(".ride-slide-range"));
  await page.until(() => /Show me as a dot to others on this ride\?/.test(document.body.textContent!));
  assert.equal(page.all("dialog").length, 1, "one dialog");
  assert.match(page.all("dialog")[0].textContent!, /Joined the ride "A friend's ride"/);
});
