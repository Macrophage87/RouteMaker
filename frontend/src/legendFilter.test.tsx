// The map key as a filter (beta feedback, 2026-12-15: "could you add a toggle (or slider) for the LTS levels? ... I
// want to toggle to see all the protected routes as a map trace without seeing anything else highlighted";
// stressStyle.js mapLevelFilter). Rendered and looked at as the rider sees it (testSupport/render.ts), and the map's
// opacities checked by what they draw: a row turned off is faded, not removed (the owner, 2026-12-15). Layers'
// mountain-bike legend too, and the map's passive corner key.
import { afterEach, mock, test } from "node:test";
import assert from "node:assert/strict";
import * as spec from "@maplibre/maplibre-gl-style-spec";
import { act } from "react";
import { click, press, render } from "./testSupport/render.ts";
import { GO_KEY_HINT, GoMapKey, HOLD_MS, MTB_MAP_KEY_HINT, MtbMapKey, MtbTrailLegend, StressLegend } from "./lib/stressLegend.ts";
import { RIDE_BUSY_FADE, fadedOpacity, setRideFocus, setStressFade } from "./lib/mapGlue.ts";
import { ROUTE_OVERLAY_FADE } from "./lib/routeColours.ts";
import {
  FACILITIES,
  FADED_OPACITY,
  HALF_STEP_MIN_ZOOM,
  MTB_LABEL_LAYER_ID,
  MTB_SIGN_LAYER_ID,
  opacityProperty,
  MTB_UNRATED_KEY,
  TRAIL_LABEL_LAYER_ID,
  contrastRatio,
  currentTiers,
  facilityColour,
  fadeOverlayLayer,
  halfStep,
  mapLevelFilter,
  setAccessibility,
  setDarkMap,
  setFacilityShown,
  setLevelShown,
  setMtbLevelShown,
  setMtbTrails,
  setRoutableMtb,
  setShown,
  showAllOnMap,
  showOnly,
  stressFilters,
  stressOverlayLayers,
  subscribeMapLevelFilter,
} from "./stressStyle.js";

afterEach(() => showAllOnMap());

/** A key's Show all buttons: each reads "Show all" and is named for screen readers with its group ("Show all Surface"). */
const showAllCount = (root: HTMLElement) => [...root.querySelectorAll("button")].filter((b) => b.textContent?.startsWith("Show all")).length;
const pressed = (button: HTMLElement) => button.getAttribute("aria-pressed");
const GO_LEVELS = ["Calm: comfortable for everyone", "Fine for most adults", "For experienced riders", "Busy, fast traffic", "Best avoided"];
/** Which of Go's levels the key shows as pressed (shown on the map). */
const goShown = (screen: { button(name: string): HTMLElement }) => GO_LEVELS.filter((name) => pressed(screen.button(name)) === "true");

/** A click with a modifier held, as a mouse makes it (detail 1). */
async function clickWith(el: HTMLElement, keys: { ctrlKey?: boolean; metaKey?: boolean }) {
  await act(async () => {
    el.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail: 1, ...keys }));
  });
}

/** A finger on the button: down, then (after `ms`, the timers mocked) up and the click a browser sends after it. */
async function touch(el: HTMLElement, ms: number, { moveBy = 0 } = {}) {
  const at = { bubbles: true, cancelable: true, pointerType: "touch", pointerId: 1, isPrimary: true, clientX: 20, clientY: 20 };
  await act(async () => {
    el.dispatchEvent(new PointerEvent("pointerdown", { ...at, button: 0 }));
  });
  if (moveBy) {
    await act(async () => {
      el.dispatchEvent(new PointerEvent("pointermove", { ...at, clientY: 20 + moveBy }));
    });
  }
  await act(async () => {
    mock.timers.tick(ms);
  });
  await act(async () => {
    el.dispatchEvent(new PointerEvent("pointerup", { ...at, button: 0 }));
    el.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail: 1 }));
  });
}

test("Go's key: each level is a toggle, pressed while it shows; a tap fades it, and Show all brings it back", async () => {
  const screen = await render(<GoMapKey stations={false} stationColours={[]} />);
  const calm = screen.button("Calm: comfortable for everyone");
  const busy = screen.button("Busy, fast traffic");
  assert.equal(pressed(calm), "true");
  assert.ok(screen.text().includes("Tap to fade or show; hold to show only that one"), "one line of hint");
  assert.equal(showAllCount(screen.container), 0, "no Show all while every level shows");

  await click(busy);
  assert.equal(pressed(screen.button("Busy, fast traffic")), "false");
  assert.equal(pressed(screen.button("Calm: comfortable for everyone")), "true", "the other levels stay");
  assert.ok(screen.button("Busy, fast traffic").closest("li")?.classList.contains("legend-faded"), "the row looks faded");
  assert.deepEqual(mapLevelFilter().levels, [4, 4.5], "Go's level fades its half step with it");

  const showAll = screen.button("Show all Map key");
  assert.ok(showAll.classList.contains("secondary"), "a real button, not link text");
  assert.ok(!showAll.classList.contains("link"));
  assert.equal(showAll.querySelector(".visually-hidden")?.textContent, " Map key", "named for screen readers with its key");
  await click(showAll);
  assert.equal(pressed(screen.button("Busy, fast traffic")), "true");
  assert.equal(showAllCount(screen.container), 0, "Show all goes once everything shows");
  assert.deepEqual(mapLevelFilter().levels, []);
  assert.equal(document.activeElement, screen.button("Calm: comfortable for everyone"), "the focus goes to the key, not lost");
});

test("Go's key: Show all shows while Plan's surface or facility fades are on, and clears them too (Go has no rows for them)", async () => {
  const screen = await render(<GoMapKey stations={false} stationColours={[]} />);
  await act(async () => {
    setShown("surfaces", "gravel", false);
    setShown("facilities", "lane", false);
    setMtbLevelShown(3, false);
  });
  assert.deepEqual(goShown(screen), GO_LEVELS, "no level of Go's is faded");
  await click(screen.button("Show all Map key"));
  assert.deepEqual(mapLevelFilter(), { levels: [], surfaces: [], facilities: [], mtb: [3] }, "the road groups cleared, the trail difficulties left");
  assert.equal(showAllCount(screen.container), 0);
});

test("Go's key: a level whose half step alone is faded (in Plan) shows as faded, and a tap shows both", async () => {
  const screen = await render(<GoMapKey stations={false} stationColours={[]} />);
  await act(async () => setLevelShown(2.5, false));
  assert.equal(pressed(screen.button("Fine for most adults")), "false");
  await click(screen.button("Fine for most adults"));
  assert.deepEqual(mapLevelFilter().levels, [], "the level and its half step both shown");
  assert.equal(pressed(screen.button("Fine for most adults")), "true");
});

test("Go's key names the national bike routes only where the map draws them alone, past zoom 7", async () => {
  for (const [zoom, shown] of [[4, true], [6.9, true], [7, false], [null, false]] as const) {
    const screen = await render(<GoMapKey stations={false} stationColours={[]} zoom={zoom} />);
    assert.equal(screen.container.textContent?.includes("National bike route"), shown, `zoom ${zoom}`);
    assert.equal(screen.container.textContent?.includes("Off-road path"), !shown, `zoom ${zoom}: in place of the paths and lanes`);
    assert.equal(screen.container.textContent?.includes("Best avoided"), !shown, `zoom ${zoom}: and of the levels`);
    await screen.unmount();
  }
});

