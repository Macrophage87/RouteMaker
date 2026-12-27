/** Go's Bikeshare and transit options, alerts and folds (the owner, 2026-12-24: one short line a fact), as seen and heard. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { click, render } from "./testSupport/render.ts";
import { BikeshareNotes, BikeshareOptions } from "./BikeshareOptions.tsx";
import { BikeshareSummary } from "./BikeshareSummary.tsx";
import { LegRows } from "./LegRows.tsx";
import { TransitSummary } from "./TransitSummary.tsx";
import { transitSaid } from "./lib/transit.ts";
import type { BikeshareOption, BikesharePlan, TransitPlan, TransitStep } from "./lib/api.ts";

const plain = (element: Element | null) => (element?.textContent ?? "").replace(/\s+/g, " ").trim();
const seen = (element: Element) => {
  const copy = element.cloneNode(true) as Element;
  copy.querySelectorAll(".visually-hidden").forEach((e) => e.remove());
  return plain(copy);
};

const dock = (name: string, bikes: number, walk_s: number, walk_m: number) => ({ kind: "dock", name, lon: -77, lat: 38.9, availability: "known", bikes_available: bikes, docks_available: 9, walk_s, walk_m, extra_m: 0, on_the_way: true, way_text: "" });
const option = (name: string, bikes: number, total_s: number, ride_m: number, over: object = {}) =>
  ({ rank: 1, chosen: false, pickup: dock(name, bikes, 180, 220), dropoff: dock("Eastern Market Metro", 3, 60, 90), pickup_station: name, dropoff_station: "em", ending: "dock", ride_m, total_s, estimated: true, cost_m: 0, text: `Pick up at ${name}, at length.`, ...over }) as unknown as BikeshareOption;
const OPTIONS = [option("20th & O St NW", 24, 3030, 7400, { estimated: false, chosen: true }), option("18th & New Hampshire Ave NW", 1, 2970, 7300)];
const plan = (over: object = {}) =>
  ({ bike: "classic", ending: "dock", start: dock("20th & O St NW", 24, 0, 0), end: dock("Eastern Market Metro", 3, 0, 0), walk_start: { duration_s: 180, distance_m: 220 }, walk_end: { duration_s: 60, distance_m: 90 }, ride_m: 7400, ride_s: 2700, walk_m: 310, walk_s: 240, dock_s: 90, total_s: 3030, availability: "live", endings: [], pricing: [], pricing_note: null, steps: [{ kind: "walk", text: "Walk to the dock." }], summary: "", notes: [], note_kinds: [], credit: "Capital Bikeshare", ...over }) as unknown as BikesharePlan;
const choices = (over: object = {}) => ({ list: OPTIONS, picked: 0, onPick: () => {}, ...over });

test("Bikeshare options: the dock and total, the walk with its bikes, the ride's time and length; one return dock said once", async () => {
  let pressed = -1;
  const screen = await render(<BikeshareOptions options={choices({ onPick: (i: number) => (pressed = i) })} plan={plan()} />);
  const [a, b] = screen.all("button");
  assert.equal(seen(a), "A20th & O St NW51 minPlannedWalk 3 min 24 bikesRide 45 min 4.6 mi (7.4 km)");
  assert.equal(seen(b), "B18th & New Hampshire Ave NW50 minestimateWalk 3 min 1 bikeRide 44 min 4.5 mi (7.3 km)");
  assert.ok(screen.button(/^B: 18th & New Hampshire Ave NW, 50 min\s*, estimate\. Walk 3 min\s*, 1 bike/), "read as it is shown");
  assert.equal(a.getAttribute("aria-pressed"), "true");
  const text = screen.text();
  assert.equal(text.match(/Return at Eastern Market Metro/g)?.length, 1);
  assert.match(text, /300 ft \(90 m\) to your destination/);
  assert.doesNotMatch(text, /at length/);
  await click(b);
  assert.equal(pressed, 1);
  await screen.unmount();
});

test("the picked option has its own plan's routed figures, not the list's estimate", async () => {
  const picked = plan({ start: dock("18th & New Hampshire Ave NW", 5, 0, 0), walk_start: { duration_s: 240, distance_m: 300 }, ride_s: 2400, ride_m: 6900, total_s: 2790 });
  const screen = await render(<BikeshareOptions options={choices({ picked: 1 })} plan={picked} />);
  assert.equal(seen(screen.all("button")[1]), "B18th & New Hampshire Ave NW47 minPlannedWalk 4 min 5 bikesRide 40 min 4.3 mi (6.9 km)");
  await screen.unmount();
});

test("two return docks are said in each option; an e-bike left at the destination, an unknown count, a Rebalance Ride", async () => {
  const away = option("Dupont", 3, 2900, 7000, { dropoff: dock("8th & D St SE", 2, 120, 160), dropoff_station: "8d" });
  const two = await render(<BikeshareOptions options={choices({ list: [OPTIONS[0], away] })} plan={plan()} />);
  assert.match(plain(two.all("button")[1]), /Return at 8th & D St SE.*520 ft \(160 m\) to your destination$/);
  await two.unmount();
  const loose = { ...dock("an e-bike outside a dock", 0, 60, 80), kind: "free_bike" };
  const out = { ...dock("your destination", 0, 0, 0), kind: "outside_dock" };
  const blind = { ...dock("P St", 0, 60, 80), availability: "unknown", bikes_available: null };
  const list = [option("x", 0, 900, 3000, { pickup: loose, dropoff: out, dropoff_station: null, ending: "outside_dock" }), option("P St", 0, 900, 3000, { pickup: blind })];
  const ebike = await render(<BikeshareOptions options={choices({ list, picked: -1 })} plan={plan({ bike: "ebike" })} />);
  assert.match(plain(ebike.all("button")[0]), /E-bike parked outside a dock.*Leave at your destination, extra fee$/);
  assert.match(plain(ebike.all("button")[1]), /Bikes unknown/);
  await ebike.unmount();
  // The docks' one end is said once, above, whichever card is picked; the other card says its own.
  for (const picked of [0, 2]) {
    const apart = { ...option("P St", 3, 900, 3000, { dropoff: out }), dropoff_station: null, ending: "outside_dock" };
    const once = await render(<BikeshareOptions options={choices({ list: [OPTIONS[0], OPTIONS[1], apart] as never, picked })} plan={plan({ bike: "ebike" })} />);
    assert.equal(once.text().match(/Return at /g)?.length, 1);
    assert.deepEqual(once.all("button").map((b) => /Leave at your destination, extra fee$/.test(plain(b))), [false, false, true]);
    await once.unmount();
  }
  const rebalance = await render(<BikeshareOptions options={choices()} plan={plan({ rebalance: true })} />);
  assert.doesNotMatch(rebalance.text(), /to your destination/);
  await rebalance.unmount();
});

test("Go's Bikeshare fold has what the rows leave out; Plan keeps the steps; the notes are outside the fold", async () => {
  const noted = plan({ availability: "unknown", notes: ["Why this dock."], note_kinds: ["detail"] });
  const go = await render(<BikeshareSummary plan={noted} onEnding={() => {}} go />);
  for (const words of ["Classic", "0.2 mi (0.3 km)", "2 min", "Take the bike", "Return the bike", "Why this dock."]) assert.ok(go.text().includes(words), words);
  assert.doesNotMatch(go.text(), /Walk to the dock\.|counts unknown/);
  await go.unmount();
  const outside = await render(<BikeshareNotes plan={noted} />);
  assert.equal(plain(document.querySelector(".bikeshare-notes")), "Bike and dock counts unknown");
  await outside.unmount();
  const planned = await render(<BikeshareSummary plan={noted} onEnding={() => {}} />);
  assert.match(planned.text(), /Walk to the dock\.[\s\S]*Bike and dock counts unknown/);
  await planned.unmount();
});

test("an e-bike that may be left outside a dock: the dock first and chosen; Plan has the choice, Go only its options list", async () => {
  const said = "Extra fee. Lock it to a public bike rack. Check the Capital Bikeshare app for shaded no-parking areas. https://capitalbikeshare.com/how-it-works/ebike";
  const ending = (kind: string, chosen: boolean, text: string) => ({ kind, offered: true, chosen, reason: null, reason_text: null, fee: null, fee_text: null, walk_m: null, text });
  const both = (outside: boolean, over: object = {}) =>
    plan({ bike: "ebike", options: [option("P St", 0, 60, 900)], endings: [ending("dock", !outside, "End at the dock at 20th St."), ending("outside_dock", outside, said)], ...over });
  const picked: string[] = [];
  const planned = await render(<BikeshareSummary plan={both(false)} onEnding={(e) => picked.push(e)} />);
  const [atDock, outside] = planned.all("radio") as HTMLInputElement[];
  assert.ok(atDock.checked && !outside.checked);
  assert.equal(planned.get("link", "Fees and parking rules").getAttribute("href"), "https://capitalbikeshare.com/how-it-works/ebike");
  assert.match(planned.text(), /Extra fee\. Lock it to a public bike rack\./);
  await click(outside);
  assert.deepEqual(picked, ["outside_dock"]);
  await planned.unmount();
  // Picked and not planned yet (Plan's Update route): the pick shows.
  const waiting = await render(<BikeshareSummary plan={both(false)} ending="outside_dock" onEnding={() => {}} />);
  assert.deepEqual((waiting.all("radio") as HTMLInputElement[]).map((r) => r.checked), [false, true]);
  await waiting.unmount();
  const go = await render(<BikeshareSummary plan={both(false)} onEnding={() => {}} go />);
  assert.equal(go.all("radio").length, 0);
  await go.unmount();
  // Stops have no options list, so the choice stays in the fold.
  const stops = await render(<BikeshareSummary plan={both(false, { options: [] })} onEnding={() => {}} go />);
  assert.equal(stops.all("radio").length, 2);
  await stops.unmount();
  // Picked: what to know is said in view, with the link.
  const notes = await render(<BikeshareNotes plan={both(true, { notes: [said], note_kinds: ["outside"] })} />);
  assert.match(notes.text(), /Lock it to a public bike rack\./);
  assert.equal(notes.all("link").length, 1);
  await notes.unmount();
});

test("a system with no live counts: unknown is said in the note alone, not on each card or row; one whose counts are out says it there", async () => {
  const at = (counts_published: boolean) => plan({ availability: "unknown", counts_published, operator: "hershey", notes: ["A note."], note_kinds: ["counts"], start: { ...dock("P St", 0, 60, 80), availability: "unknown", bikes_available: null }, end: { ...dock("20th St", 0, 60, 80), availability: "unknown", bikes_available: null }, walk_start: { distance_m: 80, duration_s: 60, geometry: { type: "LineString", coordinates: [] }, to: "" } });
  for (const counted of [false, true]) {
    const cards = await render(<BikeshareOptions options={choices()} plan={at(counted)} />);
    assert.equal(/unknown/i.test(cards.text()), counted);
    await cards.unmount();
    const rows = await render(<LegRows route={{ bikeshare: at(counted) }} />);
    assert.equal(/unknown/i.test(rows.text()), counted);
    await rows.unmount();
  }
});

test("where the ride ends is asked right after the notes, and only leaving it outside has more to say", async () => {
  const text = "Extra fee. Lock it to a public bike rack.";
  const endings = [{ kind: "dock", offered: true, chosen: true, text: "End at the dock at 20th St." }, { kind: "outside_dock", offered: true, chosen: false, text }];
  const screen = await render(<BikeshareSummary plan={plan({ bike: "ebike", options: [], endings, notes: ["A note."], note_kinds: ["operator"] })} onEnding={() => {}} />);
  const choice = document.querySelector(".bikeshare-endings")!;
  assert.equal(choice.previousElementSibling, document.querySelector(".bikeshare-notes"));
  assert.deepEqual([...choice.querySelectorAll(".hint")].map(plain), [text]);
  assert.doesNotMatch(screen.text(), /End at the dock at/);
  await screen.unmount();
});

test("a system with a live map of its own: its link is by the notes, in Go and Plan; one without has no link", async () => {
  const noted = (operator: string) => plan({ availability: "unknown", counts_published: false, operator, notes: ["A note."], note_kinds: ["counts"] });
  for (const ui of [<BikeshareNotes plan={noted("rva")} />, <BikeshareSummary plan={noted("rva")} onEnding={() => {}} />]) {
    const screen = await render(ui);
    assert.equal(screen.get("link", "RVA Bike Share Live map").getAttribute("href"), "https://rvabikes.com/map");
    assert.equal(screen.get("link", "RVA Bike Share Live map").getAttribute("target"), "_blank");
    await screen.unmount();
  }
  const without = await render(<BikeshareNotes plan={noted("hershey")} />);
  assert.equal(without.all("link").length, 0);
});

// ---- Transit ----
const step = (over: object) => ({ mode: "ride", text: "", seconds: 60, wait_s: 0, to: null, lines: [], with_bike: true, route_line: false, coordinates: [], ...over }) as unknown as TransitStep;
const RED = step({ mode: "metro", system: "Metro", lines: ["Red Line"], to: "Metro Center", toward: "Shady Grove", every_min: 6, seconds: 960, wait_s: 180, source: "scheduled", stops: [{ name: "Takoma", point: [0, 0] }, { name: "Metro Center", point: [0, 0] }] });
const TEXT = "Red Line trains are single tracking. Some trains will offload at Van Ness.";
const transit = (over: object = {}) =>
  ({
    mode: "bike-transit", key: "a", direct: false, total_s: 3060, minutes: 51, summary: "About 51 min door to door, scheduled.", bike_only_s: 4680, comparison: null, riding_quicker: false, scheduled: true, credits: [], departure: null,
    steps: [step({ to: "Takoma" }), step({ mode: "enter", elevator: true, seconds: 240 }), RED, step({ mode: "exit", elevator: false, seconds: 120 }), step({ seconds: 120 })],
    options: [
      { key: "a", label: "a", total_s: 0, minutes: 51, direct: false, chosen: true, busy_m: 0, legs: [{ mode: "ride", minutes: 4 }, { mode: "metro", system: "Metro", lines: ["Red Line"], minutes: 19 }, { mode: "bus", system: "Metrobus", lines: ["D80"], minutes: 9 }] },
      { key: "b", label: "Ride the whole way", total_s: 0, minutes: 78, direct: true, chosen: false, busy_m: 337, elevator_out: true, legs: [{ mode: "ride", minutes: 78 }] },
    ],
    notes: ["Bikes aren't allowed on Metro today (July 4).", "Metro: use the elevators and a car's end doors."], note_kinds: ["warning", "rule"],
    live: { warnings: ["Elevator out at Metro Center: carry your bike on the stairs."], alerts: [TEXT], alert_items: [{ text: TEXT, lines: ["Red Line"], kinds: ["single_tracking"], keep: ["Some trains will offload at Van Ness."] }], credit: "Data: WMATA", as_of: "" },
    ...over,
  }) as unknown as TransitPlan;
const go = (over: object = {}) => ({ transit: transit(over), distance_m: 86 });

test("above the legs, nothing to open: an elevator out, bikes not allowed, an alert's headline and the sentence that cuts service", async () => {
  const screen = await render(<LegRows route={go()} />);
  assert.deepEqual([...document.querySelectorAll(".transit-warnings > li")].map(plain), ["Elevator out at Metro Center: carry your bike on the stairs.", "Bikes aren't allowed on Metro today (July 4)."]);
  const alert = document.querySelector(".service-alerts > li")!;
  const fold = alert.querySelector("details")!;
  assert.equal(fold.open, false);
  assert.equal(plain(fold.querySelector("summary")), "Red Line: single tracking · live");
  assert.equal(plain(alert.querySelector(".alert-kept")), "Some trains will offload at Van Ness.");
  assert.ok(plain(fold).includes(TEXT), "WMATA's whole words, one tap away");
  assert.ok(alert.compareDocumentPosition(document.querySelector(".leg-rows")!) & Node.DOCUMENT_POSITION_FOLLOWING, "above the legs");
  // WMATA's words are English, and read so on a page in any language.
  for (const own of alert.querySelectorAll("details > p:first-of-type, .alert-kept")) assert.deepEqual([own.getAttribute("lang"), own.getAttribute("dir")], ["en", "auto"]);
  await screen.unmount();
});

test("the reminder to check alerts is for a timetabled trip with none listed", async () => {
  const reminded = async (over: object) => {
    const screen = await render(<TransitSummary plan={transit(over)} preset="bike-transit" />);
    const said = /Check service alerts before you go\./.test(screen.text());
    await screen.unmount();
    return said;
  };
  const { live } = transit();
  assert.equal(await reminded({}), false, "the alerts are above");
  assert.equal(await reminded({ live: { ...live, alerts: [], alert_items: [] } }), true);
  assert.equal(await reminded({ live: null }), true);
  assert.equal(await reminded({ live: null, scheduled: false }), false);
});

test("a day bikes are barred from Metro: one line on the trip that parks the bike, the ban on one that does not", async () => {
  const parked = "No bikes on Metro today (July 4): park at Eastern Market.";
  const ban = "Bikes aren't allowed on Metro today (July 4).";
  const said = async (chosen: number, notes: string[]) => {
    const options = transit().options.map((option, i) => ({ ...option, chosen: i === chosen, parked_note: i === 0 ? parked : null }));
    const plan = transit({ live: null, options, notes, note_kinds: notes.map(() => "warning"), bike_blackout: true });
    const screen = await render(<LegRows route={{ transit: plan, distance_m: 86 }} />);
    const lines = [...document.querySelectorAll(".transit-warnings > li")].map(plain);
    await screen.unmount();
    assert.equal(transitSaid({ transit: plan })!.match(/Metro today/g)?.length, 1, "said once aloud too");
    return lines;
  };
  assert.deepEqual(await said(0, []), [parked]);
  assert.deepEqual(await said(1, [ban]), [ban]);
});

test("an alert with nothing to add, or from an older plan, shows whole with no fold", async () => {
  const live = transit().live!;
  const old = await render(<LegRows route={go({ live: { ...live, alert_items: undefined } })} />);
  assert.equal(document.querySelector(".service-alerts details"), null);
  assert.match(plain(document.querySelector(".service-alerts")), new RegExp(`Service alert · live${TEXT.replace(/\./g, "\\.")}`));
  await old.unmount();
});

test("the trips: lines and minutes in the fold's name and rows, an elevator out in words, one pressed", async () => {
  let picked = "";
  const screen = await render(<TransitSummary plan={transit()} preset="bike-transit" go onPick={(key) => (picked = key)} />);
  const [trips, steps] = document.querySelectorAll<HTMLDetailsElement>(".transit-go > details");
  assert.deepEqual([trips, steps].map((fold) => [plain(fold.querySelector("summary")), fold.open]), [["Trips 51 · 78 min", false], ["All steps", false]]);
  trips.open = true;
  const [a, b] = trips.querySelectorAll("button");
  assert.equal(seen(a), "A🔴 Red Line → 🚌 D8051 min");
  assert.equal(seen(b), "BRide the whole way78 min0.2 mi (0.3 km) busy Elevator out");
  assert.ok(screen.button(/^A: Red Line, bus D80, 51 min/i), "the names said, not the emoji");
  await click(b);
  assert.equal(picked, "b");
  await screen.unmount();
});

test("the steps in Go: the station, the wait and the ride, a row each with its minutes; a bike rule with them", async () => {
  const screen = await render(<TransitSummary plan={transit()} preset="bike-transit" go />);
  const rows = [...document.querySelectorAll(".step-rows > li")].map(plain);
  assert.deepEqual(rows, ["Ride 1 min", "Into the station by elevator 4 min", "Wait for the Red Line 3 min", "Red Line 16 min1 stopMetro Center · get off", "Out of the station 2 min", "Ride 2 min"]);
  assert.match(screen.text(), /Metro: use the elevators and a car's end doors\./);
  assert.match(screen.text(), /Waits are averages\./);
  await screen.unmount();
});

test("Plan: the same trips and alerts, its own steps list", async () => {
  const screen = await render(<TransitSummary plan={transit({ steps: [step({ text: "Ride 1 min to Takoma." }), RED] })} preset="bike-transit" />);
  assert.equal(document.querySelectorAll(".transit-options button").length, 2);
  assert.ok(document.querySelector(".transit-warnings"));
  assert.ok(document.querySelector(".service-alerts"));
  assert.ok(screen.get("list", "Steps, in order"));
  assert.match(screen.text(), /Ride 1 min to Takoma\./);
  await screen.unmount();
});
