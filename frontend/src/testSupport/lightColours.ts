// The light map's colors as this app ships them (lib/lightGround.ts), with the accessibility switch's own grounds
// beside them under names the tests' surface lists match, so a color is held on both.
import { lightColours } from "../lib/lightGround.ts";

const strong = lightColours(true);
export const LIGHT = { ...lightColours(false), wood_strong: strong.wood_b, scrub_strong: strong.scrub_b, park_strong: strong.park_b, water_strong: strong.water };
