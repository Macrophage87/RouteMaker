// The routes under Go's open start row: the first three of Load route's list, one tap each.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { click, nameOf, render, type Screen } from "../testSupport/render.ts";
import { StartRoutes } from "./StartRoutes.tsx";

const real = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = real;
});
const settle = (ms = 20) => new Promise((r) => setTimeout(r, ms));
const at = (day: number) => `2026-12-0${day}T12:00:00Z`;
const saved = (id: number, name: string, made: number, over = {}) => ({ id, name, source: "plan", distance_m: 1609.344 * id, preset: "default", created_at: at(made), updated_at: at(made), ...over });
const DRAFT = { id: "abc", name: "Assistant's loop", distance_m: 16093, created_at: at(8), expires_at: new Date(Date.now() + 4.5 * 86_400_000).toISOString() };

/** The account's answers by path; a path left out is a server that does not answer. */
const answer = (paths: Record<string, unknown>) => {
  globalThis.fetch = (async (input: RequestInfo | URL) => {
    const body = await paths[new URL(String(input), "http://localhost").pathname];
    return body === undefined ? new Response("{}", { status: 503 }) : new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
  }) as typeof fetch;
};
const open = async (signedIn = true) => {
  const opened: string[] = [];
  const screen = await render(<StartRoutes signedIn={signedIn} onOpenSaved={(r) => opened.push(`saved ${r.name}`)} onOpenDraft={(r) => opened.push(`draft ${r.name}`)} onOpenKept={(r) => opened.push(`kept ${r.title}`)} />);
  await settle();
  return { screen, opened };
};
const rows = (screen: Screen) => screen.all("button").map(nameOf);

test("the three last used, drafts among them, archived ones left out, each with its length", async () => {
  answer({
    "/api/me/routes": { routes: [saved(1, "Oldest", 1), saved(2, "Opened again", 2, { opened_at: at(9) }), saved(3, "Third", 5), saved(4, "Put away", 9, { archived_at: at(9) })] },
    "/api/me/drafts": { drafts: [DRAFT] },
  });
  const { screen } = await open();
  assert.ok(screen.get("list", "My routes"));
  const [first, second, third, ...rest] = rows(screen);
  assert.match(first, /^Opened again 2\.0 mi$/);
  assert.match(second, /^Assistant's loop 10\.0 mi · Draft, 5 days left$/);
  assert.match(third, /^Third 3\.0 mi/);
  assert.deepEqual(rest, []);
});

test("in a long list, one trip's routes have one row, as in Load route's popup", async () => {
  const ends = [[-77.0434, 38.9096], [-77.0063, 38.8973]];
  const trip = (id: number, made: number) => saved(id, `Work v${id}`, made, { figures: { ends } });
  const others = [saved(1, "Lake", 4), saved(2, "Market", 3), saved(3, "Mill", 2), saved(4, "Park", 1)];
  answer({ "/api/me/routes": { routes: [trip(7, 9), trip(6, 8), trip(5, 7), ...others] }, "/api/me/drafts": { drafts: [] } });
  const { screen } = await open();
  assert.deepEqual(rows(screen).map((row) => row.split(" ")[0]), ["Work", "Lake", "Market"]);
});

test("a tap opens the route; one that answers after another was pressed opens nothing", async () => {
  let late: (body: unknown) => void = noop;
  answer({ "/api/me/routes": { routes: [saved(1, "First", 2), saved(2, "Second", 1)] }, "/api/me/routes/1": new Promise((r) => (late = r)), "/api/me/routes/2": saved(2, "Second", 1) });
  const { screen, opened } = await open();
  await click(screen.button(/^First/));
  await click(screen.button(/^Second/));
  await settle();
  late(saved(1, "First", 2));
  await settle();
  assert.deepEqual(opened, ["saved Second"]);
});

test("a route that cannot be read says so and opens nothing", async () => {
  answer({ "/api/me/routes": { routes: [saved(1, "First", 2)] } });
  const { screen, opened } = await open();
  await click(screen.button(/^First/));
  await settle();
  assert.equal(document.querySelector('[role="status"]')?.textContent, "That route could not be read; try again shortly.");
  assert.deepEqual(opened, []);
});

test("signed out with none kept, no routes yet, or no signal: nothing shown, and signed out nothing asked", async () => {
  let asked = 0;
  globalThis.fetch = (async () => (asked++, new Response("{}", { status: 503 }))) as typeof fetch;
  const out = await open(false);
  assert.equal(out.screen.text(), "");
  assert.equal(asked, 0);
  await out.screen.unmount();
  const offline = await open();
  assert.equal(offline.screen.text(), "");
  await offline.screen.unmount();
  answer({ "/api/me/routes": { routes: [] }, "/api/me/drafts": { drafts: [] } });
  assert.equal((await open()).screen.text(), "");
});

function noop() {}
