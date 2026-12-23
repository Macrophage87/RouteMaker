// My routes as the rider uses it.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { click, render } from "./testSupport/render.ts";
import { MyRoutes } from "./MyRoutes.tsx";

const realFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = realFetch;
});

test("a route that answers late does not open over one picked after it", async () => {
  const answers = new Map<string, () => void>();
  const opened: string[] = [];
  const routes = ["First", "Second"].map((name, i) => ({ id: i + 1, name, source: "plan", distance_m: 7600, preset: "default", created_at: "2026-10-15T12:00:00Z", updated_at: "2026-10-15T12:00:00Z", tags: [], archived_at: null, figures: null }));
  globalThis.fetch = (async (input: RequestInfo | URL) => {
    const id = /\/api\/me\/routes\/(\d+)/.exec(String(input))?.[1];
    if (id) await new Promise<void>((resolve) => answers.set(id, resolve));
    return new Response(JSON.stringify(id ? { ...routes[Number(id) - 1], inputs: {}, answer: null } : { routes, max: 200 }), { status: 200, headers: { "Content-Type": "application/json" } });
  }) as typeof fetch;
  const settle = () => new Promise((r) => setTimeout(r, 10));
  const screen = await render(<MyRoutes version={0} onOpen={(r) => opened.push(r.name)} onExport={() => {}} announce={() => {}} />);
  for (let i = 0; i < 20 && !screen.text().includes("Second"); i++) await settle();
  await click(screen.button("First"));
  await click(screen.button("Second"));
  answers.get("2")!();
  await settle();
  answers.get("1")!();
  await settle();
  assert.deepEqual(opened, ["Second"]);
});
