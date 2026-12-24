/**
 * THE LIGHT MAP'S GROUND. Stephen, 2026-12-24, of the map look audit's quieter ground: "I like all of these". Protomaps'
 * light water, parks and woods are the calm levels' own aqua and green at full strength, so the land is quieter here, as
 * lib/mapFlavour.ts DARK_LIFT does for the dark map: the map, the share card and the blogs' maps all take it from here.
 * `zoo` is military land too, and the background is the earth's, so the map has no second edge where the archive ends.
 * The water names (`ocean_label`) are the map's own (stressStyle.js OTHER_LABEL), for the share card, which keeps
 * Protomaps' labels: its blue is 1.9:1 on this water.
 *
 * The greens and blue were searched, not picked by eye (2026-12-24): the calm levels' fills (LTS 1, 1.5, 2) are CIEDE2000 10
 * or more from each, or as far as on Protomaps' own, in normal, protan, deutan and tritan vision (LTS 1 on woods apart: 9.6
 * for a protanope), parks and water stand off the land as they did or more, and the Penn Line's gold keeps 3:1 on all.
 */
import { namedFlavor, type Flavor } from "@protomaps/basemaps";

const GROUND: Partial<Flavor> = {
  water: "#b0c8e0",
  park_b: "#b9cbb6",
  wood_b: "#cbddc3",
  scrub_b: "#cedec5",
  industrial: "#dbdad6",
  zoo: "#d9dcd3",
  ocean_label: "#1e3a8a",
};

/**
 * With the accessibility switch, or a system asking for more contrast: searched alike against that palette's blues, each
 * ground 1.26:1 or more off the land, as Protomaps' are. The water is a clearer blue: LTS 1 there is a pale one.
 */
const STRONG_GROUND: Partial<Flavor> = { water: "#98cbf3", park_b: "#b6cca6", wood_b: "#b8cfa4", scrub_b: "#b8cbae" };

export function lightColours(strong: boolean): Flavor {
  const light = namedFlavor("light");
  return { ...light, background: light.earth, ...GROUND, ...(strong ? STRONG_GROUND : {}) };
}
