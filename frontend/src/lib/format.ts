/**
 * Numbers as the panel, the notices and the GPX export show them: US customary
 * first, metric in brackets. The owner, 2026-09-27: "This is a US-based map, so
 * people are more used to miles over km. Have both, but metric should be
 * secondary." - and 2026-09-29, "The US customary unit change wasn't made
 * yet." (OWNER-DECISIONS 85). The one formatter: nothing else writes a unit (the server's words are turned round
 * here too, `unitsFirst`).
 * Stored values and API fields stay metric.
 *
 * Metric mode (the owner, 2026-11-03: "have a metric mode in settings", "Decimals and not fractions";
 * lib/units.ts): every figure here turns round, metric first and US in brackets ("7.6 km (4.7 mi)"), and
 * Ride's voice says metres and kilometres. `both` is the one place the order is chosen.
 */

import { locale, t, tEs } from "./i18n.ts";
import { metricFirst } from "./units.ts";

const DASH = "–";
export const METRES_PER_MILE = 1609.344;
export const FEET_PER_MILE = 5280;
/** The words for the units a rider types in (the target distance, the system weight). */
export const MILES_WORD = "miles";
export const POUNDS_WORD = "pounds";
/**
 * The ride dots' reach (lib/rideGroup.ts) and places to see along a route (v0.7.0, lib/places.ts), as decimals,
 * never fractions (the owner, 2026-11-03: "Decimals and not fractions").
 */
export const QUARTER_MILE = both("0.25 mi", "400 m");
export const HALF_MILE = both("0.5 mi", "0.8 km");
export const FEET_PER_METRE = 3.28084;
export const METRES_PER_FOOT = 0.3048;
export const KM_PER_MILE = 1.609344;
export const KMH_PER_MPH = KM_PER_MILE;

/**
 * Below this a distance is given in feet (and metres): a tenth of a mile, 528
 * ft (161 m), where "0.1 mi" would stop saying anything.
 */
export const FEET_BELOW_M = METRES_PER_MILE / 10;

/** How far apart a start and an end may be for the hills slider to look for climbs (src/core/routing.py). */
export const SEEK_MAX_SPAN_M = 50_000;

/** How far apart a start and an end may be for the hills slider to weigh alternatives when avoiding hills (src/core/routing.py). */
export const AVOID_MAX_SPAN_M = 25_000;

/**
 * A US figure and its metric twin in the rider's order: "4.7 mi (7.6 km)", or in metric mode "7.6 km (4.7 mi)".
 * A function declaration, so the constants above can use it.
 */
export function both(us: string, metric: string): string {
  return metricFirst() ? `${metric} (${us})` : `${us} (${metric})`;
}

const US_UNIT = "mi|ft|mph|miles?|millas?|feet|pies|calm mi|ميل|قدم";
const METRIC_UNIT = "km|m|km\\/h|metros?|calm km|كم|متر";
/**
 * A figure or a range in one unit, then its twin in brackets. A range's words are the language's own ("0.4 à 1.2 mi",
 * "от 0.4 до 1.2 mi", "0.4〜1.2 mi（"), so any short word is taken that the twin repeats.
 */
const pairRe = (first: string, second: string) => {
  const n = "[+-]?\\d[\\d.,]*";
  return new RegExp(`((?:(\\p{L}+ ?)|(?<![\\w.,]))${n}(?:( ?[^\\s\\d().,:;]{1,8} ?)${n})?) ?(${first})( ?[(（])(\\2${n}(?:\\3${n})?) ?(${second})([)）])`, "gu");
};
const PAIR_RE = pairRe(US_UNIT, METRIC_UNIT);
const METRIC_PAIR_RE = pairRe(METRIC_UNIT, US_UNIT);
const turned = (_all: string, a: string, _lead: string, joiner: string | undefined, aUnit: string, open: string, b: string, bUnit: string, close: string) => {
  // "Route 29 and 1.2 mi (1.9 km)" is no range: its twin has one figure, so only the last one turns.
  const from = joiner && !b.includes(joiner) ? a.lastIndexOf(joiner) + joiner.length : 0;
  return `${a.slice(0, from)}${b} ${bUnit}${open}${a.slice(from)} ${aUnit}${close}`;
};

