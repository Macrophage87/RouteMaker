/**
 * The presets the public planner offers, as the SHARED API CONTRACT names them.
 *
 * The API owns what each preset does (src/core/presets.py, one module); this is
 * only the picker's list and the sentence that explains each one, so a rider
 * does not have to know the vocabulary (PLAN.md, First run).
 *
 * The words here are English, the source: what shows goes through t() (presetLabel, presetSaid, presetSummary,
 * presetDescription), so a Spanish page shows the Spanish; the ids are what is sent and kept.
 */
import { t } from "./i18n.ts";
import type { LayerKey } from "./mapViews.ts";

/**
 * The ride types that reach a place on foot, with no bike of your own (Stephen 2026-10-19): Bikeshare docks the bike
 * and walks on, and Bikeshare + walk, train or bus walks or docks too. A Metro station is then reached by its
 * nearest entrance, not the elevator a bike needs (railStations.ts, walkEntrance).
 */
export const endsOnFoot = (preset: PresetId): boolean => preset === "bikeshare" || preset === "bikeshare-transit" || onFoot(preset) || runs(preset);

/** Walk and Walk + 🚆🚌 (Stephen, 2026-11-02: "add a walk mode and a walk+transit mode"): no bike at all. */
export const ON_FOOT_PRESETS: readonly PresetId[] = ["walk", "walk-transit"];

export function onFoot(id: PresetId): boolean {
  return ON_FOOT_PRESETS.includes(id);
}

/**
 * Run (Stephen, 2026-11-02: "would run use any different routing?", "Yes, make it in its own thread"): on foot on
 * Walk's map (core/run_plan.py), at the runner's pace (lib/runPace.ts), with the hills slider, loops and a target
 * distance; no traffic slider. Followed turn by turn on foot, as Walk is.
 */
export function runs(id: PresetId): boolean {
  return id === "run";
}

export type PresetId =
  | "default"
  | "trailmaxxing"
  | "group-ride"
  | "mass-ride"
  | "mountain-goat"
  | "mountain-bike"
  | "gravel"
  | "fast"
  | "road-bike"
  | "cargo"
  | "tandem"
  | "ebike"
  | "bikeshare"
  | "novice"
  | "bike-transit"
  | "bikeshare-transit"
  | "walk"
  | "walk-transit"
  | "run"
  | "rebalance";

/**
 * The e-bike ride types (the owner, 2026-12-25: "Those should be separate settings and icons in go"): each is another
 * ride type with its motor on, a tile, name and picture of its own. What is asked for, linked and saved stays that ride
 * type and its dial, `assist` on the rider's own bike and `bike` on a share bike, so nothing older than them is broken:
 * `partsOf` takes one apart and `rideIdOf` finds the one a ride type and its dials are. Cargo's Electric assist is a
 * switch in its Ride settings, not a ride type.
 */
export type EbikeId = "bike-transit:ebike" | "bikeshare:ebike" | "bikeshare-transit:ebike" | "rebalance:ebike";

/** A ride type as the rider picks, stars and names it. */
export type RideId = PresetId | EbikeId;

export interface PresetOption<Id extends RideId = PresetId> {
  id: Id;
  /** The name as it shows; it may carry emoji (the transit types), which are never read out. */
  label: string;
  /** The name a screen reader says, where the label has emoji: "Bikeshare plus walk, train or bus". */
  spoken?: string;
  /** More words the ride type search finds it by ("transit"), never shown. */
  keywords?: string;
  /** What the ride type does today, in plain words; nothing it does not do yet. */
  description: string;
  /**
   * The gist in one short sentence, for Go's More ride types (Stephen, 2026-10-15: "a popout that
   * has all these options and explains things more"); the detail stays in `description`.
   */
  summary: string;
}

