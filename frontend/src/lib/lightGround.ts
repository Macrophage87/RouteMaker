/**
 * THE LIGHT MAP'S GROUND. Stephen, 2026-12-24, of the map look audit's quieter ground: "I like all of these". Protomaps'
 * light water, parks and woods are the calm levels' own aqua and green at full strength, so the land is quieter here, as
 * lib/mapFlavour.ts DARK_LIFT does for the dark map: the map, the share card and the blogs' maps all take it from here.
 * `zoo` is military land too, and the background is the earth's, so the map has no second edge where the archive ends.
 * The water names (`ocean_label`) are the map's own (stressStyle.js OTHER_LABEL), for the share card, which keeps
 * Protomaps' labels: its blue is 1.9:1 on this water.
 */
import { namedFlavor, type Flavor } from "@protomaps/basemaps";

const GROUND: Partial<Flavor> = {
  water: "#a6cbe3",
  park_b: "#b2d2ac",
  wood_b: "#cbddc4",
  scrub_b: "#d2e0cb",
  industrial: "#dbdad6",
  zoo: "#d9dcd3",
  ocean_label: "#1e3a8a",
};

/**
 * With the accessibility switch, or a system asking for more contrast, woods and grass stand off the land as they did
 * (1.2:1; the quiet ones are 1.08 and 1.04). The water is the same: any darker and the Penn Line's gold is under 3:1.
 */
const STRONG_GROUND: Partial<Flavor> = { wood_b: "#b4d3a8", scrub_b: "#bcd3b6" };

export function lightColours(strong: boolean): Flavor {
  const light = namedFlavor("light");
  return { ...light, background: light.earth, ...GROUND, ...(strong ? STRONG_GROUND : {}) };
}
