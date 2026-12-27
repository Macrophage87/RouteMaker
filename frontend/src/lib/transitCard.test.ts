// The lock screen's card and the corner window on transit (Stephen, 2026-12-14: "it should show the time to the next
// train/bus and when to get off in those windows").
import { test } from "node:test";
import assert from "node:assert/strict";
import type { TransitStep } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { onBoardLeg, type OnBoardState } from "./onBoard.ts";
import { onBoardStart } from "./onBoardStep.ts";
import { boardingNext, onBoardTurnCard, plannedNext, transitTurnCard, waitingCard } from "./transitCard.ts";
import type { OnwardPart } from "./onward.ts";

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

test("a transfer: the card stays up on the walk between two trains, with the next one's departure", () => {
  const second = onBoardLeg({ ...STEP, mode: "bus", lines: ["Bus 80"], system: "Metrobus", toward: "Kennedy Center", every_min: 12 })!;
  const walk = { kind: "walk", model: null, to: null, seconds: 300 } as unknown as OnwardPart;
  const parts: OnwardPart[] = [{ kind: "transit", leg: LEG }, walk, { kind: "transit", leg: second }, walk];
  const onFirst = { index: 0, board: { ...onBoardStart(T0), boardedAt: T0, at: 1 } };
  assert.equal(transitTurnCard(parts, onFirst, null, T0 + 120_000)?.title, "Get off in 8 min");
  // Off the first, walking to the bus: the bus's planned departure, not no card (that took the corner window's offer away).
  const transfer = transitTurnCard(parts, { index: 1, board: null }, null, T0 + 700_000);
  assert.equal(transfer?.title, "every 12 min · Bus 80");
  assert.equal(transfer?.arrow, "bus");
  assert.equal(transitTurnCard(parts, { index: 2, board: onBoardStart(T0) }, null, T0 + 800_000)?.title, "every 12 min · Bus 80");
  // Waiting for the first, its boarding card's row is the one shown.
  const first = { line: "Red Line", toward: "Shady Grove", text: "4 min" };
  assert.equal(transitTurnCard([walk, ...parts], { index: 0, board: null }, { leg: LEG, next: first }, T0)?.title, "4 min · Red Line");
});

test("off the last train: its station and how far the ride or walk goes, until that is over", () => {
  const walk = { kind: "walk", model: { lengthM: 800 }, to: null, seconds: 300 } as unknown as OnwardPart;
  const parts: OnwardPart[] = [{ kind: "transit", leg: LEG }, walk];
  const walking = transitTurnCard(parts, { index: 1, board: null }, null, T0);
  assert.equal(walking?.title, "Union Station");
  assert.match(walking!.body, /^Walk 0\.5 mi/);
  const riding = transitTurnCard(parts, { index: 2, board: null }, null, T0, 1931);
  assert.equal(riding?.title, "Union Station");
  assert.match(riding!.body, /^Ride 1\.2 mi/);
  assert.equal(transitTurnCard(parts, { index: 2, board: null }, null, T0), null, "walked: the trip is over");
  const boat = parts.map((part) => (part.kind === "transit" ? { ...part, leg: { ...part.leg, ferry: true } } : part));
  assert.equal(transitTurnCard(boat, { index: 2, board: null }, null, T0, 1931)?.arrow, "ferry");
});

test("a departure that may have left is never the next one: the one after it is, and its own time is said as left", () => {
  const plain = (text: string | null) => text?.replace(/\s/gu, " ") ?? null;
  const iso = (min: number) => new Date(T0 + min * 60_000).toISOString();
  const departure = { departs: "12:25 pm", departs_at: iso(-3), next: "1:25 pm", next_at: iso(57) };
  const none = { trains: [], asOf: null };
  const shown = boardingNext({ ...LEG, everyMin: null }, departure, none, T0);
  assert.equal(shown.next, "57 min");
  assert.equal(shown.first?.text, "57 min");
  assert.equal(shown.later, null);
  assert.match(plain(shown.left) ?? "", /^\d{1,2}:\d\d [AP]M$/);
  // Just due, it is still the next.
  assert.equal(boardingNext({ ...LEG, everyMin: null }, { ...departure, departs_at: iso(-1) }, none, T0).next, "Now");
  // With none after it, there is no next to show.
  const last = boardingNext({ ...LEG, everyMin: null }, { ...departure, next: null as never, next_at: null as never }, none, T0);
  assert.equal(last.next, null);
  assert.equal(last.first, null);
});