/** A row's swatch lines: each one's color, width, ends and dash. */
const swatchLines = (row: Element | null | undefined) =>
  [...(row?.querySelectorAll("svg line") ?? [])].map((l) => ({ stroke: l.getAttribute("stroke"), width: Number(l.getAttribute("stroke-width")), x1: Number(l.getAttribute("x1")), x2: Number(l.getAttribute("x2")), dash: l.getAttribute("stroke-dasharray") }));

test("Go's key: from the zoom the map draws half steps, a level's swatch shows its half step on the right, in every palette and theme; further out it does not (2026-12-24)", async () => {
  for (const accessible of [false, true]) {
    for (const dark of [false, true]) {
      setAccessibility(accessible, { remember: false });
      setDarkMap(dark);
      try {
        const near = await render(<GoMapKey stations={false} stationColours={[]} zoom={HALF_STEP_MIN_ZOOM} />);
        for (const [i, name] of GO_LEVELS.slice(0, 4).entries()) {
          const lines = swatchLines(near.button(name));
          const half = halfStep(i + 1)!;
          const middle = 34;
          assert.ok(lines.every((l) => l.x2 < middle || l.x1 > middle), `${name}: two halves with a space between`);
          assert.ok(lines.some((l) => l.x2 < middle && l.stroke === currentTiers()[i].color), `${name}: its level on the left`);
          assert.ok(lines.some((l) => l.x1 > middle && l.stroke === half.color), `${name}: its half step on the right`);
        }
        assert.equal(near.button("Best avoided").querySelector(".split-step"), null, "nothing is above Avoid");
        await near.unmount();
        for (const zoom of [HALF_STEP_MIN_ZOOM - 0.01, null]) {
          const far = await render(<GoMapKey stations={false} stationColours={[]} zoom={zoom} />);
          assert.equal(far.container.querySelectorAll(".split-step").length, 0, `zoom ${zoom}`);
          await far.unmount();
        }
      } finally {
        setAccessibility(false, { remember: false });
        setDarkMap(false);
      }
    }
  }
});

test("Go's key: a path's and the bike lanes' edges, each in words and in the map's own color and pattern, 3:1 or more on the panel (2026-12-24)", async () => {
  const names = { path: "Off-road path", protected: "Protected bike lane", lane: "Painted bike lane" } as Record<string, string>;
  for (const accessible of [false, true]) {
    for (const dark of [false, true]) {
      setAccessibility(accessible, { remember: false });
      setDarkMap(dark);
      try {
        const screen = await render(<GoMapKey stations={false} stationColours={[]} />);
        for (const facility of FACILITIES) {
          const row = [...screen.container.querySelectorAll("li")].find((li) => li.textContent === names[facility.facility]);
          assert.ok(row, facility.facility);
          assert.equal(row.querySelector("button"), null, "a row to read, not to press");
          assert.equal(row.querySelector("svg")?.getAttribute("aria-hidden"), "true", "a screen reader hears its words alone");
          const [rail, casing] = swatchLines(row);
          assert.equal(rail.stroke, facilityColour(facility));
          assert.ok(contrastRatio(rail.stroke!, dark ? "#1b1e25" : "#ffffff") >= 3, `${facility.facility}: seen on the panel`);
          assert.ok((rail.width - casing.width) / 2 >= 1.4, `${facility.facility}: an edge wide enough to see`);
          if (!facility.dash) assert.equal(rail.dash, null, "a path's edge is solid");
          else {
            const [on, off] = rail.dash!.split(" ").map(Number);
            assert.ok(on >= 1.2 && on + off <= rail.x2 - rail.x1, `${facility.facility}: a whole dash shows`);
          }
        }
        await screen.unmount();
      } finally {
        setAccessibility(false, { remember: false });
        setDarkMap(false);
      }
    }
  }
});

test("Go's key with the stress layer off has no toggles and no hint", async () => {
  const screen = await render(<GoMapKey levels={false} stations stationColours={["#e51636"]} />);
  assert.equal(screen.all("button").length, 0);
  assert.doesNotMatch(screen.text(), /Tap to fade/);
  assert.doesNotMatch(screen.text(), /path|bike lane/, "no edges either: the map draws none");
});

test("Plan's legend: each level and each half step is a toggle of its own; Avoid, the surfaces and the bike facilities toggle too", async () => {
  const screen = await render(<StressLegend facilities={new Set(["path", "protected", "lane"])} zoom={15} shown />);
  for (const half of ["1.5", "2.5", "3.5", "4.5"]) assert.equal(pressed(screen.button(new RegExp(`^LTS ${half.replace(".", "\\.")}$`))), "true", `LTS ${half}`);
  await click(screen.button(/^LTS 2\.5$/));
  assert.equal(pressed(screen.button(/^LTS 2\.5$/)), "false", "the owner's 2.5: selectable");
  assert.equal(pressed(screen.button(/^LTS 2$/)), "true", "LTS 2 stays");
  assert.deepEqual(mapLevelFilter().levels, [2.5]);
  await click(screen.button(/^LTS 2$/));
  await click(screen.button(/^LTS 2\.5$/));
  assert.deepEqual(mapLevelFilter().levels, [2], "a whole level without its half step");
  await click(screen.button("Avoid"));
  await click(screen.button("Gravel"));
  await click(screen.button("Protected"));
  assert.deepEqual(mapLevelFilter(), { levels: [2, 5], surfaces: ["gravel"], facilities: ["protected"], mtb: [] });
  assert.equal(pressed(screen.button("Protected")), "false");
  assert.equal(showAllCount(screen.container), 3, "one Show all a group");
  for (const group of ["Stress level", "Surface", "Bike infrastructure"]) {
    const button = screen.button(`Show all ${group}`);
    assert.equal(button.textContent, `Show all ${group}`, `${group}: named with its group`);
    assert.equal(button.querySelector(".visually-hidden")?.textContent, ` ${group}`, `${group}: the group's name for screen readers only`);
  }
  const showAllOf = (group: string) => screen.get("group", group).querySelector(".legend-show-all") as HTMLElement;
  await click(showAllOf("Stress level"));
  assert.deepEqual(mapLevelFilter(), { levels: [], surfaces: ["gravel"], facilities: ["protected"], mtb: [] }, "Stress level's Show all: its levels only");
  assert.equal(document.activeElement, screen.button(/^LTS 1$/), "the focus goes to the group's first row");
  await click(showAllOf("Surface"));
  assert.deepEqual(mapLevelFilter(), { levels: [], surfaces: [], facilities: ["protected"], mtb: [] }, "Surface's: its own");
  assert.equal(document.activeElement, screen.button("Paved"));
  await click(showAllOf("Bike infrastructure"));
  assert.deepEqual(mapLevelFilter(), { levels: [], surfaces: [], facilities: [], mtb: [] });
  assert.equal(showAllCount(screen.container), 0);
});

