// The closure dialog as the rider reads it: what is closed, until when, where on the route, then the source, a line each.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { ClosureDialog, type ClosureAsk } from "./ClosureDialog.tsx";

const closure = (over = {}) => ({
  id: "a", kind: "closed" as const, road: "Constitution Avenue NW", from_m: 644, to_m: 1287, end: null, source: "MPD",
  text: "Constitution Avenue NW, from 0.4 mi (0.6 km) to 0.8 mi (1.3 km) along the route, no end date given.",
  title: "Constitution Avenue NW: closed", when_text: "Closed until Dec 28", source_name: "MPD advisory", url: "https://mpdc.dc.gov/", ...over,
});
const show = (ask: Partial<ClosureAsk>) => render(<ClosureDialog ask={{ why: "ride", closures: [closure()], unchecked: null, ...ask }} onReroute={() => {}} onAnyway={() => {}} onCancel={() => {}} />);
const lines = (item: Element) => [...item.querySelectorAll("p")].map((p) => p.textContent?.trim());

test("each closure is what, when, where and source, a line each; one with no name leads with its dates", async () => {
  const screen = await show({ closures: [closure(), closure({ id: "b", title: "Closed" })] });
  assert.ok(screen.dialog("This route goes through 2 closures"));
  const [named, bare] = [...screen.container.querySelectorAll(".closure-list > li")].map(lines);
  assert.deepEqual(named, ["Constitution Avenue NW", "Closed until Dec 28", "0.4 to 0.8 mi (0.6 to 1.3 km) along the route", "Source: MPD advisory"]);
  assert.equal(bare[0], "Closed until Dec 28");
  assert.equal(bare.length, 3);
  assert.deepEqual(screen.all("button").map((b) => b.textContent), ["Reroute around them", "Ride it anyway", "Cancel"]);
});

test("a run or walk has no Reroute, and what could not be checked is said", async () => {
  const screen = await show({ onFoot: true, unchecked: "Work zones could not be checked." });
  assert.deepEqual(screen.all("button").map((b) => b.textContent), ["Ride it anyway", "Cancel"]);
  assert.match(screen.text(), /Work zones could not be checked\./);
});