/**
 * Words written elsewhere (the API's descriptions and road facts) with a US figure and its metric in brackets,
 * turned round in metric mode: "1.1 to 1.8 mi (1.7 to 2.9 km)" to "1.7 to 2.9 km (1.1 to 1.8 mi)", "12 mph
 * (19 km/h)" to "19 km/h (12 mph)", "300 ft (91 m)" to "91 m (300 ft)". As written in US mode.
 */
export function unitsFirst(text: string): string {
  if (!text) return text;
  // Back the other way in US mode, for words kept while metric was chosen (a route saved then).
  return text.replace(metricFirst() ? PAIR_RE : METRIC_PAIR_RE, turned);
}

/**
 * An API answer with every sentence in it turned round as `unitsFirst` does (a planned route, a road's facts), so
 * the panel, Go and Ride show the server's words in the rider's order. Numbers, flags and names untouched.
 */
export function unitsFirstDeep<T>(value: T): T {
  // The same answer turned round twice is the same object, so an answer kept by identity elsewhere (a shared ride's,
  // App's sharedOpen) still matches the one shown.
  const memo = metricFirst() ? TURNED_METRIC : TURNED_US;
  if (value && typeof value === "object") {
    const known = memo.get(value as object);
    if (known) return known as T;
  }
  const test = metricFirst() ? PAIR_TEST : METRIC_PAIR_TEST;
  // What holds nothing to turn is returned as it is, the same object, so a part kept by identity (a departure's
  // arrival clock, lib/departure.ts) stays the same part.
  const walk = (v: unknown): unknown => {
    if (typeof v === "string") return test.test(v) ? unitsFirst(v) : v;
    if (Array.isArray(v)) {
      // A line's coordinates hold no words: not walked.
      if (!v.length || typeof v[0] === "number" || (Array.isArray(v[0]) && typeof v[0][0] === "number")) return v;
      const out = v.map(walk);
      return out.some((x, i) => x !== v[i]) ? out : v;
    }
    if (v && typeof v === "object") {
      let out: Record<string, unknown> | null = null;
      for (const [k, x] of Object.entries(v as Record<string, unknown>)) {
        const y = walk(x);
        if (y !== x) (out ??= { ...(v as Record<string, unknown>) })[k] = y;
      }
      return out ?? v;
    }
    return v;
  };
  const out = walk(value) as T;
  if (value && typeof value === "object") memo.set(value as object, out as object);
  return out;
}
const TURNED_METRIC = new WeakMap<object, object>();
const TURNED_US = new WeakMap<object, object>();
const PAIR_TEST = new RegExp(`\\d (?:${US_UNIT}) ?[(（]`);
const METRIC_PAIR_TEST = new RegExp(`\\d (?:${METRIC_UNIT}) ?[(（]\\S`);

/** The figures of a line kept whole where it wraps: "0.1 mi", "(0.2 km)" and "7:25 AM" never break inside. */
export function unbroken(text: string): string {
  return text.replace(/(\d) (?=\p{L})/gu, "$1\u00a0");
}

function usable(value: number): boolean {
  return Number.isFinite(value) && value >= 0;
}

/** Whole units, or to the nearest ten from a hundred up: "500 ft (150 m)", not "499 ft (152 m)". */
function roundShort(value: number): number {
  return value >= 100 ? Math.round(value / 10) * 10 : Math.round(value);
}

/** Miles to one place, as the distance shows them and a file name carries them: "4.7". */
export function milesFigure(metres: number): string {
  return (metres / METRES_PER_MILE).toFixed(1);
}

/** Kilometres to one place, the bracketed figure beside the miles: "7.6". */
export function kmFigure(metres: number): string {
  return (metres / 1000).toFixed(1);
}

/**
 * Miles alone, "4.7 mi", only where a field's length cap leaves no room for the metric: a bike computer's course
 * name (TCX caps it at 15 characters). Anywhere with room says `formatDistance`.
 */
export function formatMilesCapped(metres: number): string {
  return metricFirst() ? `${kmFigure(metres)} km` : `${milesFigure(metres)} mi`;
}

