/**
 * The mountain-bike trail signs' map images (stressStyle.js MTB_SIGN; the owner, 2026-12-20, option B: "solid line +
 * trail signs"): a green circle, blue square, black diamond, red double diamond, and a brown ring for an unrated
 * trail, each in a white outline. Drawn pixel by pixel (stationIcons.ts rasterise), so node --test can look at them.
 * The legend's swatches draw the same shapes in SVG from the same numbers (mtbSignShape).
 */
import { MTB_AREA, MTB_SIGN, accessibilityOn, mtbSigns } from "../stressStyle.js";
import { hexToRgb, rasterise, type Raster, type Rgb } from "./stationIcons.ts";

export type MtbSignShape = "circle" | "square" | "diamond" | "double-diamond" | "ring" | "area";

/**
 * A sign's geometry in CSS pixels, about its centre: its box (outline included), and for a point what it is there:
 * "fill" (the sign's colour), "outline" (white) or null (clear).
 */
export function mtbSignShape(shape: MtbSignShape): { width: number; height: number; at: (dx: number, dy: number) => "fill" | "outline" | null } {
  const o = MTB_SIGN.outline;
  // A diamond's outline is `o` out from each edge: in |dx| + |dy| that is o times the square root of 2.
  const diagonal = o * Math.SQRT2;
  switch (shape) {
    case "circle": {
      const r = MTB_SIGN.circle.px / 2;
      const box = 2 * (r + o);
      return { width: box, height: box, at: (dx, dy) => pick(Math.hypot(dx, dy), r, r + o) };
    }
    case "square": {
      const h = MTB_SIGN.square.px / 2;
      const box = 2 * (h + o);
      return { width: box, height: box, at: (dx, dy) => pick(Math.max(Math.abs(dx), Math.abs(dy)), h, h + o) };
    }
    case "diamond": {
      const r = MTB_SIGN.diamond.px / 2;
      const box = 2 * (r + diagonal);
      return { width: box, height: box, at: (dx, dy) => pick(Math.abs(dx) + Math.abs(dy), r, r + diagonal) };
    }
    case "double-diamond": {
      const { px, gap } = MTB_SIGN["double-diamond"];
      const r = px / 2;
      const height = 2 * (r + diagonal);
      const side = (dx: number, dy: number) => Math.min(Math.abs(dx - gap / 2), Math.abs(dx + gap / 2)) + Math.abs(dy);
      return { width: gap + height, height, at: (dx, dy) => pick(side(dx, dy), r, r + diagonal) };
    }
    case "ring": {
      const { px, stroke } = MTB_SIGN.ring;
      const r = px / 2;
      const box = 2 * (r + stroke / 2 + o);
      return { width: box, height: box, at: (dx, dy) => pick(Math.abs(Math.hypot(dx, dy) - r), stroke / 2, stroke / 2 + o) };
    }
    case "area": {
      // The trail areas' badge (stressStyle.js MTB_AREA, lib/mtbAreas.ts mtbAreaIcon): a rounded square, two white peaks (drawn as "outline") in it.
      const { px, radius } = MTB_AREA;
      const h = px / 2;
      const box = 2 * (h + o);
      const edge = (dx: number, dy: number) => Math.hypot(Math.max(Math.abs(dx) - h + radius, 0), Math.max(Math.abs(dy) - h + radius, 0)) - radius;
      // A peak: its top at (x, top), its foot at h / 2 below the middle, `half` wide each side there.
      const peak = (dx: number, dy: number, x: number, top: number, half: number) => dy <= h / 2 && dy >= top && Math.abs(dx - x) <= (half * (dy - top)) / (h / 2 - top);
      return {
        width: box,
        height: box,
        at: (dx, dy) => {
          const d = edge(dx, dy);
          if (d > o) return null;
          if (d > 0) return "outline";
          return peak(dx, dy, h * 0.2, -h * 0.55, h * 0.62) || peak(dx, dy, -h * 0.4, -h * 0.1, h * 0.45) ? "outline" : "fill";
        },
      };
    }
  }
}

const pick = (d: number, fill: number, outline: number) => (d <= fill ? "fill" : d <= outline ? "outline" : null);

