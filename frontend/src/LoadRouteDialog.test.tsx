// Load route's rows, as the rider sees them (backlog 2026-11-12, Plan item 9: "Saved routes you can tell apart at
// 50+"): each saved route's sketch beside its name, and its figures line. Go's Saved routes is this same popup.
import { afterEach, mock, test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { choose, click, nameOf, press, render, type, type Screen } from "./testSupport/render.ts";
import { LoadRouteDialog } from "./LoadRouteDialog.tsx";
import type { DraftSummary } from "./lib/drafts.ts";
import { setUnitsForTest } from "./lib/units.ts";
import { MAX_SAVED, type Ends, type SaveBody, type SavedSummary } from "./lib/savedRoutes.ts";

// The rows say dates, by the rider's own clock and time zone: both held, so the words are the same wherever and whenever
// this runs.
process.env.TZ = "America/New_York";
mock.timers.enable({ apis: ["Date"], now: Date.parse("2026-12-24T17:00:00Z") });

const realFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = realFetch;
});

function route(id: number, name: string, figures: SavedSummary["figures"]): SavedSummary {
  return { id, name, source: "plan", distance_m: 7600, preset: "default", created_at: "2026-10-15T12:00:00Z", updated_at: "2026-10-15T12:00:00Z", tags: [], archived_at: null, figures };
}

/** A row's line as it is seen: without the words for a screen reader. */
const facts = (row: Element) => {
  const line = row.querySelector(".load-route-detail")!.cloneNode(true) as Element;
  for (const only of line.querySelectorAll(".visually-hidden")) only.remove();
  return line.textContent!.replace(/\s+/g, " ");
};

async function dialogWith(routes: SavedSummary[]) {
  globalThis.fetch = (async (input: RequestInfo | URL) => {
    const url = String(input);
    const body = url.includes("/api/me/routes") ? { routes, max: 200 } : { drafts: [] };
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  }) as typeof fetch;
  const screen = await render(
    <LoadRouteDialog open onClose={() => {}} signedIn signIn={null} preset="default" onGpx={() => {}} onOpenSaved={() => {}} onOpenDraft={() => {}} onOpenKept={() => {}} />,
  );
  // The list is read after the first paint.
  for (let i = 0; i < 20 && !screen.text().includes(routes[0].name); i++) await new Promise((r) => setTimeout(r, 5));
  return screen;
}

test("a saved route's row shows its sketch and its miles, climb and quiet share", async () => {
  const screen = await dialogWith([route(1, "Hilly Rockville loop", { sketch: [[0, 80], [40, 20], [100, 50]], climb_m: 81, quiet_pct: 78 })]);
  const row = screen.button(/^Hilly Rockville loop/);
  assert.equal(facts(row), "4.7 mi · ↑266 ft · 78% quiet · Oct 15");
  assert.equal(nameOf(row), "Hilly Rockville loop4.7 mi · 266 ft climb · 78% quiet · Saved Oct 15", "the arrow and the date in words, each read once");
  const sketch = row.querySelector("svg.route-sketch");
  assert.ok(sketch, "the sketch is drawn in the row");
  assert.equal(sketch.getAttribute("aria-hidden"), "true", "the name and figures say it; a screen reader skips the picture");
  assert.equal(sketch.querySelector("polyline")?.getAttribute("points"), "0,80 40,20 100,50");
});

test("a route without figures (an older server, a file's line) shows its distance and no picture", async () => {
  const screen = await dialogWith([route(2, "Old commute", null)]);
  const row = screen.button(/^Old commute/);
  assert.equal(row.querySelector("svg"), null);
  assert.equal(facts(row), "4.7 mi · Oct 15");
});

test("a saved route that answers late opens nothing once another is picked or the popup is closed", async () => {
  const answers = new Map<string, () => void>();
  const opened: string[] = [];
  const routes = [route(1, "First", null), route(2, "Second", null)];
  globalThis.fetch = (async (input: RequestInfo | URL) => {
    const url = String(input);
    const id = /\/api\/me\/routes\/(\d+)/.exec(url)?.[1];
    if (id) await new Promise<void>((resolve) => answers.set(id, resolve));
    const body = id ? { ...routes[Number(id) - 1], inputs: {}, answer: null } : url.includes("/api/me/routes") ? { routes, max: 200 } : { drafts: [] };
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  }) as typeof fetch;
  const dialog = (open: boolean) => (
    <LoadRouteDialog open={open} onClose={() => {}} signedIn signIn={null} preset="default" onGpx={() => {}} onOpenSaved={(r) => opened.push(r.name)} onOpenDraft={() => {}} onOpenKept={() => {}} />
  );
  const settle = () => new Promise((r) => setTimeout(r, 10));
  const screen = await render(dialog(true));
  for (let i = 0; i < 20 && !screen.text().includes("Second"); i++) await settle();
  await click(screen.button(/^First/));
  await click(screen.button(/^Second/));
  answers.get("2")!();
  await settle();
  answers.get("1")!();
  await settle();
  assert.deepEqual(opened, ["Second"]);
  await click(screen.button(/^First/));
  await screen.rerender(dialog(false));
  answers.get("1")!();
  await settle();
  assert.deepEqual(opened, ["Second"], "closed before the answer came");
});

// ---- Finding one, archiving one, and Add GPX (the design of 2026-12-24) ----

const settle = (ms = 10) => act(async () => new Promise<void>((r) => setTimeout(r, ms)));

type Answer = Response | null | Promise<Response | null>;

/** The popup over an account that keeps what is sent to it. `post` and `patch` answer a save and an archive themselves
 * where they return something; every draft is gone, or is
 * `shared`. */
