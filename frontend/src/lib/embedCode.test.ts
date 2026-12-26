import { test } from "node:test";
import assert from "node:assert/strict";
import { EMBED_COPIED, EMBED_COPY_FAILED, EMBED_HOME, EMBED_NOT_KEPT, embedCode, embedLayers, embedPressed, type EmbedPress } from "./embedCode.ts";
import type { Home } from "./myGo.ts";

const ID = "0123456789abcdef0123456789abcdef";
const LINE: [number, number][] = [[-77.05, 38.9], [-77.04, 38.92], [-77.03, 38.95]];
const CODE = embedCode("https://example.org", ID, 1609.344);

function press(over: Partial<EmbedPress> = {}) {
  const log: string[] = [];
  const save = { line: LINE, distance_m: 1609.344, inputs: { hash: "#q=secret", points: [LINE[0], LINE[2]] } } as unknown as EmbedPress["save"];
  const done = embedPressed({
    origin: "https://example.org",
    save,
    wait: "Update first",
    home: null,
    layers: [],
    keep: () => (log.push("keep"), { id: ID, kept: Promise.resolve(true) }),
    notKept: () => void log.push("not kept"),
    copy: async (text) => (log.push(text), true),
    ...over,
  });
  return { done, log };
}
const homeAt = (point: [number, number]) => ({ point, label: "Home" }) as unknown as Home;

test("the code frames the route's own page, loads lazily and names itself", () => {
  assert.equal(CODE, `<iframe src="https://example.org/embed/${ID}" title="Route map, 1.0 mi (1.6 km)" width="100%" height="450" style="border:0" loading="lazy"></iframe>`);
});

test("the layers on in the rider's map are in the address, and read back from it", async () => {
  const { done, log } = press({ layers: ["stress", "topo"] });
  await done;
  assert.ok(log[1].includes(`/embed/${ID}?layers=stress,topo"`));
  assert.deepEqual(embedLayers("?layers=topo,stress,<b>"), ["stress", "topo"]);
  assert.deepEqual(embedLayers(""), []);
});

test("a press keeps the line and copies the code before any wait, without the plan's fragment", async () => {
  const { done, log } = press();
  assert.deepEqual(log, ["keep", CODE], "copied inside the press");
  assert.deepEqual(await done, { said: EMBED_COPIED(), box: "" });
});

test("a copy that fails shows the code to copy by hand", async () => {
  assert.deepEqual(await press({ copy: async () => false }).done, { said: EMBED_COPY_FAILED(), box: CODE });
});

test("a line not kept says the code won't work, and the next press sends it again", async () => {
  const { done, log } = press({ keep: () => ({ id: ID, kept: Promise.resolve(false) }) });
  assert.deepEqual(await done, { said: EMBED_NOT_KEPT(), box: "" });
  assert.ok(log.includes("not kept"));
  assert.deepEqual(await press({ keep: () => null }).done, { said: EMBED_NOT_KEPT(), box: "" });
});

test("a route that starts, ends or stops at Home keeps and copies nothing; one that passes by is fine", async () => {
  for (const point of [LINE[0], LINE[2]]) {
    const { done, log } = press({ home: homeAt(point) });
    assert.deepEqual(await done, { said: EMBED_HOME(), box: "" });
    assert.deepEqual(log, []);
  }
  assert.equal((await press({ home: homeAt(LINE[1]) }).done).said, EMBED_COPIED());
});

test("while the route is not settled nothing is kept or copied", async () => {
  const { done, log } = press({ save: null });
  assert.equal((await done).said, "Update first");
  assert.deepEqual(log, []);
});
