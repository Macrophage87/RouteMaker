// DC's boundary stones on the map (lib/boundaryStones.ts): part of the map, with no switch, in every mode.
import { STONES, STONE_PX, stoneIcon, stoneWords, stonesGeoJson } from "../lib/boundaryStones.ts";
import { STONES_LAYER } from "./signPress.ts";
import { stopSignsLayer, useStopSigns, type StopSigns, type StopSignsProps } from "./stopSigns.ts";

export { stoneSpotRows as rowsNear } from "../lib/boundaryStones.ts";

/** Our default: they stand a mile apart, about 110 px here. */
export const STONES_MIN_ZOOM = 12;

const SIGNS: StopSigns = {
  layer: STONES_LAYER,
  px: STONE_PX,
  minZoom: STONES_MIN_ZOOM,
  nameMinZoom: 14,
  geoJson: stonesGeoJson,
  icons: ["stone", "gone"],
  draw: stoneIcon,
  card: (id, riding) => {
    const stone = STONES.find((s) => s.id === id);
    return stone ? { at: stone.at, words: stoneWords(stone, riding), noRide: stone.noRide } : null;
  },
};
export const stonesLayer = () => stopSignsLayer(SIGNS);

export function Overlay(props: StopSignsProps) {
  useStopSigns(SIGNS, props);
  return null;
}