/** "1.1 to 1.8": the two ends of a range, their unit after. */
const rangeSaid = (low: string | number, high: string | number): string => tEs("{low} to {high}", { low, high });

/**
 * What a rider may type, miles first, kilometres in brackets, as a rule says it:
 * "0.7 to 621 miles (1 to 1,000 km)" (the a11y review's N3).
 */
export function milesRange(minMiles: number, maxMiles: number, minM: number, maxM: number): string {
  const km = (m: number) => Math.round(m / 1000).toLocaleString("en-US");
  return both(tEs("{range} miles", { range: rangeSaid(minMiles, maxMiles) }), `${rangeSaid(km(minM), km(maxM))} km`);
}

/**
 * A stretch of the route, as the API's description words one (src/routemaker/describe.py
 * range_words): "1.1 to 1.8 mi (1.7 to 2.9 km)", miles to a tenth and kilometres to a tenth in
 * brackets; a short one in feet.
 */
export function formatMileRange(fromM: number, toM: number): string {
  const mi = (m: number) => (m / METRES_PER_MILE).toFixed(1);
  const km = kmFigure;
  // Under a tenth of a mile, describe.py range_words' feet rule: where it starts and how long, in feet
  // ("1.2 mi (1.9 km), for 300 ft (91 m)"). Also where both ends round to the same tenth, which
  // range_words does not check, so "0.6 to 0.6 mi" is never said.
  if (toM - fromM < FEET_BELOW_M || mi(fromM) === mi(toM)) {
    const length = toM - fromM;
    const feet = length * FEET_PER_METRE;
    const ft = feet >= 100 ? Math.round(feet / 10) * 10 : Math.round(feet);
    return tEs("{at}, for {length}", { at: both(`${mi(fromM)} mi`, `${km(fromM)} km`), length: both(`${ft} ft`, `${Math.round(length)} m`) });
  }
  return both(tEs("{from} to {to} mi", { from: mi(fromM), to: mi(toM) }), tEs("{from} to {to} km", { from: km(fromM), to: km(toM) }));
}

/** "55 to 1,543 pounds (25 to 700 kg)": a weight range, pounds first. */
export function poundsRange(minLb: number, maxLb: number, minKg: number, maxKg: number): string {
  return `${tEs("{range} pounds", { range: rangeSaid(minLb, maxLb) })} (${rangeSaid(minKg, maxKg)} kg)`;
}

/**
 * A cue sheet's distance from the start, always in tenths of a mile, never feet (lib/cueSheetPdf.ts): "12.4 mi
 * (20.0 km)", "0.0 mi (0.0 km)" at the start; and the strip's small words after its large miles figure,
 * "mi (20.0 km)".
 */
export function formatMileMarker(metres: number): string {
  return `${markerFigure(metres)} ${formatMileMarkerUnits(metres)}`;
}

/** The marker's large figure: miles, or kilometres in metric mode. */
export function markerFigure(metres: number): string {
  return metricFirst() ? kmFigure(metres) : milesFigure(metres);
}

export function formatMileMarkerUnits(metres: number): string {
  return metricFirst() ? `km (${milesFigure(metres)} mi)` : `mi (${kmFigure(metres)} km)`;
}

/**
 * A change of distance, without its sign, always in tenths of a mile (v0.7.0's change summary, lib/planFirst.ts):
 * "1.2 mi (1.9 km)"; "0.0 mi (0.0 km)" for a change too small to say.
 */
export function formatDistanceChange(metres: number): string {
  const m = Math.abs(metres);
  return both(`${(m / METRES_PER_MILE).toFixed(1)} mi`, `${kmFigure(m)} km`);
}

/** A change of distance in miles alone, without its sign, for a short line on screen: "0.3 mi" (P3's re-plan toast). */
export function formatMilesChange(metres: number): string {
  return metricFirst() ? `${kmFigure(Math.abs(metres))} km` : `${(Math.abs(metres) / METRES_PER_MILE).toFixed(1)} mi`;
}

