// Plan's Leave at (lib/startTime.ts; the owner, 2026-11-13: Plan only), as the rider sees it in When: rendered.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { render, type } from "./testSupport/render.ts";
import { DialsPanel } from "./DialsPanel.tsx";
import { startDials, type Dials } from "./lib/dials.ts";
import { startMs, wallClock } from "./lib/startTime.ts";
import { EASTERN, isoIn, setTrip } from "./lib/zones.ts";

/** The When dropdown (the owner, 2026-11-21: "When is better as a dropdown"). */
function whenPick(screen: { container: HTMLElement }): HTMLSelectElement {
  const found = [...screen.container.querySelectorAll<HTMLSelectElement>(".when-pick select")];
  assert.equal(found.length, 1);
  return found[0];
}

/** Picks a When choice by its words, as a rider would. */
async function choose(screen: { container: HTMLElement }, words: string | RegExp): Promise<void> {
  const select = whenPick(screen);
  const option = [...select.options].find((o) => (typeof words === "string" ? o.text.trim() === words : words.test(o.text.trim())));
  assert.ok(option, String(words));
  await act(async () => {
    select.value = option!.value;
    select.dispatchEvent(new window.Event("change", { bubbles: true }) as unknown as Event);
  });
}

const leaveAtCount = (screen: { container: HTMLElement }) => [...whenPick(screen).options].filter((o) => o.text.trim().startsWith("Leave at")).length;

async function panel(dials: Dials, startTime = true) {
  const commits: Dials[] = [];
  const screen = await render(<DialsPanel preset="default" dials={dials} onCommit={(d) => commits.push(d)} startTime={startTime} />);
  return { screen, commits };
}

test("Go's When has no Leave at; Plan's has it, and no time box until it is picked", async () => {
  const go = await panel(startDials("default"), false);
  assert.equal(leaveAtCount(go.screen), 0);
  await go.screen.unmount();
  const { screen, commits } = await panel(startDials("default"));
  assert.equal(screen.container.querySelectorAll('input[type="datetime-local"]').length, 0);
  await choose(screen, "Leave at");
  assert.equal(commits.length, 1);
  // Our default: the next whole hour, in Washington's time.
  assert.match(commits[0].startAt ?? "", /^\d{4}-\d{2}-\d{2}T\d{2}:00-0[45]:00$/, "with its offset from UTC");
  assert.equal(commits[0].when, null);
});

test("with a start set, the box shows it; a time typed in the past stays as typed with a hint, and is not planned", async () => {
  const later = wallClock(Date.now() + 2 * 86_400_000).slice(0, 11) + "08:00";
  const { screen, commits } = await panel({ ...startDials("default"), startAt: later });
  assert.equal(whenPick(screen).value, "start");
  const box = screen.container.querySelector<HTMLInputElement>('input[type="datetime-local"]')!;
  assert.equal(box.value, later);
  await type(box, "2020-01-01T08:00");
  assert.equal(commits.length, 0, "a past time is not planned");
  assert.equal(box.value, "2020-01-01T08:00", "what is typed is not put back");
  assert.equal(box.getAttribute("aria-invalid"), "true");
  assert.match(screen.text(), /Pick a time from now to a year ahead\./);
  const next = wallClock(Date.now() + 3 * 86_400_000).slice(0, 11) + "09:30";
  await type(box, next);
  assert.equal(commits.at(-1)?.startAt, isoIn(startMs(next)!, EASTERN));
  assert.doesNotMatch(screen.text(), /Pick a time/);
});

test("Now and the ride-time bands take the start time away", async () => {
  const later = wallClock(Date.now() + 2 * 86_400_000).slice(0, 11) + "08:00";
  const { screen, commits } = await panel({ ...startDials("default"), startAt: later });
  await choose(screen, /^Now/);
  assert.equal(commits.at(-1)?.startAt, undefined);
  await choose(screen, "Weekend");
  assert.equal(commits.at(-1)?.startAt, undefined);
  assert.equal(commits.at(-1)?.when, "weekend");
});

test("a start picked before the start point stays the same moment when that point is in Central time", async () => {
  setTrip([]);
  const first = await panel(startDials("default"));
  await choose(first.screen, "Leave at");
  await first.screen.unmount();
  const picked = first.commits[0].startAt!;
  setTrip([[-87.2169, 30.4213]]); // Pensacola
  const { screen, commits } = await panel({ ...startDials("default"), startAt: picked });
  const box = screen.container.querySelector<HTMLInputElement>('input[type="datetime-local"]')!;
  assert.equal(Date.parse(`${box.value}:00Z`), Date.parse(`${picked.slice(0, 16)}:00Z`) - 3_600_000, "the box shows it on the start's clock");
  assert.equal(startMs(picked), startMs(box.value));
  assert.equal(commits.length, 0);
  await screen.unmount();
  setTrip(null);
});
