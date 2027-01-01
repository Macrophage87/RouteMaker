/**
 * What the dials panel and the route summary show, decided here rather than
 * in the components so it is tested without a browser (the lane has no DOM
 * harness; mutation review r1, UI1-UI5: hiding the traffic-tolerant warning,
 * unlocking Mass Ride's traffic slider or letting its hills slider seek all
 * went unnoticed while the decisions lived in DialsPanel.tsx and
 * FacilityBreakdown.tsx).
 */
import {
  AVOID_MAX_SPAN_M,
  METRES_PER_MILE,
  milesRange,
  SEEK_MAX_SPAN_M,
  formatDistance,
  formatPerMile,
  formatRoughDistance,
} from "./format.ts";
import { runs, withMotor, type PresetId } from "./presets.ts";
import { t } from "./i18n.ts";
import { metricFirst } from "./units.ts";
import { GRAVEL_HINT, GRAVEL_LABEL, MTB_GRAVEL_HINT, PAVED_HINT, PAVED_LABEL, offersSurface, offersTrails, surfaceOf, type Surface } from "./surface.ts";
import { MTB_LEVEL_OPTIONS, isMtb } from "./mtbMode.ts";
import {
  HILLS_MIN,
  RIDE_SIZE_DEFAULT,
  RIDE_SIZE_MAX,
  RIDE_SIZE_MIN,
  RIDE_SIZE_STEP,
  offersRideSize,
  rideSizeOf,
  DEFAULT_CEILING_RATIO,
  targetCeilingRatio,
  TARGET_MAX_M,
  RUN_TARGET_MAX_M,
  TARGET_MIN_M,
  STRESS_MAX,
  STRESS_MIN,
  TRAFFIC_TOLERANT_WARNING,
  calmRate,
  hillsMax,
  hillsWords,
  seeksClimbs,
  offersAssist,
  offersStopsAndTurns,
  TURN_SECONDS_MAX,
  TURN_SECONDS_STEP,
  BEND_WEIGHT_MAX,
  fitBendWeight,
  fitTurnSeconds,
  offersBends,
  turnSecondsOf,
  fitWaitWeight,
  ownWaitWeight,
  waitWeightOf,
  WAIT_WEIGHT_MAX,
  fitSharpTurnWeight,
  WEIGHT_STEP,
  offersTargetDistance,
  startDials,
  trailsAreOff,
  trailsOffLocked,
  stressMax,
  stressWords,
  warnsTrafficTolerant,
  type Dials,
  worthRatio,
  LT1_GRADE_MAX_PCT,
  LT1_GRADE_MIN_PCT,
  hillsAtGrade,
  hillsGradePosition,
} from "./dials.ts";

export interface SliderView {
  min: number;
  max: number;
  /** The slider's step; absent is 5. */
  step?: number;
  /**
   * Where the slider shows another scale than the dial's own: the dial's value on the slider,
   * and back. The Hills slider shows grade percent (Stephen, 2026-10-23: "Can the slider
   * positions just be percent?").
   */
  scale?: { toSlider: (value: number) => number; fromSlider: (position: number) => number };
  words: string;
  /** What a screen reader hears for the value, where `words` leaves something only the eye sees. */
  spoken?: string;
  ends: [string, string, string];
  disabled: boolean;
  /** Its description, under it: kept short (DESCRIPTION_MAX_CHARS) where it can be. */
  note?: string;
  /**
   * The note in full, where the line shown is its short form (P10): read as the slider's description and shown
   * behind the row's (i), so nothing is lost by the shorter line.
   */
  noteSaid?: string;
  /** The detail, under a "How this works" disclosure, not read on every step. */
  how?: string;
}