test("Plan's groups each sit in their own box under a heading that names it, with their rows, notes and Show all", async () => {
  const screen = await render(<StressLegend facilities={new Set(["protected"])} zoom={15} shown />);
  const names = ["Stress level", "Surface", "Bike infrastructure"];
  assert.deepEqual(screen.all("heading").map((h) => h.textContent), names, "a visible heading a box");
  for (const name of names) {
    const box = screen.get("group", name);
    assert.ok(box.classList.contains("legend-group"), `${name}: an edged box`);
    assert.equal(box.querySelector("h4")?.textContent, name, `${name}: named by its own heading`);
    assert.equal(box.querySelector("ul")?.hasAttribute("aria-label"), false, `${name}: its list needs no second name`);
  }
  const rows = (name: string) => [...screen.get("group", name).querySelectorAll("ul button")].map((b) => b.textContent);
  assert.deepEqual(rows("Surface"), ["Paved", "Gravel", "Dirt", "Surface unknown"]);
  assert.deepEqual(rows("Bike infrastructure"), ["Protected", "None"]);
  assert.match(screen.get("group", "Stress level").textContent ?? "", /Half steps from zoom/, "the half-step note in its box");
  const infra = screen.get("group", "Bike infrastructure").textContent ?? "";
  assert.match(infra, /Painted lanes on LTS 4\+ hidden unless switched on\./, "the facility hint in its box");
  // Sharrows are said on None's own row, not in a note after the list.
  assert.equal(screen.button("None").closest("li")?.textContent, "NoneMixed traffic, sharrows too");
  assert.doesNotMatch(screen.get("group", "Surface").textContent ?? "", /Sharrows|Half steps/);
  await click(screen.button("Dirt"));
  const showAll = screen.button("Show all Surface");
  assert.equal(showAll.closest("[role=group]"), screen.get("group", "Surface"), "inside its own box");
  assert.ok(showAll.classList.contains("secondary") && !showAll.classList.contains("link"));
});

test("with no bike facility drawn, Plan has no Bike infrastructure box", async () => {
  const screen = await render(<StressLegend facilities={new Set()} zoom={15} shown />);
  assert.deepEqual(screen.all("heading").map((h) => h.textContent), ["Stress level", "Surface"]);
  assert.equal(screen.all("group", "Bike infrastructure").length, 0);
});

test("Go and Plan share the state: a level faded in one shows as faded in the other", async () => {
  const go = await render(<GoMapKey stations={false} stationColours={[]} />);
  const plan = await render(<StressLegend facilities={new Set()} zoom={15} shown />);
  await click(go.button("For experienced riders"));
  assert.equal(pressed(plan.button(/^LTS 3$/)), "false");
  assert.equal(showAllCount(plan.container), 1, "Plan offers Show all too");
  assert.equal(showAllCount(go.container), 1);
});

test("show only this: Ctrl-click (or Cmd-click) on a level shows that level alone; again, everything shows", async () => {
  const screen = await render(<GoMapKey stations={false} stationColours={[]} />);
  await clickWith(screen.button("For experienced riders"), { ctrlKey: true });
  assert.deepEqual(goShown(screen), ["For experienced riders"]);
  assert.deepEqual(mapLevelFilter().levels, [1, 1.5, 2, 2.5, 4, 4.5, 5]);
  await clickWith(screen.button("For experienced riders"), { metaKey: true });
  assert.deepEqual(goShown(screen), GO_LEVELS, "again on the only one shown: all back");
  assert.equal(showAllCount(screen.container), 0);
  // From a key with some faded: only that one shows, whatever was faded before.
  await click(screen.button("Calm: comfortable for everyone"));
  await clickWith(screen.button("Busy, fast traffic"), { ctrlKey: true });
  assert.deepEqual(goShown(screen), ["Busy, fast traffic"]);
});

test("show only this on touch: a held level shows alone, and the click that ends the hold does not toggle it", async () => {
  mock.timers.enable({ apis: ["setTimeout"] });
  try {
    const screen = await render(<GoMapKey stations={false} stationColours={[]} />);
    await touch(screen.button("Fine for most adults"), HOLD_MS);
    assert.deepEqual(goShown(screen), ["Fine for most adults"], "held: only it, and the click after it did not fade it");
    // A plain tap after the hold toggles as ever.
    await touch(screen.button("Calm: comfortable for everyone"), 100);
    assert.deepEqual(goShown(screen), ["Calm: comfortable for everyone", "Fine for most adults"]);
    // Held again on a level that is the only one shown: everything comes back.
    await click(screen.button("Calm: comfortable for everyone"));
    await touch(screen.button("Fine for most adults"), HOLD_MS);
    assert.deepEqual(goShown(screen), GO_LEVELS);
    // A finger that moves (a scroll) is no hold: it neither shows only nor toggles twice.
    await touch(screen.button("Best avoided"), HOLD_MS, { moveBy: 30 });
    assert.deepEqual(goShown(screen), GO_LEVELS.slice(0, 4), "the tap toggled it, the hold did not fire");
  } finally {
    mock.timers.reset();
  }
});

test("show only this on a Mac: a Ctrl-click arrives as a contextmenu, which shows the row alone and opens no menu", async () => {
  const screen = await render(<GoMapKey stations={false} stationColours={[]} />);
  const busy = screen.button("Busy, fast traffic");
  const at = { bubbles: true, cancelable: true, ctrlKey: true, button: 0, clientX: 20, clientY: 20 };
  let menu: MouseEvent | null = null;
  await act(async () => {
    busy.dispatchEvent(new PointerEvent("pointerdown", { ...at, pointerType: "mouse", pointerId: 1, isPrimary: true }));
    menu = new MouseEvent("contextmenu", at);
    busy.dispatchEvent(menu);
    busy.dispatchEvent(new PointerEvent("pointerup", { ...at, pointerType: "mouse", pointerId: 1, isPrimary: true }));
  });
  assert.deepEqual(goShown(screen), ["Busy, fast traffic"]);
  assert.equal(menu!.defaultPrevented, true, "no context menu over the key");
  // The next plain click toggles as ever.
  await click(screen.button("Calm: comfortable for everyone"));
  assert.deepEqual(goShown(screen), ["Calm: comfortable for everyone", "Busy, fast traffic"]);
});

test("a hold: a finger that drifts more than 10 px is no hold, one that stays within it still is; the row shows .holding meanwhile", async () => {
  mock.timers.enable({ apis: ["setTimeout"] });
  try {
    const screen = await render(<GoMapKey stations={false} stationColours={[]} />);
    // 11 px: the hold is cancelled, and the tap toggles that row alone.
    await touch(screen.button("For experienced riders"), HOLD_MS, { moveBy: 11 });
    assert.deepEqual(goShown(screen), GO_LEVELS.filter((name) => name !== "For experienced riders"), "only toggled, no show-only");
    showAllOnMap();
    // 8 px: still a hold.
    await touch(screen.button("For experienced riders"), HOLD_MS, { moveBy: 8 });
    assert.deepEqual(goShown(screen), ["For experienced riders"]);
    showAllOnMap();

    // .holding: on from the finger's press, off once the hold fires, or once it is let go or cancelled.
    const calm = screen.button("Calm: comfortable for everyone");
    const finger = { bubbles: true, cancelable: true, pointerType: "touch", pointerId: 2, isPrimary: true, clientX: 20, clientY: 20, button: 0 };
    assert.ok(!calm.classList.contains("holding"));
    await act(async () => {
      calm.dispatchEvent(new PointerEvent("pointerdown", finger));
    });
    assert.ok(screen.button("Calm: comfortable for everyone").classList.contains("holding"), "held: the row is filled");
    await act(async () => {
      mock.timers.tick(HOLD_MS);
    });
    assert.ok(!screen.button("Calm: comfortable for everyone").classList.contains("holding"), "fired: the fill goes");
    await act(async () => {
      calm.dispatchEvent(new PointerEvent("pointerdown", finger));
    });
    assert.ok(screen.button("Calm: comfortable for everyone").classList.contains("holding"));
    await act(async () => {
      calm.dispatchEvent(new PointerEvent("pointercancel", finger));
    });
    assert.ok(!screen.button("Calm: comfortable for everyone").classList.contains("holding"), "cancelled: the fill goes");
    // A mouse's press is no hold, so no fill.
    await act(async () => {
      calm.dispatchEvent(new PointerEvent("pointerdown", { ...finger, pointerType: "mouse" }));
    });
    assert.ok(!screen.button("Calm: comfortable for everyone").classList.contains("holding"));
  } finally {
    mock.timers.reset();
  }
});

