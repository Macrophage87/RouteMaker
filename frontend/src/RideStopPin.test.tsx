// A ride stop's pin on the ride's map (rideStopPin.ts), as the rider presses it: held, it opens the stop's card; a
// plain tap opens nothing; Enter or Space on the focused pin opens it.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act, useEffect, useRef } from "react";
import { press, render } from "./testSupport/render.ts";
import { rideStopPin } from "./rideStopPin.ts";
import { LONG_PRESS_MS } from "./lib/roadInfo.ts";

function Pin({ onOpen }: { onOpen: (pin: HTMLButtonElement) => void }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const pin = rideStopPin("3", "Stop 3, Botanic Garden. Open stop", onOpen);
    box.current?.append(pin);
    return () => pin.remove();
  }, [onOpen]);
  return <div ref={box} />;
}

async function pinned() {
  const opened: HTMLButtonElement[] = [];
  const screen = await render(<Pin onOpen={(pin) => opened.push(pin)} />);
  return { screen, opened, pin: screen.button("Stop 3, Botanic Garden. Open stop") };
}

const pointer = (type: string, x = 10, y = 10, pointerType = "touch") => new window.PointerEvent(type, { bubbles: true, isPrimary: true, pointerId: 1, button: 0, clientX: x, clientY: y, pointerType }) as unknown as Event;
const wait = (ms: number) => act(async () => void (await new Promise((resolve) => setTimeout(resolve, ms))));
/** A tap as a finger makes it: down, up, then the click it sends (detail 1). */
async function tap(pin: Element) {
  await act(async () => {
    pin.dispatchEvent(pointer("pointerdown"));
    pin.dispatchEvent(pointer("pointerup"));
    pin.dispatchEvent(new window.MouseEvent("click", { bubbles: true, detail: 1 }) as unknown as Event);
  });
}

test("a stop's pin held opens its card; the lift after it opens nothing more", async () => {
  const { opened, pin } = await pinned();
  assert.equal(pin.getAttribute("title"), "Press and hold, or double-tap and hold, for stop options", "the hint, read as its description");
  await act(async () => void pin.dispatchEvent(pointer("pointerdown")));
  await wait(LONG_PRESS_MS / 2);
  assert.equal(opened.length, 0, "not yet");
  await wait(LONG_PRESS_MS / 2 + 100);
  assert.deepEqual(opened, [pin], "opened once, from this pin");
  await act(async () => {
    pin.dispatchEvent(pointer("pointerup"));
    pin.dispatchEvent(new window.MouseEvent("click", { bubbles: true, detail: 1 }) as unknown as Event);
  });
  assert.equal(opened.length, 1);
});

test("a plain tap on a stop's pin opens nothing, and is not a tap on the map", async () => {
  const { screen, opened, pin } = await pinned();
  let mapClicks = 0;
  screen.container.addEventListener("click", () => (mapClicks += 1));
  await tap(pin);
  await wait(LONG_PRESS_MS + 100);
  assert.equal(opened.length, 0);
  assert.equal(mapClicks, 0);
});

test("a held finger that drifts off is a pan, not a hold", async () => {
  const { opened, pin } = await pinned();
  await act(async () => {
    pin.dispatchEvent(pointer("pointerdown", 10, 10));
    pin.dispatchEvent(pointer("pointermove", 40, 10));
  });
  await wait(LONG_PRESS_MS + 100);
  assert.equal(opened.length, 0);
});

test("Enter or Space on the focused pin opens its card", async () => {
  const { opened, pin } = await pinned();
  pin.focus();
  await press(pin, "Enter");
  assert.deepEqual(opened, [pin]);
  await press(pin, " ");
  assert.equal(opened.length, 2);
});

// 2026-12-13 review: TalkBack and VoiceOver may send their press as a click with detail 1, not 0.
test("a screen reader's press, a click with no finger or mouse behind it, opens the card whatever its detail", async () => {
  const { opened, pin } = await pinned();
  await act(async () => void pin.dispatchEvent(new window.MouseEvent("click", { bubbles: true, detail: 1 }) as unknown as Event));
  assert.deepEqual(opened, [pin]);
  await act(async () => void pin.dispatchEvent(new window.MouseEvent("click", { bubbles: true, detail: 0 }) as unknown as Event));
  assert.equal(opened.length, 2);
});

test("a finger's quick tap or a mouse click still opens nothing, and a screen reader's press after it opens the card", async () => {
  const { opened, pin } = await pinned();
  await tap(pin);
  await act(async () => {
    pin.dispatchEvent(pointer("pointerdown", 10, 10, "mouse"));
    pin.dispatchEvent(pointer("pointerup", 10, 10, "mouse"));
    pin.dispatchEvent(new window.MouseEvent("click", { bubbles: true, detail: 1 }) as unknown as Event);
  });
  await wait(LONG_PRESS_MS + 100);
  assert.equal(opened.length, 0);
  // Long after, a click with no press behind it: a screen reader's.
  await wait(1100);
  await act(async () => void pin.dispatchEvent(new window.MouseEvent("click", { bubbles: true, detail: 1 }) as unknown as Event));
  assert.deepEqual(opened, [pin]);
});

test("a plain tap on a stop's pin says how to open it; a hold, Enter and a screen reader's press do not", async () => {
  const opened: HTMLButtonElement[] = [];
  let taps = 0;
  function TapPin() {
    const box = useRef<HTMLDivElement>(null);
    useEffect(() => {
      const pin = rideStopPin("3", "Stop 3, Botanic Garden. Open stop", (p) => opened.push(p), undefined, undefined, () => (taps += 1));
      box.current?.append(pin);
      return () => pin.remove();
    }, []);
    return <div ref={box} />;
  }
  const screen = await render(<TapPin />);
  const pin = screen.button("Stop 3, Botanic Garden. Open stop");
  await tap(pin);
  assert.equal(taps, 1, "the tap is told how");
  assert.equal(opened.length, 0);
  // Held: the card opens, and the click after the lift is not a tap.
  await act(async () => void pin.dispatchEvent(pointer("pointerdown")));
  await wait(LONG_PRESS_MS + 100);
  await act(async () => {
    pin.dispatchEvent(pointer("pointerup"));
    pin.dispatchEvent(new window.MouseEvent("click", { bubbles: true, detail: 1 }) as unknown as Event);
  });
  assert.equal(opened.length, 1);
  assert.equal(taps, 1);
  // A screen reader's press opens it, with no hint.
  await act(async () => void pin.dispatchEvent(new window.MouseEvent("click", { bubbles: true, detail: 1 }) as unknown as Event));
  assert.equal(opened.length, 2);
  await press(pin, "Enter");
  assert.equal(opened.length, 3);
  assert.equal(taps, 1);
});
