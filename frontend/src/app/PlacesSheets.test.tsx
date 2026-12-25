// Go's Repair list as the rider sees it (PlacesSheets.tsx).
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "../testSupport/render.ts";
import { RepairSheet } from "./PlacesSheets.tsx";
import type { SheetNav } from "./Sheets.tsx";

test("a Repair row says a fact a line, and its details describe its Ride here", async () => {
  const nav = { view: "repair", back() {}, backLabel: () => "Back" } as unknown as SheetNav;
  const items = [{ place: { id: "a", kind: "stand" as const, lon: 0, lat: 0, name: "Union Station", kit: "pt", fee: "no" as const }, metres: 500 }];
  const screen = await render(<RepairSheet nav={nav} status="" items={items} at={new Date()} onPick={() => {}} onRide={() => {}} />);
  const row = screen.container.querySelector(".repair-list li")!;
  assert.deepEqual([...row.querySelectorAll(".row-line")].map((l) => l.textContent?.trim()), ["Pump and tools.", "Free.", "0.3 mi (0.5 km) away."]);
  const ride = screen.button("Ride here: Repair stand, Union Station");
  assert.equal(document.getElementById(ride.getAttribute("aria-describedby")!)?.textContent?.trim(), "Pump and tools. Free.");
});