/**
 * A sign's image at `pixelRatio`, in its colour and the white outline (`edge`: yellow on an ATV trail), `scale` times its size (the accessibility
 * switch's larger signs, drawn in more pixels rather than scaled up on the map, so they stay sharp).
 */
export function mtbSignIcon(shape: MtbSignShape, colour: string, pixelRatio = 2, scale = 1, edge: string = MTB_SIGN.outlineColor): Raster {
  const { width, height, at } = mtbSignShape(shape);
  const density = pixelRatio * scale;
  const w = Math.ceil(width * density);
  const h = Math.ceil(height * density);
  const fill = hexToRgb(colour);
  const outline = hexToRgb(edge);
  return rasterise(
    w,
    pixelRatio,
    (x, y): Rgb | null => {
      const part = at((x - w / 2) / density, (y - h / 2) / density);
      return part === "fill" ? fill : part === "outline" ? outline : null;
    },
    h,
  );
}

/** The trail areas' image's bottom edge, in CSS px below the badge's middle: the bar's foot and its white outline (lib/mtbAreas.ts mtbAreaIcon). */
export const barFoot = () => MTB_AREA.bar.top + MTB_AREA.bar.height + MTB_SIGN.outline;

export type Box = { left: number; right: number; top: number; bottom: number };

/** Half the trail area's image's width, in CSS px at the plain size: the badge's or, wider, its bar's and their outline. */
export const mtbAreaHalf = (bar: number = MTB_AREA.bar.width) => Math.max(MTB_AREA.px, bar) / 2 + MTB_SIGN.outline;

/**
 * Where a badge draws about its point, in CSS px: the badge and its bar `bar` px wide, and its words to the right, a
 * line each (stressStyle.js mtbAreaLayout; a line's width from its letters, at 0.6 of its size each, a little over the
 * font's; its height MapLibre's line height, 1.2 of the size; the lines centred on the badge's middle).
 */
export function mtbAreaBox(label: string, strong: boolean = accessibilityOn(), bar: number = MTB_AREA.bar.width): Box {
  const scale = strong ? MTB_SIGN.strongScale : 1;
  const half = (MTB_AREA.px / 2 + MTB_SIGN.outline) * scale;
  const size = strong ? MTB_AREA.text.strongSize : MTB_AREA.text.size;
  const lines = label.split("\n");
  const tall = (lines.length * size * 1.2) / 2;
  const wide = Math.max(...lines.map((line) => line.length)) * size * 0.6;
  return { left: -mtbAreaHalf(bar) * scale, right: mtbAreaHalf(bar) * scale + MTB_AREA.text.gap + wide, top: Math.min(-half, -tall), bottom: Math.max(barFoot() * scale, tall) };
}

/** The parts of a MapLibre map the signs' images use. */
export interface SignImageMap {
  hasImage(id: string): boolean;
  addImage(id: string, image: Omit<Raster, "pixelRatio">, options: { pixelRatio: number }): void;
}

/** The device's pixel ratio for the images, 1 to 3, as the other map icons take it. */
export function signPixelRatio(): number {
  return Math.min(Math.max(globalThis.devicePixelRatio || 1, 1), 3);
}

/**
 * Add every sign's image the map has not got, white-edged and yellow, plain and the accessibility switch's (lib/mapGlue.ts addStressOverlay,
 * before the signs' layer, so a map whose style was made again gets them again with its overlay; the switch then only
 * picks the other set, stressStyle.js mtbSignImage).
 */
export function addMtbSignImages(map: SignImageMap, pixelRatio: number = signPixelRatio()): void {
  const signs = [false, true].flatMap((atv) => [...mtbSigns(false, atv), ...mtbSigns(true, atv)]);
  for (const sign of signs as Array<{ id: string; shape: MtbSignShape; color: string; scale: number; outline: string }>) {
    if (map.hasImage(sign.id)) continue;
    const { pixelRatio: ratio, ...image } = mtbSignIcon(sign.shape, sign.color, pixelRatio, sign.scale, sign.outline);
    map.addImage(sign.id, image, { pixelRatio: ratio });
  }
}
