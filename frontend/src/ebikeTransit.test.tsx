// An e-bike on a transit trip (the owner, 2026-12-25): Ride settings' two controls, what is asked for and linked, the
// trip's rows, and the ride itself, as the rider sees and hears them.
import { test } from "node:test";
import assert from "node:assert/strict";
import { DialsPanel } from "./DialsPanel.tsx";
import { LegRows } from "./LegRows.tsx";
import type { DockInfo, DocksAnswer } from "./lib/bikeshareDocks.ts";
import type { RouteResponse, TransitPlan, TransitStep } from "./lib/api.ts";
import { dialFields, plainPreset, startDials, type Bike, type Dials } from "./lib/dials.ts";
import { dockRunOut, pickupOutSaid } from "./lib/dockWatch.ts";
import type { LonLat } from "./lib/geo.ts";
import { ownPlan } from "./lib/ownRideTypes.ts";
import { writeGpx } from "./lib/gpx.ts";
import { parseGpx } from "./lib/gpxParse.ts";
import { planFromGpx } from "./lib/gpxPlan.ts";
import { exportOf } from "./lib/gpxText.ts";
import { requestNearest } from "./lib/nearest.ts";
import { decodePlan, encodePlan } from "./lib/planHash.ts";
import type { PresetId } from "./lib/presets.ts";
import { approachWords, legDials, rideLegOf, rideNowDials, rideTripOf, shareBikeOf } from "./lib/rideTrip.ts";
import { choose } from "./lib/rideTypeDialog.ts";
import { click, render } from "./testSupport/render.ts";

const ENDS: LonLat[] = [[-77.0063, 38.8973], [-77.0436, 38.9096]];

/** Ride settings' sliders for a ride type, each change shown as the app shows it. */
async function panel(preset: PresetId, dials: Dials = startDials(preset)) {
  const seen: Dials[] = [dials];
  const show = (now: Dials) => <DialsPanel preset={preset} dials={now} onCommit={(next) => void seen.push(next)} />;
  const screen = await render(show(dials));
  const press = async (role: string, name: string | RegExp) => {
    await click(screen.get(role, name));
    await screen.rerender(show(seen.at(-1)!));
  };
  return { screen, press, now: () => seen.at(-1)! };
}

const asked = (preset: PresetId, dials: Dials) => {
  const { bike, assist, hills } = dialFields(dials) as { bike?: Bike; assist?: boolean; hills?: number };
  return { bike, assist, hills, linked: decodePlan(encodePlan(ENDS, preset, dials)).dials };
};

test("Bikeshare + transit: classic to start, as always asked for; E-bike moves Hills, is sent and comes back from the link", async () => {
  const { screen, press, now } = await panel("bikeshare-transit");
  assert.equal((screen.get("radio", /^Classic/) as HTMLInputElement).checked, true);
  assert.equal(screen.all("checkbox", "Electric assist").length, 0, "one control for the motor");
  assert.equal(asked("bikeshare-transit", now()).bike, undefined, "the request an older app sends");
  assert.doesNotMatch(screen.text(), /outside a dock/, "every ride is dock to dock here");
  await press("radio", /^E-bike/);
  assert.equal((screen.get("radio", /^E-bike/) as HTMLInputElement).checked, true);
  const sent = asked("bikeshare-transit", now());
  assert.deepEqual([sent.bike, sent.hills, sent.linked.bike, sent.linked.ending], ["ebike", -20, "ebike", undefined]);
  await press("radio", /^Classic/);
  assert.deepEqual(now(), startDials("bikeshare-transit"), "back to the plan it always was");
});

test("Own bike + transit: Electric assist off to start; on, it moves Hills, is sent and comes back from the link", async () => {
  const { screen, press, now } = await panel("bike-transit");
  assert.equal(screen.all("radio", /^E-bike/).length, 0);
  assert.equal(asked("bike-transit", now()).assist, undefined);
  assert.match(screen.text(), /resets the Hills slider/, "said before it is pressed");
  await press("checkbox", "Electric assist");
  assert.equal((screen.get("checkbox", "Electric assist") as HTMLInputElement).checked, true);
  assert.match(screen.text(), /Your choice also resets the Hills slider\./);
  const sent = asked("bike-transit", now());
  assert.deepEqual([sent.assist, sent.hills, sent.linked.assist], [true, startDials("ebike").hills, true]);
  await press("checkbox", "Electric assist");
  assert.deepEqual(now(), startDials("bike-transit"));
});

test("from E-bike or an assisted Cargo, Own bike + transit starts with the motor on; from any other ride type, off", () => {
  const on = startDials("bike-transit", null, null, true);
  assert.deepEqual(choose("bike-transit", null, startDials("ebike"), "ebike"), on);
  assert.deepEqual(choose("bike-transit", null, startDials("cargo", "cargo", null, true), "cargo"), on);
  assert.deepEqual(choose("bike-transit", null, startDials("default"), "default"), startDials("bike-transit"));
  assert.equal(choose("bikeshare-transit", null, startDials("ebike"), "ebike").bike, undefined, "a share bike is not theirs");
});