export interface PanelView {
  /** Cargo Bike's electric-assist toggle. */
  assistToggle: boolean;
  /** The note under the toggle, while assist is on. */
  assistNote: boolean;
  traffic: SliderView;
  /** The traffic-tolerant warning under the traffic slider, or null. */
  warning: string | null;
  hills: SliderView;
  /** Mass Ride's "Anticipated ride size" (PLAN items 128, 129, 139), or null on any other ride type. */
  rideSize: SliderView | null;
  /** The "Target distance" number input, or null where the traffic slider is not at the top. */
  target: TargetView | null;
  /** The "Keep to roads, not trails" switch (OWNER-DECISIONS 463, 463b), on every ride type. */
  trailsOff: TrailsOffView;
  /**
   * The Surface picker (lib/surface.ts; the owner, 2026-11-21), on a bike of the rider's own but Road Bike and Mountain
   * Bike; null on any other ride type. Easy MTB trails (the owner, 2026-11-08) is its third choice on Default and
   * Trailmaxxing.
   */
  surface: SurfaceView | null;
  /** "Waiting at lights and stops" (the owner, 2026-11-20), on a bike of the rider's own; null on any other ride type. */
  waits: SliderView | null;
  /** "Turns at junctions", on the same ride types; null on any other. */
  turns: SliderView | null;
  /** "Sharp bends", on the same ride types but Mass Ride; null on any other. */
  bends: SliderView | null;
  /** Where "Back to this ride type's settings" goes, or null when already there. */
  reset: Dials | null;
}

/**
 * Waiting at lights and stops (the owner, 2026-11-20: "Especially for pleasure and training rides, being able to spend
 * that time riding and not waiting at a light is what matters"). API `wait_weight`, link `waits`.
 */
export const WAITS_LABEL = (): string => t("Waiting at lights and stops");
export const WAITS_NOTE = (): string => t("1 second waiting counts as this many riding.");
export const WAITS_HOW = (): string =>
  t("Covers signals, stop signs and gaps in traffic. Higher means fewer stops, even if a little longer. Wait times shown stay the real ones. Starts at the ride type's own weight. At 5x, a red light counts its most.");
/** One slider for every turn (Stephen, 2027-01-01: "the turns slider should be for all turn tolerance", "turns at junction"), on roads and trails alike. API `turn_cost_s`, link `turns`. */
export const TURNS_LABEL = (): string => t("Turns at junctions");
export const TURNS_NOTE = (): string => t("A turn counts as this much more riding.");
export const TURNS_HOW = (): string =>
  t("Higher means fewer turns, even if a little longer. Sharp turns and U-turns count more. At 0, turns are free. Starts at the ride type's own.");
/** Bends too tight to ride at speed (Stephen, 2027-01-01), on roads and trails alike. API `bend_weight`, link `bends`. */
export const BENDS_LABEL = (): string => t("Sharp bends");

/** "2x": the weight as the slider says it. */
export function waitsWords(weight: number): string {
  return t("{weight}x", { weight });
}

export function waitsView(preset: PresetId, weight: number): SliderView {
  const own = ownWaitWeight(preset);
  return {
    min: own,
    max: WAIT_WEIGHT_MAX,
    step: WEIGHT_STEP,
    // What the number is (the owner, 2026-11-21: "make the multiple indicate that it's what you're expecting the app to
    // use. The expected slowdown/stop").
    words: t("{weight}x the expected stop", { weight }),
    // The real numbers at the ends (the owner, 2026-11-21: "what's the top what's the end ... The others want an actual
    // number"); Traffic keeps its words.
    ends: [waitsWords(own), "", waitsWords(WAIT_WEIGHT_MAX)],
    disabled: own >= WAIT_WEIGHT_MAX,
    note: WAITS_NOTE(),
    how: WAITS_HOW(),
  };
}

export function turnsView(seconds: number): SliderView {
  return {
    min: 0,
    max: TURN_SECONDS_MAX,
    step: TURN_SECONDS_STEP,
    words: t("{n} sec", { n: seconds }),
    ends: [t("{n} sec", { n: 0 }), "", t("{n} sec", { n: TURN_SECONDS_MAX })],
    disabled: false,
    note: TURNS_NOTE(),
    how: TURNS_HOW(),
  };
}

export function bendsView(weight: number): SliderView {
  return {
    min: 0,
    max: BEND_WEIGHT_MAX,
    step: WEIGHT_STEP,
    words: weight === 0 ? t("Off") : waitsWords(weight),
    ends: [t("Off"), "", waitsWords(BEND_WEIGHT_MAX)],
    disabled: false,
    note: t("Each second lost slowing for a bend counts as this many riding."),
    how: t("For bends too tight to ride at speed. Sweeping curves are free. Higher looks for a way round, but traffic still comes first. How fast a bend can be ridden is our estimate, not measured."),
  };
}

