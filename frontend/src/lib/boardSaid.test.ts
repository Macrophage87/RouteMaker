// What is said of a train or bus still to board, by when it is said (boardSaid.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import type { TransitDeparture, TransitStep } from "./api.ts";
import { boardSaid } from "./boardSaid.ts";
import type { LonLat } from "./geo.ts";
import { onwardOf, type OnwardPart } from "./onward.ts";

const at = (m: number): LonLat => [-77.0, 38.9 + m / 111_195];
const step = (mode: string, over: object): TransitStep => ({ mode, text: `${mode}.`, seconds: 120, wait_s: 240, to: null, lines: [], with_bike: true, route_line: false, coordinates: [], turns: [], ...over }) as unknown as TransitStep;
const vehicle = (mode: string, line: string) => step(mode, { text: `Board the ${line} toward Eastville at 4:16 PM.`, lines: [line], toward: "Eastville", stops: ["First", "Second"].map((name, i) => ({ name, point: at(i * 2000), after_s: i * 300 })), coordinates: [at(0), at(2000)] });
const departure = { step: 0, departs_at: "2026-06-01T16:16:00-04:00", next_at: "2026-06-01T16:31:00-04:00", source: "timetable" } as unknown as TransitDeparture;
const NOON = Date.parse("2026-06-01T16:00:00-04:00");
const min = (m: number) => NOON + m * 60_000;
type Part = OnwardPart & { kind: "transit" };
const part = (steps: TransitStep[], over: Partial<Part> = {}): Part => ({ ...(onwardOf([step("walk", { route_line: true }), ...steps], 0).find((p) => p.kind === "transit") as Part), ...over });

test("a departure gone by is never named: the next one is, and with none left the line, its way and the stop", () => {
  const bus = part([vehicle("bus", "D80")], { departure });
  assert.equal(boardSaid(bus, min(10)).replace(/\s/g, " "), "Put your bike on the bus's front rack. D80 toward Eastville. Get off at Second. Departs 4:16 PM scheduled.");
  const late = boardSaid(bus, min(22));
  assert.doesNotMatch(late, /4:16/);
  assert.match(late, /^Put your bike on the bus's front rack\. D80 toward Eastville\. Get off at Second\. Departs 4:31/);
  assert.doesNotMatch(boardSaid(bus, min(40)), /\d:\d\d/);
  const last = part([vehicle("bus", "D80")], { departure: { ...departure, next_at: null } });
  assert.match(boardSaid(last, min(10)), /Departs 4:16\sPM scheduled\. No later one within the hour\.$/);
  assert.doesNotMatch(boardSaid(last, min(22)), /Departs|No later/);
});

test("into a station: the way in, the bike rule once, the line and its way; where to get off is left for the platform", () => {
  const train = part([step("enter", { text: "About 2 min into the station by the elevator." }), vehicle("metro", "Red Line")], { rule: "Metro: use the elevators and a car's end doors." });
  assert.equal(boardSaid(train, NOON), "About 2 min into the station by the elevator. Metro: use the elevators and a car's end doors. Red Line toward Eastville.");
});