async function account(
  routes: SavedSummary[],
  { signedIn = true, inGo = false, post = () => null, patch = () => null, drafts = [], shared }: { signedIn?: boolean; inGo?: boolean; post?: (body: SaveBody) => Answer; patch?: (archived: boolean) => Answer; drafts?: DraftSummary[]; shared?: unknown } = {},
) {
  let all = [...routes];
  const sent: SaveBody[] = [];
  const opened: { name: string; exact: boolean; preset: string }[] = [];
  let closed = 0;
  const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const id = Number(/\/api\/me\/routes\/(\d+)/.exec(url)?.[1]);
    if (id) {
      const { archived } = JSON.parse(String(init?.body)) as { archived: boolean };
      const own = await patch(archived);
      if (own) return own;
      all = all.map((r) => (r.id === id ? { ...r, archived_at: archived ? "2026-12-24T12:00:00Z" : null } : r));
      return json(all.find((r) => r.id === id));
    }
    if (init?.method === "POST") {
      const body = JSON.parse(String(init.body)) as SaveBody;
      const own = await post(body);
      if (own) return own;
      sent.push(body);
      const made = { ...route(900 + sent.length, body.name, null), source: "gpx" as const, distance_m: body.distance_m, created_at: new Date().toISOString() };
      all = [made, ...all];
      return json(made);
    }
    if (url.includes("/api/shared-routes/")) return shared ? json(shared) : json({}, 404);
    return json(url.includes("/api/me/routes") ? { routes: all, max: 200 } : { drafts });
  }) as typeof fetch;
  const screen = await render(
    <LoadRouteDialog
      open
      inGo={inGo}
      onClose={() => (closed += 1)}
      signedIn={signedIn}
      signIn={signedIn ? null : () => {}}
      preset="default"
      onGpx={(choice, file) => opened.push({ name: file.name, ...choice })}
      onOpenSaved={() => {}}
      onOpenDraft={() => {}}
      onOpenKept={() => {}}
    />,
  );
  await settle();
  return { screen, sent, opened, now: (id: number) => all.find((r) => r.id === id), fill: (more: SavedSummary[]) => (all = [...all, ...more]), closed: () => closed };
}

const names = (screen: Screen) => [...screen.container.querySelectorAll(".load-route-row .load-route-name")].map((n) => n.textContent);
const status = (screen: Screen) => [...screen.container.querySelectorAll('[role="status"] p')].map((p) => p.textContent);
const search = (screen: Screen, text: string) => type(screen.get("searchbox", "Search routes"), text);
const many = (n: number) => Array.from({ length: n }, (_, i) => route(i + 1, `Route ${i + 1}`, null));

test("the search finds by miles, month, ride type and street, and says which street; the rest go", async () => {
  const { screen } = await account([
    { ...route(1, "To work", { sketch: null, streets: ["Matthew Henson Trail"] } as never), distance_m: 32_000 },
    { ...route(2, "Rocks", null), preset: "gravel" },
    { ...route(3, "Old one", null), created_at: "2025-02-03T12:00:00Z" },
    ...[4, 5, 6, 7].map((i) => route(i, `Other ${i}`, null)),
  ]);
  await search(screen, "20 mi");
  assert.deepEqual(names(screen), ["To work"]);
  await search(screen, "gravel");
  assert.deepEqual(names(screen), ["Rocks"]);
  await search(screen, "feb 2025");
  assert.deepEqual(names(screen), ["Old one"]);
  assert.equal(facts(screen.button(/^Old one/)), "4.7 mi · Feb 3, 2025");
  await search(screen, "henson");
  assert.equal(facts(screen.button(/^To work/)), "On Matthew Henson Trail · 19.9 mi · Oct 15");
  await search(screen, "work");
  assert.doesNotMatch(screen.button(/^To work/).textContent ?? "", /Henson/);
});

test("a short list has no search box; a search says how many archived routes match, and shows them", async () => {
  const short = await account(many(6));
  assert.equal(short.screen.all("searchbox").length, 0);
  await short.screen.unmount();
  const { screen } = await account([...many(7), { ...route(8, "Beach", null), archived_at: "2026-11-01T12:00:00Z" }]);
  await search(screen, "beach");
  assert.deepEqual(names(screen), []);
  await click(screen.button("1 archived match"));
  assert.deepEqual(names(screen), ["Beach"]);
  assert.equal(document.activeElement, screen.get("heading", "Archived routes"));
});

test("a route opened since it was saved says when it was opened, and is on top", async () => {
  const { screen } = await account([route(1, "New", null), { ...route(2, "Used", null), created_at: "2024-01-05T12:00:00Z", opened_at: "2025-12-20T12:00:00Z" }, { ...route(3, "Used since", null), opened_at: "2026-10-20T12:00:00Z" }]);
  assert.deepEqual(names(screen), ["Used since", "New", "Used"]);
  assert.match(nameOf(screen.button(/^Used since/)), /Opened Oct 20$/);
  assert.match(nameOf(screen.button(/^Used\s*4/)), /Opened Dec 20, 2025$/);
});

test("it opens on its name; Close is a button beside it", async () => {
  const { screen, closed } = await account(many(2));
  assert.equal(document.activeElement, screen.get("heading", "Load route"));
  await click(screen.button("Close"));
  assert.equal(closed(), 1);
});

test("Archive leaves Undo in the row's own place, with the focus on it, and Undo puts the row back there", async () => {
  const { screen } = await account(many(4));
  const items = () => [...screen.container.querySelectorAll(".load-route-item")].map((li) => li.getAttribute("data-row"));
  const before = items();
  await click(screen.button("Archive Route 2"));
  assert.deepEqual(items(), before, "nothing moved");
  assert.deepEqual(names(screen), ["Route 1", "Route 3", "Route 4"]);
  assert.equal(document.activeElement, screen.button("Undo"));
  assert.ok(status(screen).includes("Archived Route 2."));
  await click(screen.button("Undo"));
  assert.deepEqual(names(screen), ["Route 1", "Route 2", "Route 3", "Route 4"]);
  assert.equal(document.activeElement, screen.button("Archive Route 2"));
});