/** The "Target distance" dial (OWNER-DECISIONS 256, 271), in miles first, kilometres in brackets. */
export interface TargetView {
  label: string;
  /** What the input holds, in miles to a tenth; empty is the default. */
  value: string;
  min: number;
  max: number;
  /** The rule for an entry the planner will not take, as words (not a colour). */
  rule: string;
  /** Under the input, and its description: what it does, and what is set (short). */
  hint: string;
  /** The detail, under a "How this works" disclosure: not read on every focus. */
  how?: string;
}

/** The "Keep to roads, not trails" switch: on and unchangeable on Mass Ride, the rider's on any other ride type. */
export interface TrailsOffView {
  label: string;
  checked: boolean;
  /** Always on (Mass Ride): the switch stays in the Tab order, but a press changes nothing. */
  locked: boolean;
  /** Its description, read on focus: short, in plain words. */
  hint: string;
  /** What exactly is left out, under "How this works": read when opened. */
  how: string;
  /** Read after "How this works", not shown, to tell its disclosure from the other dials' ones. */
  howAbout: string;
}

/** The Surface picker: its choice, its choices smoothest first, and what each does for the row's (i). */
export interface SurfaceView {
  value: Surface;
  /** Easy MTB trails is left out while Keep to roads is on, which wins. */
  options: readonly (readonly [Surface, string])[];
  info: readonly (readonly [string, string])[];
}

/** The owner, 2026-11-08: "allow trailmaxxing to use MTB trails too", opt in, "And default". API `easy_mtb`, link `easymtb`. */
export const EASY_MTB_LABEL = (): string => t("Easy MTB trails");
export const EASY_MTB_LOCKED_HINT = (): string => t("Not used while Keep to roads is on.");
export const EASY_MTB_HOW = (): string =>
  t("Uses the off-road map, as Gravel does. Allows mountain-bike trails rated 0, 1 or not rated. Rated 2 or harder: left out where there is a way round. If one is still used, the route says so. Dirt can be muddy after rain.");

/**
 * Mountain Bike's "ATV trails" (the owner, 2026-12-24: "Have a switch, by default off to add atv trails too"), in Plan
 * alone so Go stays simple. API `atv_trails`, link `atv`. Off: no route uses them (core/routing.py atv_trails).
 */
export const ATV_TRAILS_LABEL = (): string => t("ATV trails");
/** The (i) button's subject, in English: InfoButton words it in the page's language. */
export const ATV_TRAILS_ABOUT = "ATV trails";
export const ATV_TRAILS_INFO = (): string => t("Shared with ATVs and dirt bikes; a permit may be required.");
/** By the switch, while the live map is too old for it (lib/atvTrails.ts). */
export const ATV_TRAILS_WAIT = (): string => t("Starts with the next map update.");

/** OWNER-DECISIONS 463b: checked is roads only. The link and API keep `trailsoff` / `trails_off`. */
export const TRAILS_OFF_LABEL = (): string => t("Keep to roads, not trails");
/**
 * What "trails" means, as the no-trail graph builds it (`pipeline.variants.inject`,
 * `TRAIL_CLASS_HIGHWAY`): every way tagged cycleway, footway, path, pedestrian,
 * bridleway or steps is left out, whatever its bicycle tag, plus the roadways of
 * bridges that are ridden by their side path (Chain Bridge, the George Mason span,
 * the Wilson Bridge). What stays is every street and road bikes may use.
 */
export const TRAILS_OFF_HINT = (): string => t("No bike paths, trails or stairs. Can use the Key and Memorial Bridge roadways.");
export const TRAILS_OFF_LOCKED_HINT = (): string => `${t("A mass ride always keeps to roads.")} ${TRAILS_OFF_HINT()}`;
/** The (i) button's subject, in English: InfoButton words it in the page's language. */
export const TRAILS_OFF_HOW_ABOUT = (): string => "keep to roads";
export const TRAILS_OFF_HOW = (): string =>
  t("Skipped: bike paths, trails, sidewalks, boardwalks, pedestrian streets, bridle paths and stairs, even if signed for bikes. Also skipped: bridges with only a side path for bikes, such as Chain Bridge. Kept: unpaved farm and forest roads, and painted bike lanes, with no extra credit. Never against one-way traffic. No route where roads alone cannot join your points.");

/** The target is typed in miles, or in kilometres in metric mode (lib/units.ts). */
export const TARGET_LABEL = (): string => metricFirst() ? t("Target distance (km)") : t("Target distance (miles)");
const typedUnitM = (): number => (metricFirst() ? 1000 : METRES_PER_MILE);