/** How far along a route, miles first: "mile 12.4 (20.0 km)"; under a tenth of a mile, "the start". */
export function formatMilePost(metres: number): string {
  if (!usable(metres) || metres < FEET_BELOW_M) return t("the start");
  const vars = { mile: milesFigure(metres), km: kmFigure(metres) };
  return metricFirst() ? t("km {km} (mile {mile})", vars) : t("mile {mile} ({km} km)", vars);
}

/** "4.7 mi (7.6 km)"; below a tenth of a mile "500 ft (150 m)". */
export function formatDistance(metres: number): string {
  if (!usable(metres)) return DASH;
  if (metres < FEET_BELOW_M) {
    return both(`${roundShort(metres * FEET_PER_METRE)} ft`, `${roundShort(metres)} m`);
  }
  return both(`${milesFigure(metres)} mi`, `${kmFigure(metres)} km`);
}

/** A distance in space, "36 million mi (57.9 million km)" (lib/planetWalk.ts). */
export function formatSpaceMiles(miles: number): string {
  // Pashto has no words for these in Intl ("2.8G"): all the digits.
  const words = locale().startsWith("ps") ? {} : ({ notation: "compact", compactDisplay: "long" } as const);
  const say = new Intl.NumberFormat(locale(), { ...words, maximumSignificantDigits: 3 });
  return both(`${say.format(miles)} mi`, `${say.format((miles * METRES_PER_MILE) / 1000)} km`);
}

/**
 * The rider's first unit alone, "4.7 mi" (or "7.6 km" in metric mode); below a tenth of a mile "500 ft" ("150 m"). For
 * Ride mode's To stop and To the end rows, which stay one line each on a phone with large text (Stephen 2026-11-30:
 * the top panel ran over so many lines he could not see the map); the next turn keeps both units.
 */
export function formatDistanceOneUnit(metres: number): string {
  if (!usable(metres)) return DASH;
  const metric = metricFirst();
  if (metres < FEET_BELOW_M) return metric ? `${roundShort(metres)} m` : `${roundShort(metres * FEET_PER_METRE)} ft`;
  return metric ? `${kmFigure(metres)} km` : `${milesFigure(metres)} mi`;
}

/**
 * A station's distance from where the rider is (the nearest-stations lists, OWNER-DECISIONS 466a):
 * miles to a tenth with the metres in brackets to the nearest ten while under a kilometre,
 * "0.2 mi (320 m)", then kilometres, "1.8 mi (2.9 km)"; below a tenth of a mile feet first,
 * "490 ft (150 m)".
 */
export function formatStationDistance(metres: number): string {
  if (!usable(metres)) return tEs("distance unknown");
  if (metres < FEET_BELOW_M) {
    const feet = metres >= 30 ? Math.round((metres * FEET_PER_METRE) / 10) * 10 : Math.round(metres * FEET_PER_METRE);
    return both(`${feet} ft`, `${roundShort(metres)} m`);
  }
  const metric = metres < 995 ? `${Math.round(metres / 10) * 10} m` : `${kmFigure(metres)} km`;
  return both(`${milesFigure(metres)} mi`, metric);
}

/**
 * A radius said aloud as a friendly figure ("Use my location", OWNER-DECISIONS
 * 395): below a tenth of a mile, the nearest 10 ft (at least 10), so 15 m is
 * "50 ft (15 m)" and not a falsely precise "49 ft"; miles from there on.
 */
export function formatRadius(metres: number): string {
  if (!usable(metres) || metres >= FEET_BELOW_M) return formatDistance(metres);
  const feet = Math.max(10, Math.round((metres * FEET_PER_METRE) / 10) * 10);
  const metric = metres >= 100 ? Math.round(metres / 10) * 10 : Math.max(1, Math.round(metres));
  return both(`${feet} ft`, `${metric} m`);
}

/**
 * A rough location's radius said as "about" a figure (Go's start line for a rough fix, appMode.ts goStartLine): miles to
 * a tenth below a mile, whole miles from there; kilometres to a tenth below 2 km, whole from there. So 1,200 m is
 * "0.7 mi (1.2 km)", 3,000 m "2 mi (3 km)" and 16 km "10 mi (16 km)"; below a tenth of a mile as formatRadius says it.
 */
