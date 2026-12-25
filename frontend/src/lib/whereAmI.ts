// "Where am I?" (WEB-NAV-plan.md section 3; OWNER-DECISIONS 369, 465): the rider's place in the route's own street
// names, said and shown. Apart from navigate.ts, whose code the page loads first, as only Ride asks.
import { formatDistance, spokenDistance } from "./format.ts";
import { language, t } from "./i18n.ts";
import { shortStreets } from "./cueShown.ts";
import { mileWords, trailMileAt, type TrailMiles } from "./trailMiles.ts";
import {
  ARRIVED_SAID,
  COMMON_WAY,
  TRAIL_MARKER_M,
  ahead,
  compassWord,
  cueShort,
  cueWords,
  inSentence,
  isStartUTurn,
  isTrail,
  isUnnamed,
  lowerFirst,
  pointAt,
  routeJunctions,
  saysNothing,
  stretchAt,
  toGo,
  wayBack,
  wayRidden,
  wayWords,
  type Cue,
  type RideModel,
  type RideState,
  type RouteJunction,
} from "./navigate.ts";

export type RoutePlace =
  | { kind: "junction"; junction: RouteJunction }
  | { kind: "trail"; trail: string; junction: RouteJunction; metres: number; direction: string }
  | { kind: "street"; street: string }
  | null;

/**
 * Where the rider is, in the route's own street names (OWNER-DECISIONS 369, 465): the nearest named
 * junction, behind or ahead (so it may be the last one passed rather than the true nearest, as the owner
 * accepted); on a named trail with no junction within TRAIL_MARKER_M, the trail and a distance from the
 * nearest junction of it, with the direction from there ("Capital Crescent Trail, about 1.2 miles
 * northwest of Massachusetts Avenue"). The trail's mile markers are not in the route's data (whereAmI
 * takes them from lib/trailMiles.ts where the file knows the trail), so here the distance is from a
 * junction a reader can find on any map: one
 * on the trail itself whose other street has a real name. With none, just the trail. An unnamed way is never a trail and
 * never the street measured from (the owner, 2026-10-12: "about 1.2 miles south of unnamed path").
 */
export function placeOnRoute(model: RideModel, progressM: number): RoutePlace {
  const junctions = routeJunctions(model);
  const stretch = stretchAt(model, progressM);
  const nearest = nearestOf(junctions, progressM);
  if (isTrail(stretch) && (!nearest || Math.abs(nearest.atM - progressM) > TRAIL_MARKER_M)) {
    // Only the trail's own junctions with a named street (where the route met it, the roads it
    // crosses), the last behind before the next ahead. Never a junction off the trail: a distance from
    // there helps no one find the rider.
    const onTrail = junctions.filter((j) => j.streets.includes(stretch.street) && !isUnnamed(otherStreet(j, stretch.street)));
    const behind = onTrail.filter((j) => j.atM <= progressM).at(-1);
    const from = behind ?? onTrail.find((j) => j.atM > progressM);
    if (!from) return { kind: "street", street: stretch.street };
    const here = pointAt(model, progressM);
    const there = pointAt(model, from.atM);
    return { kind: "trail", trail: stretch.street, junction: from, metres: Math.abs(progressM - from.atM), direction: compassWord(there, here) };
  }
  if (nearest) return { kind: "junction", junction: nearest };
  return stretch?.street && !isUnnamed(stretch.street) ? { kind: "street", street: stretch.street } : null;
}

function nearestOf(junctions: RouteJunction[], progressM: number): RouteJunction | null {
  let nearest: RouteJunction | null = null;
  for (const j of junctions) if (!nearest || Math.abs(j.atM - progressM) < Math.abs(nearest.atM - progressM)) nearest = j;
  return nearest;
}

/**
 * The other street of a trail's junction: "Massachusetts Avenue Northwest". For a junction the trail is
 * not part of, the named one of its two streets (the first when both are).
 */
export function otherStreet(junction: RouteJunction, trail: string): string {
  const [a, b] = junction.streets;
  if (a === trail) return b;
  if (b === trail) return a;
  return isUnnamed(a) ? b : a;
}

/**
 * "Where am I?" (plan section 3): the street now, the next cue and its distance, the miles to the next
 * stop and to the end. `metric` adds the brackets for the screen; speech has US units only. On a named
 * trail far from any junction, the trail marker of OWNER-DECISIONS 465 ("Navigation cues on those
 * trails can use the same markers"): its mile marker where `miles` (lib/trailMiles.ts) knows the trail
 * ("On the Capital Crescent Trail, at mile marker 3." or "at about mile 3.2."), else the distance from a
 * junction of it. An unnamed way is said plainly ("On an unnamed path."), with no distance from anywhere.
 */