test("a detour from a transit trip rides as E-bike on an own e-bike, else as Everyday", () => {
  assert.equal(plainPreset(startDials("bike-transit", null, null, true), "bike-transit"), "ebike");
  assert.equal(plainPreset(startDials("bike-transit"), "bike-transit"), "default");
});

test("Cargo's Electric assist still leaves its Hills where they are", async () => {
  const { press, now } = await panel("cargo", { ...startDials("cargo"), hills: 15 });
  await press("checkbox", "Electric assist");
  assert.deepEqual([now().assist, now().hills], [true, 15]);
});

test("changing ride type keeps the e-bike where the new one has it, and the rider's own ride type keeps it apart", () => {
  const ebike = startDials("bikeshare", null, null, false, "ebike");
  assert.equal(choose("bikeshare-transit", null, ebike).bike, "ebike");
  assert.equal(choose("bike-transit", null, ebike).bike, undefined);
  const plain = startDials("bikeshare-transit");
  assert.notEqual(ownPlan("bikeshare-transit", { ...plain, bike: "ebike" }), ownPlan("bikeshare-transit", plain));
});

// --- The trip -------------------------------------------------------------------------------------------------------

const KX = 111_195 * Math.cos((38.9 * Math.PI) / 180);
const at = (east: number, north: number): LonLat => [-77.05 + east / KX, 38.9 + north / 111_195];
const step = (s: Partial<TransitStep>): TransitStep =>
  ({ text: "", seconds: 60, wait_s: 0, to: null, lines: [], with_bike: false, route_line: false, coordinates: [], ...s }) as TransitStep;
const METRO = step({ mode: "metro", system: "Metro", to: "Federal Triangle", lines: ["Orange Line"], text: "Board the Orange Line.", coordinates: [at(1000, 0), at(5000, 4000)] });

/** Walk to a dock, ride to the train, and a share bike on from it: `bike` as the planner's steps name it. */
function shareTrip(bike: Bike): RouteResponse {
  const word = bike === "ebike" ? "an e-bike" : "a classic bike";
  const steps = [
    step({ mode: "take", to: "4th & E St NW", bike, text: `Walk 5 min to the bikeshare dock at 4th & E St NW and take ${word}.`, coordinates: [at(0, -400), at(0, 0)] }),
    step({ mode: "bikeshare", to: "Eastern Market", route_line: true, text: "Ride the bikeshare bike 4 min and dock it at Eastern Market." }),
    METRO,
    step({ mode: "take", to: "12th & Pennsylvania", bike, text: `Walk 1 min to the bikeshare dock at 12th & Pennsylvania and take ${word}.`, coordinates: [at(5000, 4000), at(5050, 4000)] }),
    step({ mode: "bikeshare", to: "14th & F", text: "Ride the bikeshare bike 3 min and dock it at 14th & F.", coordinates: [at(5050, 4000), at(5800, 4000)] }),
  ];
  return route("bikeshare-transit", steps, bike === "ebike");
}

function route(preset: PresetId, steps: TransitStep[], assist: boolean): RouteResponse {
  return {
    preset, geometry: { type: "LineString", coordinates: [at(0, 0), at(1000, 0)] }, distance_m: 1000, duration_s: 240, stress_spans: [], leg_ends: [1], dials: { assist },
    transit: { mode: preset, key: "k", options: [], steps, departure: null, credits: [], notes: [], live: null } as unknown as TransitPlan,
  } as unknown as RouteResponse;
}

const TRIP = [at(0, -400), at(5800, 4000)];

test("the trip's rows name the bike at each dock", async () => {
  for (const [bike, word] of [["ebike", "E-bike"], ["classic", "Classic bike"]] as const) {
    const screen = await render(<LegRows route={shareTrip(bike) as never} />);
    const rows = [...screen.container.querySelectorAll("ol.leg-rows > li")].map((li) => li.textContent ?? "");
    assert.deepEqual(rows.filter((row) => row.includes(word)).length, 2, rows.join("\n"));
    await screen.unmount();
  }
});

test("Ride says an e-bike at the dock, before the train and after it, and a classic still a classic", () => {
  const trip = rideTripOf(shareTrip("ebike"), TRIP)!;
  assert.match(approachWords(trip.approach!, null).shown, /^Walk to 4th & E St NW/);
  assert.equal(trip.approach!.reached, "At 4th & E St NW. Take an e-bike.");
  assert.equal(trip.shareDocks!.bike, "ebike");
  assert.equal(rideTripOf(shareTrip("classic"), TRIP)!.approach!.reached, "At 4th & E St NW. Take a classic bike.");
  assert.equal(rideTripOf(shareTrip("classic"), TRIP)!.shareDocks!.bike, "classic");
});

