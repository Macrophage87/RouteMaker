/**
 * The words and numbers behind the (i) on each setting of Plan's ride type card (Stephen, 2026-12-31: "explain how we got
 * these values"). The numbers are the planner's own, asked for as a graph opens at the settings shown
 * (src/core/ride_figures.py; "Make sure these update as logic updates"). The few a sentence below states itself are in
 * QUOTED, which tests/test_ride_figures.py holds to the planner's.
 */
import { dialFields, hillsGradePosition, rideStart, sharpTurnWeightOf, turnSecondsOf, waitWeightOf, type Dials } from "./dials.ts";
import { FEET_PER_METRE, formatDistance, formatFeet, formatShortFeet, formatSpeed, KM_PER_MILE, METRES_PER_FOOT, METRES_PER_MILE, SEEK_MAX_SPAN_M, formatRoughDistance } from "./format.ts";
import { t } from "./i18n.ts";
import { rideIdOf, type PresetId } from "./presets.ts";
import { SEEK_PER_PCT } from "./ridePriorities.ts";
import { readSpeeds, speedFor, takesRiderSpeed, withSpeed } from "./ridingSpeed.ts";
import { metricFirst } from "./units.ts";

export type GraphId = "traffic" | "hills" | "surface" | "turns" | "bends" | "waits";

/** core/ride_figures.py `figures`: `road` and `junction` by LEVELS, `climb` by whole percent, the rest in the order drawn. */
export interface RideFigures {
  mph: number;
  road: number[];
  junction: number[];
  avoid_entry: number;
  entry_from: number;
  junction_times: number[];
  red_minutes: number;
  climb_time: number[];
  climb: number[];
  surface: number[];
  loose_gravel: boolean;
  turn: number[];
  /** By BEND_FT: the seconds lost, and what they count as. */
  bend_shown: number[];
  bend: number[];
  wait_shown: number[];
  wait: number[];
}

export const LEVELS = [1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5] as const;

/** The bends graphed, by radius in feet (core/ride_figures.py BEND_FT). */
export const BEND_FT = [15, 30, 50, 100] as const;

/** Planner figures the sentences below quote (tests/test_ride_figures.py). */
export const QUOTED = {
  lts3JunctionMi: 0.3,
  lts4JunctionMi: 0.76,
  avoidJunctionMi: 2,
  lts45Mi: 5.7,
  lts45DetourMi: 1,
  pushWeight: 5,
  jogFt: 330,
  suburbanWeight: 2,
  mostWeight: 5,
  climbFtPerMile: 79,
  slowestKmh: 8,
  leanDeg: 15,
};

/** The figures at these settings, or null where they did not come. */
export async function loadFigures(preset: PresetId, dials: Dials, signal?: AbortSignal): Promise<RideFigures | null> {
  try {
    const own = takesRiderSpeed(preset) ? withSpeed(dials, speedFor(readSpeeds(), rideIdOf(preset, dials))) : dials;
    const response = await fetch("/api/ride-figures", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ preset, ...dialFields(own) }),
      signal,
    });
    return response.ok ? ((await response.json()) as RideFigures) : null;
  } catch {
    return null;
  }
}

/** What a tap on the graph chooses between. */
export function graphNames(graph: GraphId): string[] {
  if (graph === "traffic") return LEVELS.map((level) => (level === 5 ? t("Avoid") : String(level)));
  if (graph === "hills") return Array.from({ length: 13 }, (_, grade) => `${grade}%`);
  if (graph === "surface") return [t("Paved"), t("Gravel"), t("Dirt"), t("Rough path")];
  if (graph === "turns") return [t("Turn"), t("2nd quick"), t("Sharp"), t("U-turn")];
  if (graph === "bends") return BEND_FT.map(formatShortFeet);
  return [t("Stop sign"), t("City light"), t("Suburban light")];
}

/** Where each graph starts: what the setting is mostly about. */
export const FIRST_PICK: Readonly<Record<GraphId, number>> = { traffic: 6, hills: 8, surface: 1, turns: 0, bends: 1, waits: 1 };

/** Three digits at most: "1.05", "4.3", "14". */
export const short = (n: number) => String(n >= 10 ? Math.round(n) : n >= 2 ? Number(n.toFixed(1)) : Number(n.toFixed(2)));