test("show only this from the keyboard: Shift+Enter, described on each toggle by the keyboard words alone", async () => {
  const screen = await render(<GoMapKey stations={false} stationColours={[]} />);
  const calm = screen.button("Calm: comfortable for everyone");
  const described = (calm.getAttribute("aria-describedby") ?? "").split(" ").map((id) => document.getElementById(id)?.textContent);
  // Not the visible tap and hold hint, which a screen reader reads once where it stands.
  assert.deepEqual(described, ["Shift+Enter shows only this one"]);
  assert.ok(screen.text().includes("Tap to fade or show; hold to show only that one"));
  await act(async () => {
    calm.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", shiftKey: true, bubbles: true, cancelable: true }));
  });
  assert.deepEqual(goShown(screen), ["Calm: comfortable for everyone"]);
  await press(calm, "Enter");
  assert.deepEqual(goShown(screen), ["Calm: comfortable for everyone"], "a plain Enter is the button's own click, no show-only");
});

test("Plan's rows say a few words or none beside their names, never their names again (the owner, 2026-12-16: \"try using fewer words\")", async () => {
  const screen = await render(<StressLegend facilities={new Set(["path", "protected", "lane"])} zoom={15} shown />);
  const words = (name: string) =>
    [...screen.get("group", name).querySelectorAll("li")].map((li) => [li.querySelector(".stress-name")?.textContent ?? "", li.querySelector(".stress-label")?.textContent ?? null] as const);
  assert.deepEqual(words("Surface"), [
    ["Paved", null],
    ["Gravel", "Grey; darker = busier"],
    ["Dirt", "Brown; darker = busier"],
    ["Surface unknown", "Paved or unpaved"],
  ]);
  assert.deepEqual(words("Bike infrastructure"), [
    ["Path", "Off-road"],
    ["Protected", "Separated from traffic"],
    ["Painted", "No separation"],
    ["None", "Mixed traffic, sharrows too"],
  ]);
  for (const [name, label] of [...words("Surface"), ...words("Bike infrastructure")]) {
    if (label === null) continue;
    assert.ok(label.split(/\s+/).length <= 4, `${name}: ${label}`);
    assert.ok(!label.toLowerCase().includes(name.toLowerCase()), `${name}: its words do not say its name again`);
  }
});

test("Plan: only Protected fades the other bike facilities, None too, and leaves the levels and surfaces as they are", async () => {
  const screen = await render(<StressLegend facilities={new Set(["path", "protected", "lane"])} zoom={15} shown />);
  assert.ok(screen.text().includes("hold or Ctrl-click to show only one"));
  await clickWith(screen.button("Protected"), { ctrlKey: true });
  assert.deepEqual(mapLevelFilter(), { levels: [], surfaces: [], facilities: ["path", "lane", "none"], mtb: [] });
  assert.equal(pressed(screen.button("Protected")), "true");
  assert.equal(pressed(screen.button(/^LTS 1$/)), "true");
  await clickWith(screen.button("Protected"), { ctrlKey: true });
  assert.deepEqual(mapLevelFilter(), { levels: [], surfaces: [], facilities: [], mtb: [] }, "again: all back");

  await click(screen.button("Painted"));
  await clickWith(screen.button(/^LTS 2\.5$/), { ctrlKey: true });
  assert.deepEqual(mapLevelFilter(), { levels: [1, 1.5, 2, 3, 3.5, 4, 4.5, 5], surfaces: [], facilities: ["lane"], mtb: [] }, "only 2.5; the facilities as they were");
});

// ---- the map: a faded row draws at FADED_OPACITY of its own opacity (the owner, 2026-12-15: "Instead of hidden,
// reduce the alpha so the rest pop out"), by paint opacity alone; the filters stay as they were ----

const WHEN = "weekday_offpeak";
type Layer = { id: string; type: string; minzoom?: number; maxzoom?: number; paint?: Record<string, unknown> };
type Opacities = Record<string, number>;

function drawsWith(filter: unknown, properties: Record<string, unknown>, zoom = 15): boolean {
  const compiled = spec.featureFilter(filter as never, "filter").filter;
  return compiled({ zoom } as never, { type: 2, properties, geometry: [] } as never);
}

/** The opacity a layer draws a feature at, at a zoom: its line's, or a name's text (MapLibre's default 1 if it sets none). */
function opacityAt(layer: Layer, properties: Record<string, unknown>, zoom: number): number {
  const name = opacityProperty(layer);
  const value = layer.paint?.[name];
  if (value === undefined) return 1;
  const propertySpec = (layer.type === "symbol" ? spec.latest.paint_symbol : spec.latest.paint_line)[name as never];
  const expression = spec.createPropertyExpression(value as never, "paint", propertySpec as never);
  assert.equal(expression.result, "success", `${layer.id}: ${JSON.stringify(expression.value)}`);
  return (expression.value as { evaluate(globals: object, feature: object): number }).evaluate({ zoom }, { type: 2, properties, geometry: [] });
}

/** Every overlay layer that draws a feature at a zoom (its filter and zooms), with the opacity it draws it at. */
function drawing(properties: Record<string, unknown>, zoom = 15, routable: number | null = null): Opacities {
  const filters = stressFilters(WHEN, false, false, routable ?? false) as Record<string, unknown>;
  const out: Opacities = {};
  for (const layer of stressOverlayLayers("stress", WHEN) as Layer[]) {
    const filter = filters[layer.id];
    if (filter === undefined || (layer.minzoom !== undefined && zoom < layer.minzoom) || (layer.maxzoom !== undefined && zoom >= layer.maxzoom)) continue;
    if (drawsWith(filter, properties, zoom)) out[layer.id] = opacityAt(layer, properties, zoom);
  }
  return out;
}

/** The same layers draw it, each at FADED_OPACITY of what it was. */
function assertFaded(after: Opacities, before: Opacities, what: string) {
  assert.deepEqual(Object.keys(after), Object.keys(before), `${what}: the same layers still draw it`);
  for (const [id, opacity] of Object.entries(before)) {
    assert.ok(Math.abs(after[id] - opacity * FADED_OPACITY) < 1e-9, `${what}: ${id} at ${after[id]}, not ${FADED_OPACITY} x ${opacity}`);
  }
}

