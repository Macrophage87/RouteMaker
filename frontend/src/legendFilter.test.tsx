// The map key as a filter (beta feedback, 2026-12-15: "could you add a toggle (or slider) for the LTS levels? ... I
// want to toggle to see all the protected routes as a map trace without seeing anything else highlighted";
// stressStyle.js mapLevelFilter). Rendered and looked at as the rider sees it (testSupport/render.ts), and the map's
// filters checked by what they draw. Layers' mountain-bike legend too, and the map's passive corner key (at the end).
import { afterEach, mock, test } from "node:test";
import assert from "node:assert/strict";
import * as spec from "@maplibre/maplibre-gl-style-spec";
import { act } from "react";
import { click, press, render } from "./testSupport/render.ts";
import { GO_KEY_HINT, GoMapKey, HOLD_MS, MTB_MAP_KEY_HINT, MtbMapKey, MtbTrailLegend, StressLegend } from "./lib/stressLegend.ts";
import { setStressWhen } from "./lib/mapGlue.ts";
import {
  MTB_LABEL_LAYER_ID,
  MTB_UNRATED_KEY,
  TRAIL_LABEL_LAYER_ID,
  mapLevelFilter,
  setFacilityShown,
  setLevelShown,
  setMtbLevelShown,
  setMtbTrails,
  showAllOnMap,
  stressFilters,
  stressOverlayLayers,
} from "./stressStyle.js";

afterEach(() => showAllOnMap());

const screenButtons = (root: HTMLElement, name: string) => [...root.querySelectorAll("button")].filter((b) => b.textContent === name).length;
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

test("Go's key: each level is a toggle, pressed while it shows; a tap hides it, and Show all brings it back", async () => {
  const screen = await render(<GoMapKey stations={false} stationColours={[]} />);
  const calm = screen.button("Calm: comfortable for everyone");
  const busy = screen.button("Busy, fast traffic");
  assert.equal(pressed(calm), "true");
  assert.ok(screen.text().includes("Tap to hide or show; hold to show only that one"), "one line of hint");
  assert.equal(screen.all("button", "Show all").length, 0, "no Show all while every level shows");

  await click(busy);
  assert.equal(pressed(screen.button("Busy, fast traffic")), "false");
  assert.equal(pressed(screen.button("Calm: comfortable for everyone")), "true", "the other levels stay");
  assert.ok(screen.button("Busy, fast traffic").closest("li")?.classList.contains("legend-hidden"), "the row looks hidden");
  assert.deepEqual(mapLevelFilter().levels, [4]);

  await click(screen.button("Show all"));
  assert.equal(pressed(screen.button("Busy, fast traffic")), "true");
  assert.equal(screen.all("button", "Show all").length, 0, "Show all goes once everything shows");
  assert.deepEqual(mapLevelFilter().levels, []);
  assert.equal(document.activeElement, screen.button("Calm: comfortable for everyone"), "the focus goes to the key, not lost");
});

test("Go's key with the stress layer off has no toggles and no hint", async () => {
  const screen = await render(<GoMapKey levels={false} stations stationColours={["#e51636"]} />);
  assert.equal(screen.all("button").length, 0);
  assert.doesNotMatch(screen.text(), /Tap to hide/);
});

test("Plan's legend: a level's row hides it and its half step; Avoid and the bike facilities toggle too", async () => {
  const screen = await render(<StressLegend facilities={new Set(["path", "protected", "lane"])} zoom={15} shown />);
  const lts2 = screen.button(/^LTS 2$/);
  assert.equal(pressed(lts2), "true");
  assert.equal(screen.all("button", /^LTS 2\.5/).length, 0, "the half step is no toggle of its own");
  await click(lts2);
  assert.equal(pressed(screen.button(/^LTS 2$/)), "false");
  const half = [...screen.container.querySelectorAll("li.half-step-row")].find((li) => li.textContent?.startsWith("LTS 2.5"));
  assert.ok(half?.classList.contains("legend-hidden"), "LTS 2.5 follows LTS 2");
  await click(screen.button("Avoid"));
  await click(screen.button("Protected"));
  assert.deepEqual(mapLevelFilter(), { levels: [2, 5], facilities: ["protected"], mtb: [] });
  assert.equal(pressed(screen.button("Protected")), "false");
  await click(screen.button("Show all"));
  assert.deepEqual(mapLevelFilter(), { levels: [], facilities: [], mtb: [] });
});