/** Calm miles as the rider's own units count them. */
export const inUnits = (miles: number) => (metricFirst() ? miles * KM_PER_MILE : miles);
export const calmUnit = () => (metricFirst() ? t("calm km") : t("calm mi"));
const calm = (miles: number) => `${short(inUnits(miles))} ${calmUnit()}`;
const feet = (n: number) => formatFeet(n * METRES_PER_FOOT);

/** The charge for entering a road of this level, calm miles; 0 for none. */
export const entryOf = (figures: RideFigures, at: number) => (LEVELS[at] >= figures.entry_from ? figures.avoid_entry : 0);

/** What the chosen bar or point says; the numbers between ** are bold. */
export function lead(graph: GraphId, f: RideFigures, at: number): string {
  const strong = (n: number | string) => `**${n}**`;
  if (graph === "traffic") {
    const level = LEVELS[at] === 5 ? t("Avoid") : `LTS ${LEVELS[at]}`;
    const entry = entryOf(f, at);
    return [
      t("{level}: a mile of road counts as {n} calm miles.", { level, n: strong(short(f.road[at])) }),
      f.junction[at] > 0 ? t("A junction counts as {n}.", { n: strong(calm(f.junction[at])) }) : t("Its junctions are free."),
      entry > 0 && t("Each time you enter the road adds {n}.", { n: strong(calm(entry)) }),
    ].filter(Boolean).join(" ");
  }
  if (graph === "hills") {
    const [all, time] = [short(f.climb[at]), short(f.climb_time[at])];
    const said = t("A mile at {grade}% counts as {n} flat miles.", { grade: at, n: strong(all) });
    return all === time ? said : `${said} ${t("The time alone is {n}.", { n: time })}`;
  }
  if (graph === "surface") return t("{surface}: a mile counts as {n} paved miles.", { surface: graphNames(graph)[at], n: strong(short(f.surface[at])) });
  if (graph === "turns") {
    const metres = (f.turn[at] * f.mph * KM_PER_MILE) / 3.6;
    return t("{turn}: counts as {n} seconds of riding, about {distance}.", { turn: graphNames(graph)[at], n: strong(f.turn[at]), distance: feet(Math.round((metres * FEET_PER_METRE) / 10) * 10) });
  }
  if (graph === "bends") return t("A bend of {radius} radius: {shown} seconds lost count as {n}.", { radius: feet(BEND_FT[at]), shown: short(f.bend_shown[at]), n: strong(short(f.bend[at])) });
  return t("{place}: a wait of {shown} seconds counts as {n}.", { place: graphNames(graph)[at], shown: f.wait_shown[at], n: strong(f.wait[at]) });
}

export type Tag = "study" | "measured" | "router" | "choice" | "default";
export const tagName = (tag: Tag): string =>
  ({ study: () => t("Study"), measured: () => t("Measured"), router: () => t("Router"), choice: () => t("Our choice"), default: () => t("Our default") })[tag]();

export interface Source {
  tag: Tag;
  name: string;
  line: string;
  /** The evidence the line rests on, opened in a new tab (Stephen, 2027-01-01). */
  cites?: readonly Cite[];
}
export interface Cite {
  name: string;
  url: string;
}
const from = (tag: Tag, name: string, line: string, ...cites: Cite[]): Source => ({ tag, name, line, cites });

/** What the lines cite, at the help pages' own addresses (docs/generator/sources.py; tests/test_ride_figures.py holds them to it). */
const CITED = {
  mekuria: { name: "Mekuria 2012", url: "https://transweb.sjsu.edu/sites/default/files/1005-low-stress-bicycling-network-connectivity.pdf" },
  furth: { name: "Furth 2017", url: "https://peterfurth.sites.northeastern.edu/level-of-traffic-stress/" },
  broach: { name: "Portland 2012", url: "https://ppms.trec.pdx.edu/media/1307553839HIVYEAW.pdf" },
  zimmermann: { name: "Eugene 2017", url: "https://doi.org/10.1016/j.trc.2016.12.009" },
  martin1998: { name: "Martin 1998", url: "https://doi.org/10.1123/jab.14.3.276" },
  allen_coggan: { name: "Allen, Coggan 2019", url: "https://books.google.com/books?vid=ISBN9781948006101" },
  skov: { name: "Skov-Petersen 2018", url: "https://repository.up.ac.za/bitstream/handle/2263/65159/SkovPetersen_How_2018.pdf?sequence=1" },
  fajans: { name: "Fajans, Curry 2001", url: "https://www.accessmagazine.org/spring-2001/bicyclists-hate-stop-signs" },
} satisfies Record<string, Cite>;

