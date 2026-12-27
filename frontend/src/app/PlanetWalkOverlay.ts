// The Planet Walk's Sun and planets on the map (lib/planetWalk.ts): part of the map, with no switch, in every mode. A press opens the planet's card, with Ride here as at other stops.
import { PLANET_PX, WALK_STOPS, planetIcon, walkGeoJson, walkWords } from "../lib/planetWalk.ts";
import { PLANETS_LAYER } from "./signPress.ts";
import { stopSignsLayer, useStopSigns, type StopSigns, type StopSignsProps } from "./stopSigns.ts";

export { walkSpotRows as rowsNear } from "../lib/planetWalk.ts";

export const PLANETS_MIN_ZOOM = 13;
/** Mercury to Mars from here: further out they would lie on the Sun. */
export const INNER_MIN_ZOOM = 15;

const PLANETS: StopSigns = {
  layer: PLANETS_LAYER,
  px: PLANET_PX,
  minZoom: PLANETS_MIN_ZOOM,
  nameMinZoom: 16,
  filter: ["step", ["zoom"], ["!", ["get", "inner"]], INNER_MIN_ZOOM, true],
  geoJson: walkGeoJson,
  icons: WALK_STOPS.map((s) => s.id),
  draw: planetIcon,
  card: (id, riding) => {
    const stop = WALK_STOPS.find((s) => s.id === id);
    return stop ? { at: stop.at, words: walkWords(stop, riding) } : null;
  },
};
export const planetsLayer = () => stopSignsLayer(PLANETS);

export function Overlay(props: StopSignsProps) {
  useStopSigns(PLANETS, props);
  return null;
}
