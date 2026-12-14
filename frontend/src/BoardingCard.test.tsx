// Waiting to board, rendered: the "Next bus" row the rider sees is the one the lock screen's card and the corner window
// are given (onNext, lib/transitCard.ts), and it is taken back as the card goes (boarded).
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { BoardingCard } from "./OnBoardCard.tsx";
import { onBoardLeg } from "./lib/onBoard.ts";
import type { TransitStep } from "./lib/api.ts";
import type { BoardingNext } from "./lib/transitCard.ts";

const NAMES = ["Takoma", "Fort Totten", "Union Station"];
const BUS = onBoardLeg({
  mode: "bus",
  text: "Board Bus 80 toward Kennedy Center; ride 10 min to Union Station.",
  seconds: 600,
  wait_s: 240,
  to: "Union Station",
  lines: ["Bus 80"],
  system: "Metrobus",
  with_bike: true,
  route_line: false,
  coordinates: NAMES.map((_, i) => [-77, 38.9 + i * 0.01]),
  stops: NAMES.map((name, i) => ({ name, point: [-77, 38.9 + i * 0.01], after_s: i * 300 })),
  toward: "Kennedy Center",
} as TransitStep)!;

test("the Next bus row shown is the one reported for the lock screen's card, and none once the card goes", async () => {
  const told: (BoardingNext | null)[] = [];
  const departure = { departs: "5:07 pm", departs_at: new Date(Date.now() + 6 * 60_000 + 30_000).toISOString() };
  const screen = await render(<BoardingCard leg={BUS} departure={departure} onNext={(next) => told.push(next)} />);
  assert.match(screen.text(), /Next bus\s*7 min/);
  assert.deepEqual(told, [{ line: "Bus 80", toward: "Kennedy Center", text: "7 min" }]);
  await screen.unmount();
  assert.equal(told.at(-1), null);
});