const rideTime = () => from("default", t("Ride time"), t("Rush hour, nights and weekends change this. Not shown here."));

function trafficSources(f: RideFigures, dials: Dials): Source[] {
  const extra = (at: number) => short(f.road[at] - 1);
  const top = dials.stress === 100;
  const novice = f.entry_from < 5;
  return [
    from("study", t("Levels"), t("Speed, lanes and traffic volume, from published tables, then rated road by road."), CITED.mekuria, CITED.furth),
    ...(novice ? [from("choice", t("One level busier"), t("Every road is priced as the next level up, and LTS 4 and up as Avoid."))] : []),
    ...(top
      ? [
          from("choice", t("Busiest first"), t("Avoids LTS {level} and up first. The graph shows how far it will detour.", { level: novice ? 3 : 4 })),
          from("default", t("Roads"), t("Miles worth riding to avoid a mile: {a} for LTS 3, {b} for LTS 4, {c} for Avoid.", { a: extra(4), b: extra(6), c: extra(8) })),
        ]
      : [from("router", t("Roads"), t("The router's price at this setting. Real roads vary.")), ...((dials.stress ?? 0) > 80 ? [from("default", t("Above 80"), t("Adds our own price to the router's."))] : [])]),
    from("default", t("LTS 1.5 and 2"), f.road[2] < 1.5 ? t("Only break ties between similar routes.") : t("Count for more than the tiebreak other rides use.")),
    ...(top || novice ? [] : [from("choice", "LTS 4.5", t("{n} more per mile than LTS 4. Detours add at most 25%, or {distance} if that is more.", { n: QUOTED.lts45Mi, distance: formatDistance(QUOTED.lts45DetourMi * METRES_PER_MILE) }))]),
    from("default", novice ? t("Entering LTS 4 and up") : t("Entering Avoid"), t("{n} each time, on top of the road's own cost.", { n: calm(f.avoid_entry) })),
    from("study", t("LTS 3 junction"), t("{n}: the top of what GPS studies of riders found.", { n: calm(QUOTED.lts3JunctionMi) }), CITED.broach, CITED.zimmermann),
    from("choice", t("Harder junctions"), t("{a} at LTS 4 and {b} at Avoid. Portland riders: {c} to {d}.", { a: calm(QUOTED.lts4JunctionMi), b: calm(QUOTED.avoidJunctionMi), c: short(inUnits(0.32)), d: calm(0.62) }), CITED.broach),
    ...(top
      ? [from("default", t("At this setting"), t("Junctions count {a} times that at LTS 3, {b} times at LTS 4 and up, and LTS 4 at least {n} minutes.", { a: f.junction_times[0], b: f.junction_times[1], n: f.red_minutes }))]
      : [
          ...(f.junction_times[0] < 1 ? [from("default", t("At this setting"), t("Junctions count {n}% of that.", { n: Math.round(f.junction_times[0] * 100) }))] : []),
          from("choice", t("Worst junctions"), t("LTS 4 and up add {n} minutes. Riders said bad junctions counted too little.", { n: f.red_minutes })),
        ]),
    rideTime(),
  ];
}

/** Where a setting started and, once the rider has moved it, where it is. */
const started = (own: string, now: string) => (own === now ? t("Starts at {own}.", { own }) : t("Starts at {own}. Yours is {now}.", { own, now }));

/** How Mountain Goat chooses a climb to ride out of its way for (core/hillseek.py, core/routing.py choose_climb). */
export function seekSources(dials: Dials): Source[] {
  const at = (hills: number) => `${Math.round(hills / SEEK_PER_PCT)}%`;
  return [
    from("default", t("Worth the detour"), t("{climb} of climbing per extra mile.", { climb: feet(QUOTED.climbFtPerMile) })),
    from("choice", t("Busy climbs"), t("Skipped if a calmer climb is nearly as good.")),
    from("default", t("Long rides"), t("No search between points over {span} apart.", { span: formatRoughDistance(SEEK_MAX_SPAN_M) })),
    from("default", t("This ride type"), started(at(rideStart("mountain-goat").hills), at(dials.hills))),
  ];
}

