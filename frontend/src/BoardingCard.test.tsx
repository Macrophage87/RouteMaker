// Waiting to board, rendered: the "Next bus" row the rider sees is the one the lock screen's card and the corner window
// are given (onNext, lib/transitCard.ts), and it is taken back as the card goes (boarded).
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { render } from "./testSupport/render.ts";
import { BoardingCard } from "./OnBoardCard.tsx";
import { onBoardLeg } from "./lib/onBoard.ts";
import type { StationTimes, TransitStep } from "./lib/api.ts";
import { clearStationTimes } from "./lib/stationTimes.ts";
import type { BoardingNext } from "./lib/transitCard.ts";

const NAMES = ["Takoma", "Fort Totten", "Union Station"];
const STEP = {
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
} as TransitStep;
const BUS = onBoardLeg(STEP)!;

test("the Next bus row shown is the one reported for the lock screen's card, and none once the card goes", async () => {
  const told: (BoardingNext | null)[] = [];
  const departure = { departs: "5:07 pm", departs_at: new Date(Date.now() + 6 * 60_000 + 30_000).toISOString() };
  const screen = await render(<BoardingCard leg={BUS} departure={departure} onNext={(next) => told.push(next)} />);
  assert.match(screen.text(), /Next bus\s*7 min/);
  assert.deepEqual(told, [{ line: "Bus 80", toward: "Kennedy Center", text: "7 min" }]);
  await screen.unmount();
  assert.equal(told.at(-1), null);
});

/** The card with the station's answer, its page shown or hidden; the reads made, and what it told the lock screen's card. */
async function waiting(step: Partial<TransitStep>, answer: Partial<StationTimes>, visibility: "visible" | "hidden" = "visible", departure: Parameters<typeof BoardingCard>[0]["departure"] = null) {
  clearStationTimes();
  const real = globalThis.fetch;
  const asked: string[] = [];
  globalThis.fetch = (async (url: string) => {
    asked.push(String(url));
    return new Response(JSON.stringify({ service_day: "2026-12-24", source: "scheduled", lines: [], live: null, arrivals: [], ...answer }), { status: 200 });
  }) as typeof fetch;
  let state = visibility;
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
  const told: (BoardingNext | null)[] = [];
  const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 0)));
  const screen = await render(<BoardingCard leg={onBoardLeg({ ...STEP, ...step } as TransitStep)!} departure={departure} onNext={(next) => told.push(next)} />);
  await settle();
  const show = async () => {
    state = "visible";
    await act(async () => void document.dispatchEvent(new Event("visibilitychange")));
    await settle();
  };
  return { screen, asked, told, show, done: () => ((globalThis.fetch = real), delete (document as { visibilityState?: string }).visibilityState) };
}
const arrival = (system: string, line: string, toward: string | null, minutes: number[]) => ({ system, line, toward, minutes, times: [], credit: "" });

test("a hidden browser page reads no live times till it shows again", async () => {
  const live = { station: "Takoma", trains: [{ line: "Red Line", toward: "Shady Grove", minutes: [4], when: "4 min" }], elevators: [], alerts: [], credit: "", as_of: new Date().toISOString() };
  const w = await waiting({ mode: "metro", system: "Metro", lines: ["Red Line"], toward: "Shady Grove", every_min: 6 }, { live }, "hidden");
  try {
    assert.equal(w.asked.length, 0);
    assert.equal(w.told.at(-1)?.text, "every 6 min");
    await w.show();
    assert.equal(w.asked.length, 1);
    assert.equal(w.told.at(-1)?.text, "4 min");
  } finally {
    w.done();
  }
});

test("a bus's live minutes the rider's way are its Next bus and After that; none live, how often it runs", async () => {
  const w = await waiting({ every_min: 12 }, { arrivals: [arrival("Metrobus", "Bus 80", "Fort Totten", [1]), arrival("Ride On", "Bus 80", "Kennedy Center", [2]), arrival("Metrobus", "Bus 80", "Kennedy Center", [6, 18])] });
  try {
    assert.match(w.asked[0], /station-times\?.*&bus=1$/);
    assert.match(w.screen.text(), /Next bus(Bus 80)+ 6 min\s*After that(Bus 80)+ 18 min/);
    assert.deepEqual(w.told.at(-1), { line: "Bus 80", toward: "Kennedy Center", text: "6 min" });
  } finally {
    w.done();
  }
  const none = await waiting({ every_min: 12 }, {});
  try {
    assert.match(none.screen.text(), /Next bus\s*every 12 min/);
  } finally {
    none.done();
  }
});

test("live times that come with terms say so on the boarding card, and only while they show", async () => {
  const said = "Using these times means you agree to Swiftly's terms.";
  const rider_terms = "/about/acknowledgements.html#swiftly";
  for (const [minutes, terms, shown] of [[[6], rider_terms, true], [[6], null, false], [[], rider_terms, false]] as const) {
    const w = await waiting({ every_min: 12 }, { arrivals: minutes.length ? [{ ...arrival("Metrobus", "Bus 80", "Kennedy Center", [...minutes]), rider_terms: terms }] : [] });
    try {
      assert.equal(w.screen.text().includes(said), shown);
      // Never a link: opened mid-ride, the page would replace the ride in the phone app.
      assert.equal(w.screen.container.querySelector("a"), null);
    } finally {
      w.done();
    }
  }
});

test("a bus whose way the feed does not say counts only where the line goes one way", async () => {
  const way = (toward: string) => ({ system: "Metrobus", mode: "bus", line: "Bus 80", station: "Takoma", kind: "next" as const, every_min: null, toward, time: "5:42 pm", at: null, today: true });
  for (const { lines, text } of [
    { lines: [way("Kennedy Center")], text: "6 min" },
    { lines: [way("Kennedy Center"), way("Fort Totten")], text: "every 12 min" },
  ]) {
    const w = await waiting({ every_min: 12 }, { lines, arrivals: [arrival("Metrobus", "Bus 80", null, [6])] });
    try {
      assert.equal(w.told.at(-1)?.text, text);
    } finally {
      w.done();
    }
  }
});

test("light rail has its live minutes; a commuter train keeps the plan's departure, as not every train takes a bike", async () => {
  const rail = await waiting({ mode: "light-rail", system: "Light RailLink", lines: ["Light RailLink"], toward: "Hunt Valley", every_min: 20 }, { arrivals: [arrival("Light RailLink", "Light RailLink", "Hunt Valley", [7])] });
  try {
    assert.match(rail.screen.text(), /Next train(Light RailLink)+ 7 min/);
  } finally {
    rail.done();
  }
  const departs_at = new Date(Date.now() + 19 * 60_000 + 30_000).toISOString();
  const marc = await waiting({ mode: "rail", system: "MARC", lines: ["Penn Line"], toward: "Perryville" }, { arrivals: [arrival("MARC", "Penn Line", "Perryville", [3])] }, "visible", { departs: "5:42 pm", departs_at });
  try {
    assert.equal(marc.asked.length, 0);
    assert.equal(marc.told.at(-1)?.text, "20 min");
  } finally {
    marc.done();
  }
});