/** The input's text for a length in metres: miles (or km) to a tenth, no trailing ".0"; empty for none. */
export function targetText(metres: number | undefined): string {
  if (metres === undefined) return "";
  const figure = Math.round((metres / typedUnitM()) * 10) / 10;
  return String(figure);
}

/** Metres for what was typed in miles (or km), or undefined for empty (the default); null where it is not a usable entry. */
export function parseTarget(text: string, maxM: number = TARGET_MAX_M): number | undefined | null {
  const trimmed = text.trim().replace(metricFirst() ? /\s*(km|kilometers?|kilometres?)$/i : /\s*(mi|miles)$/i, "");
  if (trimmed === "") return undefined;
  if (!/^\d+(\.\d+)?$/.test(trimmed)) return null;
  const metres = Math.round(Number(trimmed) * typedUnitM());
  return metres >= TARGET_MIN_M && metres <= maxM ? metres : null;
}

const runTargetMaxTyped = (): number => Math.floor(RUN_TARGET_MAX_M / typedUnitM());
export const parseRunTarget = (text: string): number | undefined | null => parseTarget(text, RUN_TARGET_MAX_M);

const TARGET_MIN_MILES = Math.ceil((TARGET_MIN_M / METRES_PER_MILE) * 10) / 10;
const TARGET_MAX_MILES = Math.floor(TARGET_MAX_M / METRES_PER_MILE);
/** The input's own bounds, in the unit typed. */
const targetMinTyped = (): number => Math.ceil((TARGET_MIN_M / typedUnitM()) * 10) / 10;
const targetMaxTyped = (): number => Math.floor(TARGET_MAX_M / typedUnitM());

/** A description is read on every focus, so it is kept under this many characters (the a11y review's N1). */
export const DESCRIPTION_MAX_CHARS = 150;

export function targetView(dials: Dials, preset?: PresetId): TargetView {
  const set = dials.targetDistanceM;
  // One short sentence or two as the description; the ordering detail is under
  // "How this works" (`how`), read only when opened. Novice and Nervous has no distance limit of its own
  // (Stephen 2026-12-11: "No cap"), so with no target it says so (core.presets: its `ceiling_ratio` is None).
  const hint =
    set === undefined
      ? preset === "novice"
        ? t("Optional: aims for the calmest route within this. Empty: no limit.")
        : t("Optional: aims for the calmest route within this. Empty: up to {ratio} times the usual route.", { ratio: DEFAULT_CEILING_RATIO })
      : t("Optional: aims for the calmest route within {distance}. Never past {limit}.", { distance: formatDistance(set), limit: formatDistance(set * targetCeilingRatio(preset)) });
  return {
    label: TARGET_LABEL(),
    value: targetText(set),
    min: targetMinTyped(),
    max: targetMaxTyped(),
    rule: t("Enter {range}, or leave it empty.", { range: milesRange(TARGET_MIN_MILES, TARGET_MAX_MILES, TARGET_MIN_M, TARGET_MAX_M) }),
    hint,
    how: TARGET_HOW(preset),
  };
}

/** Run's target distance (2026-11-02): with Make it a loop and the start alone, a loop about that long. */
export function runTargetView(dials: Dials): TargetView {
  return {
    ...targetView(dials),
    max: runTargetMaxTyped(),
    rule: t("Enter {range}, or leave it empty.", { range: milesRange(TARGET_MIN_MILES, Math.floor(RUN_TARGET_MAX_M / METRES_PER_MILE), TARGET_MIN_M, RUN_TARGET_MAX_M) }),
    hint: RUN_TARGET_HINT(),
    how: RUN_TARGET_HOW(),
  };
}

export const RUN_TARGET_HINT = (): string => t("Optional: the most trail within this. With Make it a loop and only a start: a loop about this long.");
export const RUN_TARGET_HOW = (): string => t("With stops, each part gets its share of the target. It takes the most trail and fewest traffic lights within that. With only a start and Make it a loop, it tries 6 directions. Loops within 12% of the target come first. Then the least repeated ground, then the most trail and fewest traffic lights.");

/**
 * Run's hills (2026-11-02): the slider's left half, from not minding climbs (the middle) to avoiding them, as
 * Valhalla's walking `use_hills` reads it (core/presets.py use_hills_for). A runner's climbs are not a bike's gears, so
 * the slider shows words, not grades.
 */
