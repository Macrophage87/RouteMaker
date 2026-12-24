// Load route's rows, as the rider sees them (backlog 2026-11-12, Plan item 9: "Saved routes you can tell apart at
// 50+"): each saved route's sketch beside its name, and its figures line. Go's Saved routes is this same popup.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { choose, click, press, render, type, type Screen } from "./testSupport/render.ts";
import { LoadRouteDialog } from "./LoadRouteDialog.tsx";
import { MAX_SAVED, type SaveBody, type SavedSummary } from "./lib/savedRoutes.ts";

const realFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = realFetch;
});

function route(id: number, name: string, figures: SavedSummary["figures"]): SavedSummary {
  return { id, name, source: "plan", distance_m: 7600, preset: "default", created_at: "2026-10-15T12:00:00Z", updated_at: "2026-10-15T12:00:00Z", tags: [], archived_at: null, figures };
}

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
  assert.match(row.textContent ?? "", /4\.7 mi · 266 ft climb · 78% quiet · Saved Oct\s15$/);
  const sketch = row.querySelector("svg.route-sketch");
  assert.ok(sketch, "the sketch is drawn in the row");
  assert.equal(sketch.getAttribute("aria-hidden"), "true", "the name and figures say it; a screen reader skips the picture");
  assert.equal(sketch.querySelector("polyline")?.getAttribute("points"), "0,80 40,20 100,50");
});

test("a route without figures (an older server, a file's line) shows its distance and no picture", async () => {
  const screen = await dialogWith([route(2, "Old commute", null)]);
  const row = screen.button(/^Old commute/);
  assert.equal(row.querySelector("svg"), null);
  assert.match(row.textContent ?? "", /4\.7 mi · Saved Oct\s15$/);
  assert.doesNotMatch(row.textContent ?? "", /climb|quiet/);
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

/** The popup over an account that keeps what is sent to it. `post` answers a save itself where it returns something. */
async function account(routes: SavedSummary[], { signedIn = true, post = () => null }: { signedIn?: boolean; post?: (body: SaveBody) => Response | null } = {}) {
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
      all = all.map((r) => (r.id === id ? { ...r, archived_at: archived ? "2026-12-24T12:00:00Z" : null } : r));
      return json(all.find((r) => r.id === id));
    }
    if (init?.method === "POST") {
      const body = JSON.parse(String(init.body)) as SaveBody;
      const own = post(body);
      if (own) return own;
      sent.push(body);
      const made = { ...route(900 + sent.length, body.name, null), source: "gpx" as const, distance_m: body.distance_m, created_at: new Date().toISOString() };
      all = [made, ...all];
      return json(made);
    }
    return json(url.includes("/api/me/routes") ? { routes: all, max: 200 } : { drafts: [] });
  }) as typeof fetch;
  const screen = await render(
    <LoadRouteDialog
      open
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
  return { screen, sent, opened, fill: (more: SavedSummary[]) => (all = [...all, ...more]), closed: () => closed };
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
  assert.match(screen.button(/^Old one/).textContent ?? "", /Saved Feb\s3,\s2025$/);
  await search(screen, "henson");
  assert.match(screen.button(/^To work/).textContent ?? "", /On Matthew Henson Trail · 19\.9 mi/);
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
  assert.match(screen.button(/^Used since/).textContent ?? "", /Opened Oct\s20/);
  assert.match(screen.button(/^Used\s*4/).textContent ?? "", /Opened Dec\s20,\s2025$/);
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
  await click(screen.button("Save to my routes"));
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
  await click(screen.button("Save to my routes"));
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
  assert.equal(screen.all("button", "Save to my routes").length, 0);
  await click(screen.button("Open"));
  assert.equal(opened.length, 1);
  await click(screen.button("Back"));
  await pickFiles(screen, [big(), gpx("a.gpx", "Small one")]);
  await click(screen.button("Save to my routes"));
  await settle(50);
  assert.deepEqual(sent.map((s) => s.name), ["Small one"]);
  assert.deepEqual(status(screen), ["Added Small one.", "Big is too big to save."]);
});

test("a file already in the list is not saved twice, and its row is shown", async () => {
  const { screen, sent } = await account(many(3));
  await pickFiles(screen, [gpx("a.gpx", "Loop"), gpx("copy.gpx", "Loop")]);
  await click(screen.button("Save to my routes"));
  await settle(50);
  assert.equal(sent.length, 1, "picked twice, saved once");
  await pickFiles(screen, [gpx("a.gpx", "Loop")]);
  assert.deepEqual(status(screen), ["Loop looks already saved."]);
  assert.equal(document.activeElement, screen.button(/^Loop/));
  assert.equal(sent.length, 1);
});

test("files that do not all fit in the account: none are saved, archived routes counted, and it says how many fit", async () => {
  const full = many(MAX_SAVED - 1).map((r, i) => (i < 50 ? { ...r, archived_at: "2026-11-01T12:00:00Z" } : r));
  const { screen, sent, fill } = await account(full);
  await pickFiles(screen, [gpx("a.gpx", "Aa"), gpx("b.gpx", "Bbbb")]);
  assert.deepEqual(status(screen), ["Only 1 more fit. None were saved."]);
  // One fits; another tab saves one before Save is pressed.
  await pickFiles(screen, [gpx("a.gpx", "Aa")]);
  fill([route(500, "From another tab", null)]);
  await click(screen.button("Save to my routes"));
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
  await click(screen.button("Save to my routes"));
  await settle(50);
  assert.deepEqual(status(screen), ["The route was not saved; try again shortly."]);
  down = false;
  await click(screen.button("Save to my routes"));
  await settle(50);
  assert.equal(sent[0].inputs.preset, "gravel");
  assert.deepEqual(status(screen), ["Added Loop."]);
});

test("some saved before a failure: those are listed and the others named", async () => {
  const { screen } = await account(many(3), { post: (body) => (body.name === "Aa" ? new Response("{}", { status: 503 }) : null) });
  await pickFiles(screen, [gpx("a.gpx", "Aa"), gpx("b.gpx", "Bbbb")]);
  await click(screen.button("Save to my routes"));
  await settle(50);
  assert.equal(names(screen)[0], "Bbbb");
  assert.deepEqual(status(screen), ["Added Bbbb.", "The route was not saved; try again shortly.", "Aa was not saved."]);
});

test("signed out: Sign in first, then one file, which only opens", async () => {
  const { screen, opened } = await account([], { signedIn: false });
  assert.ok(screen.all("link")[0].compareDocumentPosition(screen.button("Open GPX file")) & Node.DOCUMENT_POSITION_FOLLOWING);
  assert.equal(screen.container.querySelector<HTMLInputElement>('input[type="file"]')!.multiple, false);
  await pickFiles(screen, [gpx("a.gpx", "Loop")]);
  assert.equal(screen.all("button", "Save to my routes").length, 0);
  await click(screen.button("Open"));
  assert.deepEqual(opened, [{ name: "a.gpx", preset: "default", exact: false }]);
});