export const PRESETS: readonly PresetOption[] = [
  {
    // "Everyday", "Calm" and "Cargo" (the owner's pick of 2026-12-23) were Default, Novice and Nervous and Cargo
    // Bike: the names only, so ids, links and saved rides are as they were, and the search still finds the old names.
    id: "default",
    label: "Everyday",
    keywords: "default",
    description: "Paths and quiet streets, even if slower.",
    summary: "Paths and quiet streets.",
  },
  {
    id: "trailmaxxing",
    label: "Trailmaxxing",
    description: "The least stressful route, even if longer. Aims for your target distance. Busy streets only as a last resort.",
    summary: "The calmest route, aimed at your target distance.",
  },
  {
    id: "group-ride",
    label: "Group Ride",
    description: "A group riding with traffic. Quiet roads, fewer turns and gates.",
    summary: "A group on quiet roads with few turns.",
  },
  {
    id: "mass-ride",
    label: "Mass Ride",
    description: "A large group taking the road, no trails. Never against one-way traffic.",
    summary: "A large group taking the road at parade pace.",
  },
  {
    id: "mountain-goat",
    label: "Mountain Goat",
    description: "Picks the hilliest of a few routes. Up to half again as long.",
    summary: "Seeks out climbs for a hillier ride.",
  },
  {
    // docs/MTB-TOPO-PLAN.md, slice 6: a ride type of its own, separate from Mountain Goat (OWNER-DECISIONS 148).
    id: "mountain-bike",
    label: "Mountain Bike",
    description: "Trails at your level, joined by calm roads. Never trails closed to bikes, or mapped closed when wet.",
    summary: "Trails at your level, linked by calm roads.",
  },
  {
    id: "gravel",
    label: "Gravel",
    description: "Looks for gravel and dirt, up to a quarter longer.",
    summary: "Treats unpaved roads and trails like pavement.",
  },
  {
    id: "fast",
    // "Fast" until the owner, 2026-12-23: "Maybe call fast more direct", "Or just direct" (More direct is Go's route option).
    label: "Direct",
    keywords: "fast",
    // The owner, 2026-11-20: "Make fast faster. Have that as the subtitle, direct as possible."
    description: "Most direct, whatever the traffic.",
    summary: "As direct as possible.",
  },
  {
    // Road Bike (Stephen, 2026-11-02), replacing the Avoid gravel box: its own map, where gravel, dirt and
    // winding trails cost a road bike dear (core.presets ROAD_BIKE). Old links with the box ticked open it
    // (`AVOID_GRAVEL_BECOMES`).
    id: "road-bike",
    label: "Road Bike",
    keywords: "road bike pavement paved avoid gravel dirt",
    description: "Avoids gravel, dirt and winding trails. Fewer turns.",
    summary: "Pavement and few turns, at road-bike pace.",
  },
  {
    id: "cargo",
    label: "Cargo",
    keywords: "cargo bike",
    description: "For cargo or passengers. Gentle grades, no narrow barriers.",
    summary: "Gentle hills and no narrow barriers.",
  },
  {
    // Tandem (Stephen, 2026-11-08: "Build a tandem ride type"): a long bike for two (core.presets TANDEM).
    id: "tandem",
    label: "Tandem",
    keywords: "tandem two riders bicycle built for two",
    description: "No narrow barriers. Fewer turns, gentler hills.",
    summary: "Two riders: no narrow barriers, fewer turns.",
  },
  {
    id: "ebike",
    label: "E-bike",
    description: "Skips ways mapped closed to e-bikes. Fine with hills for a more direct route.",
    summary: "Electric assist, so hills matter less.",
  },
  {
    id: "bikeshare",
    label: "Bikeshare",
    description: "Walk to a dock, ride, walk the rest. Live dock counts, where available.",
    summary: "Walk to a dock, ride a shared bike, walk on.",
  },
  {
    // v0.7.0, Novice and Nervous (Stephen 2026-10-13), in Riding with kids' place (old links open it: PRESET_ALIASES).
    id: "novice",
    label: "Calm",
    keywords: "novice and nervous beginner kids children",
    description: "For riders new to traffic. Avoids heavy traffic, whatever the distance. Other busy streets only to skip a long detour.",
    summary: "Busy streets avoided hard, for new riders.",
  },
  {
    // TRANSIT-ASSIST (Stephen, 2026-10-12): transit is two commuting ride types, chosen like any other.
    // Renamed with emoji that evening (20:35): the emoji are aria-hidden wherever the name shows
    // (PresetName), and `spoken` is the name a screen reader hears. The ids and links are unchanged.
    id: "bike-transit",
    label: "Own Bike + 🚆🚌",
    spoken: "Own bike plus train or bus",
    keywords: "transit metro marc vre light raillink subwaylink bus rack elevator",
    description: "Only stations a bike can get into. Scheduled times; live WMATA if leaving now.",
    summary: "Your bike plus a train or bus.",
  },
  {
    id: "bikeshare-transit",
    label: "Bikeshare + 🚶🚆🚌",
    spoken: "Bikeshare plus walk, train or bus",
    keywords: "transit metro marc vre light raillink subwaylink dock",
    description: "Bikes or walks the whole way if quicker. Scheduled times; live WMATA if leaving now.",
    summary: "Bikeshare or walking plus a train or bus.",
  },
  {
    // Walk and Walk + 🚆🚌 (Stephen, 2026-11-02: "add a walk mode and a walk+transit mode"): planned as the transit
    // ride types are (core/transit.py plan_walk, plan_walk_transit), from a start and an end, on foot.
    id: "walk",
    label: "Walk",
    keywords: "foot pedestrian walking",
    description: "Sidewalks, paths and crosswalks. Turn-by-turn directions.",
    summary: "On foot, turn by turn.",
  },
  {
    id: "walk-transit",
    label: "Walk + 🚆🚌",
    spoken: "Walk plus train or bus",
    keywords: "transit foot pedestrian walking metro marc vre light raillink subwaylink",
    description: "Walks the whole way if quicker. Scheduled times; live WMATA if leaving now.",
    summary: "Walking plus a train or bus.",
  },
  {
    // Run (Stephen, 2026-11-02): planned on foot by core/run_plan.py.
    id: "run",
    label: "Run",
    keywords: "running jog jogging foot trail loop",
    description: "Trails, paths and quiet streets. Few traffic lights, lit ways after dark.",
    summary: "A run on trails and paths, turn by turn.",
  },
  {
    // REBALANCE-RIDE (Stephen, 2026-10-12): an Adventure ride type; the description is his.
    id: "rebalance",
    label: "Rebalance Ride",
    description:
      "Move a bikeshare bike from a crowded station to one that needs bikes. Rides like this can earn bikeshare reward points (Bike Angels in the Capital Bikeshare app); your points show there, not here.",
    summary: "Move a shared bike where bikes are needed.",
  },
];