test("Go and Plan share the state: a level hidden in one shows as hidden in the other", async () => {
  const go = await render(<GoMapKey stations={false} stationColours={[]} />);
  const plan = await render(<StressLegend facilities={new Set()} zoom={15} shown />);
  await click(go.button("For experienced riders"));
  assert.equal(pressed(plan.button(/^LTS 3$/)), "false");
  assert.equal(screenButtons(plan.container, "Show all"), 1, "Plan offers Show all too");
  assert.equal(screenButtons(go.container, "Show all"), 1);
});

test("show only this: Ctrl-click (or Cmd-click) on a level shows that level alone; again, everything shows", async () => {
  const screen = await render(<GoMapKey stations={false} stationColours={[]} />);
  await clickWith(screen.button("For experienced riders"), { ctrlKey: true });
  assert.deepEqual(goShown(screen), ["For experienced riders"]);
  assert.deepEqual(mapLevelFilter().levels, [1, 2, 4, 5]);
  await clickWith(screen.button("For experienced riders"), { metaKey: true });
  assert.deepEqual(goShown(screen), GO_LEVELS, "again on the only one shown: all back");
  assert.equal(screen.all("button", "Show all").length, 0);
  // From a key with some hidden: only that one shows, whatever was hidden before.
  await click(screen.button("Calm: comfortable for everyone"));
  await clickWith(screen.button("Busy, fast traffic"), { ctrlKey: true });
  assert.deepEqual(goShown(screen), ["Busy, fast traffic"]);
});

