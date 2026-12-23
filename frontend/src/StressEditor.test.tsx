// The road panel's stress editor (StressEditor.tsx), rendered, with the server's answers held back by the test.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { click, render, type } from "./testSupport/render.ts";
import { StressEditor } from "./StressEditor.tsx";
import { STRETCH_WAIT } from "./lib/stressEditor.ts";

const realFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = realFetch;
});

const STATE = {
  osm_way_id: 7,
  classifier_step: 3,
  can_raise_only: true,
  current: { step: 3, source: "classifier", category: null },
  expected: "piece-token",
  steps: [1, 2, 3, 4, 5].map((step) => ({ step, label: `LTS ${step}`, words: `level ${step}` })),
  categories: [{ id: "other", label: "other" }],
  reason_max: 500,
  note_max: 200,
  recent_edit: null,
  pieces: 1,
};
const STRETCH = { name: "K Street", osm_way_ids: [7, 8], pieces: 2, length_m: 800, capped: false, expected: "stretch-token" };
const answer = (body: unknown, status = 200) => ({ ok: status < 400, status, json: async () => body }) as unknown as Response;

test("Save pressed while the named stretch is still being found says to wait, and saves the stretch once it is", async () => {
  let found: (r: Response) => void = () => undefined;
  const sent: { osm_way_ids: number[] }[] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      sent.push(JSON.parse(String(init.body)));
      return answer({ message: "Not now." }, 503);
    }
    return String(url).endsWith("/stretch") ? new Promise<Response>((done) => (found = done)) : answer(STATE);
  }) as unknown as typeof fetch;
  const screen = await render(<StressEditor origin="" wayId={7} title="K Street" onClose={() => undefined} onChanged={() => undefined} />);
  await type(screen.all("textbox")[0], "Fast traffic");
  await click(screen.get("radio", /whole named stretch/));
  await click(screen.button("Save"));
  assert.ok(screen.text().includes(STRETCH_WAIT));
  assert.equal(sent.length, 0);
  assert.equal(screen.button("Save").getAttribute("aria-disabled"), null);
  await act(async () => found(answer({ stretch: STRETCH })));
  await click(screen.button("Save"));
  assert.deepEqual(sent.map((s) => s.osm_way_ids), [[7, 8]]);
});