/** A GPX track of its own length, so no two look the same. */
function gpx(name: string, title = "", points = 4, pad = ""): File {
  const line = Array.from({ length: points }, (_, i) => `<trkpt lat="${38.9 + i * 0.001 * (1 + title.length / 10)}" lon="-77.05"/>`).join("");
  return new File([`<gpx version="1.1" creator="x" xmlns="http://www.topografix.com/GPX/1/1"><trk>${title && `<name>${title}</name>`}<trkseg>${line}</trkseg></trk>${pad && `<!--${pad}-->`}</gpx>`], name);
}

async function pickFiles(screen: Screen, files: File[]) {
  const input = screen.container.querySelector<HTMLInputElement>('input[type="file"]')!;
  Object.defineProperty(input, "files", { value: files, configurable: true });
  await act(async () => void input.dispatchEvent(new Event("change", { bubbles: true })));
  await settle(50);
}

test("Add GPX opens the picker within the press, and a cancel leaves the list as it was", async () => {
  const { screen, closed } = await account(many(3));
  const input = screen.container.querySelector<HTMLInputElement>('input[type="file"]')!;
  assert.ok(input.multiple);
  let asked = 0;
  input.click = () => void (asked += 1);
  screen.button("Add GPX").click();
  assert.equal(asked, 1);
  await act(async () => void input.dispatchEvent(new Event("cancel", { bubbles: true, cancelable: true })));
  assert.equal(closed(), 0);
  assert.equal(names(screen).length, 3);
});

test("one file: named by its track, saved on the ride type and followed as chosen, then first in the list", async () => {
  const { screen, sent } = await account(many(3));
  await pickFiles(screen, [gpx("export_1.gpx", "Sunday Gravel")]);
  assert.ok(screen.get("heading", "Sunday Gravel"));
  assert.equal(sent.length, 0, "nothing is sent before Save");
  const ride = screen.get("combobox", /^Ride type/);
  assert.equal(document.activeElement, ride);
  await choose(ride, "gravel");
  await click(screen.get("radio", /^Exactly as drawn/));
  await click(screen.button("Save"));
  await settle(50);
  assert.equal(sent.length, 1);
  assert.equal(sent[0].name, "Sunday Gravel");
  assert.equal(sent[0].source, "gpx");
  assert.equal(sent[0].inputs.preset, "gravel");
  assert.match(String(sent[0].inputs.hash), /preset=gravel.*&follow=exact$/);
  assert.match(sent[0].gpx ?? "", /<trkpt/);
  assert.equal(names(screen)[0], "Sunday Gravel");
  assert.deepEqual(status(screen), ["Added Sunday Gravel."]);
  assert.equal(document.activeElement, screen.button(/^Sunday Gravel/));
});

test("one file opens without saving, as chosen; Escape goes back to the list", async () => {
  const { screen, sent, opened, closed } = await account(many(3));
  await pickFiles(screen, [gpx("a.gpx")]);
  assert.ok(screen.get("heading", "a"), "no track name: the file's");
  await press(screen.get("combobox", /^Ride type/), "Escape");
  assert.equal(closed(), 0);
  assert.equal(document.activeElement, screen.button("Add GPX"));
  await pickFiles(screen, [gpx("a.gpx")]);
  await click(screen.button("Open without saving"));
  assert.deepEqual(opened, [{ name: "a.gpx", preset: "default", exact: false }]);
  assert.equal(sent.length, 0);
});

test("several files are asked about once, saved in the order picked; one that cannot be read is named, the rest go in", async () => {
  const { screen, sent } = await account(many(3));
  await pickFiles(screen, [gpx("a.gpx", "Aa"), new File(["not a track"], "ride.fit"), gpx("b.gpx", "Bbbb")]);
  assert.ok(screen.get("heading", "2 files"));
  assert.equal(screen.all("button", "Open without saving").length, 0, "only one can be on the map");
  assert.deepEqual(status(screen), ["Can't open ride.fit."]);
  await click(screen.button("Save"));
  await settle(50);
  assert.equal(sent.length, 2);
  assert.deepEqual(names(screen).slice(0, 2), ["Aa", "Bbbb"]);
  assert.deepEqual(status(screen), ["Added 2 routes.", "Can't open ride.fit."]);
});

