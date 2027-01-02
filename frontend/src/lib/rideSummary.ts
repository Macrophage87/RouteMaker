/**
 * The one-line summary of the ride settings, for the sidebar's "Ride" button
 * (OWNER-DECISIONS 312, mockup v3): "Everyday · quiet streets · hills up to 6% ·
 * now". It names the ride type, what the Traffic and Hills sliders are set to,
 * and when; a target distance ("about 20 mi (32.2 km)", miles first), a loop, out and
 * back or "avoid gravel" is added only when it is set. It never
 * says the rider and bike weight, which is private (313-314): that has its own
 * line, status only, in the expanded settings.
 *
 * The same parts are shown joined with a middle dot and read joined with
 * commas (`rideSummarySpoken`), so a screen reader does not say "middle dot".
 */
import { CARRYINGS, WHENS, easyMtbOn, fitSharpTurnWeight, fitTrailLevel, offersAtvTrails, offersAvoidFerries, offersPaved, fitTarget, fitTurnSeconds, fitBendWeight, turnSecondsOf, fitWaitWeight, offersStopsAndTurns, waitWeightOf, hillsGradePosition, seeksClimbs, stressMax, trailsOffLocked, whenInSentence, type Dials } from "./dials.ts";
import { formatDistance } from "./format.ts";
import { onFoot, presetLabel, presetSaid, rideIdOf, runs, type PresetId, type RideId } from "./presets.ts";
import { isCustom } from "./rideTypeDialog.ts";
import { t } from "./i18n.ts";
import { MTB_LEVEL_OPTIONS } from "./mtbMode.ts";
import { startMs, startShort } from "./startTime.ts";

/** The traffic slider's position in two or three words. */
export function trafficShort(stress: number): string {
  if (stress <= 10) return t("traffic tolerant");
  if (stress < 30) return t("direct");
  if (stress <= 50) return t("balanced traffic");
  if (stress < 75) return t("quiet streets");
  if (stress <= 80) return t("low stress");
  if (stress < 95) return t("calm");
  return t("calmest");
}

/**
 * The hills slider's position, as the slider says it (`hillsWords`, review N1): the grade it sets, "hills up to 6%";
 * Mountain Goat's right half, "some extra climbing" or "seeks hills".
 */
export function hillsShort(hills: number, climbs: boolean): string {
  if (climbs && hills > 0) return hills < 80 ? t("some extra climbing") : t("seeks hills");
  return t("hills up to {grade}%", { grade: hillsGradePosition(hills) });
}

/** The ride time: "now" for "when I'm planning", else the option's own words, first letter lowered. */
export function whenShort(when: Dials["when"], startAt?: string): string {
  // Plan's day and start time (lib/startTime.ts): "leave Sat, Nov 15, 8:00 AM".
  const starts = startMs(startAt);
  if (when === null && starts !== null) return t("leave {time}", { time: startShort(starts) });
  if (when === null) return t("now");
  const label = WHENS.find((option) => option.id === when)?.label;
  return label ? whenInSentence(label) : t("now");
}

/** The ride type as the summary names it: "Everyday", "Custom (based on Everyday)", with its load and assist. */
export function rideTypeShort(preset: PresetId, dials: Dials, name: (id: RideId) => string = presetLabel): string {
  const carrying = CARRYINGS.find((c) => c.id === dials.carrying);
  const custom = isCustom(preset, dials);
  const ride = rideIdOf(preset, dials);
  // "Cargo with passengers", not "Cargo, cargo with passengers".
  const whole = carrying?.id === "people" && !custom;
  return (
    (custom ? t("Custom (based on {type})", { type: name(ride) }) : whole ? carrying.label : name(ride)) +
    (carrying && !whole ? `, ${carrying.label.toLowerCase()}` : "") +
    (dials.assist && ride === preset ? t(", electric assist") : "")
  );
}

/** A set target distance, miles first: "about 20.0 mi (32.2 km)"; null with none. */
export function targetShort(metres: Dials["targetDistanceM"]): string | null {
  const target = fitTarget(metres);
  return target === undefined ? null : t("about {distance}", { distance: formatDistance(target) });
}