const EBIKE_RIDES: readonly PresetOption<EbikeId>[] = [
  {
    id: "bike-transit:ebike",
    label: "Own E-bike + 🚆🚌",
    spoken: "Own e-bike plus train or bus",
    keywords: "transit metro marc vre light raillink subwaylink bus rack elevator electric assist",
    description: "Your own e-bike, so hills matter less. Only stations a bike can get into. Scheduled times; live WMATA if leaving now.",
    summary: "Your e-bike plus a train or bus.",
  },
  {
    id: "bikeshare:ebike",
    label: "Bikeshare e-bike",
    keywords: "electric assist",
    description: "Assisted: hills barely count and the pace is faster. It may also start from an e-bike left outside a dock.",
    summary: "A shared e-bike, so hills barely count.",
  },
  {
    id: "bikeshare-transit:ebike",
    label: "Bikeshare e-bike + 🚶🚆🚌",
    spoken: "Bikeshare e-bike plus walk, train or bus",
    keywords: "transit metro marc vre light raillink subwaylink dock electric assist",
    description: "E-bikes only, from dock to dock. Bikes or walks the whole way if quicker. Scheduled times; live WMATA if leaving now.",
    summary: "A shared e-bike or walking plus a train or bus.",
  },
  {
    id: "rebalance:ebike",
    label: "Rebalance e-bike",
    keywords: "ride electric assist",
    description: "A Rebalance Ride on an e-bike. Assisted: hills barely count and the pace is faster.",
    summary: "Move a shared e-bike where bikes are needed.",
  },
];

/** Every ride type the rider can pick, an e-bike one after the regular one. */
export const RIDES: readonly PresetOption<RideId>[] = PRESETS.flatMap((p) => [p, ...EBIKE_RIDES.filter((e) => e.id === `${p.id}:ebike`)]);

export function rideOption(id: RideId): PresetOption<RideId> | undefined {
  return RIDES.find((r) => r.id === id);
}

/** A ride type with its motor on or off: its e-bike type where it has one, else itself. */
export function withMotor(preset: PresetId, on: boolean): RideId {
  return (on && EBIKE_RIDES.find((e) => e.id === `${preset}:ebike`)?.id) || preset;
}

export function partsOf(id: RideId): { preset: PresetId; ebike: boolean } {
  const [preset, motor] = id.split(":");
  return { preset: preset as PresetId, ebike: motor !== undefined };
}

/** The ride type in use, by the plan's own ride type and its dials (or a route's: `assist` there is any motor). */
export function rideIdOf(preset: PresetId, dials: { assist?: boolean | null; bike?: string | null } | null | undefined): RideId {
  return withMotor(preset, dials?.assist === true || dials?.bike === "ebike");
}

/** The transit ride types (lib/transit.ts): a start and an end, no loop, the trip in steps. */
export const TRANSIT_PRESETS: readonly PresetId[] = ["bike-transit", "bikeshare-transit", "walk", "walk-transit"];

export function isTransit(id: PresetId): boolean {
  return TRANSIT_PRESETS.includes(id);
}

/** The ride types planned as a bikeshare trip (core.bikeshare): Bikeshare and Rebalance Ride. */
export const BIKESHARE_PRESETS: readonly PresetId[] = ["bikeshare", "rebalance"];