/** The ride types core/fit_round.py does not charge for rough unpaved path. */
const DIRT_RIDES: ReadonlySet<PresetId> = new Set<PresetId>(["gravel", "mountain-bike", "mountain-goat"]);

/** How the figures were got, a short line each. */
export function sources(graph: GraphId, f: RideFigures, preset: PresetId, dials: Dials, share: number): Source[] {
  const start = rideStart(rideIdOf(preset, dials));
  if (graph === "traffic") return trafficSources(f, dials);
  if (graph === "hills") {
    const at = (hills: number) => `${hillsGradePosition(hills)}%`;
    return [
      from("study", t("Time"), t("Cycling physics: weight, grade, rolling and air drag."), CITED.martin1998),
      from("default", t("Slowest climb"), t("Never slower than {speed}. Steeper costs effort, not time.", { speed: formatSpeed(QUOTED.slowestKmh) })),
      from("study", t("Comfortable grade"), t("The steepest you can climb and still talk, about 75% of your one-hour power."), CITED.allen_coggan),
      from("choice", t("Steeper"), t("Costs extra past your comfortable grade, rising fast.")),
      from("default", t("Too steep to ride"), t("Pushing counts {n} times its time.", { n: QUOTED.pushWeight })),
      from(preset === "default" ? "choice" : "default", t("This ride type"), started(at(start.hills), at(dials.hills))),
    ];
  }
  if (graph === "surface") {
    return [
      from("router", t("Slower riding"), t("The router's speed on each surface.")),
      ...(share > 0 ? [from("router", t("Roughness"), t("The router's penalty for each surface, times this setting."))] : []),
      from("choice", t("Gravel"), f.loose_gravel ? t("Priced as loose gravel, since thin tires can't handle it.") : t("Priced as packed gravel, since those paths ride fine.")),
      ...(DIRT_RIDES.has(preset) ? [] : [from("default", t("Rough paths"), t("We add more when choosing between routes."))]),
      dials.paved
        ? from("default", t("Paved only"), t("Sets this to {n} of 100.", { n: Math.round(share * 100) }))
        : from(share === 0.25 ? "router" : "default", t("This ride type"), t("Starts at {own}.", { own: Math.round(share * 100) })),
    ];
  }
  if (graph === "turns") {
    const sharp = sharpTurnWeightOf(preset, dials);
    return [
      from("default", t("Each turn"), t("Copenhagen riders: {right} for a right, {left} for a left.", { right: feet(62), left: feet(154) }), CITED.skov),
      from("default", t("Two quick turns"), t("The second, within {distance}, counts double.", { distance: feet(QUOTED.jogFt) })),
      from("default", t("Sharp and U-turns"), sharp === 1 || turnSecondsOf(preset, dials) === 0 ? t("Extra seconds.") : t("Extra seconds, times {n}.", { n: sharp })),
      from("default", t("Braking"), t("The time lost slowing down and speeding up.")),
    ];
  }
  if (graph === "bends") {
    return [
      from("default", t("Bend speed"), t("What a comfortable {n}° lean allows. Not measured.", { n: QUOTED.leanDeg })),
      from("default", t("Braking"), t("The time lost slowing down and speeding up.")),
      from("default", t("Which bends"), t("Read from the map's lines, on roads and trails. Sweeping curves are free, and junctions are under Turns.")),
      from("choice", t("Which way round"), t("Traffic still comes first.")),
    ];
  }
  const weight = waitWeightOf(preset, dials);
  return [
    from("default", t("Stop sign"), t("About 8 seconds at {speed}. A 2001 study suggests 9.5.", { speed: formatSpeed(18) }), CITED.fajans),
    from("measured", t("City light"), t("The median red crossing a big road, on DC-area rides."), { name: t("Our measurements"), url: "/about/routing.html#junction-time" }),
    from("choice", t("Suburban light"), t("On a big road, counted {n} times, or up to {most} with this setting.", { n: QUOTED.suburbanWeight, most: QUOTED.mostWeight })),
    from("default", t("This ride type"), started(`${waitWeightOf(preset, start)}×`, `${weight}×`)),
    rideTime(),
  ];
}