export function formatAboutRadius(metres: number): string {
  if (!usable(metres) || metres < FEET_BELOW_M) return formatRadius(metres);
  const miles = metres / METRES_PER_MILE;
  const mi = miles < 0.95 ? miles.toFixed(1) : String(Math.round(miles));
  const km = metres < 1_950 ? String(Number((metres / 1000).toFixed(1))) : String(Math.round(metres / 1000));
  return both(`${mi} mi`, `${km} km`);
}

/**
 * A set distance in whole feet, metres in brackets, whatever its size: "1,000 ft (305 m)". For a figure
 * chosen in feet (the water list's reach), which formatDistance would say as "0.2 mi (0.3 km)".
 */
export function formatFeet(metres: number): string {
  const feet = Math.round(metres * FEET_PER_METRE);
  return both(`${feet.toLocaleString("en-US")} ft`, `${Math.round(metres)} m`);
}

/** A length under a bar, in the rider's first units alone: "30 ft" or "9 m". */
export function formatShortFeet(feet: number): string {
  return metricFirst() ? `${Math.round(feet / FEET_PER_METRE)} m` : `${feet} ft`;
}

/** A tide's height to a tenth: "-1.3 ft (-0.4 m)" (the beach path's low tides, lib/beaches.ts). */
export function formatTideFeet(feet: number): string {
  return both(`${feet.toFixed(1)} ft`, `${(feet / FEET_PER_METRE).toFixed(1)} m`);
}

/** A short chart's height label, a round figure in feet alone, the unit once: "450 ft", "1,000 ft" (the ride's elevation graph, lib/aheadGraph.ts). */
export function formatAxisFeet(feet: number): string {
  return `${Math.round(feet).toLocaleString("en-US")} ft`;
}

/** A height tick in metric mode (lib/units.ts): "40 m". */
export function formatAxisMetres(metres: number): string {
  return `${Math.round(metres).toLocaleString("en-US")} m`;
}

/**
 * A place on a chart's distance axis, miles first, kilometres in brackets, short enough to label a tick:
 * "0 mi (0 km)", "4 mi (6.4 km)", "26 mi (42 km)" (the route chart, OWNER-DECISIONS 322).
 */
export function formatAxisDistance(metres: number): string {
  const at = Math.max(Number.isFinite(metres) ? metres : 0, 0);
  const short = (value: number) => (value >= 10 ? Math.round(value) : Number(value.toFixed(1))).toString();
  return both(`${short(at / METRES_PER_MILE)} mi`, `${short(at / 1000)} km`);
}

/**
 * A run of road or path for the map's explanations, given in miles: feet (and kilometres) below
 * half a mile, so a quarter mile reads "1,320 ft (0.4 km)" and not the "0.3 mi" that
 * `formatDistance`'s one decimal rounds it to, which is not the bar; from half a mile as
 * `formatDistance` says it.
 */
export function formatRunMiles(miles: number): string {
  const metres = miles * METRES_PER_MILE;
  if (miles < 0.5) return both(`${Math.round(miles * FEET_PER_MILE).toLocaleString("en-US")} ft`, `${kmFigure(metres)} km`);
  return formatDistance(metres);
}

/** An extra distance inside a sentence, miles first, metric in brackets: "+1.2 mi (1.9 km)". */
export function formatExtra(metres: number): string {
  if (!usable(metres)) return DASH;
  return `+${both(`${milesFigure(metres)} mi`, `${kmFigure(metres)} km`)}`;
}

/**
 * A distance for every mile of something, from a ratio (metres per metre): to a
 * tenth below ten miles, so the calm curve's 0.585 at position 85 is "0.6 mi
 * (0.9 km)" and not a rounded-up "1 mi (1 km)"; whole units from ten up.
 */
export function formatPerMile(ratio: number): string {
  if (!usable(ratio)) return DASH;
  if (ratio < 10) {
    const miles = Math.max(0.1, Math.round(ratio * 10) / 10);
    return both(`${miles.toFixed(1)} mi`, `${kmFigure(miles * METRES_PER_MILE)} km`);
  }
  return formatRoughDistance(ratio * METRES_PER_MILE);
}