export function whereAmI(
  model: RideModel,
  state: RideState,
  metric = false,
  miles: TrailMiles | null = null,
  arriving: ((seconds: number) => string) | null = null,
): string {
  const dist = (m: number) => (metric ? formatDistance(m) : spokenDistance(m));
  if (state.arrived) return t(ARRIVED_SAID);
  if (state.progressM === null) return t("Finding your place on the route.");
  if (state.off) {
    const back = wayBack(model, state);
    return back
      ? t("Off the planned route. The route is {distance} to the {direction}.", { distance: dist(back.metres), direction: back.direction })
      : t("Off the planned route.");
  }
  const place = placeOnRoute(model, state.progressM);
  const stretch = stretchAt(model, state.progressM);
  // A named trail is "the" trail, with the marker or without: "On the Capital Crescent Trail."
  // In Spanish a lane named after its street brings its own article ("el carril bici de ..."), so not "el el" (D16).
  const way = isTrail(stretch)
    ? language() !== "en" && / bike lane$/.test(stretch.street)
      ? wayWords(stretch.street)
      : t("the {trail}", { trail: stretch.street })
    : (wayRidden(stretch) ?? t("the route"));
  // Away from a junction on a trail the file knows, its mile marker, posted or computed, in place of the
  // distance from a junction (465: "Navigation cues on those trails can use the same markers").
  const mile =
    place?.kind !== "junction" && stretch && !isUnnamed(stretch.street) ? trailMileAt(miles, stretch.street, pointAt(model, state.progressM)) : null;
  const sentences = [
    mile
      ? t("On {way}, at {mile}.", { way, mile: mileWords(mile) })
      : place?.kind === "trail"
        ? t("On {way}, about {distance} {direction} of {street}.", { way, distance: dist(place.metres), direction: place.direction, street: otherStreet(place.junction, place.trail) })
        : t("On {way}.", { way }),
  ];
  const progress = state.progressM;
  const cue = model.cues.find((c) => ahead(model, c, progress) && (c.kind === "turn" || c.kind === "onto" || (c.kind === "hazard" && !c.steep) || c.kind === "walk"));
  if (isStartUTurn(cue)) sentences.push(t("Next: {cue}", { cue: lowerFirst((cue as Cue).text) }));
  else if (cue) {
    sentences.push(t("Next, in {distance}: {cue}", { distance: dist(cue.atM - state.progressM), cue: inSentence(cue, cueWords(cue, !metric)) }));
  }
  const togo = toGo(model, state.progressM);
  // ", arriving about 6:42 AM" where the caller gives the clock (lib/arrival.ts).
  const at = (seconds: number | null) => (arriving && seconds !== null ? t(", arriving about {time}", { time: arriving(seconds) }) : "");
  if (togo.stop) sentences.push(t("{distance} to stop {number}{arriving}.", { distance: capital(dist(togo.stop.metres)), number: togo.stop.number, arriving: at(togo.stop.seconds) }));
  sentences.push(t("{distance} to the end{arriving}.", { distance: capital(dist(togo.end.metres)), arriving: at(togo.end.seconds) }));
  return sentences.join(" ");
}

/**
 * "Where am I?" as shown (the UI review, 2026-10-28: the whole sentence was a six-line box over the map): two short
 * lines, the street ("N St NW"), then the next cue's distance and street and the arrival clock ("1.0 mi (1.6 km) → New
 * Jersey Ave NW · 8:06 AM"). The voice and screen readers keep whereAmI's sentence.
 */
export function whereAmIShown(
  model: RideModel,
  state: RideState,
  miles: TrailMiles | null = null,
  arriving: ((seconds: number) => string) | null = null,
): string[] {
  if (state.arrived) return [t(ARRIVED_SAID)];
  if (state.progressM === null) return [t("Finding your place on the route.")];
  if (state.off) {
    const back = wayBack(model, state);
    return back
      ? [t("Off the planned route."), t("The planned route is {distance} to the {direction}.", { distance: formatDistance(back.metres), direction: back.direction })]
      : [t("Off the planned route.")];
  }
  const progress = state.progressM;
  const stretch = stretchAt(model, progress);
  const named = stretch && !isUnnamed(stretch.street) ? shortStreets(stretch.street as string) : null;
  const mile = named ? trailMileAt(miles, stretch!.street as string, pointAt(model, progress)) : null;
  const street = named ?? capital(wayRidden(stretch) ?? t("the route"));
  const lines = [mile ? `${street} · ${mileWords(mile)}` : street];
  const cue = model.cues.find((c) => ahead(model, c, progress) && (c.kind === "turn" || c.kind === "onto" || (c.kind === "hazard" && !c.steep) || c.kind === "walk"));
  const next: string[] = [];
  if (cue) {
    // A turn's street, else the named path it leads to, else a jog's next named street; any other cue its short words.
    const turning = cue.kind === "turn" || cue.kind === "onto";
    const names = turning ? [cue.toward, cue.street, ...(cue.then ?? []).flatMap((then) => [then.toward, then.street])] : [];
    const target = names.find((name) => !saysNothing(name) && !COMMON_WAY.test(name as string));
    const onto = target ? shortStreets(target) : cueShort(cueWords(cue, false));
    next.push(isStartUTurn(cue) ? cueShort(cue.text) : `${formatDistance(cue.atM - progress)} → ${onto}`);
  }
  const end = toGo(model, progress).end;
  if (arriving && end.seconds !== null) next.push(arriving(end.seconds));
  if (next.length) lines.push(next.join(" · "));
  return lines;
}

function capital(text: string): string {
  return text ? text[0].toUpperCase() + text.slice(1) : text;
}