const docks = (classic: number, ebikes: number) => async (): Promise<DocksAnswer> => ({
  availability: "live", as_of: null, free_bikes: [], operators: [], credit: [],
  docks: [{ id: "a", name: "4th & E St NW", lon: at(0, 0)[0], lat: at(0, 0)[1], classic, ebikes, docks: 4, closed: false } as DockInfo],
});

test("a dock with classic bikes only is no e-bike's, and not empty for a classic", async () => {
  const look = (bike: Bike, classic: number, ebikes: number) => {
    const watched = rideTripOf(shareTrip(bike), TRIP)!.shareDocks!;
    return dockRunOut("pickup", watched.pickup!, watched.bike, new Set(), docks(classic, ebikes));
  };
  assert.equal(await look("ebike", 5, 0), 0);
  assert.equal(await look("classic", 5, 0), null);
  assert.equal(await look("ebike", 0, 5), null);
  assert.equal(await look("classic", 0, 5), 0);
  assert.equal(pickupOutSaid("4th & E St NW", "ebike"), "No e-bikes at 4th & E St NW now.");
});

test("a ride's own requests keep the e-bike: a re-plan of the line, the trip checked again, and the ride after the train", () => {
  const dials = startDials("bikeshare-transit", null, null, false, "ebike");
  const planned = shareTrip("ebike");
  assert.equal(shareBikeOf(planned, dials), "ebike");
  // The line re-planned: the E-bike ride type at the share e-bike's own pace.
  const leg = rideLegOf(planned, TRIP, false);
  assert.equal(leg.preset, "ebike");
  const replan = dialFields(legDials(dials, leg.preset, "ebike")) as Record<string, unknown>;
  assert.deepEqual([replan.bike, replan.assist, replan.cycling_speed_kmh], [undefined, undefined, 20]);
  // The trip's check, and the trip on from a train that another one follows.
  assert.equal(rideNowDials(dials).bike, "ebike");
  assert.equal(legDials(dials, "bikeshare-transit").bike, "ebike");
  // The ride after the last train: Bikeshare, with an e-bike.
  assert.equal(leg.trip!.rest!.preset, "bikeshare");
  assert.equal(legDials(dials, "bikeshare", "ebike").bike, "ebike");
});

test("an own e-bike's legs are the E-bike ride type's, and a share bike after parking it is a classic", () => {
  const dials = startDials("bike-transit", null, null, true);
  const steps = [step({ mode: "ride", to: "Eastern Market", route_line: true }), METRO, step({ mode: "ride", text: "Ride 3 min.", coordinates: [at(5000, 4000), at(5800, 4000)] })];
  const leg = rideLegOf(route("bike-transit", steps, true), TRIP, false);
  assert.deepEqual([leg.preset, leg.trip!.rest!.preset], ["ebike", "ebike"]);
  assert.deepEqual([legDials(dials, "ebike").assist, legDials(dials, "ebike").hills], [false, startDials("ebike").hills]);
  assert.equal(legDials(dials, "bike-transit").assist, true, "the trip checked again");
  const plain = rideLegOf(route("bike-transit", steps, false), TRIP, false);
  assert.deepEqual([plain.preset, plain.trip!.rest!.preset], ["default", "default"]);
  const after = legDials(dials, "bikeshare");
  assert.deepEqual([after.assist, after.bike, after.hills], [false, undefined, startDials("bikeshare").hills]);
});

test("a GPX file of an e-bike trip opens on the e-bike again", () => {
  const answered = { stress: 80, hills: -20, when: null, carrying: null, assist: true };
  const opened = (preset: PresetId) => planFromGpx(parseGpx(writeGpx(exportOf({ ...route(preset, [], true), climb_m: 0, descent_m: 0, attribution: [], dials: answered } as never, ENDS)))).dials;
  assert.deepEqual([opened("bikeshare-transit")?.bike, opened("bikeshare-transit")?.assist], ["ebike", undefined]);
  assert.deepEqual([opened("bike-transit")?.bike, opened("bike-transit")?.assist], [undefined, true]);
});

test("the way to the nearest water on an own e-bike is ridden as E-bike, else as Everyday", async () => {
  const sent = async (assist: boolean) => {
    let body: Record<string, unknown> = {};
    const place = { id: "n1", kind: "water" as const, point: at(100, 0), title: "Water", details: [] };
    await requestNearest(at(0, 0), [place], "bike-transit", startDials("bike-transit", null, null, assist), async (_url: string, init: RequestInit) => {
      body = JSON.parse(String(init.body)) as Record<string, unknown>;
      return new Response("{}", { status: 500 });
    });
    return [body.preset, body.assist, body.hills];
  };
  assert.deepEqual(await sent(true), ["ebike", undefined, startDials("ebike").hills]);
  assert.deepEqual(await sent(false), ["default", undefined, 0]);
});
