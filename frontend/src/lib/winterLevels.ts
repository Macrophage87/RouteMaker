// The levels of a snow and ice report (lib/rideWinter.ts has the owner's words for the scale), apart from the menu so
// the map's marks (lib/winterMarks.ts) read them without loading it.
export type WinterLevel = 0 | 1 | 2 | 3 | 4 | 5;

/** The levels a rider reports, in the owner's order, each with its short words. */
export const WINTER_LEVELS: readonly { level: WinterLevel; label: string }[] = [
  { level: 1, label: "Some snow or ice, easy to ride around" },
  { level: 2, label: "Snow or ice, needs care" },
  { level: 3, label: "Needs studs or fat tires" },
  { level: 4, label: "Walk the bike" },
  { level: 5, label: "Impassable" },
];

/** Said on the window when a report (or a clearing) has been sent, its spot and level the detail: the reports are asked again. */
export const WINTER_SENT_EVENT = "routemaker:winter-report";

/** How often the current reports are asked again, for the map's marks and a ride's warnings, milliseconds. Our default, unmeasured. */
export const WINTER_MARKS_EVERY_MS = 5 * 60_000;
