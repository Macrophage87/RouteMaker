/**
 * What each kind of stop's card says (lib/stopCard.ts), most important first: what it is, open or closed now where
 * the mapped hours can be read (else the hours cleaned up: lib/openingHours.ts), how far or the detour, then a stand's kit or a sight's
 * details. The lists say the same facts; the card adds the website and the one action.
 */
import { foodHoursText, foodHowFarLines, foodKindText, type FoodResult } from "./food.ts";
import type { Nearby, NearestPlace } from "./nearest.ts";
import { howFar } from "./nearest.ts";
import { kindText, sightHowFar, type SightPlace, type SightResult } from "./places.ts";
import { repairDetails, repairHowFar, repairTitle, type RepairNearby, type RepairPlace } from "./repair.ts";
import { t, tEs } from "./i18n.ts";
import { openNowText, sightLinks, type StopCardWords } from "./stopCard.ts";
import { WATER_CAUTION } from "./waterRestrooms.ts";
import { zoneAt } from "./zones.ts";

export const REPAIR_CAUTION = WATER_CAUTION;

const sentence = (text: string) => (text ? `${text.charAt(0).toUpperCase()}${text.slice(1)}.` : "");

/** "Open now · closes 10 PM." where it can be read, else the hours cleaned up; with none mapped, `fallback` (a farm stand's seasonal note). */
function hoursLine(place: SightPlace, at: Date, fallback: string): string {
  return openNowText(place.hours, at, zoneAt([place.lon, place.lat])) ?? fallback;
}

export function foodWords(result: FoodResult, at: Date): StopCardWords {
  const { place } = result;
  const hours = foodHoursText(place, at);
  return { title: place.name, lines: [`${foodKindText(place)}.`, ...(hours ? [hours] : []), ...foodHowFarLines(result)], website: place.website };
}

/**
 * A place to see's name, what it is and its brief description (Stephen 2026-12-26: "Links and a brief description"),
 * or with none the town ("Waterfall near Luray."), and its links.
 */
export function sightFacts(place: SightPlace, lines: readonly string[]): StopCardWords {
  const { name: title, about, town } = place;
  const kind = kindText(place);
  const first = about || !town ? kind : t("{kind} near {place}", { kind, place: town });
  return { title, lines: [`${first}.`, ...lines], ...(about && { about }), links: sightLinks(place) };
}

export function sightWords(place: SightPlace, at: Date, result?: SightResult): StopCardWords {
  const hours = hoursLine(place, at, "");
  const how = result ? sightHowFar(result) : "";
  // "+0.4 mi (0.6 km)" alone is a detour off the route (lib/places.ts sightHowFar).
  const far = how.startsWith("+") ? tEs("{far} detour.", { far: how }) : sentence(how);
  return sightFacts(place, [...(hours ? [hours] : []), ...(far ? [far] : [])]);
}

export function repairWords(place: RepairPlace, at: Date, item?: RepairNearby): StopCardWords {
  const far = item ? sentence(repairHowFar(item)) : "";
  // The caution the repair card always had (a stand may be broken, a shop's hours out of date).
  return { title: repairTitle(place), lines: [...repairDetails(place, at), ...(far ? [far] : []), REPAIR_CAUTION], website: place.website };
}

/** Water, a restroom or a Metro station from the nearest list. */
export function nearbyWords(item: Nearby): StopCardWords {
  return placeWords(item.place, sentence(howFar(item)));
}

export function placeWords(place: NearestPlace, far = ""): StopCardWords {
  return { title: place.title, lines: [...place.details, ...(far ? [far] : [])] };
}