test("show only this on touch: a held level shows alone, and the click that ends the hold does not toggle it", async () => {
  mock.timers.enable({ apis: ["setTimeout"] });
  try {
    const screen = await render(<GoMapKey stations={false} stationColours={[]} />);
    await touch(screen.button("Fine for most adults"), HOLD_MS);
    assert.deepEqual(goShown(screen), ["Fine for most adults"], "held: only it, and the click after it did not hide it");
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
  assert.ok(screen.text().includes("Tap to hide or show; hold to show only that one"));
  await act(async () => {
    calm.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", shiftKey: true, bubbles: true, cancelable: true }));
  });
  assert.deepEqual(goShown(screen), ["Calm: comfortable for everyone"]);
  await press(calm, "Enter");
  assert.deepEqual(goShown(screen), ["Calm: comfortable for everyone"], "a plain Enter is the button's own click, no show-only");
});

test("Plan: only Protected hides every level and the other facilities; only a level keeps the facilities as they are", async () => {
  const screen = await render(<StressLegend facilities={new Set(["path", "protected", "lane"])} zoom={15} shown />);
  assert.ok(screen.text().includes("hold it or Ctrl-click it to show only that one"));
  await clickWith(screen.button("Protected"), { ctrlKey: true });
  assert.deepEqual(mapLevelFilter(), { levels: [1, 2, 3, 4, 5], facilities: ["lane", "path"], mtb: [] });
  assert.equal(pressed(screen.button("Protected")), "true");
  assert.equal(pressed(screen.button(/^LTS 1$/)), "false");
  await clickWith(screen.button("Protected"), { ctrlKey: true });
  assert.deepEqual(mapLevelFilter(), { levels: [], facilities: [], mtb: [] }, "again: all back");

  await click(screen.button("Painted"));
  await clickWith(screen.button(/^LTS 2$/), { ctrlKey: true });
  assert.deepEqual(mapLevelFilter(), { levels: [1, 3, 4, 5], facilities: ["lane"], mtb: [] }, "the facility rails as they were");
});

function drawsWith(filter: unknown, properties: Record<string, unknown>, zoom = 15): boolean {
  const compiled = spec.featureFilter(filter as never, "filter").filter;
  return compiled({ zoom } as never, { type: 2, properties, geometry: [] } as never);
}

/** The ids of the overlay layers that would draw a feature at street zoom. */
function drawnBy(properties: Record<string, unknown>): string[] {
  const filters = stressFilters("weekday_offpeak", false, false, false) as Record<string, unknown>;
  return (stressOverlayLayers("stress") as Array<{ id: string }>)
    .filter((layer) => filters[layer.id] !== undefined && drawsWith(filters[layer.id], properties))
    .map((layer) => layer.id);
}

test("a hidden level draws nothing on the map, its half step, casing and surface marks too; the rest draw as before", () => {
  const halfTwo = { tier: 2, half: true, facility: "none", unpaved: false };
  const unpavedTwo = { tier: 2, facility: "none", unpaved: true };
  const three = { tier: 3, facility: "none" };
  assert.ok(drawnBy(halfTwo).includes("stress-half-2"));
  const before = drawnBy(three);
  setLevelShown(2, false);
  assert.deepEqual(drawnBy(halfTwo), []);
  assert.deepEqual(drawnBy(unpavedTwo), []);
  assert.deepEqual(drawnBy(three), before);
  setLevelShown(2, true);
  assert.ok(drawnBy(halfTwo).includes("stress-half-2"));
});

test("only the protected lanes: every level hidden, the protected rails still draw and nothing else does", () => {
  for (const level of [1, 2, 3, 4, 5]) setLevelShown(level, false);
  setFacilityShown("path", false);
  setFacilityShown("lane", false);
  const protectedLane = drawnBy({ tier: 2, facility: "protected" });
  assert.ok(protectedLane.length > 0 && protectedLane.every((id) => id.includes("protected")), protectedLane.join());
  assert.deepEqual(drawnBy({ tier: 1, trail: true, facility: "path", unpaved: false }), []);
  assert.deepEqual(drawnBy({ tier: 2, facility: "lane" }), []);
  assert.deepEqual(drawnBy({ tier: 1, facility: "none" }), []);
});

test("nothing hidden leaves the map's filters exactly as they were", () => {
  const before = JSON.stringify(stressFilters("weekday_offpeak", false, false, false));
  setLevelShown(3, false);
  assert.notEqual(JSON.stringify(stressFilters("weekday_offpeak", false, false, false)), before);
  showAllOnMap();
  assert.equal(JSON.stringify(stressFilters("weekday_offpeak", false, false, false)), before);
});

// ---- the mountain-bike trails' keys (the owner, 2026-12-15: "Do this for MTB trails. For instance, some people might
// want to filter out the trails they wouldn't ride on as too difficult") ----

/** A key's own Show all (the screens share one page, and each key has its own). */
const showAllIn = (root: HTMLElement) => [...root.querySelectorAll("button")].find((b) => b.textContent === "Show all") as HTMLElement;

const MTB_ROWS = ["Mountain-bike trail", "Level 1 (green)", "Level 2 (blue)", "Level 3 (black)", "Level 4 (red)"];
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
    // A difficulty hidden from Layers: the corner key still names every look, and still has nothing to press.
    await click(layers.button("Level 4 (red)"));
    assert.deepEqual(mapLevelFilter().mtb, [4]);
    assert.equal(key.container.querySelectorAll("li").length, MTB_ROWS.length);
    assert.equal(key.container.querySelectorAll(".legend-hidden").length, 0);
    assert.equal(key.container.querySelectorAll("button").length, 0);
  }));

test("Layers' mountain-bike legend: each difficulty is a toggle; a tap hides it, Show all brings it back, and the stress key is left alone", () =>
  withMtbLayer(async () => {
    const screen = await render(<MtbTrailLegend />);
    const go = await render(<GoMapKey stations={false} stationColours={[]} />);
    assert.deepEqual(mtbShown(screen), MTB_ROWS);
    assert.equal(screen.container.querySelectorAll(".legend-filter").length, 1, "one hint line");
    assert.ok(screen.text().includes(GO_KEY_HINT), "Go's one translated hint line");
    assert.equal(screenButtons(screen.container, "Show all"), 0);

    await click(screen.button("Level 4 (red)"));
    assert.deepEqual(mtbShown(screen), MTB_ROWS.slice(0, 4));
    assert.ok(screen.button("Level 4 (red)").closest("li")?.classList.contains("legend-hidden"), "the row looks hidden");
    assert.ok(screen.button("Level 4 (red)").closest("li")?.textContent?.includes("S4 or above"), "the long words stay beside the button");
    assert.deepEqual(mapLevelFilter(), { levels: [], facilities: [], mtb: [4] });
    await click(screen.button("Level 3 (black)"));
    assert.deepEqual(mapLevelFilter().mtb, [3, 4]);
    assert.equal(screenButtons(go.container, "Show all"), 0, "the stress key's Show all is for its own levels");
    assert.deepEqual(goShown(go), GO_LEVELS, "no stress level hidden");

    await click(showAllIn(screen.container));
    assert.deepEqual(mtbShown(screen), MTB_ROWS);
    assert.equal(screenButtons(screen.container, "Show all"), 0);
    assert.equal(document.activeElement, screen.button("Mountain-bike trail"), "the focus goes to the key's first row");
  }));