export function usesBikeshare(id: PresetId): boolean {
  return BIKESHARE_PRESETS.includes(id);
}

/** Ride types planned from a start and an end only (no loop, no stops): the bikeshare and transit types. */
export function twoPointsOnly(id: PresetId): boolean {
  return usesBikeshare(id) || isTransit(id);
}

export const DEFAULT_PRESET: PresetId = "default";

export function isPreset(value: unknown): value is PresetId {
  return typeof value === "string" && PRESETS.some((p) => p.id === value);
}

/** Old ride type ids that open a ride type now named otherwise (links, saved settings, GPX, My Go). */
export const PRESET_ALIASES: Readonly<Record<string, PresetId>> = { kids: "novice" };

/** A ride type id, an old one read as the ride type it became; null when it is neither. */
export function resolvePreset(value: unknown): PresetId | null {
  if (isPreset(value)) return value;
  if (typeof value === "string" && Object.hasOwn(PRESET_ALIASES, value)) return PRESET_ALIASES[value];
  return null;
}

/** As resolvePreset, and an e-bike type's own id (a favorite's). */
export function resolveRide(value: unknown): RideId | null {
  return RIDES.find((r) => r.id === value)?.id ?? resolvePreset(value);
}

export function parsePreset(value: unknown): PresetId {
  return resolvePreset(value) ?? DEFAULT_PRESET;
}

/** The name as it shows (it may carry emoji: show it with PresetName, which hides them from a screen reader). */
export function presetLabel(id: RideId): string {
  const label = rideOption(id)?.label;
  return label ? t(label) : id;
}

/** The gist as it shows, in the page's language. */
export function presetSummary(option: PresetOption<RideId>): string {
  return t(option.summary);
}

/** What the ride type does, in the page's language. */
export function presetDescription(option: PresetOption<RideId>): string {
  return t(option.description);
}

/** Whether the ride type's own name is already a ride's (Mass Ride, Group Ride, Rebalance Ride): "Mass Ride", not "Mass Ride ride". */
export function presetNamesRide(id: RideId): boolean {
  return /\bRide$/.test(rideOption(id)?.label ?? "");
}

/** The name in words, for anything said or written as plain text (announcements, shared text, aria-labels). */
export function presetSaid(id: RideId): string {
  const option = rideOption(id);
  const said = option?.spoken ?? option?.label;
  return said ? t(said) : id;
}

/** The layers of every ride type not named below. */
const EVERY_RIDE = ["stress", "water", "metro", "marc"] as const;

/**
 * The layers on the map for each ride type (the owner, 2026-12-27: "reasonable default layer settings for each ride
 * type"; which ones is our default, unmeasured), until the rider saves their own (lib/mapViews.ts RideLayers). An e-bike
 * ride type and the rider's own have their base type's; the Mass Ride map has its own switches. Walk keeps the stress
 * map, though its colors rate cycling: without it the map loses the small streets, the paths and the trails' names.
 * Rail is on for every one (the owner, 2026-12-27: "keep rail on... that's how they get around").
 */
const RIDE_LAYERS: Readonly<Partial<Record<PresetId, readonly LayerKey[]>>> = {
  "road-bike": [...EVERY_RIDE, "climbs"],
  "mountain-goat": [...EVERY_RIDE, "climbs", "topo"],
  gravel: [...EVERY_RIDE, "mtb", "topo"],
  "mountain-bike": [...EVERY_RIDE, "mtb", "topo"],
  rebalance: ["stress", "metro", "marc"],
};

export function rideTypeLayers(id: PresetId): readonly LayerKey[] {
  return RIDE_LAYERS[id] ?? EVERY_RIDE;
}

/** What they were until v0.54.0: a device from before the views is compared with these (lib/mapViews.ts viewAtLoad). */
export function oldRideTypeLayers(id: PresetId): readonly LayerKey[] {
  if (id === "gravel" || id === "mountain-bike") return [...EVERY_RIDE, "mtb", "topo"];
  return id === "mountain-goat" ? [...EVERY_RIDE, "climbs", "topo"] : EVERY_RIDE;
}

/**
 * The ride types a link or saved plan with the retired "Avoid gravel" box ticked opens as Road Bike
 * (Stephen, 2026-11-02: "Replace the box"): a rider's own bike, carrying nothing. Elsewhere the box
 * is dropped, Novice and Nervous and Trailmaxxing included: they keep their calm start and Novice's
 * protections. The same list as core.presets.AVOID_GRAVEL_BECOMES.
 */
export const AVOID_GRAVEL_BECOMES: readonly PresetId[] = ["default", "fast", "gravel", "mountain-goat"];