export function runHillsView(hills: number): SliderView {
  return {
    min: HILLS_MIN,
    max: 0,
    words: hills <= -67 ? t("Avoids climbs") : hills < -20 ? t("Fewer climbs") : t("Doesn't mind hills"),
    ends: [t("Avoid hills"), "", t("Doesn't mind hills")],
    disabled: false,
    note: RUN_HILLS_NOTE(),
  };
}

export const RUN_HILLS_NOTE = (): string => t("Left keeps the run off climbs where a flatter way is near.");

/** The target's "How this works" (OWNER-DECISIONS 258-262, 267, 271, 287(2), 287(3), 435). */
export const TARGET_HOW = (preset?: PresetId): string =>
  t("First: the fewest heavy-traffic roads and very high stress junctions. Then: the fewest busy roads and higher stress junctions. Then: the shortest. Up to your target, each extra mile must avoid a tenth of a mile of busy road. Goes past your target only to avoid enough busy road, never past {ratio} times it. If even the calmest route is over your target, the summary says how far.", { ratio: targetCeilingRatio(preset) });

export const MASS_RIDE_TRAFFIC_NOTE = (): string =>
  t("Takes the most direct road, not side streets.");
/**
 * What the top of the traffic slider does (OWNER-DECISIONS 163, 164): past the
 * old top it stops pricing the router's own roads harder and starts searching
 * for calmer, longer routes, and says so before it plans one.
 */
export function calmNote(stress: number, _preset?: PresetId): string | undefined {
  // What the score's rate accepts, capped by the worth bar every longer route must meet
  // (OWNER-DECISIONS 435, "One rule": `worthRatio`).
  const rate = Math.min(calmRate(stress), worthRatio(stress));
  if (calmRate(stress) <= 0) return undefined;
  // The top (OWNER-DECISIONS 256, 257, 271): no rate; the least stressful route towards
  // the target distance, within its ceiling (1.25 times the target, 1.6 on Trailmaxxing, or 1.6 times the
  // usual route with none). The order it weighs things in is CALM_HOW(), under "How
  // this works": this is the slider's description, read at every step (the a11y review's N1).
  if (stress >= STRESS_MAX) {
    return t("Calmest: the least stressful route, within a distance limit. The summary says how much longer it is.");
  }
  // Short sentences (a11y review of integrate-2: one 49-word sentence, which
  // changes at every step and is the slider's description).
  return t("Rides up to about {rate} extra to avoid a mile of busy road (LTS 3). Heavy traffic (LTS 4): twice that. Roads best avoided: 3 times that. The route can be many times the straight-line distance. The summary says how much longer it is.", { rate: formatPerMile(rate) });
}

/**
 * The note's line as shown (P10): one short line under the slider. The full sentence (`calmNote`) is read as the
 * slider's description and shown behind its (i).
 */
export function calmNoteShort(stress: number, preset?: PresetId): string | undefined {
  const full = calmNote(stress, preset);
  if (full === undefined || stress >= STRESS_MAX) return full;
  const rate = Math.min(calmRate(stress), worthRatio(stress));
  return t("Calm detour: up to {rate} extra per busy mile avoided.", { rate: formatPerMile(rate) });
}

/** The top of the traffic slider's (i): the order it weighs things in. */
export const CALM_HOW = (preset?: PresetId): string =>
  t("First: avoids heavy-traffic roads (LTS 4) and very high stress junctions. Second: avoids busy roads (LTS 3) and higher stress junctions. Third: follows the Hills slider. Last: takes the shorter way. A quiet street counts the same as a trail. On Trailmaxxing, Cargo with passengers and Tandem, low-stress streets (LTS 2) count a little extra. The Calm ride type treats every road as one step busier, with no distance limit unless you set a target. Others stop at {target} times your target, or {usual} times the usual route with none.", { target: targetCeilingRatio(preset), usual: DEFAULT_CEILING_RATIO });

export const MASS_RIDE_HILLS_NOTE = (): string =>
  t("Doesn't look for climbs: parade pace is too slow to balance on one.");
export const SEEK_NOTE = (): string =>
  t("Compares a few routes for climbs, up to half again as long. Needs just a start and an end, up to {span} apart.", { span: formatRoughDistance(SEEK_MAX_SPAN_M) });