test("a file that cannot be read alone says why, in the list", async () => {
  const { screen } = await account(many(3));
  await pickFiles(screen, [new File(["not a track"], "ride.fit")]);
  assert.match(status(screen).join(" "), /^Can't open ride\.fit\. \S/);
  assert.equal(names(screen).length, 3);
});

test("a file too big to save is said, and can still be opened; beside others the rest go in", async () => {
  const { screen, sent, opened } = await account(many(3));
  const big = () => gpx("big.gpx", "Big", 4, "x".repeat(4 * 1024 * 1024));
  await pickFiles(screen, [big()]);
  assert.deepEqual(status(screen), ["Big is too big to save."]);
  assert.equal(screen.all("button", "Save").length, 0);
  await click(screen.button("Open"));
  assert.equal(opened.length, 1);
  await click(screen.button("Back"));
  await pickFiles(screen, [big(), gpx("a.gpx", "Small one")]);
  await click(screen.button("Save"));
  await settle(50);
  assert.deepEqual(sent.map((s) => s.name), ["Small one"]);
  assert.deepEqual(status(screen), ["Added Small one.", "Big is too big to save."]);
});

test("a file that looks saved already: said and left to the rider on its own, left out of several", async () => {
  const { screen, sent } = await account(many(3));
  await pickFiles(screen, [gpx("a.gpx", "Loop"), gpx("copy.gpx", "Loop")]);
  await click(screen.button("Save"));
  await settle(50);
  assert.equal(sent.length, 1, "picked twice, saved once");
  await pickFiles(screen, [gpx("a.gpx", "Loop")]);
  assert.deepEqual(status(screen), ["Loop may already be saved."]);
  assert.ok(screen.button("Open without saving"));
  await click(screen.button("Save"));
  await settle(50);
  assert.equal(sent.length, 2, "another route of the same name and length can still be saved");
  assert.deepEqual(status(screen), ["Added Loop."]);
  await pickFiles(screen, [gpx("a.gpx", "Loop"), gpx("b.gpx", "Another")]);
  assert.deepEqual(status(screen), ["Loop looks already saved."]);
  await click(screen.button("Save"));
  await settle(50);
  assert.deepEqual(sent.map((s) => s.name), ["Loop", "Loop", "Another"], "among several it is left out");
});

test("files that do not all fit in the account: none are saved, archived routes counted, and it says how many fit", async () => {
  const full = many(MAX_SAVED - 1).map((r, i) => (i < 50 ? { ...r, archived_at: "2026-11-01T12:00:00Z" } : r));
  const { screen, sent, fill } = await account(full);
  await pickFiles(screen, [gpx("a.gpx", "Aa"), gpx("b.gpx", "Bbbb")]);
  assert.deepEqual(status(screen), ["Room for 1 more. None saved."]);
  // One fits; another tab saves one before Save is pressed.
  await pickFiles(screen, [gpx("a.gpx", "Aa")]);
  fill([route(500, "From another tab", null)]);
  await click(screen.button("Save"));
  await settle(50);
  assert.equal(sent.length, 0);
  assert.deepEqual(status(screen), ["Your account is full."]);
  assert.ok(screen.button("Open"));
});

test("a save that fails keeps the questions as answered, to try again", async () => {
  let down = true;
  const { screen, sent } = await account(many(3), { post: () => (down ? new Response("{}", { status: 503 }) : null) });
  await pickFiles(screen, [gpx("a.gpx", "Loop")]);
  await choose(screen.get("combobox", /^Ride type/), "gravel");
  await click(screen.button("Save"));
  await settle(50);
  assert.deepEqual(status(screen), ["The route was not saved; try again shortly."]);
  down = false;
  await click(screen.button("Save"));
  await settle(50);
  assert.equal(sent[0].inputs.preset, "gravel");
  assert.deepEqual(status(screen), ["Added Loop."]);
});

test("some saved before a failure: those are listed and the others named", async () => {
  const { screen } = await account(many(3), { post: (body) => (body.name === "Aa" ? new Response("{}", { status: 503 }) : null) });
  await pickFiles(screen, [gpx("a.gpx", "Aa"), gpx("b.gpx", "Bbbb")]);
  await click(screen.button("Save"));
  await settle(50);
  assert.equal(names(screen)[0], "Bbbb");
  assert.deepEqual(status(screen), ["Added Bbbb.", "The route was not saved; try again shortly.", "Aa not saved."]);
});

test("signed out: Sign in first, then one file, which only opens", async () => {
  const { screen, opened } = await account([], { signedIn: false });
  assert.ok(screen.all("link")[0].compareDocumentPosition(screen.button("Open GPX file")) & Node.DOCUMENT_POSITION_FOLLOWING);
  assert.equal(screen.container.querySelector<HTMLInputElement>('input[type="file"]')!.multiple, false);
  await pickFiles(screen, [gpx("a.gpx", "Loop")]);
  assert.equal(screen.all("button", "Save").length, 0);
  await click(screen.button("Open"));
  assert.deepEqual(opened, [{ name: "a.gpx", preset: "default", exact: false }]);
});

const refused = () => new Response("{}", { status: 503 });

test("files are saved so that the server never deletes an archived route for them; the account full, the rest are named", async () => {
  const full = () => new Response(JSON.stringify({ error: "You have 200 saved routes, the most an account keeps.", code: "full" }), { status: 409 });
  const { screen, sent } = await account(many(3), { post: (body) => (body.name === "Aa" ? full() : null) });
  await pickFiles(screen, [gpx("a.gpx", "Aa"), gpx("b.gpx", "Bbbb")]);
  await click(screen.button("Save"));
  await settle(50);
  assert.ok(sent.every((body) => body.keep_archived === true));
  assert.deepEqual(status(screen), ["Added Bbbb.", "Your account is full.", "Aa not saved."]);
});

test("a single file saved meanwhile is asked about once more before it is saved twice", async () => {
  const { screen, sent, fill } = await account(many(3));
  await pickFiles(screen, [gpx("a.gpx", "Loop")]);
  await click(screen.button("Save"));
  await settle(50);
  await pickFiles(screen, [gpx("b.gpx", "Lane")]);
  fill([{ ...route(700, "Lane", null), source: "gpx", distance_m: sent[0].distance_m }]);
  await click(screen.button("Save"));
  await settle(50);
  assert.equal(sent.length, 1);
  assert.deepEqual(status(screen), ["Lane may already be saved."]);
  await click(screen.button("Save"));
  await settle(50);
  assert.equal(sent.length, 2);
});

test("Back while several files are saved: the list says what went in and what did not", async () => {
  let answer = () => {};
  const { screen, sent } = await account(many(3), { post: () => new Promise<null>((resolve) => (answer = () => resolve(null))) });
  await pickFiles(screen, [gpx("a.gpx", "Aa"), gpx("b.gpx", "Bbbb"), gpx("c.gpx", "Cccccc")]);
  await click(screen.button("Save"));
  await settle(50);
  await click(screen.button("Back"));
  assert.equal(document.activeElement, screen.button("Add GPX"));
  answer();
  await settle(50);
  assert.deepEqual(sent.map((s) => s.name), ["Cccccc"], "none is sent after Back");
  assert.deepEqual(status(screen), ["Added Cccccc.", "Aa not saved.", "Bbbb not saved."]);
  assert.equal(names(screen)[0], "Cccccc");
  assert.equal(document.activeElement, screen.button("Add GPX"));
});

test("in Go a file is asked its ride type alone, and saved to follow the roads", async () => {
  const { screen, sent } = await account(many(3), { inGo: true });
  await pickFiles(screen, [gpx("a.gpx", "Loop")]);
  assert.ok(screen.get("combobox", /^Ride type/));
  assert.equal(screen.all("radio").length, 0);
  await click(screen.button("Save"));
  await settle(50);
  assert.match(String(sent[0].inputs.hash), /&follow=roads$/);
});

test("Archive and a quick Undo reach the server in that order, whichever it would answer first", async () => {
  const waits: (() => void)[] = [];
  const { screen, now } = await account(many(3), { patch: (archived) => (archived ? new Promise<null>((resolve) => waits.push(() => resolve(null))) : null) });
  await click(screen.button("Archive Route 2"));
  await click(screen.button("Undo"));
  await settle();
  waits[0]();
  await settle();
  assert.equal(now(2)?.archived_at, null);
  assert.deepEqual(names(screen), ["Route 1", "Route 2", "Route 3"]);
});

test("an Archive the server refuses puts the row back, with the focus on its Archive button", async () => {
  const { screen } = await account(many(3), { patch: () => refused() });
  await click(screen.button("Archive Route 2"));
  await settle();
  assert.deepEqual(names(screen), ["Route 1", "Route 2", "Route 3"]);
  assert.equal(document.activeElement, screen.button("Archive Route 2"));
  assert.deepEqual(status(screen), ["That could not be changed; try again shortly."]);
});

test("an Undo the server refuses: the row goes, as the server has it, and the focus is on the next one", async () => {
  const { screen, now } = await account(many(3), { patch: (archived) => (archived ? null : refused()) });
  await click(screen.button("Archive Route 2"));
  await click(screen.button("Undo"));
  await settle();
  assert.ok(now(2)?.archived_at);
  assert.deepEqual(names(screen), ["Route 1", "Route 3"]);
  assert.equal(document.activeElement, screen.button(/^Route 3/));
});

test("a draft that turns out to be gone leaves the focus on the row after it", async () => {
  const draft = (id: string, name: string, day: string): DraftSummary => ({ id: id.repeat(32), name, source: "plan", distance_m: 8000, preset: "default", created_at: `2026-12-${day}T12:00:00Z`, expires_at: "2026-12-30T12:00:00Z" }) as DraftSummary;
  const { screen } = await account(many(2), { drafts: [draft("a", "First draft", "23"), draft("b", "Second draft", "22")] });
  screen.button(/^First draft/).focus();
  await click(screen.button(/^First draft/));
  await settle();
  assert.deepEqual(status(screen), ["That draft is gone."]);
  assert.equal(document.activeElement, screen.button(/^Second draft/));
});

test("a closure is the first of a row's facts", async () => {
  const { screen } = await account([{ ...route(1, "Shut", null), preset: "gravel", source: "gpx", fixed: true, closure_alerts: [{}] as never }]);
  assert.equal(facts(screen.button(/^Shut/)), "Closure · 4.7 mi · Gravel · GPX · Fixed · Oct 15");
});

test("the search box says what can be typed, in the rider's own unit, and is named Search routes", async () => {
  const { screen } = await account(many(7));
  assert.equal(screen.get("searchbox", "Search routes").getAttribute("placeholder"), "Name, street or miles");
  await screen.unmount();
  setUnitsForTest("metric");
  try {
    const metric = await account(many(7));
    assert.equal(metric.screen.get("searchbox", "Search routes").getAttribute("placeholder"), "Name, street or km");
  } finally {
    setUnitsForTest("us");
  }
});

// ---- The routes of one trip (the owner, 2026-12-24: "I like the version idea") ----

const COMMUTE: Ends = [[-77.03, 39.0], [-77.04, 38.9]];
/** Four routes of one commute, the first the most recent, and as many other routes as asked. */
function commutes(others = 4): SavedSummary[] {
  const on = (id: number, name: string, day: number, ends: Ends | null): SavedSummary => ({ ...route(id, name, { sketch: null, climb_m: null, quiet_pct: null, ends }), created_at: new Date(Date.UTC(2026, 10, day, 12)).toISOString() });
  return [
    ...[1, 2, 3, 4].map((i) => on(i, `Creek Commute ${i}`, 25 - i, COMMUTE)),
    ...Array.from({ length: others }, (_, i) => on(11 + i, `Other ${i + 1}`, 15 - i, null)),
  ];
}
const more = (screen: Screen) => screen.all("button", / more, same start and end as |^Hide routes /);
/** Compared here, as a failed assert.equal of two elements prints the whole page. */
const focusOn = (el: Element) => assert.ok(document.activeElement === el, `the focus is on "${document.activeElement && nameOf(document.activeElement)}", not "${nameOf(el)}"`);
const nested = (screen: Screen) => [...screen.container.querySelectorAll(".load-route-list li li .load-route-name")].map((n) => n.textContent);

test("the routes of a trip are one row; the button under it opens the others in place, and keeps the focus", async () => {
  const { screen } = await account(commutes());
  assert.deepEqual(names(screen), ["Creek Commute 1", "Other 1", "Other 2", "Other 3", "Other 4"]);
  const button = screen.button("3 more, same start and end as Creek Commute 1");
  assert.equal(button.textContent, "3 more, same start and end");
  assert.equal(button.getAttribute("aria-expanded"), "false");
  button.focus();
  await click(button);
  focusOn(button);
  assert.equal(nameOf(button), "Hide routes with the same start and end as Creek Commute 1");
  assert.equal(button.textContent, "Hide");
  assert.equal(button.getAttribute("aria-expanded"), "true");
  assert.deepEqual(nested(screen), ["Creek Commute 2", "Creek Commute 3", "Creek Commute 4"]);
  assert.ok(button.closest("li")!.querySelector('ul[role="list"]'), "a list inside the trip's item");
  assert.ok(screen.button("Archive Creek Commute 3"));
  await click(button);
  assert.deepEqual(nested(screen), []);
  focusOn(button);
});

test("six routes or fewer do not fold", async () => {
  const { screen } = await account(commutes(2));
  assert.equal(names(screen).length, 6);
  assert.equal(more(screen).length, 0);
});

test("a search or a tag lists every match on its own; All folds them again", async () => {
  const { screen } = await account(commutes().map((r) => (r.id < 4 ? { ...r, tags: ["work"] } : r)));
  await search(screen, "commute");
  assert.deepEqual(names(screen), ["Creek Commute 1", "Creek Commute 2", "Creek Commute 3", "Creek Commute 4"]);
  assert.equal(more(screen).length, 0);
  await search(screen, "");
  assert.equal(more(screen).length, 1);
  await click(screen.button("work"));
  assert.deepEqual(names(screen), ["Creek Commute 1", "Creek Commute 2", "Creek Commute 3"]);
  await click(screen.button("All"));
  assert.equal(more(screen).length, 1);
});

/** Runs `then` with the timers held, so Undo's 8 seconds pass at a word. */
async function held(then: (pass: () => Promise<void>) => Promise<void>) {
  const real = window.setTimeout;
  const waiting: (() => void)[] = [];
  window.setTimeout = ((run: () => void, ms?: number) => (ms === 8000 ? waiting.push(run) : real(run, ms))) as unknown as typeof window.setTimeout;
  try {
    await then(() => act(async () => waiting.splice(0).forEach((run) => run())));
  } finally {
    window.setTimeout = real;
  }
}

test("Archive on a trip's row: Undo in its place, then the next route takes over, with the focus", () =>
  held(async (pass) => {
    const { screen } = await account(commutes());
    await click(screen.button("Archive Creek Commute 1"));
    focusOn(screen.button("Undo"));
    assert.ok(screen.button("3 more, same start and end as Creek Commute 1"));
    await click(screen.button("Undo"));
    focusOn(screen.button("Archive Creek Commute 1"));
    await click(screen.button("Archive Creek Commute 1"));
    await settle();
    await pass();
    assert.deepEqual(names(screen).slice(0, 2), ["Creek Commute 2", "Other 1"]);
    assert.ok(screen.button("2 more, same start and end as Creek Commute 2"));
    focusOn(screen.button(/^Creek Commute 2/));
  }));

test("archiving one route leaves the trip open; so does its top row going, and the focus stays on the button it was on", () =>
  held(async (pass) => {
    const { screen } = await account(commutes(5));
    await click(more(screen)[0]);
    await click(screen.button("Archive Creek Commute 3"));
    focusOn(screen.button("Undo"));
    await settle();
    await pass();
    assert.deepEqual(nested(screen), ["Creek Commute 2", "Creek Commute 4"]);
    focusOn(screen.button(/^Creek Commute 4/));
    await click(screen.button("Archive Creek Commute 1"));
    await settle();
    screen.button("Archive Creek Commute 4").focus();
    await pass();
    assert.deepEqual(names(screen).slice(0, 2), ["Creek Commute 2", "Creek Commute 4"]);
    assert.equal(more(screen).length, 0, "the two left are both listed, with no button");
    focusOn(screen.button("Archive Creek Commute 4"));
  }));

test("a list grown short while the popup is open stays folded, its search box and the focus where they were", () =>
  held(async (pass) => {
    const { screen } = await account(commutes(3));
    await click(screen.button("Archive Other 3"));
    await settle();
    more(screen)[0].focus();
    await pass();
    assert.deepEqual(names(screen), ["Creek Commute 1", "Other 1", "Other 2"]);
    focusOn(screen.button("3 more, same start and end as Creek Commute 1"));
    assert.ok(screen.get("searchbox", "Search routes"));
  }));

test("files added: a new one is on top of its trip; of several on one trip each is shown, the focus on the first", async () => {
  // What the server says of each file: on the commute, made a minute apart.
  let made = 0;
  const post = (body: SaveBody) => {
    made += 1;
    const row = { ...route(900 + made, body.name, { sketch: null, climb_m: null, quiet_pct: null, ends: COMMUTE }), created_at: new Date(Date.now() + made * 60_000).toISOString() };
    return new Response(JSON.stringify(row), { status: 201, headers: { "Content-Type": "application/json" } });
  };
  const one = await account(commutes(), { post });
  await pickFiles(one.screen, [gpx("a.gpx", "Way A")]);
  await click(one.screen.button("Save"));
  await settle(50);
  focusOn(one.screen.button(/^Way A/));
  assert.ok(one.screen.button("4 more, same start and end as Way A"), "it heads its trip, still folded");
  await one.screen.unmount();
  const { screen } = await account(commutes(), { post });
  await pickFiles(screen, [gpx("a.gpx", "Way A"), gpx("b.gpx", "Way Bee")]);
  await click(screen.button("Save"));
  await settle(50);
  assert.deepEqual(names(screen).slice(0, 3), ["Way A", "Way Bee", "Creek Commute 1"]);
  focusOn(screen.button(/^Way A/));
});

/** The routes of a trip in this order, the first the most recent, the others long before six routes of other places. */
const spread = (...trip: string[]): SavedSummary[] => {
  const at = (id: number, name: string, days: number, ends: Ends | null): SavedSummary => ({ ...route(id, name, { sketch: null, climb_m: null, quiet_pct: null, ends }), created_at: new Date(Date.UTC(2026, 11, 20 - days, 12)).toISOString() });
  return [...trip.map((name, i) => at(i + 1, name, i === 0 ? 0 : 20 + i, COMMUTE)), ...[1, 2, 3, 4, 5, 6].map((i) => at(10 + i, `Other ${i}`, i, null))];
};
const OTHERS = ["Other 1", "Other 2", "Other 3", "Other 4", "Other 5", "Other 6"];
const draftOf = (name: string, day: string): DraftSummary => ({ id: "d".repeat(32), name, source: "plan", distance_m: 8000, preset: "default", created_at: `2026-${day}T12:00:00Z`, expires_at: "2026-12-30T12:00:00Z", ends: COMMUTE });

test("the trip keeps its place when its top row is archived, the next route older than all the others", () =>
  held(async (pass) => {
    const { screen } = await account(spread("A", "B", "C", "D"));
    await click(screen.button("Archive A"));
    await settle();
    await pass();
    assert.deepEqual(names(screen), ["B", ...OTHERS]);
    assert.ok(screen.button("2 more, same start and end as B"));
    // And again, down to two: both listed at once, in the trip's place, and still there once Undo has gone.
    await click(screen.button("Archive B"));
    assert.deepEqual(names(screen), ["C", "D", ...OTHERS]);
    assert.equal(more(screen).length, 0);
    await settle();
    await pass();
    assert.deepEqual(names(screen), ["C", "D", ...OTHERS]);
    await click(screen.button("Archive C"));
    await settle();
    await pass();
    assert.deepEqual(names(screen), ["D", ...OTHERS]);
  }));

test("a draft deleted from the top of its trip leaves its place to the next route", () =>
  held(async (pass) => {
    const { screen } = await account(spread("A", "B", "C").map((r) => (r.id === 1 ? { ...r, created_at: "2026-11-01T12:00:00Z" } : r)), { drafts: [draftOf("Draft", "12-23")] });
    assert.deepEqual(names(screen), ["Draft", ...OTHERS]);
    await click(screen.button("Delete Draft"));
    await pass();
    assert.deepEqual(names(screen), ["B", ...OTHERS]);
  }));

test("a trip opened down to two keeps both where they are; Undo brings its button back, open", () =>
  held(async (pass) => {
    const { screen } = await account(spread("A", "B", "C"));
    await click(more(screen)[0]);
    await click(screen.button("Archive B"));
    assert.deepEqual(names(screen), ["A", "C", ...OTHERS]);
    await click(screen.button("Undo"));
    assert.deepEqual(names(screen), ["A", "B", "C", ...OTHERS]);
    assert.ok(screen.button(/^Hide routes/));
    focusOn(screen.button("Archive B"));
    await click(screen.button("Archive B"));
    await settle();
    await pass();
    assert.deepEqual(names(screen), ["A", "C", ...OTHERS]);
  }));

test("two routes of one trip are two rows, each in its own place", async () => {
  const { screen } = await account(spread("A", "B"));
  assert.deepEqual(names(screen), ["A", ...OTHERS, "B"]);
  assert.equal(more(screen).length, 0);
});

test("an archive or a delete found by a search: once the search is cleared its trip is open, with Undo in it", () =>
  held(async (pass) => {
    const { screen } = await account(spread("A", "B", "C", "D"), { drafts: [draftOf("Draft", "11-01")] });
    for (const [find, press, left] of [["b", "Archive B", ["A", "C", "D", "Draft"]], ["draft", "Delete Draft", ["A", "C", "D"]]] as const) {
      await search(screen, find);
      await click(screen.button(press));
      await settle();
      await search(screen, "");
      assert.ok(screen.button("Undo").closest("li li"), press);
      assert.deepEqual(names(screen), [...left, ...OTHERS]);
      await pass();
      assert.deepEqual(names(screen), [...left, ...OTHERS], "open still once Undo has gone");
      await click(screen.button(/^Hide routes/));
    }
  }));

test("Hide pressed while a route's Undo is up: Undo stays, the count leaves its route out, and Undo puts it back in the closed trip", () =>
  held(async (pass) => {
    const { screen } = await account(spread("A", "B", "C", "D"));
    await click(more(screen)[0]);
    await click(screen.button("Archive C"));
    await settle();
    await click(screen.button(/^Hide routes/));
    assert.deepEqual(names(screen), ["A", ...OTHERS]);
    const button = screen.button("2 more, same start and end as A");
    assert.equal(button.getAttribute("aria-expanded"), "false");
    await click(screen.button("Undo"));
    assert.deepEqual(names(screen), ["A", ...OTHERS]);
    focusOn(screen.button("3 more, same start and end as A"));
    await settle();
    await pass();
  }));

test("saving a draft in an open trip leaves the trip open", async () => {
  // Starts 300 m apart, B, A, the draft, E: B is with A but not with the saved draft, and E the other way round, so of the
  // rows the rider opened only the draft's is left.
  const from = (m: number): Ends => [[COMMUTE[0][0] + m / 86_513, COMMUTE[0][1]], COMMUTE[1]];
  const post = (body: SaveBody) => {
    const made = { ...route(901, body.name, { sketch: null, climb_m: null, quiet_pct: null, ends: from(300) }), created_at: new Date().toISOString() };
    return new Response(JSON.stringify(made), { status: 201, headers: { "Content-Type": "application/json" } });
  };
  const shared = { id: "d".repeat(32), name: "Draft", source: "plan", distance_m: 8000, line: COMMUTE, inputs: { preset: "default", hash: "#p=1", dials: {} }, answer: null };
  const at: Record<string, number> = { B: -300, E: 600 };
  const list = spread("A", "B", "E").map((r) => (r.name in at ? { ...r, figures: { ...r.figures!, ends: from(at[r.name]) } } : r));
  const { screen } = await account(list, { drafts: [{ ...draftOf("Draft", "12-10"), ends: from(300) }], post, shared });
  assert.equal(nameOf(more(screen)[0]), "2 more, same start and end as A");
  await click(more(screen)[0]);
  await click(screen.button("Save Draft to My routes"));
  await settle(30);
  assert.deepEqual(names(screen).slice(0, 3), ["Draft", "A", "E"]);
  assert.ok(screen.button("Hide routes with the same start and end as Draft"));
  focusOn(screen.button("Archive Draft"));
});

test("a trip the rider closed stays closed when a route archived from it is restored", () =>
  held(async (pass) => {
    const { screen } = await account(spread("A", "B", "C", "D", "E"));
    await click(more(screen)[0]);
    for (const name of ["A", "C"]) {
      await click(screen.button(`Archive ${name}`));
      await settle();
      await pass();
    }
    await click(screen.button("Hide routes with the same start and end as B"));
    await click(screen.button("Archived (2)"));
    await click(screen.button("Restore A"));
    await click(screen.button("Restore C"));
    await settle();
    await click(screen.button("Back"));
    assert.deepEqual(names(screen), ["A", ...OTHERS]);
    assert.ok(screen.button("4 more, same start and end as A"));
  }));

test("a closure on a route folded away is said on the button that opens them, and not once they are open", async () => {
  const shut = commutes().map((r) => (r.id === 3 ? { ...r, closure_alerts: [{}] as never } : r));
  const { screen } = await account(shut);
  const button = more(screen)[0];
  assert.equal(nameOf(button), "Closure · 3 more, same start and end as Creek Commute 1");
  assert.match(button.textContent!, /^Closure\u00a0· 3 more, same start and end$/);
  assert.doesNotMatch(facts(screen.button(/^Creek Commute 1/)), /Closure/, "the row says its own alone");
  await click(button);
  assert.equal(nameOf(button), "Hide routes with the same start and end as Creek Commute 1");
  assert.match(facts(screen.button(/^Creek Commute 3/)), /^Closure/);
});

test("a file added, or a draft saved, before the list's first read answers stays in the list", async () => {
  const shared = { id: "d".repeat(32), name: "Draft", source: "plan", distance_m: 8000, line: COMMUTE, inputs: { preset: "default", hash: "#p=1", dials: {} }, answer: null };
  for (const add of ["Race", "Draft"] as const) {
    const { screen } = await account(many(2), { drafts: [draftOf("Draft", "12-10")], shared });
    await screen.unmount();
    // The same account opened again, its first read held.
    const site = globalThis.fetch;
    let release = () => {};
    let reads = 0;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const answer = await site(input, init);
      if (init?.method !== "POST" && String(input).endsWith("/api/me/routes") && reads++ === 0) await new Promise<void>((r) => (release = r));
      return answer;
    }) as typeof fetch;
    const slow = await render(<LoadRouteDialog open onClose={() => {}} signedIn signIn={null} preset="default" onGpx={() => {}} onOpenSaved={() => {}} onOpenDraft={() => {}} onOpenKept={() => {}} />);
    await settle();
    if (add === "Race") {
      await pickFiles(slow, [gpx("race.gpx", "Race")]);
      await click(slow.button("Save"));
    } else await click(slow.button("Save Draft to My routes"));
    await settle(50);
    assert.ok(slow.button(`Archive ${add}`));
    await act(async () => release());
    await settle();
    for (const name of [add, "Route 1", "Route 2"]) assert.equal(slow.all("button", `Archive ${name}`).length, 1, name);
    await slow.unmount();
  }
});

