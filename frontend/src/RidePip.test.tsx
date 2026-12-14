import assert from "node:assert/strict";
import { test } from "node:test";
import { act } from "react";
import { PIP_CLASS, RidePip, onCornerWindow, pageOutOfSight, useCornerWindow } from "./RidePip.tsx";
import { RIDE_CUE_PLUGIN, speaksAloud, type CapacitorBridge, type Shell } from "./lib/nativeShell.ts";
import { render, spokenText } from "./testSupport/render.ts";
import type { TurnCard } from "./lib/turnCard.ts";

const LEFT: TurnCard = { title: "450 ft · Left", body: "Church St NW\nThen in 0.3 mi · Right · R St NW", still: "Left · Church St NW", arrow: "left", index: 4 };

/** What the corner window shows, as read aloud (the arrow is a picture, hidden from screen readers). */
function windowText(): string {
  const view = document.querySelector(".ride-pip-view");
  return view ? spokenText(view).replace(/\s+/g, " ").trim() : "";
}

test("the corner window shows the next turn's arrow, the distance and turn, and the street, and nothing else", async () => {
  await render(<RidePip card={LEFT} />);
  const view = document.querySelector(".ride-pip-view");
  assert.ok(view);
  assert.equal(view.querySelector(".ride-pip-title")?.textContent, "450 ft · Left");
  assert.equal(view.querySelector(".ride-pip-street")?.textContent, "Church St NW");
  assert.equal(windowText(), "450 ft · LeftChurch St NW");
  // The turn after it does not fit a window this small; there is nothing to tap.
  assert.equal(windowText().includes("Then in"), false);
  assert.equal(view.querySelectorAll("button, a, input").length, 0);
  const arrow = view.querySelector("svg.ride-pip-arrow");
  assert.equal(arrow?.getAttribute("aria-hidden"), "true");
  assert.equal(arrow?.getAttribute("data-arrow"), "left");
  assert.ok(arrow?.querySelector("polygon"), "an arrowhead");
});

test("off route or a closure ahead: the note's sentence under a warning sign, as the lock screen's card says it", async () => {
  await render(<RidePip card={{ title: "Off the planned route.", body: "", still: "Off the planned route.", arrow: "straight", index: -1 }} />);
  assert.equal(windowText(), "Off the planned route.");
  assert.equal(document.querySelector(".ride-pip-street"), null);
  assert.equal(document.querySelector(".ride-pip-arrow")?.getAttribute("data-arrow"), "caution");
});

test("arrived: the finish flag and the words", async () => {
  await render(<RidePip card={{ title: "You have arrived at the end of the route.", body: "", still: "", arrow: "end", index: -1 }} />);
  assert.equal(windowText(), "You have arrived at the end of the route.");
  assert.equal(document.querySelector(".ride-pip-arrow")?.getAttribute("data-arrow"), "finish");
});

test("on a train: when to get off under a train, in the lock screen card's words", async () => {
  await render(<RidePip card={{ title: "Get off in 6 min", body: "Union Station · 3 stops left", still: "Get off at Union Station", arrow: "train", index: -2 }} />);
  assert.equal(windowText(), "Get off in 6 minUnion Station · 3 stops left");
  assert.equal(document.querySelector(".ride-pip-arrow")?.getAttribute("data-arrow"), "train");
});

test("waiting for a bus: its minutes and line, then its way, under a bus", async () => {
  await render(<RidePip card={{ title: "4 min · Bus 80", body: "Bus 80 toward Kennedy Center\nGet off at Union Station", still: "", arrow: "bus", index: -2 }} />);
  assert.equal(windowText(), "4 min · Bus 80Bus 80 toward Kennedy Center");
  assert.equal(document.querySelector(".ride-pip-arrow")?.getAttribute("data-arrow"), "bus");
});

interface Call {
  plugin: string;
  method: string;
  options?: Record<string, unknown>;
}