/** At the top of the traffic slider seeking climbs only breaks ties (OWNER-DECISIONS 298(3)). */
export const SEEK_CALM_NOTE = (): string =>
  t("Climbs only choose between equally calm routes.");
/** "Fine with hills", the right half on every ride type but Mountain Goat (FOLLOWUP-HILLS-TOLERATE, OWNER-DECISIONS 242). */
export const TOLERATE_NOTE = (): string =>
  t("Climbs up to this grade cost only their time. A shorter, hillier route wins where it is quicker, never a busier one. Needs just a start and an end, up to {span} apart.", { span: formatRoughDistance(AVOID_MAX_SPAN_M) });
/** At the top of the traffic slider the stress order decides; its distance counts each climb's time. */
export const TOLERATE_CALM_NOTE = (): string =>
  t("Calmest route decides; climbs cost their time.");
export const AVOID_NOTE = (): string =>
  t("Climbs cost the time they take. Past this grade, steeper and longer climbs cost more. On some ride types, so do long steep descents. Compares a few routes, for a start and an end up to {span} apart.", { span: formatRoughDistance(AVOID_MAX_SPAN_M) });
/** Each hills note's one line as shown (P10); the note in full is read and is behind the row's (i). */
export const HILLS_NOTE_SHORT = (): ReadonlyMap<string, string> => new Map([
  [SEEK_NOTE(), t("Looks for climbs, on routes up to half again as long.")],
  [TOLERATE_NOTE(), t("Climbs up to this grade cost only their time.")],
  [AVOID_NOTE(), t("Grades past this one cost extra.")],
]);
/**
 * The Hills slider's help (Stephen, 2026-10-23): "have the rider estimate the steepest they can climb for several
 * minutes without any labored breating using their lowest gears. If they are metric people then say upper end of
 * Zone 2 Power (75% FTP)", "And just leave as is and adjust if not sure", and "Just make it clear that while we're
 * using an FTP model, were just basing it on a comfortable climb grade". The slider sets that grade
 * (`routemaker.hill_cost.lt1_grade_for`).
 */
export const HILLS_HOW = (): string =>
  t("Set the steepest grade you can climb for several minutes in your lowest gears, without labored breathing. If unsure, leave it and adjust after a ride or two. Every climb counts as the time it takes. Past this grade it counts for more, and pushing the bike is the last resort. With a power meter: the grade you climb at the top of Zone 2, 75% of FTP.");

/**
 * The panel for a ride type, the committed dials, and the position being
 * dragged (`draft`, which is what the words and the warning follow).
 */