test("the search finds the date a row shows", async () => {
  const { screen } = await account([{ ...route(1, "Winter loop", null), created_at: "2026-12-20T17:00:00Z" }, { ...route(2, "Solstice", null), created_at: "2026-12-02T17:00:00Z" }, ...many(8).slice(2)]);
  await search(screen, "Dec 20");
  assert.deepEqual(names(screen), ["Winter loop"]);
});

test("each of a row's figures keeps its own order on a right-to-left page", async () => {
  const { screen } = await account([route(1, "Hilly", { sketch: null, climb_m: 81, quiet_pct: 78 } as never)]);
  assert.deepEqual([...screen.button(/^Hilly/).querySelectorAll("bdi")].map((b) => b.textContent).filter((x) => x !== "Hilly"), ["4.7 mi", "↑266 ft", "78% quiet", "Oct 15"]);
});

/** The popup over a first read of the list that answers only at `release`, with what `first` makes of the account then. */
async function heldRead(add: "file" | "draft", first: (rows: SavedSummary[]) => SavedSummary[] | null) {
  const shared = { id: "d".repeat(32), name: "Draft", source: "plan", distance_m: 8000, line: COMMUTE, inputs: { preset: "default", hash: "#p=1", dials: {} }, answer: null };
  const { screen: before } = await account(many(2), { drafts: [draftOf("Draft", "12-10")], shared });
  await before.unmount();
  const site = globalThis.fetch;
  let release = () => {};
  let reads = 0;
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const mine = init?.method !== "POST" && String(input).endsWith("/api/me/routes") && reads++ === 0;
    if (!mine) return site(input, init);
    await new Promise<void>((r) => (release = r));
    const rows = first(((await (await site(input, init)).json()) as { routes: SavedSummary[] }).routes);
    return new Response(JSON.stringify(rows ? { routes: rows, max: 200 } : {}), { status: rows ? 200 : 503, headers: { "Content-Type": "application/json" } });
  }) as typeof fetch;
  const screen = await render(<LoadRouteDialog open onClose={() => {}} signedIn signIn={null} preset="default" onGpx={() => {}} onOpenSaved={() => {}} onOpenDraft={() => {}} onOpenKept={() => {}} />);
  await settle();
  if (add === "file") {
    await pickFiles(screen, [gpx("race.gpx", "Race")]);
    await click(screen.button("Save"));
  } else await click(screen.button("Save Draft to My routes"));
  await settle(50);
  return { screen, answer: async () => (await act(async () => release()), await settle()) };
}

test("a route archived before the list's first read answers stays archived, though that read still has it", async () => {
  const { screen, answer } = await heldRead("draft", (rows) => rows.map((r) => ({ ...r, archived_at: null })));
  await click(screen.button("Archive Draft"));
  await settle();
  assert.ok(screen.button("Archived (1)"));
  await answer();
  assert.ok(screen.button("Archived (1)"));
  assert.ok(screen.button("Archive Route 1"), "the rest of the read is listed");
});

test("once a save has read the list again, the first read brings nothing back when it answers late, nor says the list failed", async () => {
  const gone = route(77, "Gone since", null);
  for (const first of [(rows: SavedSummary[]) => [...rows, gone], () => null]) {
    const { screen, answer } = await heldRead("file", first);
    const words = screen.text();
    await answer();
    assert.equal(screen.text(), words);
    assert.ok(screen.button("Archive Race"));
    await screen.unmount();
  }
});