/**
 * A group's length, a rough figure: under a mile in feet to the nearest 10 and metres to the
 * nearest 5, "1,560 ft (475 m)"; from a mile, miles to two places, "1.18 mi (1.9 km)".
 */
export function formatGroupLength(metres: number): string {
  if (!usable(metres)) return DASH;
  if (metres < METRES_PER_MILE) {
    const feet = Math.round((metres * FEET_PER_METRE) / 10) * 10;
    return both(`${feet.toLocaleString("en-US")} ft`, `${Math.round(metres / 5) * 5} m`);
  }
  return both(`${(metres / METRES_PER_MILE).toFixed(2)} mi`, `${kmFigure(metres)} km`);
}

/** A round figure for a limit or a span, in whole units: "31 mi (50 km)". */
export function formatRoughDistance(metres: number): string {
  if (!usable(metres)) return DASH;
  return both(`${Math.round(metres / METRES_PER_MILE)} mi`, `${Math.round(metres / 1000)} km`);
}

/** The same in the rider's own unit alone: "124 mi". */
export const formatRoughOneUnit = (metres: number): string => formatRoughDistance(metres).replace(/ \(.*\)$/, "");

export function formatDuration(seconds: number): string {
  if (!usable(seconds)) return DASH;
  const minutes = Math.max(1, Math.round(seconds / 60));
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  return `${hours} h ${String(minutes % 60).padStart(2, "0")} min`;
}

/** A climb, a descent or an elevation: "266 ft (81 m)", "2,930 ft (893 m)" (thousands separated, as the repo writes them). */
export function formatClimb(metres: number): string {
  if (!usable(metres)) return DASH;
  return both(`${Math.round(metres * FEET_PER_METRE).toLocaleString("en-US")} ft`, `${Math.round(metres).toLocaleString("en-US")} m`);
}

/** The same in the rider's own unit alone: "266 ft". */
export const formatClimbOneUnit = (metres: number): string => formatClimb(metres).replace(/ \(.*\)$/, "");

/**
 * A length with the unit spelled out, miles to a tenth first, kilometres in brackets: "2.1 miles (3.4 km)",
 * "1.0 mile (1.6 km)". For a figure said as a name (the Climbs layer's "Category 3 climb, 2.1 miles (3.4 km)
 * at 4.6%", the owner's wording), where formatDistance would say "mi" and switch to feet when short.
 */
export function formatMilesSpelled(metres: number): string {
  if (!usable(metres)) return DASH;
  const miles = (metres / METRES_PER_MILE).toFixed(1);
  return both(spelledUnit(Number(miles), miles, "mile"), `${kmFigure(metres)} km`);
}

/**
 * A figure with its unit spelled out in the language in force, singular or plural as that language has it ("2.1 miles",
 * "2.1 millas", "5 segundos"), from the browser's own unit names (Intl), so no catalog holds them. The figure is ours as
 * written (a point for decimals, Western digits), as everywhere else in the app; a language that says "one" by the word
 * alone keeps its word. Was English only ("mile/miles" by hand; backlog 2026-11-12, languages).
 */
function spelledUnit(value: number, figure: string, unit: "mile" | "second"): string {
  try {
    const parts = new Intl.NumberFormat(locale(), {
      style: "unit",
      unit,
      unitDisplay: "long",
      numberingSystem: "latn",
      // A whole figure ("1.0") takes the word of the whole number ("1.0 mile", the owner's example), not CLDR's "1.0 miles".
      maximumFractionDigits: Number.isInteger(value) ? 0 : (figure.split(".")[1]?.length ?? 0),
    }).formatToParts(value);
    const isNumber = (type: string) => type === "integer" || type === "decimal" || type === "fraction" || type === "group";
    let placed = false;
    const out = parts
      .map((part) => {
        if (!isNumber(part.type)) return part.value;
        if (placed) return "";
        placed = true;
        return figure;
      })
      .join("");
    return out.trim() || `${figure} ${unit}s`;
  } catch {
    return `${figure} ${value === 1 ? unit : `${unit}s`}`;
  }
}

/** A speed from km/h: "12 mph (19 km/h)". */
export function formatSpeed(kmh: number): string {
  if (!usable(kmh)) return DASH;
  return both(`${Math.round(kmh / KMH_PER_MPH)} mph`, `${Math.round(kmh)} km/h`);
}