export function panelView(preset: PresetId, dials: Dials, draft: Dials = dials): PanelView {
  const locked = stressMax(preset) === 0;
  const seek = hillsMax(preset) > 0;
  const climbs = seeksClimbs(preset);
  // The ride type's start for what the bike carries, at the ride time and
  // with the assist the rider chose: going back resets the sliders only.
  const plain = startDials(preset, dials.carrying, dials.when, dials.assist, dials.bike ?? null);
  // A Mass Ride hides Make it a loop and keeps it for the next ride type
  // (OWNER-DECISIONS 374): there it is no moved setting, and Reset keeps it.
  const hiddenLoop = preset === "mass-ride" && dials.loop === true;
  // Every other choice (the trails, the surface, Leave at, the party, how an e-bike ends) stays as the rider set it.
  const { waitWeight: _w, sharpTurnWeight: _s, fewerTurns: _f, turnSeconds: _u, bendWeight: _b, targetDistanceM: _t, rideSize: _r, loop: _l, outAndBack: _o, ...kept } = dials;
  const start: Dials = { ...kept, stress: plain.stress, hills: plain.hills, ...(hiddenLoop ? { loop: true } : {}) };
  const moved =
    fitWaitWeight(preset, dials.waitWeight) !== undefined ||
    fitSharpTurnWeight(preset, dials.sharpTurnWeight) !== undefined ||
    (dials.fewerTurns === true && offersStopsAndTurns(preset)) ||
    fitTurnSeconds(preset, dials.turnSeconds) !== undefined ||
    fitBendWeight(preset, dials.bendWeight) !== undefined ||
    dials.stress !== start.stress ||
    dials.hills !== start.hills ||
    dials.targetDistanceM !== undefined ||
    (dials.loop === true && !hiddenLoop) ||
    (offersRideSize(preset) && rideSizeOf(dials) !== RIDE_SIZE_DEFAULT);
  let hillsNote: string | undefined;
  if (!seek) hillsNote = MASS_RIDE_HILLS_NOTE();
  else if (draft.hills > 0 && climbs) hillsNote = draft.stress >= STRESS_MAX ? SEEK_CALM_NOTE() : SEEK_NOTE();
  else if (draft.hills > 0) hillsNote = draft.stress >= STRESS_MAX ? TOLERATE_CALM_NOTE() : TOLERATE_NOTE();
  else if (draft.hills < 0) hillsNote = AVOID_NOTE();
  return {
    assistToggle: offersAssist(preset) && withMotor(preset, true) === preset,
    assistNote: offersAssist(preset) && dials.assist && withMotor(preset, true) === preset,
    traffic: {
      min: STRESS_MIN,
      // A locked slider still spans the whole range, so its thumb sits at the
      // direct end rather than filling the track.
      max: locked ? STRESS_MAX : stressMax(preset),
      words: stressWords(draft.stress),
      ends: [t("Traffic tolerant"), t("Balanced"), t("Calm at any cost")],
      disabled: locked,
      ...shortNote(locked ? MASS_RIDE_TRAFFIC_NOTE() : calmNote(draft.stress, preset), locked ? undefined : calmNoteShort(draft.stress, preset)),
      ...(!locked && draft.stress >= STRESS_MAX ? { how: CALM_HOW(preset) } : {}),
    },
    warning: warnsTrafficTolerant(preset, draft.stress) ? TRAFFIC_TOLERANT_WARNING() : null,
    hills: climbs
      ? {
          min: HILLS_MIN,
          max: hillsMax(preset),
          words: hillsWords(draft.hills, climbs),
          // Grades where the slider sets one (its left half); its right half seeks climbs, which has no grade.
          ends: [`${LT1_GRADE_MIN_PCT}%`, `${hillsGradePosition(0)}%`, t("Seek hills")],
          disabled: false,
          ...shortNote(hillsNote, hillsNote && HILLS_NOTE_SHORT().get(hillsNote)),
          how: HILLS_HOW(),
        }
      : {
          min: LT1_GRADE_MIN_PCT,
          max: hillsGradePosition(hillsMax(preset)),
          step: 1,
          scale: { toSlider: hillsGradePosition, fromSlider: hillsAtGrade },
          words: hillsWords(draft.hills, climbs),
          ends: seek
            ? [`${LT1_GRADE_MIN_PCT}%`, `${hillsGradePosition(0)}%`, `${LT1_GRADE_MAX_PCT}%`]
            : [`${LT1_GRADE_MIN_PCT}%`, "", `${hillsGradePosition(0)}%`],
          disabled: false,
          ...shortNote(hillsNote, hillsNote && HILLS_NOTE_SHORT().get(hillsNote)),
          how: HILLS_HOW(),
        },
    rideSize: offersRideSize(preset) ? rideSizeView(rideSizeOf(draft)) : null,
    target: runs(preset) ? runTargetView(dials) : offersTargetDistance(preset, dials.stress) ? targetView(dials, preset) : null,
    trailsOff: {
      label: TRAILS_OFF_LABEL(),
      checked: trailsAreOff(preset, dials),
      locked: trailsOffLocked(preset),
      hint: trailsOffLocked(preset) ? TRAILS_OFF_LOCKED_HINT() : TRAILS_OFF_HINT(),
      how: TRAILS_OFF_HOW(),
      howAbout: TRAILS_OFF_HOW_ABOUT(),
    },
    surface: surfaceView(preset, dials),
    waits: offersStopsAndTurns(preset) ? waitsView(preset, waitWeightOf(preset, draft)) : null,
    turns: offersStopsAndTurns(preset) ? turnsView(turnSecondsOf(preset, draft)) : null,
    bends: offersBends(preset) ? bendsView(fitBendWeight(preset, draft.bendWeight) ?? 0) : null,
    reset: moved ? start : null,
  };
}