/** The summary's parts, in order (312's: ride type, traffic and hills, when, target distance, loop, roads only, gravel). */
export function rideSummaryParts(preset: PresetId, dials: Dials, name: (id: RideId) => string = presetLabel): string[] {
  const locked = stressMax(preset) === 0;
  const target = targetShort(dials.targetDistanceM);
  // Walk and Walk + 🚆🚌 (2026-11-02): no traffic or hills to say, only when.
  if (onFoot(preset)) return [rideTypeShort(preset, dials, name), whenShort(dials.when, dials.startAt)];
  // Run (2026-11-02): its hills, when, its target and loop; no traffic.
  if (runs(preset)) {
    return [
      rideTypeShort(preset, dials, name),
      ...(dials.hills < -20 ? [t("fewer climbs")] : []),
      whenShort(dials.when, dials.startAt),
      ...(target ? [target] : []),
      ...(dials.loop === true ? [t("loop")] : []),
    ];
  }
  return [
    rideTypeShort(preset, dials, name),
    locked ? t("most direct roadway") : trafficShort(dials.stress),
    hillsShort(dials.hills, seeksClimbs(preset)),
    whenShort(dials.when, dials.startAt),
    ...(target ? [target] : []),
    ...(dials.loop === true && preset !== "mass-ride" ? [dials.outAndBack === true ? t("out and back") : t("loop")] : []),
    ...(dials.trailsOff === true && !trailsOffLocked(preset) ? [t("roads only")] : []),
    ...(easyMtbOn(preset, dials) && fitTrailLevel(preset, dials) === undefined ? [t("easy MTB trails")] : []),
    // A harder level beside it (the Surface setting): "MTB trails up to Level 3 (black)".
    ...(easyMtbOn(preset, dials) && fitTrailLevel(preset, dials) !== undefined
      ? [t("MTB trails up to {level}", { level: MTB_LEVEL_OPTIONS.find((o) => o.level === dials.mtbLevel)?.label ?? String(dials.mtbLevel) })]
      : []),
    ...(dials.paved === true && offersPaved(preset) ? [t("paved only")] : []),
    ...(dials.avoidFerries === true && offersAvoidFerries(preset) ? [t("no ferries")] : []),
    ...(dials.atvTrails === true && offersAtvTrails(preset) ? [t("ATV trails")] : []),
    // Plan's Stops and turns (2026-11-20): said only where the rider changed them from the ride type's own.
    ...(fitWaitWeight(preset, dials.waitWeight) !== undefined ? [t("waits count {weight}x", { weight: waitWeightOf(preset, dials) })] : []),
    ...(dials.fewerTurns === true && offersStopsAndTurns(preset) ? [t("fewer turns")] : []),
    ...(fitTurnSeconds(preset, dials.turnSeconds) !== undefined ? [t("turns count {n} sec", { n: turnSecondsOf(preset, dials) })] : []),
    ...(fitBendWeight(preset, dials.bendWeight) !== undefined ? [t("sharp bends count {weight}x", { weight: fitBendWeight(preset, dials.bendWeight)! })] : []),
    ...(fitSharpTurnWeight(preset, dials.sharpTurnWeight) !== undefined
      ? [t("sharp turns count {weight}x", { weight: fitSharpTurnWeight(preset, dials.sharpTurnWeight) ?? 1 })]
      : []),
  ];
}

/** What is shown: "Everyday · quiet streets · hills up to 6% · now". */
export function rideSummary(preset: PresetId, dials: Dials): string {
  return rideSummaryParts(preset, dials).join(" · ");
}

/** What is read: the same parts with commas. */
export function rideSummarySpoken(preset: PresetId, dials: Dials): string {
  return rideSummaryParts(preset, dials, presetSaid).join(", ");
}

/**
 * The Ride settings line's words (edit-route redesign, Stephen 2026-10-18): the summary without the ride type, which
 * has its own button above it ("quiet streets · hills up to 6% · now").
 */
export function settingsSummary(preset: PresetId, dials: Dials): string {
  return rideSummaryParts(preset, dials).slice(1).join(" · ");
}

/** The same, as read: joined with commas. */
export function settingsSummarySpoken(preset: PresetId, dials: Dials): string {
  return rideSummaryParts(preset, dials, presetSaid).slice(1).join(", ");
}

/**
 * The settings in a few words, on Plan's ride card (app/RideCard.tsx): when, the hills, and how many more are set
 * ("Now, hills 8%, +1 more"). The traffic is the ride type's own (a change of it makes the type Custom), and the card's title
 * says the loop. The button's description has them all (settingsSummarySpoken).
 */
export function settingsShort(preset: PresetId, dials: Dials): string {
  const when = whenShort(dials.when, dials.startAt);
  const hills = hillsShort(dials.hills, seeksClimbs(preset));
  const bare = onFoot(preset) || runs(preset);
  const rest = rideSummaryParts(preset, { ...dials, loop: undefined })
    .slice(bare ? 1 : 2)
    .filter((part) => part !== when && part !== hills);
  const said = [when, ...(bare ? [] : [seeksClimbs(preset) && dials.hills > 0 ? hills : t("hills {grade}%", { grade: hillsGradePosition(dials.hills) })])];
  const text = [...said, ...(rest.length > 0 ? [t("+{count} more", { count: rest.length })] : [])].join(", ");
  return text.slice(0, 1).toUpperCase() + text.slice(1);
}
