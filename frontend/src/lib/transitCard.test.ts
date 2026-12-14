// The lock screen's card and the corner window on transit (Stephen, 2026-12-14: "it should show the time to the next
// train/bus and when to get off in those windows").
import { test } from "node:test";
import assert from "node:assert/strict";
import type { TransitStep } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { onBoardLeg, onBoardStart, type OnBoardState } from "./onBoard.ts";
import { boardingNext, onBoardTurnCard, plannedNext, waitingCard } from "./transitCard.ts";

const north = (m: number): LonLat => [-77.0, 38.9 + m / 111_195];
const NAMES = ["Takoma", "Fort Totten", "Brookland-CUA", "Rhode Island Ave", "NoMa-Gallaudet U", "Union Station"];
const STEP: TransitStep = {
  mode: "metro",
  text: "Board the Red Line toward Shady Grove; ride 10 min to Union Station.",
  seconds: 600,
  wait_s: 240,
  to: "Union Station",
  lines: ["Red Line"],
  system: "Metro",
  with_bike: true,
  route_line: false,
  coordinates: NAMES.map((_, i) => north(i * 1200)),
  stops: NAMES.map((name, i) => ({ name, point: north(i * 1200), after_s: i * 120 })),
  toward: "Shady Grove",
};
const LEG = onBoardLeg(STEP)!;
const T0 = Date.parse("2026-12-14T17:00:00Z");

test("waiting: the boarding card's next train, its minutes first, then its way and the stop to get off", () => {
  const live = { trains: [{ line: "Red Line", toward: "Shady Grove", minutes: [4, 12] }], asOf: new Date(T0).toISOString() };
  const shown = boardingNext(LEG, null, live, T0);
  assert.deepEqual(shown.first, { line: "Red Line", toward: "Shady Grove", text: "4 min" });
  const card = waitingCard(LEG, shown.first);
  assert.equal(card.title, "4 min · Red Line");
  assert.equal(card.body, "Red Line toward Shady Grove\nGet off at Union Station");
  assert.equal(card.still, "Red Line toward Shady Grove", "an older app's notice has no minutes to go stale");
  assert.equal(card.arrow, "train");
  // A minute on, the same reading counts down: a new title, so the card is updated.
  assert.equal(waitingCard(LEG, boardingNext(LEG, null, live, T0 + 60_000).first).title, "3 min · Red Line");
});

test("waiting with no live trains: the plan's timed departure, as the boarding card shows it; a bus shows a bus", () => {
  const departure = { departs: "12:07 pm", departs_at: new Date(T0 + 7 * 60_000).toISOString() };
  const shown = boardingNext(LEG, departure, { trains: [], asOf: null }, T0);
  assert.equal(shown.next, "7 min");
  assert.equal(waitingCard(LEG, shown.first).title, "7 min · Red Line");
  const bus = onBoardLeg({ ...STEP, mode: "bus", lines: ["Bus 80"], system: "Metrobus", toward: null, every_min: 12 })!;
  const card = waitingCard(bus, plannedNext(bus, T0));
  assert.equal(card.title, "every 12 min · Bus 80");
  assert.equal(card.body, "Bus 80\nGet off at Union Station");
  assert.equal(card.arrow, "bus");
  // Nothing known of when: the way alone, never a made-up time.
  assert.equal(waitingCard(LEG, plannedNext(LEG, T0)).title, "Red Line toward Shady Grove");
});

test("on board: the time and stops to the stop to get off, counting down; then 'Get off at next stop'", () => {
  const board: OnBoardState = { ...onBoardStart(T0), boardedAt: T0, at: 1 };
  const card = onBoardTurnCard(LEG, board, T0 + 120_000);
  assert.equal(card.title, "Get off in 8 min");
  assert.equal(card.body, "Union Station · 4 stops left");
  assert.equal(card.still, "Get off at Union Station");
  assert.equal(card.arrow, "train");
  assert.equal(onBoardTurnCard(LEG, board, T0 + 180_000).title, "Get off in 7 min");
  const near = onBoardTurnCard(LEG, { ...board, at: 4, left: 4, saidNext: true }, T0 + 520_000);
  assert.equal(near.title, "Get off at next stop");
  assert.equal(near.body, "Union Station");
});