const filtersNow = (routable: number | null = null) => JSON.stringify(stressFilters(WHEN, false, false, routable ?? false));

test("the fade is one constant, between 0.15 and 0.25: the rows left on pop out and the faded roads stay as context", () => {
  assert.ok(FADED_OPACITY >= 0.15 && FADED_OPACITY <= 0.25, String(FADED_OPACITY));
});

/** Each layer draws it at FADED_OPACITY of what it did (`faded`), or as before. */
function assertFadedAs(after: Opacities, before: Opacities, faded: boolean, what: string) {
  if (faded) assertFaded(after, before, what);
  else assert.deepEqual(after, before, `${what}: as before`);
}

test("a faded level draws at the fade, casing and surface marks too, but not its half step; a faded half step only its own", () => {
  const halfTwo = { tier: 2, half: true, facility: "none", unpaved: false };
  const two = { tier: 2, facility: "none" };
  const unpavedTwo = { tier: 2, facility: "none", unpaved: true };
  const three = { tier: 3, facility: "none" };
  const filters = filtersNow();
  const [half0, two0, unpaved0, three0] = [drawing(halfTwo), drawing(two), drawing(unpavedTwo), drawing(three)];
  assert.ok("stress-half-2" in half0 && "stress-casing-2" in half0 && "stress-2" in half0, Object.keys(half0).join());
  assert.ok("stress-unpaved-2" in unpaved0);
  setLevelShown(2, false);
  assertFadedAs(drawing(two), two0, true, "LTS 2");
  assertFadedAs(drawing(unpavedTwo), unpaved0, true, "unpaved LTS 2");
  assertFadedAs(drawing(halfTwo), half0, false, "LTS 2.5 with LTS 2 faded");
  assert.deepEqual(drawing(three), three0, "LTS 3 as it was");
  assert.equal(filtersNow(), filters, "the filters as they were: faded, not removed");
  setLevelShown(2, true);
  setLevelShown(2.5, false);
  assertFadedAs(drawing(halfTwo), half0, true, "LTS 2.5, in every layer that draws it");
  assertFadedAs(drawing(two), two0, false, "LTS 2 with LTS 2.5 faded");
  // A road closed to cars now draws as a path at 1, with no half step: it is LTS 1's, not 2.5's.
  const weekendOnly = { tier: 2, half: true, facility: "none", car_free: "weekday_offpeak" };
  const weekend0 = (setLevelShown(2.5, true), drawing(weekendOnly));
  setLevelShown(2.5, false);
  assert.deepEqual(drawing(weekendOnly), weekend0, "closed to cars now: not 2.5");
  setLevelShown(1, false);
  assertFaded(drawing(weekendOnly), weekend0, "closed to cars now: LTS 1");
});

test("a surface-unknown trail rated a half step draws as its level (the half layers leave it out), so fades with the level, not the half step", () => {
  const unknownHalf = { tier: 1, half: true, trail: true, facility: "path" };
  const before = drawing(unknownHalf);
  assert.ok("stress-unknown" in before && !Object.keys(before).some((id) => id.includes("half")), Object.keys(before).join());
  setLevelShown(1.5, false);
  assert.deepEqual(drawing(unknownHalf), before, "LTS 1.5 faded: as before");
  setLevelShown(1.5, true);
  setLevelShown(1, false);
  assertFaded(drawing(unknownHalf), before, "LTS 1 faded");
});

test("a faded surface fades those roads and trails in every layer, rails too; the others as before", () => {
  const ways = {
    paved: { tier: 1, trail: true, facility: "path", unpaved: false },
    gravel: { tier: 1, trail: true, facility: "path", unpaved: true },
    dirt: { tier: 2, trail: true, facility: "none", unpaved: true, rough: true },
    unknown: { tier: 1, trail: true, facility: "path" },
    street: { tier: 2, facility: "lane" },
  };
  const before = Object.fromEntries(Object.entries(ways).map(([k, p]) => [k, drawing(p)]));
  assert.ok("stress-unknown" in before.unknown && "facility-path" in before.paved, "each draws");
  for (const surface of ["paved", "gravel", "dirt", "unknown"]) {
    showAllOnMap();
    setShown("surfaces", surface, false);
    for (const [k, p] of Object.entries(ways)) {
      const fadedNow = k === surface || (surface === "paved" && k === "street");
      assertFadedAs(drawing(p), before[k], fadedNow, `${k} with ${surface} faded`);
    }
  }
});

test("a faded bike facility fades its rails and its ways' stress lines; None the ways with none", () => {
  const ways = {
    path: { tier: 1, trail: true, facility: "path", unpaved: false },
    protected: { tier: 2, facility: "protected" },
    lane: { tier: 2, facility: "lane" },
    none: { tier: 2, facility: "none" },
    untagged: { tier: 3 },
  };
  const before = Object.fromEntries(Object.entries(ways).map(([k, p]) => [k, drawing(p)]));
  assert.ok("facility-protected" in before.protected && "stress-2" in before.protected);
  for (const facility of ["path", "protected", "lane", "none"]) {
    showAllOnMap();
    setFacilityShown(facility, false);
    for (const [k, p] of Object.entries(ways)) {
      const fadedNow = k === facility || (facility === "none" && k === "untagged");
      assertFadedAs(drawing(p), before[k], fadedNow, `${k} with ${facility} faded`);
    }
  }
});

test("only the protected lanes (show only Protected): their rails and lines at full strength, the other ways faded; Show all of the group undoes it", () => {
  const protectedLane = { tier: 2, facility: "protected" };
  const others = { path: { tier: 1, trail: true, facility: "path", unpaved: false }, lane: { tier: 2, facility: "lane" }, street: { tier: 1, facility: "none" } };
  const protected0 = drawing(protectedLane);
  const others0 = Object.fromEntries(Object.entries(others).map(([k, p]) => [k, drawing(p)]));
  showOnly("facilities", "protected");
  assert.deepEqual(drawing(protectedLane), protected0);
  assert.ok(Object.keys(protected0).some((id) => id.startsWith("facility-protected")), "the rails draw");
  for (const [k, p] of Object.entries(others)) assertFaded(drawing(p), others0[k], k);
  setShown("facilities", [], true);
  showOnly("facilities", "protected");
  assert.deepEqual(mapLevelFilter().facilities, [], "again: the group whole");
  for (const [k, p] of Object.entries(others)) assert.deepEqual(drawing(p), others0[k], k);
});

test("a road faded by any group draws faded once, not twice", () => {
  const lane = { tier: 2, facility: "lane", unpaved: true };
  const lane0 = drawing(lane);
  setLevelShown(2, false);
  setFacilityShown("lane", false);
  setShown("surfaces", "gravel", false);
  assertFaded(drawing(lane), lane0, "LTS 2, Painted and Gravel");
});

test("Show all brings every layer back exactly; nothing faded leaves the overlay's style exactly as it was", () => {
  const layers = stressOverlayLayers("stress", WHEN) as Layer[];
  const before = JSON.stringify(layers);
  const filters = filtersNow();
  assert.ok(!before.includes(`["*",${FADED_OPACITY}`), "no fade in it");
  // The mountain-bike lines set no opacity of their own, as before the key.
  for (const layer of layers.filter((l) => l.id.startsWith("mtb-"))) assert.equal(layer.paint?.["line-opacity"], undefined, layer.id);
  for (const layer of layers) assert.equal(fadeOverlayLayer(layer), layer, `${layer.id}: the same layer`);
  setLevelShown(3, false);
  setFacilityShown("lane", false);
  setMtbLevelShown(2, false);
  assert.notEqual(JSON.stringify(stressOverlayLayers("stress", WHEN)), before);
  assert.equal(filtersNow(), filters);
  showAllOnMap();
  assert.equal(JSON.stringify(stressOverlayLayers("stress", WHEN)), before);
});