function fakeShell(plugins = [RIDE_CUE_PLUGIN]): { found: Shell; send: (data: unknown) => void; calls: Call[] } {
  let listener: ((data: unknown) => void) | null = null;
  const calls: Call[] = [];
  const bridge: CapacitorBridge = {
    isNativePlatform: () => true,
    getPlatform: () => "android",
    isPluginAvailable: (name) => plugins.includes(name),
    nativePromise: (plugin, method, options) => {
      calls.push({ plugin, method, options });
      return Promise.resolve(undefined);
    },
    nativeCallback: (plugin, method, options, callback) => {
      calls.push({ plugin, method, options });
      listener = callback;
      return "cb1";
    },
  };
  return { found: { bridge, locates: true, speaks: true, notice: null }, send: (data) => listener?.(data), calls };
}

test("the app's pip event says when the window starts and ends; nothing is asked in a browser or an older app", async () => {
  const fake = fakeShell();
  const heard: boolean[] = [];
  const stop = onCornerWindow((on) => heard.push(on), fake.found);
  assert.deepEqual(fake.calls, [{ plugin: RIDE_CUE_PLUGIN, method: "addListener", options: { eventName: "pip" } }]);
  for (const data of [{ on: true }, { on: "yes" }, null, { on: false }]) fake.send(data);
  assert.deepEqual(heard, [true, false], "only a true or false is taken");
  stop();
  assert.deepEqual(fake.calls[1], { plugin: RIDE_CUE_PLUGIN, method: "removeListener", options: { eventName: "pip", callbackId: "cb1" } });
  // An app before the cue plugin, a bridge that cannot say which plugins it has, a browser.
  const older = fakeShell([]);
  onCornerWindow(() => assert.fail("never"), older.found)();
  const bare = fakeShell();
  delete (bare.found.bridge as Partial<CapacitorBridge>).isPluginAvailable;
  onCornerWindow(() => assert.fail("never"), bare.found)();
  onCornerWindow(() => assert.fail("never"), null)();
  assert.deepEqual([...older.calls, ...bare.calls], []);
});

function Ride({ found }: { found: Shell | null }) {
  const corner = useCornerWindow(found);
  return (
    <>
      <p>Full ride screen</p>
      {corner ? <RidePip card={LEFT} /> : null}
    </>
  );
}

test("in the app, the window's view comes when the app goes to its corner window and goes when it comes back", async () => {
  const fake = fakeShell();
  const screen = await render(<Ride found={fake.found} />);
  assert.equal(document.querySelector(".ride-pip-view"), null);
  assert.equal(document.documentElement.classList.contains(PIP_CLASS), false);
  await act(async () => fake.send({ on: true }));
  assert.equal(windowText(), "450 ft · LeftChurch St NW");
  // The page under it is hidden by styles.css while the class is on.
  assert.equal(document.documentElement.classList.contains(PIP_CLASS), true);
  // TalkBack reads nothing in the window (the ride's live regions are hidden with the page): "My screen reader" cues
  // are said by the app's voice, as with the phone locked.
  assert.equal(pageOutOfSight(), true);
  assert.equal(speaksAloud("screen-reader", pageOutOfSight(), fake.found), true);
  await act(async () => fake.send({ on: false }));
  assert.equal(pageOutOfSight(), false);
  assert.equal(speaksAloud("screen-reader", pageOutOfSight(), fake.found), false, "back in full: the screen reader alone");
  assert.equal(document.querySelector(".ride-pip-view"), null);
  assert.equal(document.documentElement.classList.contains(PIP_CLASS), false);
  assert.equal(screen.text(), "Full ride screen");
});

test("in a browser or an app without the window: the ride as before, never the window's view", async () => {
  const screen = await render(<Ride found={null} />);
  assert.equal(screen.text(), "Full ride screen");
  assert.equal(document.querySelector(".ride-pip-view"), null);
});
