// Plan in English and Go in the rider's language, as rendered (the 2026-12-02 review, A1, A3 and A9). Arabic is in
// force before any component loads, as on an Arabic phone: the labels a module makes as it loads are in it too. Go's
// surfaces are rendered and every phrase t() was asked for and the catalog lacks fails the test, so a phrase moved
// into Go is found from what Go shows, not from a list kept by hand. Looked at as the rider sees it.
import { test } from "node:test";
import assert from "node:assert/strict";
import { loadLanguage, recordMissing, setLanguageForTest } from "./lib/i18n.ts";

setLanguageForTest("ar");
await loadLanguage("ar");
const { click, render } = await import("./testSupport/render.ts");
const { RideSection } = await import("./app/Planner.tsx");
const { MapTools } = await import("./MapTools.tsx");
const { LoadRouteDialog } = await import("./LoadRouteDialog.tsx");
const { startDials } = await import("./lib/dials.ts");
const { PlanEnglish } = await import("./lib/planScope.ts");
const { PRESETS } = await import("./lib/presets.ts");
const { RideTypePicker, RideTypeTiles } = await import("./RideTypePicker.tsx");
const { DialsPanel } = await import("./DialsPanel.tsx");
const { SaveRoute } = await import("./SaveRoute.tsx");
const { MyRoutes } = await import("./MyRoutes.tsx");
const { ShareMenu } = await import("./app/ShareMenu.tsx");
type PresetId = import("./lib/presets.ts").PresetId;

/** The words a rider sees or hears in `root`: text and the names and values read out, not inside another language's mark. */
function words(root: Element): string[] {
  const out: string[] = [];
  const walk = (node: Node) => {
    if (node.nodeType === Node.TEXT_NODE) {
      const text = (node.textContent ?? "").trim();
      if (text) out.push(text);
      return;
    }
    if (node.nodeType !== Node.ELEMENT_NODE) return;
    const el = node as Element;
    if (el.tagName === "SCRIPT" || el.tagName === "STYLE") return;
    const lang = el.getAttribute("lang");
    // The route's own sentences and names keep the language they are marked with.
    if (lang !== null && el !== root && !lang.startsWith("en")) return;
    for (const name of ["aria-label", "title", "placeholder", "aria-valuetext", "aria-description"]) {
      const value = el.getAttribute(name);
      if (value) out.push(value);
    }
    el.childNodes.forEach(walk);
  };
  walk(root);
  return out;
}

const ARABIC = /[؀-ۿ]/;
/** English words left in an Arabic screen: three words running together, two in lower case (a name such as Beach Drive is not). */
const ENGLISH = /\b[A-Za-z]+[ ,;:'-]+[a-z]+[ ,;:'-]+[a-z]+\b/;

const rideSection = (plan: boolean, preset: PresetId = "fast") => (
  <PlanEnglish value={plan}>
    <RideSection preset={preset} dials={startDials(preset)} choosePreset={() => {}} commitDials={() => {}} route={null} typeCard={plan} popout />
  </PlanEnglish>
);

test("Plan's Ride settings popup is all English in Arabic, for every ride type, though Go shows it in Arabic (A1)", async () => {
  const arabic = new Set<string>();
  for (const { id } of PRESETS) {
    const screen = await render(rideSection(true, id));
    for (const w of words(screen.container)) if (ARABIC.test(w)) arabic.add(w);
    await screen.unmount();
  }
  assert.deepEqual([...arabic], [], "no Arabic inside Plan, which is marked English");
  const go = await render(rideSection(false));
  assert.ok(words(go.container).some((w) => ARABIC.test(w)), "the same popup in Go is in Arabic");
});

test("Go: the Ride settings popup is in the rider's language, every line of it, for every ride type (A3, A9)", async () => {
  const missing = new Set<string>();
  const english = new Set<string>();
  for (const { id } of PRESETS) {
    recordMissing();
    const screen = await render(rideSection(false, id));
    const adjust = screen.all("button").find((b) => b.getAttribute("aria-haspopup") === "dialog");
    if (adjust) await click(adjust);
    for (const phrase of recordMissing()) missing.add(phrase);
    for (const w of words(screen.container)) if (ENGLISH.test(w)) english.add(w);
    await screen.unmount();
  }
  assert.deepEqual([...missing], [], "phrases Go asked for that the Arabic catalog lacks");
  assert.deepEqual([...english], [], "English left on Go's screen");
});

