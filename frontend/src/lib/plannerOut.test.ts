/** When the phone stands in for the planner (lib/plannerOut.ts): what counts as out, and a request that stalls. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { requestRoute } from "./api.ts";
import { OUT, answerOrOut, plannerOut } from "./plannerOut.ts";

const POINTS: [number, number][] = [[-77.05, 38.9], [-77.03, 38.91]];
const errorOf = async (answer: () => Response | Promise<Response>) => {
  const result = await requestRoute(POINTS, "default", { fetchImpl: async () => answer() });
  assert.ok(!result.ok);
  return result.error;
};
const json = (status: number, body: unknown, headers = {}) => new Response(JSON.stringify(body), { status, headers });
const page = (status: number) => new Response("<html>Sign in to this Wi-Fi</html>", { status, headers: { "Content-Type": "text/html" } });

test("out: no connection, our routers or server down, and a page that is not the planner's", async () => {
  const out: [string, () => Response][] = [
    ["no connection", () => { throw new TypeError("Failed to fetch"); }],
    ["the routing engine down", () => json(502, { detail: "The router did not answer." })],
    ["nginx with nothing behind it", () => page(502)],
    ["timed out", () => page(504)],
    ["a failure in the server", () => json(500, { detail: "x" })],
    ["a Wi-Fi sign-in page", () => page(200)],
    ["a firewall's refusal", () => page(403)],
    ["a firewall's not found, never said as no route", () => page(404)],
    ["network sign-in required", () => json(511, {})],
  ];
  for (const [what, answer] of out) assert.equal(plannerOut(await errorOf(answer)), true, what);
});

test("not out: the planner looked and said no, asked to slow down, or a long ride ran out of time or waits its turn", async () => {
  for (const [status, body] of [[404, { detail: "No route joins these points on this preset." }], [422, {}], [400, { detail: "Bad" }], [409, { code: "confirm_long" }], [429, {}], [503, { code: "long_ride_timed_out" }], [503, { code: "long_queued" }]] as const)
    assert.equal(plannerOut(await errorOf(() => json(status, body))), false, `${status} ${JSON.stringify(body)}`);
  assert.equal(plannerOut(await errorOf(() => page(401))), false, "signed out");
});

test("a stalled request is given up on only once the server does not answer a small check either", async () => {
  const never = new Promise<string>(() => {});
  assert.equal(await answerOrOut(never, async () => false, 5), OUT);
  // There, only slow (a long calm plan): waited for, checked again and again.
  let checks = 0;
  const slow = new Promise<string>((resolve) => setTimeout(() => resolve("route"), 120));
  assert.equal(await answerOrOut(slow, async () => (checks++, true), 5), "route");
  assert.ok(checks >= 2, `${checks}`);
  // A crowded network: small checks get through until one does not.
  checks = 0;
  assert.equal(await answerOrOut(never, async () => ++checks < 3, 5), OUT);
  assert.equal(checks, 3);
  // Answered during the check: the answer. In good time: no check at all.
  assert.equal(await answerOrOut(new Promise((resolve) => setTimeout(() => resolve("late"), 15)), () => new Promise((resolve) => setTimeout(() => resolve(false), 60)), 5), "late");
  assert.equal(await answerOrOut(Promise.resolve("now"), async () => assert.fail("checked")), "now");
  await assert.rejects(answerOrOut(Promise.reject(new Error("x")), async () => false, 5), /x/);
});