/** A speed from mph in the rider's units alone: "8 mph", or "13 km/h" in metric mode (a summary line has no room for both). */
export function formatSpeedOneUnit(mph: number): string {
  if (!usable(mph)) return DASH;
  return metricFirst() ? `${Math.round(mph * KMH_PER_MPH)} km/h` : `${Math.round(mph)} mph`;
}

/** A range of speeds from mph: "6 to 8 mph (10 to 13 km/h)", said as a range by a screen reader (not "6 minus 8"), miles first (the Mass Ride map's 6 to 8 mph, OWNER-DECISIONS 326). */
export function formatSpeedRange(lowMph: number, highMph: number): string {
  if (!usable(lowMph) || !usable(highMph)) return DASH;
  return both(`${rangeSaid(Math.round(lowMph), Math.round(highMph))} mph`, `${rangeSaid(Math.round(lowMph * KMH_PER_MPH), Math.round(highMph * KMH_PER_MPH))} km/h`);
}

/** A whole number of seconds, for "trying again in ...": "1 second", "5 seconds". */
export function formatSeconds(seconds: number): string {
  return spelledUnit(seconds, String(seconds), "second");
}

/** The distance as said, one unit only (Ride mode, WEB-NAV-plan.md Q4): "50 feet", "300 feet", "700 feet", "0.4 miles", "1 mile".
 *  Feet up to just under 1,000 ft, so a first warning at riding speed (about 160-300 m) is not
 *  rounded to tenths of a mile, up to a third off (routing audit D7). In metric mode metres up to just under
 *  a kilometre, on the same steps ("50 meters", "300 meters"), then kilometres to a tenth ("1.5 kilometers"). */
export function spokenDistance(metres: number): string {
  const m = Math.max(0, metres);
  if (metricFirst()) {
    if (m < 950) {
      const rounded = m >= 500 ? Math.round(m / 100) * 100 : m >= 200 ? Math.round(m / 50) * 50 : Math.max(10, Math.round(m / 10) * 10);
      return t("{n} meters", { n: rounded });
    }
    const km = Math.round(m / 100) / 10;
    if (km === 1) return t("1 kilometer");
    return t("{n} kilometers", { n: Number.isInteger(km) ? km.toFixed(0) : km.toFixed(1) });
  }
  const feet = m * FEET_PER_METRE;
  if (feet < 950) {
    const rounded = feet >= 500 ? Math.round(feet / 100) * 100
      : feet >= 200 ? Math.round(feet / 50) * 50 : Math.max(10, Math.round(feet / 10) * 10);
    return t("{n} feet", { n: rounded });
  }
  const miles = Math.round((m / METRES_PER_MILE) * 10) / 10;
  if (miles === 1) return t("1 mile");
  return t("{n} miles", { n: Number.isInteger(miles) ? miles.toFixed(0) : miles.toFixed(1) });
}

/** An area (Reach's rings, lib/reach.ts): "12 sq mi (31 km²)", or in metric mode "31 km² (12 sq mi)". */
export function areaText(sqMi: number, km2: number): string {
  const fixed = (n: number) => (n >= 10 ? n.toFixed(0) : n.toFixed(1));
  return both(`${fixed(sqMi)} sq mi`, `${fixed(km2)} km²`);
}

/**
 * A distance in the rider's own unit alone, as the lock screen's turn card shows it (lib/turnCard.ts): "450 ft",
 * "0.3 mi", "150 m", "1.2 km". Short distances to the nearest 50 (10 below 200), as the voice says them, so the card
 * changes every few seconds, not on every fix.
 */
export function cardDistance(metres: number): string {
  const m = Math.max(0, Number.isFinite(metres) ? metres : 0);
  const step = (v: number) => (v >= 200 ? Math.round(v / 50) * 50 : Math.max(10, Math.round(v / 10) * 10));
  if (metricFirst()) return m < 950 ? `${step(m)} m` : `${kmFigure(m)} km`;
  return m < FEET_BELOW_M ? `${step(m * FEET_PER_METRE)} ft` : `${milesFigure(m)} mi`;
}
