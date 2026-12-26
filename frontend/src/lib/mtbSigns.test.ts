// The mountain-bike trail signs' map images (v0.45.0; the owner, 2026-12-20, option B: "solid line + trail signs"):
// each level's shape in its colour inside a white outline, the unrated trails' brown ring, added once with the overlay.
import { test } from "node:test";
import assert from "node:assert/strict";
import { MTB_ATV_EDGE, MTB_LEVELS, MTB_SIGN, MTB_TRAIL, mtbSignImageId } from "../stressStyle.js";
import { addMtbSignImages, mtbSignIcon, mtbSignShape, type MtbSignShape } from "./mtbSigns.ts";
import { hexToRgb } from "./stationIcons.ts";

/** The pixel at (x, y) of an image, as [r, g, b, a]. */
function pixel(image: { width: number; data: Uint8Array }, x: number, y: number): number[] {
  const i = (Math.floor(y) * image.width + Math.floor(x)) * 4;
  return [...image.data.slice(i, i + 4)];
}

test("each sign's size on the map: a 14 px circle, a 12.5 px square, a 16 px diamond, a double diamond twice as wide, a small ring", () => {
  const box = (shape: MtbSignShape) => mtbSignShape(shape);
  const o = 2 * MTB_SIGN.outline;
  assert.equal(box("circle").width, 14 + o);
  assert.equal(box("square").width, 12.5 + o);
  assert.ok(Math.abs(box("diamond").height - (16 + 2 * MTB_SIGN.outline * Math.SQRT2)) < 1e-9);
  assert.ok(box("double-diamond").width > 1.5 * box("diamond").width && box("double-diamond").height === box("diamond").height);
  assert.ok(box("ring").width < box("circle").width, "the unrated ring is the smallest");
});

test("a sign is its colour in the middle, white at its edge, clear in its corners, at the device's pixel ratio", () => {
  for (const ratio of [1, 2, 3]) {
    for (const level of MTB_LEVELS) {
      const image = mtbSignIcon(level.sign as MtbSignShape, level.color, ratio);
      const { width, height } = mtbSignShape(level.sign as MtbSignShape);
      assert.equal(image.width, Math.ceil(width * ratio));
      assert.equal(image.height, Math.ceil(height * ratio));
      assert.equal(image.pixelRatio, ratio);
      // The double diamond's middle is where its two diamonds meet: its fill is a little to each side.
      const x = level.sign === "double-diamond" ? image.width / 2 + (MTB_SIGN["double-diamond"].gap / 2) * ratio : image.width / 2;
      assert.deepEqual(pixel(image, x, image.height / 2), [...hexToRgb(level.color), 255], `level ${level.level} at ${ratio}x`);
      if (level.sign !== "square") assert.equal(pixel(image, 0, 0)[3], 0, "a clear corner");
    }
  }
  // The white outline, just outside the shape: the circle's edge, straight up from its middle.
  const circle = mtbSignIcon("circle", MTB_LEVELS[0].color, 2);
  const y = circle.height / 2 - (MTB_SIGN.circle.px / 2 + MTB_SIGN.outline / 2) * 2;
  assert.deepEqual(pixel(circle, circle.width / 2, y), [255, 255, 255, 255]);
  // The ring: clear in its middle, brown on its band.
  const ring = mtbSignIcon("ring", MTB_TRAIL.color, 2);
  assert.equal(pixel(ring, ring.width / 2, ring.height / 2)[3], 0, "an open ring");
  assert.deepEqual(pixel(ring, ring.width / 2 + (MTB_SIGN.ring.px / 2) * 2, ring.height / 2), [...hexToRgb(MTB_TRAIL.color), 255]);
});

test("the overlay adds every sign's image once: the four levels' and the ring, white-edged and yellow, plain and the switch's, none twice", () => {
  const images = new Map<string, { width: number; height: number; ratio: number }>();
  const map = {
    hasImage: (id: string) => images.has(id),
    addImage: (id: string, image: { width: number; height: number }, options: { pixelRatio: number }) => {
      assert.ok(!images.has(id), `${id} added twice`);
      images.set(id, { width: image.width, height: image.height, ratio: options.pixelRatio });
    },
  };
  addMtbSignImages(map, 2);
  addMtbSignImages(map, 2);
  const ids = (strong: boolean, atv: boolean) => [...MTB_LEVELS.map((l) => mtbSignImageId(l.level, strong, atv)), mtbSignImageId(null, strong, atv)];
  // The trail areas' badges have an image each, made with their bars (lib/mtbAreas.ts).
  assert.deepEqual([...images.keys()], [...ids(false, false), ...ids(true, false), ...ids(false, true), ...ids(true, true)]);
  for (const image of images.values()) assert.equal(image.ratio, 2);
  // The switch's signs are drawn larger in more pixels at the same ratio, not scaled up on the map, so they stay sharp.
  for (const level of [1, 2, 3, 4, null]) {
    const plain = images.get(mtbSignImageId(level))!;
    const strong = images.get(mtbSignImageId(level, true))!;
    assert.ok(Math.abs(strong.width / plain.width - MTB_SIGN.strongScale) < 0.1, `level ${level ?? "unrated"}`);
  }
});

// The owner, 2026-12-26, of trails shared with ATVs: "have that white be a caution yellow".
test("a shared ATV trail's signs are outlined in yellow where the others are white, and are the same shape and color", () => {
  const images = new Map<string, { width: number; data: Uint8Array }>();
  addMtbSignImages({ hasImage: (id) => images.has(id), addImage: (id, image) => void images.set(id, image as never) }, 2);
  for (const strong of [false, true]) {
    for (const level of [1, 2, 3, 4, null]) {
      const white = images.get(mtbSignImageId(level, strong))!.data;
      const yellow = images.get(mtbSignImageId(level, strong, true))!.data;
      let changed = 0;
      for (let i = 0; i < white.length; i += 4) {
        // Fully drawn pixels only: at the edges two colors mix.
        if (white[i + 3] !== 255) continue;
        const was = [...white.slice(i, i + 3)];
        if (was.some((v) => v !== 255)) continue;
        assert.deepEqual([...yellow.slice(i, i + 3)], [...hexToRgb(MTB_ATV_EDGE)], `level ${level ?? "unrated"}`);
        changed += 1;
      }
      assert.ok(changed > 40, `level ${level ?? "unrated"}: ${changed} outline pixels`);
      assert.deepEqual([...yellow].filter((_, i) => i % 4 === 3), [...white].filter((_, i) => i % 4 === 3), "the same shape");
    }
  }
});

test("the switch's unrated ring is the darker brown the legend draws it in", () => {
  const ring = mtbSignIcon("ring", MTB_TRAIL.strongColor, 2, MTB_SIGN.strongScale);
  assert.deepEqual(pixel(ring, ring.width / 2 + (MTB_SIGN.ring.px / 2) * 2 * MTB_SIGN.strongScale, ring.height / 2), [...hexToRgb(MTB_TRAIL.strongColor), 255]);
});