/** The Surface picker on this ride type, or null where it has none (lib/surface.ts). */
export function surfaceView(preset: PresetId, dials: Dials): SurfaceView | null {
  if (!offersSurface(preset)) return null;
  const trails = offersTrails(preset);
  const open = trails && !trailsAreOff(preset, dials);
  const levels = MTB_LEVEL_OPTIONS.filter((option) => option.level >= 2);
  // Mountain Bike's level 1 is its own easiest level; elsewhere Easy MTB trails also rides unrated trails.
  const easyHow = isMtb(preset) ? MTB_LEVEL_OPTIONS[0].hint : EASY_MTB_HOW();
  return {
    value: surfaceOf(preset, dials),
    options: [
      ["paved", PAVED_LABEL()],
      ["gravel", GRAVEL_LABEL()],
      ...(open
        ? [["easy-mtb", EASY_MTB_LABEL()] as const, ...levels.map((option) => [`mtb-${option.level}` as Surface, mtbUpTo(option.label)] as const)]
        : []),
    ],
    info: [
      [PAVED_LABEL(), PAVED_HINT()],
      [GRAVEL_LABEL(), isMtb(preset) ? MTB_GRAVEL_HINT() : GRAVEL_HINT()],
      ...(trails && !open ? [[EASY_MTB_LABEL(), EASY_MTB_LOCKED_HINT()] as const] : []),
      ...(open ? [[EASY_MTB_LABEL(), easyHow] as const, ...levels.map((option) => [mtbUpTo(option.label), option.hint] as const)] : []),
    ],
  };
}

/** Mountain Bike's hardest trail, on Plan's main page (DialsPanel.tsx RideTypeSettings). */
export const HARDEST_TRAIL_LABEL = (): string => t("Hardest trail");
/** The (i) button's subject, in English: InfoButton words it in the page's language. */
export const HARDEST_TRAIL_ABOUT = "hardest trail";

/**
 * Surface's trail choices by their level alone ("Level 2 (blue)"), which fits a phone's line. A ride set to no trails
 * in Ride settings' Surface (Paved only) keeps that as the choice shown.
 */
export function hardestTrailView(surface: SurfaceView | null): SurfaceView | null {
  if (!surface) return null;
  const levels = new Map<Surface, (typeof MTB_LEVEL_OPTIONS)[number]>(
    MTB_LEVEL_OPTIONS.map((option) => [option.level === 1 ? "easy-mtb" : (`mtb-${option.level}` as Surface), option]),
  );
  const options = surface.options.filter(([id]) => levels.has(id) || id === surface.value);
  return {
    value: surface.value,
    options: options.map(([id, words]) => [id, levels.get(id)?.label ?? words] as const),
    info: MTB_LEVEL_OPTIONS.map((option) => [option.label, option.hint] as const),
  };
}

/** "MTB trails up to Level 3 (black)": a trail choice's name, from the level's own words. */
function mtbUpTo(level: string): string {
  return t("MTB trails up to {level}", { level });
}

/** The ride size slider's name: its unit is in it, so it is said with the number (riders). */
export const RIDE_SIZE_LABEL = (): string => t("Anticipated ride size (riders)");
export const RIDE_SIZE_NOTE = (): string =>
  t("Sets the group's length, which the corker load uses. The route prefers roads wide enough for it.");
/** Its line as shown (P10); RIDE_SIZE_NOTE() is read, and is behind the row's (i). */
export const RIDE_SIZE_NOTE_SHORT = (): string => t("Sets group length; route prefers wide roads.");

/** A note and its shown short form: `noteSaid` only where the two differ. */
function shortNote(note: string | undefined, shown: string | undefined): { note?: string; noteSaid?: string } {
  if (note === undefined) return {};
  return shown && shown !== note ? { note: shown, noteSaid: note } : { note };
}

/** "500 riders", as the slider's value text and the words beside its name. */
export function rideSizeWords(riders: number): string {
  return t("{count} riders", { count: riders.toLocaleString("en-US") });
}

export function rideSizeView(riders: number): SliderView {
  return {
    min: RIDE_SIZE_MIN,
    max: RIDE_SIZE_MAX,
    step: RIDE_SIZE_STEP,
    words: rideSizeWords(riders),
    ends: [RIDE_SIZE_MIN.toLocaleString("en-US"), "", RIDE_SIZE_MAX.toLocaleString("en-US")],
    disabled: false,
    ...shortNote(RIDE_SIZE_NOTE(), RIDE_SIZE_NOTE_SHORT()),
  };
}

/** The route summary's warning for the dials a route was planned with, or null. */
export function routeWarning(preset: PresetId, dials: { stress: number } | undefined): string | null {
  return dials !== undefined && warnsTrafficTolerant(preset, dials.stress) ? TRAFFIC_TOLERANT_WARNING() : null;
}