test("a stress key's Show all leaves the hidden trail difficulties hidden, and the trails' Show all the stress levels", () =>
  withMtbLayer(async () => {
    const mtb = await render(<MtbTrailLegend />);
    const go = await render(<GoMapKey stations={false} stationColours={[]} />);
    await click(mtb.button("Level 3 (black)"));
    await click(go.button("Best avoided"));
    await click(showAllIn(go.container));
    assert.deepEqual(mapLevelFilter(), { levels: [], facilities: [], mtb: [3] });
    await click(go.button("Best avoided"));
    await click(showAllIn(mtb.container));
    assert.deepEqual(mapLevelFilter(), { levels: [5], facilities: [], mtb: [] });
  }));

test("show only one difficulty: Ctrl-click, a held finger or Shift+Enter; again, every difficulty shows", () =>
  withMtbLayer(async () => {
    const screen = await render(<MtbTrailLegend />);
    await clickWith(screen.button("Level 1 (green)"), { ctrlKey: true });
    assert.deepEqual(mtbShown(screen), ["Level 1 (green)"]);
    assert.deepEqual(mapLevelFilter().mtb, [0, 2, 3, 4], "the unrated trails hidden too");
    await clickWith(screen.button("Level 1 (green)"), { metaKey: true });
    assert.deepEqual(mtbShown(screen), MTB_ROWS);

    await act(async () => {
      screen.button("Level 2 (blue)").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", shiftKey: true, bubbles: true, cancelable: true }));
    });
    assert.deepEqual(mtbShown(screen), ["Level 2 (blue)"]);
    showAllOnMap();

    mock.timers.enable({ apis: ["setTimeout"] });
    try {
      await touch(screen.button("Mountain-bike trail"), HOLD_MS);
      assert.deepEqual(mtbShown(screen), ["Mountain-bike trail"], "held: only it, and the click after it did not hide it");
      await touch(screen.button("Mountain-bike trail"), HOLD_MS);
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

/** Every filter the overlay sets (stressFilters: the stress layers, the mountain-bike layers, their names) that would draw a feature. */
function everyLayerDrawing(properties: Record<string, unknown>, zoom: number, routable: number | null): string[] {
  const filters = stressFilters("weekday_offpeak", false, false, routable ?? false) as Record<string, unknown>;
  return Object.entries(filters)
    .filter(([, filter]) => drawsWith(filter, properties, zoom))
    .map(([id]) => id);
}

test("a hidden difficulty's trails draw in no layer: their line, white edge, ticks and name, the zoomed-out line, and the routable lines in Mountain Bike", () => {
  const black = { mtb: true, mtb_level: 3, tier: 1, facility: "none", unpaved: true, name: "Rocky Ridge" };
  const blue = { mtb: true, mtb_level: 2, tier: 1, facility: "none", unpaved: true, name: "Easy Loop" };
  const unrated = { mtb: true, tier: 1, facility: "none", unpaved: true, name: "Old Spur" };
  // Every ride type but Mountain Bike (the not-for-routes look), and Mountain Bike at levels 2 and 4 (its trails up to
  // the level drawn in the routable layers), close in and zoomed out (the overview line, z7-11).
  for (const routable of [null, 2, 4]) {
    for (const zoom of [10, 15]) {
      const before = everyLayerDrawing(blue, zoom, routable);
      const drawsBlack = everyLayerDrawing(black, zoom, routable);
      if (zoom === 15 || routable !== null) assert.ok(drawsBlack.length > 0, `level 3 draws at first (${routable}, z${zoom})`);
      if (zoom === 15) assert.ok(drawsBlack.includes(MTB_LABEL_LAYER_ID), "its name too");
      setMtbLevelShown(3, false);
      assert.deepEqual(everyLayerDrawing(black, zoom, routable), [], `hidden: nothing draws level 3 (${routable}, z${zoom})`);
      assert.deepEqual(everyLayerDrawing(blue, zoom, routable), before, "level 2 draws as before");
      setMtbLevelShown(MTB_UNRATED_KEY, false);
      assert.deepEqual(everyLayerDrawing(unrated, zoom, routable), [], "the unrated ones hide too");
      showAllOnMap();
    }
  }
  // Mountain Bike at level 4: a level 3 trail draws in the routable layers; hidden, it draws in none of them.
  assert.ok(everyLayerDrawing(black, 15, 4).some((id) => id.startsWith("stress-")));
});

test("a hidden difficulty leaves a road's filters as they were, and nothing hidden leaves every filter exactly as it was", () => {
  const road = { tier: 2, facility: "lane" };
  for (const routable of [null, 2]) {
    const before = JSON.stringify(stressFilters("weekday_offpeak", false, false, routable ?? false));
    const drawsRoad = everyLayerDrawing(road, 15, routable);
    setMtbLevelShown(4, false);
    assert.deepEqual(everyLayerDrawing(road, 15, routable), drawsRoad);
    showAllOnMap();
    assert.equal(JSON.stringify(stressFilters("weekday_offpeak", false, false, routable ?? false)), before);
  }
});

test("the major trails' names: they stay while the trail still draws (LTS 1 or its path rails), and go once neither does", () => {
  // The names' own tiles carry the name alone, no level (core/stress_tiles.py TRAIL_NAME_LAYER).
  const name = { trail_name: "Rock Creek Trail" };
  const names = () => everyLayerDrawing(name, 12, null).includes(TRAIL_LABEL_LAYER_ID);
  const trail = { tier: 1, trail: true, facility: "path", unpaved: false };
  assert.ok(names(), "drawn at first");
  setLevelShown(1, false);
  assert.ok(everyLayerDrawing(trail, 12, null).length > 0, "LTS 1 hidden: the trail still draws as its path rails");
  assert.ok(names(), "so its name stays");
  setLevelShown(1, true);
  setFacilityShown("path", false);
  assert.ok(names(), "the path rails hidden alone: LTS 1 still draws it, and names it");
  setLevelShown(1, false);
  assert.deepEqual(everyLayerDrawing(trail, 12, null), [], "both hidden: the trail draws in no layer");
  assert.ok(!names(), "and its name goes with it");
  showAllOnMap();
  // Only Protected (the beta request): every level and the path rails hidden, so no trail name.
  for (const level of [1, 2, 3, 4, 5]) setLevelShown(level, false);
  setFacilityShown("path", false);
  setFacilityShown("lane", false);
  assert.ok(!names());
  showAllOnMap();
  assert.ok(names(), "Show all: named again");
  // A hidden trail difficulty or another level leaves them as they are.
  setLevelShown(3, false);
  setMtbLevelShown(4, false);
  assert.ok(names());
});

test("showAllOnMap brings back every level, bike facility and trail difficulty at once", () => {
  setLevelShown(2, false);
  setFacilityShown("protected", false);
  setMtbLevelShown(MTB_UNRATED_KEY, false);
  setMtbLevelShown(4, false);
  assert.deepEqual(mapLevelFilter(), { levels: [2], facilities: ["protected"], mtb: [0, 4] });
  showAllOnMap();
  assert.deepEqual(mapLevelFilter(), { levels: [], facilities: [], mtb: [] });
});

test("a planned route's line is never filtered: the key's filters touch only the overlay's layers, never the route's", () => {
  for (const level of [1, 2, 3, 4, 5]) setLevelShown(level, false);
  for (const level of [MTB_UNRATED_KEY, 1, 2, 3, 4]) setMtbLevelShown(level, false);
  setFacilityShown("protected", false);
  const set: string[] = [];
  const map = { getLayer: () => true, setFilter: (id: string) => set.push(id), setPaintProperty: () => {}, setLayoutProperty: () => {} };
  setStressWhen(map as never, "weekday_offpeak");
  assert.ok(set.length > 0);
  assert.deepEqual(set.filter((id) => id.startsWith("route")), []);
});
