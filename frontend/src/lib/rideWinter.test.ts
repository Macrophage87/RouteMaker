// Ride's snow and ice report (lib/rideWinter.ts): the menu as the rider sees it, and what is sent.
import { test } from "node:test";
import assert from "node:assert/strict";
import { createElement } from "react";
import { click, render } from "../testSupport/render.ts";
import { RIDE_WINTER_NAME, RideWinterMenu, sendWinterReport, winterReportNear, winterSaid, type WinterLevel } from "./rideWinter.ts";

test("the menu offers the five levels with the owner's numbers, and one press picks", async () => {
  const picked: WinterLevel[] = [];
  const screen = await render(createElement(RideWinterMenu, { id: "w", open: true, near: false, onPick: (l: WinterLevel) => picked.push(l), onClose: () => {} }));
  assert.match(screen.text(), new RegExp(RIDE_WINTER_NAME));
  const text = screen.text();
  for (const words of ["1Some snow or ice, easy to ride around", "2Snow or ice, needs care", "3Needs studs or fat tires", "4Walk the bike", "5Impassable"]) assert.ok(text.includes(words), words);
  assert.doesNotMatch(text, /No snow or ice now/, "0 is only to correct another report");
  assert.match(text, /On the path or road itself\. Snow on the grass beside it does not count\./);
  await click(screen.get("button", /Walk the bike/));
  assert.deepEqual(picked, [4]);
});

test("0 is offered only where a report is near, and says it clears it", async () => {
  const picked: WinterLevel[] = [];
  const screen = await render(createElement(RideWinterMenu, { id: "w", open: true, near: true, onPick: (l: WinterLevel) => picked.push(l), onClose: () => {} }));
  await click(screen.get("button", /No snow or ice now \(clears the report here\)/));
  assert.deepEqual(picked, [0]);
});

test("a report sends the spot and the level, and nothing about the rider", async () => {
  const calls: { url: string; init: RequestInit }[] = [];
  const post = (async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    return { ok: true } as Response;
  }) as typeof fetch;
  assert.equal(await sendWinterReport("https://x.test", 3, [-77.03123456, 38.90123456], post), true);
  assert.equal(calls[0].url, "https://x.test/api/winter-reports");
  const { token, ...rest } = JSON.parse(String(calls[0].init.body));
  assert.deepEqual(rest, { lon: -77.03123, lat: 38.90123, level: 3 });
  // A random mark for this page alone (the owner, 2026-12-09): the same on its next report, so the server counts
  // one page's reports of one spot once.
  assert.match(token, /^[0-9a-f]{32}$/);
  await sendWinterReport("https://x.test", 5, [-77.03, 38.9], post);
  assert.equal(JSON.parse(String(calls[1].init.body)).token, token);
});

test("a send that fails says so, and the look for a near report is null when it cannot be asked", async () => {
  const down = (async () => {
    throw new Error("offline");
  }) as unknown as typeof fetch;
  assert.equal(await sendWinterReport("https://x.test", 2, [-77, 38.9], down), false);
  assert.equal(await winterReportNear("https://x.test", [-77, 38.9], down), null);
  const found = (async () => ({ ok: true, json: async () => ({ level: 4 }) }) as Response) as typeof fetch;
  assert.equal(await winterReportNear("https://x.test", [-77, 38.9], found), 4);
  assert.match(winterSaid(2, false), /could not be sent/);
  assert.equal(winterSaid(2, true), "Reported: Snow or ice, needs care.");
  assert.equal(winterSaid(0, true), "The report here was cleared.");
});
