/** The ride screen's walks and stations (Stephen, 2026-11-08, a walk and Metro ride): arrows on walks. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const ride = readFileSync(new URL("../RideMode.tsx", import.meta.url), "utf8");

test("a walk's next turn shows with its arrow, as a ride's: before the line and after it", () => {
  assert.match(ride, /<CueShape shape=\{cue\.movement \? arrowFor\(cue\) : "cross"\} \/>/);
  assert.match(ride, /<WalkTurnCard model=\{approach\.walk\} state=\{tripRef\.current\.walk \?\? null\} weak=\{!!gps\} \/>/);
  assert.match(ride, /<WalkTurnCard model=\{onwardPart\.model\} state=\{onward\?\.walk \?\? null\} weak=\{!!gps\} \/>/);
});

// The way out of the station, said once and shown till the walk is under way: RideTransitParts.test.tsx.
