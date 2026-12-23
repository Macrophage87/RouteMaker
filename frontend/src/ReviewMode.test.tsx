// Review's list and card (ReviewMode.tsx), rendered, with the server answering in the order the test chooses.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { choose, click, render, type Screen } from "./testSupport/render.ts";
import { ReviewMode } from "./ReviewMode.tsx";

const realFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = realFetch;
});

const road = (way: number, name: string) => ({
  queue: "rebuild", osm_way_id: way, name, area: "DC", reason: "", kind: "raised", kind_label: "Raised", old_step: 2, new_step: 3,
  old_words: "", new_words: "", old_closed: false, new_closed: false, old_rule: null, new_rule: null, old_source: null, new_source: null,
  sources: [], ratings: [], spread: null, length_m: 100, length: "300 ft (100 m)", ways: [way], pieces: 1, aadt: null, bbox: null,
  geometry: null, point: null, actions: ["accept"], ruling: null,
});
const QUEUE = {
  queue: "rebuild", label: "Rebuild", build_id: "b", computed_for: "b", computed_at: null, note: "", total: 3, reviewed: 0, wired: true,
  kinds: [], areas: [{ area: "Arlington", count: 1 }, { area: "Bethesda", count: 1 }], sources: [],
};

/** Review with its lists; each question for a list's roads waits in `asked` until the test answers it. `next`: the roads Next discrepancy goes to. */
async function review() {
  const asked: { url: string; answer: (roads: object[]) => Promise<void> }[] = [];
  const next: number[] = [];
  const reply = (body: unknown) => ({ ok: true, status: 200, json: async () => body }) as unknown as Response;
  globalThis.fetch = (async (url: string) => {
    if (String(url).includes("/api/review/queues")) return reply({ queues: [QUEUE] });
    if (String(url).includes("/api/review/next")) return reply({ next: { queue: "rebuild", osm_way_id: next.shift() } });
    if (!String(url).includes("/api/review/items")) return new Promise<Response>(() => undefined);
    return new Promise<Response>((done) => {
      asked.push({ url: String(url), answer: (items) => act(async () => done(reply({ items, total: items.length, page: 1 }))) });
    });
  }) as unknown as typeof fetch;
  const noop = () => undefined;
  const screen = await render(<ReviewMode getMap={() => null} announce={noop} onStressChanged={noop} onHazardsChanged={noop} list="rebuild" />);
  return { screen, asked, next };
}
const roads = (screen: Screen) => [...screen.container.querySelectorAll(".review-road")].map((b) => b.textContent);

test("the list shows the filter chosen last, though the one before it answers later", async () => {
  const { screen, asked } = await review();
  await asked[0].answer([road(1, "First Street")]);
  assert.deepEqual(roads(screen), ["First Street"]);
  await choose(screen.get("combobox", /^Area/), "Arlington");
  await choose(screen.get("combobox", /^Area/), "Bethesda");
  assert.equal(asked.length, 3);
  await asked[2].answer([road(3, "Bethesda Avenue")]);
  await asked[1].answer([road(2, "Wilson Boulevard")]);
  assert.deepEqual(roads(screen), ["Bethesda Avenue"]);
});

test("the card shows the road asked for last, though the one before it answers later", async () => {
  const { screen, asked, next } = await review();
  await asked[0].answer([]);
  next.push(11, 12);
  await click(screen.button(/Next discrepancy/));
  await click(screen.button(/Next discrepancy/));
  const [first, second] = [11, 12].map((way) => asked.find((a) => a.url.includes(`way=${way}`)));
  assert.ok(first && second);
  await second.answer([road(12, "Second Road")]);
  await first.answer([road(11, "Earlier Road")]);
  assert.equal(screen.all("heading", /Second Road/).length, 1);
  assert.equal(screen.all("heading", /Earlier Road/).length, 0);
});