test("Go: Map tools, opened, is in the rider's language (A3, A9)", async () => {
  recordMissing();
  const screen = await render(<MapTools onAddPoint={() => {}} addDisabled={false} setsEnd onRoadInfo={() => {}} onCrosshair={() => {}} />);
  await click(screen.all("button")[0]);
  assert.deepEqual(recordMissing(), []);
  assert.deepEqual(words(document.body).filter((w) => ENGLISH.test(w)), []);
});

test("Go: Saved routes, while it reads them, is in the rider's language (A3, A9)", async () => {
  const realFetch = globalThis.fetch;
  globalThis.fetch = (() => new Promise<Response>(() => {})) as typeof fetch;
  try {
    recordMissing();
    await render(<LoadRouteDialog open onClose={() => {}} signedIn signIn={null} preset="default" onGpx={() => {}} onOpenSaved={() => {}} onOpenDraft={() => {}} onOpenKept={() => {}} />);
    assert.deepEqual(recordMissing(), []);
  } finally {
    globalThis.fetch = realFetch;
  }
});

/** Renders `node` in Plan (or in Go), with the account's routes still being read. */
async function shown(node: React.ReactNode, plan: boolean): Promise<string[]> {
  const realFetch = globalThis.fetch;
  globalThis.fetch = (() => new Promise<Response>(() => {})) as typeof fetch;
  try {
    const screen = await render(<PlanEnglish value={plan}>{node}</PlanEnglish>);
    const out = words(screen.container);
    await screen.unmount();
    return out;
  } finally {
    globalThis.fetch = realFetch;
  }
}

test("Plan's riding speed, Leave at, the map bar's Save route, My routes and Share are English in Arabic; Go's are Arabic (A1)", async () => {
  const dials = (
    <DialsPanel preset="default" dials={startDials("default")} onCommit={() => {}} ridingSpeed={{ mph: 12, saved: null, onChange: () => {}, onSave: () => {} }} startTime stopsAndTurns />
  );
  const plan = [
    ...(await shown(dials, true)),
    ...(await shown(<SaveRoute bar defaultName={() => "A to B"} onSave={async () => "Saved."} />, true)),
    ...(await shown(<MyRoutes version={0} onOpen={() => {}} onExport={() => {}} announce={() => {}} versions sharedLinks />, true)),
    ...(await shown(<ShareMenu choices={[]} />, true)),
  ];
  assert.deepEqual(plan.filter((w) => ARABIC.test(w)), [], "no Arabic inside Plan");
  for (const english of ["Riding speed", "Save route", "Share"]) assert.ok(plan.some((w) => w.includes(english)), english);
  // The Waits and Turns (i) texts say the slider starts at the ride type's own, with no list of ride types (A3).
  const how = plan.filter((w) => /Starts at the ride type's own/.test(w));
  assert.equal(how.length, 2, "Waits and Turns each say where the slider starts");
  assert.ok(!how.some((w) => /Road Bike|Tandem 2x/.test(w)), "no per-ride-type list");
  // The riding speed sits under Hills.
  const order = plan.join("\n");
  assert.ok(order.indexOf("Hills") >= 0 && order.indexOf("Hills") < order.indexOf("Riding speed"), "Riding speed under Hills");
  const go = [...(await shown(dials, false)), ...(await shown(<SaveRoute bar defaultName={() => "A to B"} onSave={async () => "Saved."} />, false))];
  assert.ok(go.some((w) => w.includes("سرعة")), "Go's riding speed is in Arabic");
  assert.ok(!go.some((w) => w.includes("Save route")), "Go's Save route is in Arabic");
});

test("Plan's ride types are all English in Arabic, What each does and the search included", async () => {
  await RideTypeTiles.load();
  const screen = await render(
    <PlanEnglish value={true}>
      <RideTypePicker preset="default" dials={startDials("default")} onChoose={() => {}} />
    </PlanEnglish>,
  );
  const english = (where: string) => assert.deepEqual(words(document.body).filter((text) => ARABIC.test(text)), [], where);
  await click(screen.button(/Change$/));
  english("the tiles");
  await click(screen.button("What each does"));
  english("What each does");
  await click(screen.button("Back to Ride type"));
  await click(screen.button("More rides"));
  english("More rides");
  await click(screen.button("Search ride types"));
  const { type } = await import("./testSupport/render.ts");
  await type(screen.get("searchbox", "Search ride types") as HTMLInputElement, "goat");
  english("the search");
});
