/**
 * The simulated ride's window (Stephen, 2026-12-24: "a way to simulate travelling down a route ... for both testing and
 * presentations"; "the computer simulator should be an emulator of the rides"): on a computer, Start ride opens this
 * same site in a phone-sized window and hands it the planned route. This small part loads with the app; the simulator
 * itself (sim/simRide.tsx) only when one starts.
 *
 * The route is handed over in memory, on the page that opened the window, and taken once: never in an address, storage
 * or on the server. So the window opened by itself or reloaded, or a link, is always the ordinary app.
 */
import type { ReactNode } from "react";
import type { LonLat } from "./geo.ts";
import type { LeftRide } from "./rideResume.ts";
import type { RideGeoEnv } from "./rideWatch.ts";
import type { RideFix, RideModel } from "./navigate.ts";
import type { RouteNote } from "./routeNotes.ts";

/** The window's name: a second press uses the same window. */
const NAME = "routemaker-simulated-ride";
/** Its size, a large phone's (our default, unmeasured), less where the screen is smaller. */
const WIDTH = 430;
const HEIGHT = 930;
const HANDED = "routemakerSimulatedRide";

/** A simulated ride under way, as App and Ride mode see it. */
export interface SimRide {
  ride: LeftRide;
  notes: readonly RouteNote[];
  /** Its places' names, as the planner had them. */
  names: readonly { point: LonLat; name: string; label: string }[];
  /** In place of the browser's location, which is never read. */
  env: RideGeoEnv;
  /** The label, with Pause and Next turn till the ride has arrived. */
  bar(arrived: boolean): ReactNode;
  /** Ride mode's line, at the start and after each re-route: ridden from here on. */
  follow(model: RideModel): void;
  /** Ride mode's answer to Next turn: the ride placed `atM` along its line. */
  onJump: ((atM: number, fix: RideFix) => void) | null;
  /** Closes the window; where the ride is in the planner's own window, gives the page back its location, network and storage. */
  end(): void;
}

let now: SimRide | null = null;
/** The simulated ride this page is on, or null: set once as it starts. */
export const simNow = (): SimRide | null => now;
export const setSim = (sim: SimRide | null): void => void (now = sim);

type Holder = { [HANDED]?: string };

/** Opens the window with `ride` waiting for it; false where the browser opened none. Inside the press. */
export function openSimWindow(ride: string): boolean {
  const holder = window as Holder;
  holder[HANDED] = ride;
  const size = `popup,width=${Math.min(WIDTH, screen.availWidth)},height=${Math.min(HEIGHT, screen.availHeight)}`;
  const opened = window.open("/", NAME, size);
  if (!opened) delete holder[HANDED];
  return !!opened;
}

/**
 * The ride handed to this window by the page that opened it, taken so a reload finds none; null in any other window.
 * With none to ride it is the ordinary app, so it gives up the name: Simulate ride there opens a window, not itself.
 */
export function takeSimRide(): string | null {
  if (window.name !== NAME) return null;
  try {
    const holder = window.opener as Holder | null;
    const ride = holder?.[HANDED];
    if (holder && ride) {
      delete holder[HANDED];
      return ride;
    }
  } catch {
    // Opened by another site: nothing of its page can be read.
  }
  window.name = "";
  return null;
}
