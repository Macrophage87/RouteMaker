// The ride rail's last-resort buttons, short of room (lib/railFit.ts useRailFitMoves): what is in the rail and in More
// stays put, whatever measures the rail again.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act, useRef } from "react";
import { render } from "./testSupport/render.ts";
import { railLeastPx, useRailFitMoves } from "./lib/railFit.ts";

/** The most of five buttons and two movable ones (Text, then Share live) that fit: `room` pills. */
function Rail({ seen }: { seen: number[] }) {
  const rail = useRef<HTMLDivElement>(null);
  const { moved } = useRailFitMoves(rail, false, 2);
  seen.push(moved);
  return (
    <div className="app">
      <div ref={rail}>
        {["Locate", "Detour", "Dock", "311", "More"].map((name) => <button key={name}>{name}</button>)}
        {moved < 1 && <button>Text</button>}
        {moved < 2 && <button>Share live</button>}
      </div>
    </div>
  );
}

test("measured twice before React draws, a full rail keeps its buttons where they are", async () => {
  const proto = window.HTMLElement.prototype;
  const was = { offsetHeight: Object.getOwnPropertyDescriptor(proto, "offsetHeight"), clientHeight: Object.getOwnPropertyDescriptor(window.Element.prototype, "clientHeight") };
  const realResize = globalThis.ResizeObserver;
  let measure = () => {};
  let room = railLeastPx(6);
  Object.defineProperty(proto, "offsetHeight", { configurable: true, get: () => 44 });
  Object.defineProperty(proto, "clientHeight", { configurable: true, get: () => room });
  globalThis.ResizeObserver = class {
    constructor(run: () => void) {
      measure = run;
    }
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
  try {
    const seen: number[] = [];
    const screen = await render(<Rail seen={seen} />);
    assert.deepEqual(screen.all("button").map((b) => b.textContent), ["Locate", "Detour", "Dock", "311", "More", "Share live"], "one moved: the rest fit");
    // The map grows and shrinks again in one go: two measurements before the next draw.
    for (const px of [railLeastPx(7), railLeastPx(6)]) {
      room = px;
      await act(async () => {
        measure();
        measure();
      });
    }
    const settled = seen.length;
    for (let i = 0; i < 3; i += 1) await act(async () => { measure(); measure(); });
    assert.deepEqual(screen.all("button").map((b) => b.textContent), ["Locate", "Detour", "Dock", "311", "More", "Share live"]);
    assert.ok(seen.slice(settled).every((moved) => moved === 1), `never moved again: ${seen.join(" ")}`);
    assert.ok(seen.every((moved) => moved <= 1), `never both: ${seen.join(" ")}`);
  } finally {
    globalThis.ResizeObserver = realResize;
    if (was.offsetHeight) Object.defineProperty(proto, "offsetHeight", was.offsetHeight);
    delete (proto as { clientHeight?: number }).clientHeight;
  }
});