/** The overlay as a whole style, for MapLibre's own validator: a vector source for the tiles' layers, GeoJSON for the rest (the Mass Ride hazards). */
function overlayStyle() {
  const layers = stressOverlayLayers("stress", WHEN) as Array<Layer & { source: string; "source-layer"?: string }>;
  const tiled = new Set(layers.filter((l) => l["source-layer"]).map((l) => l.source));
  const vector = { type: "vector", tiles: ["https://example.invalid/{z}/{x}/{y}.pbf"] };
  const geojson = { type: "geojson", data: { type: "FeatureCollection", features: [] } };
  const sources = Object.fromEntries([...new Set(layers.map((l) => l.source))].map((id) => [id, tiled.has(id) ? vector : geojson]));
  return { version: 8, glyphs: "https://example.invalid/{fontstack}/{range}.pbf", sources, layers };
}

test("the faded overlay is a valid MapLibre style: each zoom curve stays outermost, in every ride type and with any row faded", () => {
  const states: Array<[string, () => void]> = [
    ["nothing faded", () => {}],
    ["LTS 1", () => setLevelShown(1, false)],
    ["LTS 3", () => setLevelShown(3, false)],
    ["Avoid", () => setLevelShown(5, false)],
    ["only LTS 2", () => showOnly("levels", 2)],
    ["LTS 2.5", () => setLevelShown(2.5, false)],
    ["LTS 2 and 2.5", () => setShown("levels", [2, 2.5], false)],
    ["gravel and dirt", () => setShown("surfaces", ["gravel", "dirt"], false)],
    ["every surface", () => setShown("surfaces", ["paved", "gravel", "dirt", "unknown"], false)],
    ["no facility", () => setFacilityShown("none", false)],
    ["every facility", () => setShown("facilities", ["path", "protected", "lane", "none"], false)],
    ["only Protected", () => showOnly("facilities", "protected")],
    ["painted lanes", () => setFacilityShown("lane", false)],
    ["trail difficulties", () => {
      setMtbLevelShown(MTB_UNRATED_KEY, false);
      setMtbLevelShown(3, false);
    }],
    ["everything", () => {
      showOnly("facilities", "protected");
      setFacilityShown("protected", false);
      showOnly("mtb", 1);
    }],
  ];
  try {
    for (const routable of [null, 3]) {
      setRoutableMtb(routable);
      for (const [name, fade] of states) {
        showAllOnMap();
        fade();
        const errors = spec.validateStyleMin(overlayStyle() as never).map((e: { message: string }) => e.message);
        assert.deepEqual(errors, [], `${name}, Mountain Bike ${routable}`);
      }
    }
  } finally {
    setRoutableMtb(null);
  }
});

// ---- the mountain-bike trails' keys (the owner, 2026-12-15: "Do this for MTB trails. For instance, some people might
// want to filter out the trails they wouldn't ride on as too difficult") ----

/** A key's own Show all (the screens share one page, and each key has its own). */
const showAllIn = (root: HTMLElement) => [...root.querySelectorAll("button")].find((b) => b.textContent?.startsWith("Show all")) as HTMLElement;

const MTB_ROWS = ["Unrated", "Level 1 (green)", "Level 2 (blue)", "Level 3 (black)", "Level 4 (red)"];
/** Which of Layers' mountain-bike difficulties show as pressed (shown on the map). */
const mtbShown = (screen: { button(name: string): HTMLElement }) => MTB_ROWS.filter((name) => pressed(screen.button(name)) === "true");

/** Render with the mountain-bike layer on, as a rider who turned it on in Layers. */
async function withMtbLayer<T>(body: () => Promise<T>): Promise<T> {
  setMtbTrails(true, { remember: false });
  try {
    return await body();
  } finally {
    setMtbTrails(false, { remember: false });
  }
}

test("the map's mountain-bike corner key stays a passive key: nothing to press, and its hint is about the trails", () =>
  withMtbLayer(async () => {
    const key = await render(<MtbMapKey drawn />);
    const layers = await render(<MtbTrailLegend />);
    assert.equal(key.container.querySelectorAll("button").length, 0, "no toggles in the corner key");
    assert.equal(MTB_MAP_KEY_HINT, "Tap a trail for details");
    assert.ok(key.text().includes(MTB_MAP_KEY_HINT));
    // A difficulty faded from Layers: the corner key still names every look, and still has nothing to press.
    await click(layers.button("Level 4 (red)"));
    assert.deepEqual(mapLevelFilter().mtb, [4]);
    assert.equal(key.container.querySelectorAll("li").length, MTB_ROWS.length + 1, "and the ATV trails' yellow edge");
    assert.equal(key.container.querySelectorAll(".legend-faded").length, 0);
    assert.equal(key.container.querySelectorAll("button").length, 0);
  }));

test("the mountain-bike keys show each trail's sign, not dashes, and name the sign in words (v0.45.0; the owner, 2026-12-20)", () =>
  withMtbLayer(async () => {
    const layers = await render(<MtbTrailLegend />);
    const key = await render(<MtbMapKey drawn />);
    // Layers says the sign in words, so the shape is never only a picture.
    for (const [name, sign] of [["Level 1 (green)", "circle sign"], ["Level 2 (blue)", "square sign"], ["Level 3 (black)", "diamond sign"], ["Level 4 (red)", "double diamond sign"], ["Unrated", "ring"]]) {
      const row = layers.button(name).closest("li")!.textContent!;
      assert.ok(row.includes(sign), `${name}: ${row}`);
    }
    // Each row's swatch and the corner key's draw the sign on a solid line, in the order of the rows.
    for (const screen of [layers, key]) {
      const signs = [...screen.container.querySelectorAll("svg .mtb-sign")].map((g) => g.getAttribute("class")!.replace("mtb-sign mtb-sign-", ""));
      assert.deepEqual(signs, ["ring", "circle", "square", "diamond", "double-diamond", "ring"]);
      // The last is a trail shared with ATVs: its edge and its sign's outline yellow, said in words; no other row's.
      const rows = [...screen.container.querySelectorAll("li")];
      assert.deepEqual(rows.map((row) => row.querySelectorAll('[stroke="#ffd60a"]').length), [0, 0, 0, 0, 0, 2]);
      assert.equal(rows.at(-1)!.textContent, "Shared with ATVs");
      assert.equal(screen.container.querySelectorAll("svg [stroke-dasharray]").length, 0, "no dashes");
      assert.ok(!/dash/i.test(screen.text()), screen.text());
    }
  }));

