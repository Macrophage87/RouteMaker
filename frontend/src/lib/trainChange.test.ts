// A change of train: "Next stop" names the train to change to; with no change its words stay as they were.
import { test } from "node:test";
import assert from "node:assert/strict";
import type { TransitStep } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { type OnBoardState } from "./onBoard.ts";
import { onBoardStep } from "./onBoardStep.ts";
import { onwardOf } from "./onward.ts";

const north = (m: number): LonLat => [-77, 38.9 + m / 111_195];
const leg = (from: number, to: number, lines: string[], name: string, mode = "metro") =>
  ({ mode, text: `Board ${lines[0]}.`, seconds: 300, wait_s: 60, to: name, lines, with_bike: true, route_line: false, coordinates: [], stops: [{ name: "From", point: north(from), after_s: 0 }, { name, point: north(to), after_s: 300 }] }) as unknown as TransitStep;
const RIDE = { mode: "ride", text: "", seconds: 60, wait_s: 0, to: null, lines: [], with_bike: true, route_line: true, coordinates: [] } as unknown as TransitStep;
/** What is said as the first train leaves for its last stop. */
function said(steps: TransitStep[]): string[] {
  const part = onwardOf([RIDE, ...steps], 0)[0];
  assert.equal(part.kind, "transit");
  if (part.kind !== "transit") return [];
  const state: OnBoardState = { since: 0, boardedAt: 10_000, at: 0, left: 0, atSince: 0, fixAt: 9000, saidNext: false, saidOff: false, done: false };
  return onBoardStep(part.leg, state, 11_000, null).said;
}
const TO = "Metro Center";

test("a change is named with the next stop", () => {
  assert.deepEqual(said([leg(0, 3000, ["Green Line"], TO), leg(3020, 9000, ["Red Line"], "Takoma")]), ["Next stop: Metro Center. Change to the Red Line there."]);
  assert.deepEqual(said([leg(0, 3000, ["Red Line"], TO), leg(3020, 9000, ["Blue Line", "Orange Line"], "Rosslyn")]), ["Next stop: Metro Center. Change to the Blue Line or Orange Line there."]);
});

test("off a bus onto a train, the stop button and the change are both said", () => {
  assert.deepEqual(said([leg(0, 3000, ["Bus 80"], TO, "bus"), leg(3020, 9000, ["Red Line"], "Takoma")]), ["Next stop: Metro Center. Press the stop button to get off there.", "Change to the Red Line there."]);
});

test("no change, a bus next, or a train from another station: the words as they were", () => {
  const plain = ["Next stop: Metro Center. Get off there."];
  assert.deepEqual(said([leg(0, 3000, ["Green Line"], TO)]), plain);
  assert.deepEqual(said([leg(0, 3000, ["Green Line"], TO), leg(3020, 9000, ["Bus 80"], "Takoma", "bus")]), plain);
  assert.deepEqual(said([leg(0, 3000, ["Green Line"], TO), leg(4000, 9000, ["Red Line"], "Takoma")]), plain);
});
