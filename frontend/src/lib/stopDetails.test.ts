// A stop's details (Stephen 2026-12-13: a shopping list, an interval set): kept clean, on the stop's pair, in the link
// (`sd=`), within its share of the link, in a GPX file's route point, and never on a via point.
import { test } from "node:test";
import assert from "node:assert/strict";
import type { LonLat } from "./geo.ts";
import {
  DETAILS_LINK_MAX,
  STOP_DETAILS_MAX,
  ViaMarks,
  cleanStopDetails,
  decodeStopDetails,
  encodeStopDetails,
  stopDetails,
  stopDetailsFit,
} from "./pointKinds.ts";
import { decodePlan, encodePlan } from "./planHash.ts";
import { writeGpx } from "./gpx.ts";

const p = (lon: number): LonLat => [lon, 38.9];

test("details are kept as plain text: line breaks kept, other control characters out, at most STOP_DETAILS_MAX", () => {
  assert.equal(cleanStopDetails("  Milk \r\n\tEggs  \r\n\n\n\nBread\u0007 "), "Milk\nEggs\n\nBread");
  assert.equal(cleanStopDetails("   \n  "), undefined);
  assert.equal(cleanStopDetails(undefined), undefined);
  assert.equal(cleanStopDetails("<script>x</script>"), "<script>x</script>", "kept as words: shown as text, never run");
  assert.equal(Array.from(cleanStopDetails("é".repeat(STOP_DETAILS_MAX + 50)) ?? "").length, STOP_DETAILS_MAX);
  // Characters, not UTF-16 units: an emoji is never cut in half.
  assert.equal(Array.from(cleanStopDetails("🥚".repeat(STOP_DETAILS_MAX + 1)) ?? "").length, STOP_DETAILS_MAX);
});

test("details stay on the stop's pair through a move and a switch of kind, and a via point carries none", () => {
  const marks = new ViaMarks();
  const stop = marks.named(p(-77.01), "Grocery");
  marks.setDetails(stop, "Milk\nEggs");
  assert.equal(marks.detailsOf(marks.moved(stop, p(-77.011))), "Milk\nEggs");
  const via = marks.withKind(stop, "via");
  assert.equal(marks.detailsOf(marks.withKind(via, "stop")), "Milk\nEggs");
  const points = [p(-77.0), stop, via, p(-77.03)];
  assert.deepEqual([...stopDetails(points, marks.detailsOf, marks.isVia)], [[1, "Milk\nEggs"]], "the via point's left out");
  marks.setDetails(stop, "  ");
  assert.equal(marks.detailsOf(stop), undefined, "blank takes them away");
});

test("the link carries each stop's details (`sd=`) and reads them back; an older link has none", () => {
  const marks = new ViaMarks();
  const list = "Milk & eggs\n#2 bread; 50% off\n4 x 4 min @ 300 W";
  const points = [p(-77.0), marks.named(p(-77.01), "Grocery"), p(-77.02), p(-77.03)];
  marks.setDetails(points[1], list);
  marks.setDetails(points[2], "Intervals: 5 x 3 min");
  const details = stopDetails(points, marks.detailsOf, marks.isVia);
  const hash = encodePlan(points, "default", undefined, [], [], undefined, "q", [], undefined, details);
  assert.equal(new URLSearchParams(hash.slice(1)).getAll("sd").length, 2);
  assert.ok(!hash.includes("\n") && !hash.includes(" "), "written as the address writes it");
  assert.deepEqual([...decodePlan(hash).details], [[1, list], [2, "Intervals: 5 x 3 min"]]);
  assert.equal(decodePlan(encodePlan(points, "default", undefined, [], [], undefined, "q", [], undefined, new Map())).details.size, 0);
  // An end, a point past the plan, junk and blank are dropped; what is read is cleaned again.
  assert.deepEqual([...decodeStopDetails(["0:Start", "4:Past", "x:y", "2:", "2:  Ok\u0000 "], 4)], [[2, "Ok"]]);
});

test("the details' share of the link: those past DETAILS_LINK_MAX are left out, and the page can tell beforehand", () => {
  const full = "Milk\n".repeat(STOP_DETAILS_MAX / 5);
  const many = new Map([1, 2, 3, 4, 5, 6].map((i) => [i, full]));
  const values = encodeStopDetails(many);
  assert.ok(values.length < 6 && values.length > 0);
  const length = values.reduce((n, v) => n + 4 + new URLSearchParams({ sd: v }).toString().length - 3, 0);
  assert.ok(length <= DETAILS_LINK_MAX, `${length}`);
  assert.equal(stopDetailsFit(many), false);
  assert.equal(stopDetailsFit(new Map([[1, full]])), true);
});

test("a GPX file carries a stop's details as its route point's description, escaped", () => {
  const points = [p(-77.0), p(-77.01), p(-77.02)];
  const gpx = writeGpx({
    name: "n",
    description: "d",
    attribution: [],
    preset: "default",
    planPoints: points,
    stopNames: new Map([[1, "Grocery"]]),
    stopDetails: new Map([[1, "Milk & <eggs>\nBread"]]),
    geometry: points,
  });
  assert.match(gpx, /<name>Grocery<\/name>\n\s*<desc>Milk &amp; &lt;eggs&gt;\nBread<\/desc>\n\s*<\/rtept>/);
  assert.equal(gpx.match(/<rtept[^>]*>\s*<name>[^<]*<\/name>\s*<desc>/g)?.length, 1, "only the stop with details");
});

// The same lists as tests/test_mcp_stop_details.py: the connector counts the link as the page does, commas as written.
const AT_CAP = new Map([1, 2, 3, 4].map((i): [number, string] => [i, "a,".repeat(250)]).concat([[5, "a,".repeat(180)]]));

test("the details' share counts the link as it is written, commas as ','; a comma-heavy list at the cap fits, one more does not", () => {
  assert.equal(stopDetailsFit(AT_CAP), true);
  assert.equal(stopDetailsFit(new Map([...AT_CAP, [5, `${"a,".repeat(180)}a`]])), false);
  // What was counted is what the page writes: the `sd` parts of its own link, each with its "&", are exactly the share.
  const points = [0, 1, 2, 3, 4, 5, 6].map((i) => p(-77.06 + i / 100));
  const hash = encodePlan(points, "default", undefined, [], [], new Map(), "q", [], new Map(), AT_CAP);
  const written = hash.slice(1).split("&").filter((part) => part.startsWith("sd="));
  assert.equal(written.length, 5);
  assert.equal(written.reduce((n, part) => n + 1 + part.length, 0), DETAILS_LINK_MAX);
  assert.ok(written[0].includes(","), "commas written as ','");
  // A key that is not a plain number is ignored.
  assert.deepEqual(decodeStopDetails(["²:Milk", "1:Eggs"], 3), new Map([[1, "Eggs"]]));
});