test("Layers' mountain-bike legend: each difficulty is a toggle; a tap fades it, Show all brings it back, and the stress key is left alone", () =>
  withMtbLayer(async () => {
    const screen = await render(<MtbTrailLegend />);
    const go = await render(<GoMapKey stations={false} stationColours={[]} />);
    // In its own box under its heading, as Plan's groups are (the owner, 2026-12-16).
    const box = screen.get("group", "Mountain-bike difficulty");
    assert.ok(box.classList.contains("legend-group"));
    assert.equal(screen.get("heading", "Mountain-bike difficulty").closest("[role=group]"), box);
    assert.equal(box.querySelectorAll(".legend-toggle").length, MTB_ROWS.length, "every row in the box");
    assert.ok(box.textContent?.includes(GO_KEY_HINT), "its hint in the box");
    assert.deepEqual(mtbShown(screen), MTB_ROWS);
    assert.equal(screen.container.querySelectorAll(".legend-filter").length, 1, "one hint line");
    assert.ok(screen.text().includes(GO_KEY_HINT), "Go's one translated hint line");
    assert.equal(showAllCount(screen.container), 0);

    await click(screen.button("Level 4 (red)"));
    assert.deepEqual(mtbShown(screen), MTB_ROWS.slice(0, 4));
    assert.ok(screen.button("Level 4 (red)").closest("li")?.classList.contains("legend-faded"), "the row looks faded");
    assert.ok(screen.button("Level 4 (red)").closest("li")?.textContent?.includes("S4 or above"), "the long words stay beside the button");
    assert.deepEqual(mapLevelFilter(), { levels: [], surfaces: [], facilities: [], mtb: [4] });
    await click(screen.button("Level 3 (black)"));
    assert.deepEqual(mapLevelFilter().mtb, [3, 4]);
    assert.equal(showAllCount(go.container), 0, "the stress key's Show all is for its own levels");
    assert.deepEqual(goShown(go), GO_LEVELS, "no stress level faded");

    assert.equal(screen.button("Show all Mountain-bike difficulty").closest("[role=group]"), box, "Show all inside the box");
    await click(showAllIn(screen.container));
    assert.deepEqual(mtbShown(screen), MTB_ROWS);
    assert.equal(showAllCount(screen.container), 0);
    assert.equal(document.activeElement, screen.button("Unrated"), "the focus goes to the key's first row");
  }));

test("a stress key's Show all leaves the faded trail difficulties faded, and the trails' Show all the stress levels", () =>
  withMtbLayer(async () => {
    const mtb = await render(<MtbTrailLegend />);
    const go = await render(<GoMapKey stations={false} stationColours={[]} />);
    await click(mtb.button("Level 3 (black)"));
    await click(go.button("Best avoided"));
    await click(showAllIn(go.container));
    assert.deepEqual(mapLevelFilter(), { levels: [], surfaces: [], facilities: [], mtb: [3] });
    await click(go.button("Best avoided"));
    await click(showAllIn(mtb.container));
    assert.deepEqual(mapLevelFilter(), { levels: [5], surfaces: [], facilities: [], mtb: [] });
  }));

test("show only one difficulty: Ctrl-click, a held finger or Shift+Enter; again, every difficulty shows", () =>
  withMtbLayer(async () => {
    const screen = await render(<MtbTrailLegend />);
    await clickWith(screen.button("Level 1 (green)"), { ctrlKey: true });
    assert.deepEqual(mtbShown(screen), ["Level 1 (green)"]);
    assert.deepEqual(mapLevelFilter().mtb, [0, 2, 3, 4], "the unrated trails faded too");
    await clickWith(screen.button("Level 1 (green)"), { metaKey: true });
    assert.deepEqual(mtbShown(screen), MTB_ROWS);

    await act(async () => {
      screen.button("Level 2 (blue)").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", shiftKey: true, bubbles: true, cancelable: true }));
    });
    assert.deepEqual(mtbShown(screen), ["Level 2 (blue)"]);
    showAllOnMap();

    mock.timers.enable({ apis: ["setTimeout"] });
    try {
      await touch(screen.button("Unrated"), HOLD_MS);
      assert.deepEqual(mtbShown(screen), ["Unrated"], "held: only it, and the click after it did not fade it");
      await touch(screen.button("Unrated"), HOLD_MS);
      assert.deepEqual(mtbShown(screen), MTB_ROWS, "held again: all back");
    } finally {
      mock.timers.reset();
    }
  }));

test("Layers' mountain-bike toggles are described by the keyboard words alone, not by the visible hint", () =>
  withMtbLayer(async () => {
    const layers = await render(<MtbTrailLegend />);
    const red = layers.button("Level 4 (red)");
    assert.deepEqual(
      (red.getAttribute("aria-describedby") ?? "").split(" ").map((id) => document.getElementById(id)?.textContent),
      ["Shift+Enter shows only this one"],
    );
    assert.ok(layers.text().includes(GO_KEY_HINT), "the hint is still on the page, as plain text");
  }));

test("a faded difficulty's trails draw faded in every layer: line, white edge, sign, name, the zoomed-out line, and the routable lines in Mountain Bike", () => {
  const black = { mtb: true, mtb_level: 3, tier: 1, facility: "none", unpaved: true, name: "Rocky Ridge" };
  const blue = { mtb: true, mtb_level: 2, tier: 1, facility: "none", unpaved: true, name: "Easy Loop" };
  const unrated = { mtb: true, tier: 1, facility: "none", unpaved: true, name: "Old Spur" };
  const road = { tier: 2, facility: "lane" };
  // Every ride type but Mountain Bike (the not-for-routes look), and Mountain Bike at levels 2 and 4 (its trails up to
  // the level drawn in the routable layers), close in and zoomed out (the overview line, z7-11).
  try {
    for (const routable of [null, 2, 4]) {
      setRoutableMtb(routable);
      for (const zoom of [10, 15]) {
        const where = `Mountain Bike ${routable}, z${zoom}`;
        const filters = filtersNow(routable);
        const [black0, blue0, unrated0, road0] = [black, blue, unrated, road].map((p) => drawing(p, zoom, routable));
        if (zoom === 15 || routable !== null) assert.ok(Object.keys(black0).length > 0, `level 3 draws at first (${where})`);
        if (zoom === 15) assert.ok(MTB_LABEL_LAYER_ID in black0, "its name too");
        if (zoom === 15 && routable === null) assert.ok(MTB_SIGN_LAYER_ID in black0, "and its signs");
        setMtbLevelShown(3, false);
        assertFaded(drawing(black, zoom, routable), black0, `level 3 (${where})`);
        assert.deepEqual(drawing(blue, zoom, routable), blue0, `level 2 as before (${where})`);
        assert.deepEqual(drawing(road, zoom, routable), road0, `a road as before (${where})`);
        setMtbLevelShown(MTB_UNRATED_KEY, false);
        assertFaded(drawing(unrated, zoom, routable), unrated0, `the unrated ones (${where})`);
        assert.equal(filtersNow(routable), filters, "nothing filtered out");
        showAllOnMap();
      }
    }
    // Mountain Bike at level 4: a level 3 trail draws in the routable layers, and fades there.
    setRoutableMtb(4);
    const routable0 = drawing(black, 15, 4);
    assert.ok(Object.keys(routable0).some((id) => id.startsWith("stress-")));
    setMtbLevelShown(3, false);
    assertFaded(drawing(black, 15, 4), routable0, "level 3 in the routable layers");
  } finally {
    setRoutableMtb(null);
  }
});

