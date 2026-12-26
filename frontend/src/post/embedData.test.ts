import { test } from "node:test";
import assert from "node:assert/strict";
import { Window } from "happy-dom";
import { extentOf, pinsOf, readEmbedData, type Position } from "./embedData.ts";

const A: Position = [-77.05, 38.9];
const B: Position = [-77.03, 38.95];
const C: Position = [-77.06, 38.92];

function page(data: string | null): Document {
  const { document } = new Window();
  if (data !== null) {
    const script = document.createElement("script");
    script.id = "embed-data";
    script.type = "application/json";
    script.textContent = data;
    document.body.append(script);
  }
  return document as unknown as Document;
}

test("the page's route is read; none, a broken one or one with no line draws nothing", () => {
  const data = { line: [A, B], stops: [], picture: "/s/x/preview.png" };
  assert.deepEqual(readEmbedData(page(JSON.stringify(data))), data);
  for (const bad of [null, "{not json", "{}", JSON.stringify({ line: [A], stops: [] })]) assert.equal(readEmbedData(page(bad)), null);
});

test("the map is fitted to the whole line", () => {
  assert.deepEqual(extentOf([A, C, B]), [[-77.06, 38.9], [-77.03, 38.95]]);
});

test("start, finish and numbered stops are lettered, not told by color alone", () => {
  assert.deepEqual(pinsOf({ line: [A, C, B], stops: [C] }).map((p) => [p.text, p.label]), [["1", "Stop 1"], ["F", "Finish"], ["S", "Start"]]);
});

test("a loop has one pin for its start and finish", () => {
  assert.deepEqual(pinsOf({ line: [A, B, A], stops: [] }).map((p) => p.label), ["Start and finish"]);
});