test("the major trails' names stay drawn, and fade with LTS 1 or the paths, which draw the named trails", () => {
  // The names' own tiles carry the name alone, no level (core/stress_tiles.py TRAIL_NAME_LAYER).
  const name = { trail_name: "Rock Creek Trail" };
  const names = () => drawing(name, 12)[TRAIL_LABEL_LAYER_ID];
  assert.equal(names(), 1, "drawn at full strength at first");
  setLevelShown(1, false);
  assert.equal(names(), FADED_OPACITY, "LTS 1 faded");
  showAllOnMap();
  showOnly("facilities", "protected");
  assert.equal(names(), FADED_OPACITY, "only Protected (the beta request)");
  showAllOnMap();
  assert.equal(names(), 1, "Show all: at full strength again");
  setLevelShown(3, false);
  setLevelShown(1.5, false);
  setMtbLevelShown(4, false);
  assert.equal(names(), 1, "another level or a trail difficulty leaves them as they are");
});

test("showAllOnMap brings back every level, surface, bike facility and trail difficulty at once", () => {
  setLevelShown(2, false);
  setShown("surfaces", "dirt", false);
  setFacilityShown("protected", false);
  setMtbLevelShown(MTB_UNRATED_KEY, false);
  setMtbLevelShown(4, false);
  assert.deepEqual(mapLevelFilter(), { levels: [2], surfaces: ["dirt"], facilities: ["protected"], mtb: [0, 4] });
  showAllOnMap();
  assert.deepEqual(mapLevelFilter(), { levels: [], surfaces: [], facilities: [], mtb: [] });
});

test("the map follows the key in place: the opacities set again, back to as they were on Show all, and a planned route's line never touched", () => {
  const calls: Array<[string, string, unknown]> = [];
  const map = {
    getLayer: () => true,
    setFilter: () => assert.fail("a fade sets no filter"),
    setPaintProperty: (id: string, name: string, value: unknown) => calls.push([id, name, value]),
    setLayoutProperty: () => {},
  };
  const opacity = (id: string) => calls.filter(([i, name]) => i === id && name.endsWith("-opacity")).at(-1)?.[2];
  const layer = (id: string) => (stressOverlayLayers("stress", WHEN) as Layer[]).find((l) => l.id === id)!;
  const plain = { stress2: layer("stress-2").paint!["line-opacity"], signs: layer(MTB_SIGN_LAYER_ID).paint?.["icon-opacity"] };
  for (const level of [1, 2, 3, 4, 5]) setLevelShown(level, false);
  for (const level of [MTB_UNRATED_KEY, 1, 2, 3, 4]) setMtbLevelShown(level, false);
  setFacilityShown("protected", false);
  setStressFade(map as never, true);
  assert.deepEqual(opacity("stress-2"), layer("stress-2").paint!["line-opacity"]);
  assert.notDeepEqual(opacity("stress-2"), plain.stress2, "faded");
  assert.deepEqual(opacity(MTB_SIGN_LAYER_ID), layer(MTB_SIGN_LAYER_ID).paint!["icon-opacity"]);
  assert.ok(calls.some(([id, name]) => id === MTB_SIGN_LAYER_ID && name === "icon-opacity"), "a sign's icon, not a text");
  assert.ok(calls.some(([id, name]) => id === TRAIL_LABEL_LAYER_ID && name === "text-opacity"));
  assert.deepEqual(calls.map(([id]) => id).filter((id) => id.startsWith("route")), [], "never the route's layers");
  showAllOnMap();
  setStressFade(map as never, true);
  assert.deepEqual(opacity("stress-2"), plain.stress2, "back as it was");
  assert.equal(plain.signs, undefined);
  assert.equal(opacity(MTB_SIGN_LAYER_ID), undefined, "the signs back to MapLibre's default, as they were");
});

// ---- The key's fade with the route's and the ride's (release review of v0.42.0): one place composes the three. ----

/** A map that records each opacity set on it, with every overlay layer present. */
function recordingMap() {
  const set: Record<string, unknown> = {};
  const map = {
    getLayer: () => true,
    setFilter: () => {},
    setPaintProperty: (id: string, name: string, value: unknown) => {
      if (name.endsWith("-opacity")) set[id] = value;
    },
    setLayoutProperty: () => {},
  };
  return { map, set };
}
const ownOpacity = (id: string) => (stressOverlayLayers("stress", WHEN) as Layer[]).find((l) => l.id === id)!.paint?.["line-opacity"];

test("a key row tapped with a route showing keeps the route's fade on the other levels, and on the faded one", async () => {
  const { map, set } = recordingMap();
  // As MapView listens: each key change sets the overlay again under the route showing.
  const stop = subscribeMapLevelFilter(() => setStressFade(map as never, true, ROUTE_OVERLAY_FADE));
  try {
    const screen = await render(<StressLegend facilities={new Set(["path", "protected", "lane"])} zoom={15} shown />);
    await click(screen.button(/^LTS 2$/));
    assert.deepEqual(set["stress-1"], fadedOpacity(ownOpacity("stress-1"), ROUTE_OVERLAY_FADE), "LTS 1 keeps the route's fade, not full strength");
    assert.deepEqual(set["stress-2"], fadedOpacity(ownOpacity("stress-2"), ROUTE_OVERLAY_FADE), "LTS 2: the key's fade times the route's");
    assert.notDeepEqual(set["stress-2"], set["stress-1"]);
    await click(screen.button("Show all Stress level"));
    assert.deepEqual(set["stress-2"], fadedOpacity(ownOpacity("stress-2"), ROUTE_OVERLAY_FADE), "Show all: back to the route's fade only");
  } finally {
    stop();
  }
});

test("Show all at a ride's start keeps the ride's busy fade", () => {
  const { map, set } = recordingMap();
  setLevelShown(1, false);
  try {
    setRideFocus(map as never, true, null);
    // RideMode resets the key as the ride starts; MapView's listener sets the overlay again.
    showAllOnMap();
    setStressFade(map as never, true, 1);
    assert.deepEqual(set["stress-4"], fadedOpacity(ownOpacity("stress-4"), RIDE_BUSY_FADE), "LTS 4 stays faded for the ride");
    assert.deepEqual(set["stress-1"], ownOpacity("stress-1"), "a calm way at its own strength");
  } finally {
    setRideFocus(map as never, false, null);
  }
});

test("the key draws a path and a protected lane as the map does: one solid line zoomed out, edges from z13.5, always edges with the accessibility switch (2026-12-27)", async () => {
  const strokes = async (zoom: number) => {
    const page = await render(<StressLegend facilities={new Set(["path", "protected"])} zoom={zoom} shown />);
    try {
      return ["Path", "Protected"].map((name) => {
        const row = [...page.container.querySelectorAll(".legend-facilities .legend-toggle")].find((b) => b.textContent === name)!;
        return [...row.querySelectorAll("line")].map((l) => l.getAttribute("stroke-dasharray"));
      });
    } finally {
      await page.unmount();
    }
  };
  assert.deepEqual(await strokes(12), [[null], [null]]);
  assert.deepEqual((await strokes(13.5)).map((lines) => lines.length), [2, 2]);
  setAccessibility(true, { remember: false });
  try {
    assert.deepEqual((await strokes(12)).map((lines) => lines.length), [2, 2]);
  } finally {
    setAccessibility(false, { remember: false });
  }
});
