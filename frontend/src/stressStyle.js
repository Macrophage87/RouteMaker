/**
 * The stress overlay's paint definition.
 *
 * Kept as data rather than as inline style calls so that it can be asserted:
 * the accessibility rule is that nothing encodes meaning in colour alone, and a
 * rule that lives only in a reviewer's memory is one dash width away from being
 * broken. Each tier therefore carries a dash pattern and a label as well as a
 * colour, which also makes the overlay legible in the printed black and white a
 * marshal actually carries.
 *
 * Relative luminance decreases monotonically as stress rises, so the ordering
 * survives greyscale printing rather than running through hues that flatten
 * into the same grey. The test computes that luminance from the colour itself;
 * an earlier version compared a `lightness` number typed by hand beside each
 * colour, which meant the palette could violate the property while the test
 * passed. It did: LTS4 was the darkest tier of the four and sat eight grey
 * levels from LTS1, so on a marshal's black-and-white sheet "comfortable" and
 * "heavy traffic" printed the same.
 *
 * Each tier also carries a casing: a solid line drawn under it, two pixels
 * wider, in a colour chosen to stand apart from both the tier and whatever the
 * line is drawn over. The calm tiers are light greens, and on the base map
 * they are drawn over parkland, woods and scrub that are the same light greens
 * (LTS 1 against the park fill was 1.00:1), so without the casing the calmest
 * streets - the ones this map exists to find - were the invisible ones. A dark
 * casing under LTS 1 and 2 and a white one under LTS 3 and 4 keeps every tier
 * at least 3:1 from the map (WCAG 1.4.11's figure for graphics) and from both
 * themes' panel behind the legend; stressContrast.test.ts measures that
 * against the base map's own fill colours.
 */

import { MASS_SOURCE_ID, massHides, massLayers } from "./massStyle.js";
import { seaNameLayer } from "./lib/seaNames.ts";

// The tiers' shapes: what tells them apart without colour. Weight rises with
// stress (OWNER-DECISIONS 274, 283: "If I didn't see the key, I'd think that
// LTS4 was lower stress"): ink - the share of the line that is drawn (the dash
// duty cycle) times its width - rises strictly from LTS 1 to Avoid. LTS 1 is a
// thin solid line; LTS 2 and LTS 3 are dashed, LTS 3 with the shorter dash and
// the wider line; LTS 4 is near-solid and heavy (long dashes, a pixel's gap per
// five); Avoid is the widest and keeps a dash-dot nothing else has. Every dash
// list has an even length (see below).
//
// A dash's gaps show the casing under it, so a gap is only as calm as its share
// of the line times the casing's contrast with the line ("harshness",
// gapHarshness below). OWNER-DECISIONS 292: LTS 3's [2, 1] over a near-black
// casing ("that black in the LTS3 is a bit too harsh, especially with LTS4 being
// white") was the harshest pattern on the map, 1.51 against LTS 4's 0.67. Its
// dash keeps its length (8.5 px, the short dash that is LTS 3's own) and its gap
// is cut to 0.4 of the width (1.7 px, a sixth of the line) over a softer brown
// casing: 0.60, no harsher than LTS 4. stressSalience.test.ts holds harshness
// non-decreasing from LTS 3 to LTS 4 to Avoid in every palette, plain and strong.
// The labels are the owner's step words (OWNER-DECISIONS 441l, 441j: "5 is just avoid"), the
// ones the road panel and its editor use (core/segment_info.py TIER_WORDS); 460.8-11 switched
// the legend to them from its own.
const TIER_SHAPES = [
  // A solid line is `null`, never [1]: a one-entry dash array is an odd list,
  // which SVG (the legend) repeats into [1, 1] - a dashed swatch for a line
  // the map draws solid (OWNER-DECISIONS 279). Every dash here has an even length.
  { tier: 1, label: "Comfortable for everyone", short: "LTS 1", dash: null, width: 2.5 },
  { tier: 2, label: "Fine for adults", short: "LTS 2", dash: [4, 1], width: 3.25 },
  { tier: 3, label: "For experienced cyclists", short: "LTS 3", dash: [2, 0.4], width: 4.25 },
  { tier: 4, label: "High stress: busy, fast traffic", short: "LTS 4", dash: [8, 1], width: 5 },
  // Not a Furth tier: legal for a bicycle and best avoided (the owner's fifth
  // category, 2026-09-27): the widest line and a dash-dot nothing else uses.
  { tier: 5, label: "Avoid", short: "Avoid", dash: [5, 1, 0.5, 1], width: 6.5 },
];

/**
 * THE STRESS COLOURS, in one place. The owner, 2026-09-29: "Also, let's change
 * the color scheme. I like LTS 1 and 2. Maybe yellow and orange for LTS 3,
 * orange and red for LTS 4, and red and black for Avoid." (OWNER-DECISIONS
 * 74). LTS 1 and 2 are kept as they were; two readings of "X and Y" were built
 * for the owner to choose between. OWNER-DECISIONS 351 (2026-10-04, on the
 * warm palette's LTS 3, which "looks unpaved" beside the brown unpaved ramp,
 * 350): "2 tone is better", "Make two-tone the default". So the default is
 * "twotone", in the owner's colours, and "blended" (a link's `?palette=warm`)
 * stays as an option. Where the two-tone colours break a rule the warm palette
 * keeps, the break is reported, not fixed: testSupport/defaultConflicts.ts
 * lists them, and defaultPalette.test.ts holds the default to every other rule
 * and to exactly those. 371 took two of the fixes proposed: LTS 3 and LTS 4 are
 * ringed in near-black (#1c1917), which makes both 3:1 on the base map, and the
 * yellow is #f3c81a (#f2c21b before), 1.44:1 from LTS 4 for a deuteranope.
 * What is left: the line on its own edge inside the ring, the greyscale order,
 * LTS 4 less saturated than LTS 3, Avoid against LTS 4 under deuteranopia, and
 * the same-tier paved/unpaved pairs listed there.
 *
 * - "blended": one colour per tier between the two named - LTS 3 amber (over
 *   a dark casing, since amber is not 3:1 on the base map's greens), LTS 4 a
 *   saturated red (over white) and Avoid a near-black (over a bright red
 *   casing). Relative luminance still falls tier by tier (0.57, 0.28, 0.23,
 *   0.12, 0.003), so greyscale print keeps the order; LTS 2 and 3 are only 1.17:1 apart in grey, where their dashes
 *   (long, even) tell them apart - an amber dark enough for 1.4:1 is brown.
 *   OWNER-DECISIONS 274 (2026-10-03: "LTS3 looks more distinctive than LTS4
 *   and Avoid is hard to tell apart"): LTS 4 was a dark, dull red (#a32814,
 *   CIELAB chroma 64, the same as LTS 3's amber) and Avoid a dark maroon
 *   (#4a0810) beside it. LTS 4 is now a saturated red (#c80018, chroma about 80, 15
 *   more than the amber) and Avoid a near-black on a coral-red casing, wider
 *   still and dashed as nothing else is, so the pair differ in shape, width
 *   and casing as well as hue; stressContrast.test.ts holds the salience order
 *   and that separation.
 * - "twotone" (the default since 351): the first colour as the line, the
 *   second as its casing - LTS 3 yellow on orange, LTS 4 orange on red, Avoid
 *   red on black, LTS 3 and LTS 4 ringed in near-black (371). Closer to the
 *   owner's words; inside the ring the line on its edge is 1.53:1 (LTS 3) and
 *   2.34:1 (LTS 4), and the greyscale order is lost (defaultPalette.test.ts and
 *   testSupport/defaultConflicts.ts hold exactly what is reported).
 * - "cvd" (OWNER-DECISIONS 208): the colour-blind-friendly option a rider
 *   switches to in the panel. Not a reading of the owner's colours: it is
 *   chosen by measurement to stay apart under protanopia, deuteranopia and
 *   tritanopia (Machado 2009, severity 1.0). The comfortable tiers are light
 *   and mid blue, LTS 3 a burnt orange, LTS 4 a dark red and Avoid a
 *   blue-black: blue against orange is the pair all three deficiencies keep,
 *   and the lightness falls tier by tier, so greyscale order holds too.
 *   Every adjacent pair is CIEDE2000 20 or more apart under normal vision and
 *   under each simulation (stressContrast.test.ts; the table is in
 *   docs/DEVELOPMENT.md, "The accessibility switch and the colour-blind-friendly
 *   palette"). The blue-black is not a neutral black on purpose: a protanope
 *   sees LTS 4's dark red as near-black, and a neutral black Avoid beside it
 *   measures about 17 apart (#000000, 16.9 under protanopia). LTS 4 and
 *   Avoid are told apart by casing too: white under LTS 4, light yellow under
 *   Avoid.
 */
export const PALETTES = {
  blended: {
    1: { color: "#9ed3ac", casing: "#2f5d47" },
    2: { color: "#57a06c", casing: "#1a2638", gap: "#7a8fa3" },
    3: { color: "#bf730b", casing: "#45290a" },
    4: { color: "#c80018", casing: "#ffffff" },
    5: { color: "#14040a", casing: "#ee3b2c" },
  },
  twotone: {
    // A beta tester, 2026-12-15: LTS 1 and 1.5 were too similar. LTS 1 a pale aqua (#9ed3ac before), 1.5 a
    // brighter mint (HALF_PALETTES), 19 CIEDE2000 apart (12.4 for a tritanope; 8.0 before).
    1: { color: "#b3e6e0", casing: "#2f5d47" },
    2: { color: "#57a06c", casing: "#1a2638", gap: "#7a8fa3" },
    // 371: the yellow a shade lighter (#f2c21b before), so LTS 3 and LTS 4 are 1.4:1 apart for a deuteranope;
    // LTS 3 and LTS 4 ringed in near-black, so both are 3:1 on the base map; Avoid ringed in the legend only.
    3: { color: "#f3c81a", casing: "#f28c28", ring: "#1c1917" },
    // The owner, 2026-10-31: "I think today's orange should be 3.5 with 4 at some sort of red and 4.5
    // darkred". LTS 4 is a red on a near-black red edge, 3:1 from it, so it needs no ring (today's orange on
    // red is 3.5's look, HALF_PALETTES; a white edge vanished into the route's white band, and the owner saw
    // "LTS4 width looks smaller"). Avoid, red before, is the route's magenta (avoidColour.ts; the owner's pick,
    // 2026-10-31), so no red is Avoid; on the map its edge is white, 3:1 and more from LTS 4's dark one, and
    // ringed in near-black, so it is 3:1 on the park greens too.
    4: { color: "#e3261c", casing: "#560a0e" },
    5: { color: "#d6008f", casing: "#ffffff", ring: "#1c1917" },
  },
  cvd: {
    1: { color: "#d2eafc", casing: "#0a1a2f" },
    2: { color: "#5d99d2", casing: "#0a1a2f", gap: "#a7b4c1" },
    3: { color: "#cd4b0a", casing: "#0a1a2f" },
    4: { color: "#6a0a06", casing: "#ffffff" },
    // Avoid's casing is a light yellow (Okabe-Ito #f0e442) of its own, as the
    // default palette's Avoid has its red: on white like LTS 4's, the pair were
    // 1.56:1 apart on the same casing (the a11y review's SF5), and this palette is
    // the one the accessibility switch turns on. Not white, and not LTS 3's
    // orange; 14.8:1 from the blue-black line (stressSalience.test.ts holds the
    // pair apart in casing, and Avoid's line 3:1 from it).
    5: { color: "#08081e", casing: "#f0e442" },
  },
};

/**
 * A half step's own colours (the owner, 2026-10-30: "There's definitely room in the color spectrum
 * where we are drawing routes to include half steps"), by palette and the half step's lower level:
 * its line, its casing (the route's halo, 3:1 from the line but for the default's 3.5, the two-tone reading
 * kept from the old LTS 4, inside its ring) and a near-black ring where it needs one. 1.5 and 2.5 are in-between greens, 3.5 is the default palette's old LTS 4 (orange on
 * red, ringed) and 4.5 a dark red on LTS 4's red, ringed, the reverse of LTS 4 (2026-10-31). From HALF_STEP_MIN_ZOOM the map draws a
 * paved half step in these over its lower level's pattern, and the route draws its sections in them
 * (routeColours.ts). The colour-blind-friendly palette has none (`HALF_DASHED`): no in-between colour
 * there is far enough from both its neighbours for every colour vision (about 7 to 15 CIEDE2000 at
 * best), so a half step keeps the lower level's colour with the next level's dash, the cue that is
 * not colour (441u, 458), on the map and on the route alike.
 */
export const HALF_PALETTES = {
  blended: {
    1: { color: "#7bb98c", casing: "#2f5d47" },
    2: { color: "#968c49", casing: "#1a2638" },
    3: { color: "#c54d14", casing: "#ffffff" },
    4: { color: "#670d16", casing: "#ffffff" },
  },
  twotone: {
    1: { color: "#50d490", casing: "#2f5d47" }, // a brighter mint (#6fc48a before; 2026-12-15, see PALETTES.twotone)
    2: { color: "#9fb83a", casing: "#1a2638" },
    3: { color: "#f28c28", casing: "#c81e1e", ring: "#1c1917" },
    4: { color: "#560a0e", casing: "#e3261c", ring: "#1c1917" },
  },
};

/** The palettes whose half steps are the lower level with the next level's dash, not colours of their own. */
export const HALF_DASHED = new Set(["cvd"]);

/**
 * The outline on a half step's dash where the dash is too close to its line (458b), by palette and the
 * half step's lower level: the default palette's 3.5 (LTS 4's orange dash on LTS 3's yellow, about
 * 1.5:1) gets a near-black outline, and the colour-blind palette's 4.5 (Avoid's blue-black dash on LTS
 * 4's dark red, about 1.6:1) a white one. Its 2.5 has a navy one since 2026-12-24 (the owner's yes to the
 * map look audit): LTS 3's dash on LTS 2's blue is about 1.5:1 in the weakest color vision. Each is at least 3:1
 * from both the dash and the line
 * (halfSteps.test.ts; HALF_OUTLINE_MIN_CONTRAST). See `halfStepLayers`.
 */
export const HALF_OUTLINES = {
  cvd: { 2: "#0a1a2f", 4: "#ffffff" },
};

/** The palette the map uses unless the address or the accessibility switch asks for another. */
export const DEFAULT_PALETTE = "twotone";

/**
 * The palettes' names in a link (`?palette=`), which say nothing of who uses them
 * (OWNER-DECISIONS 321: "Make sure that the link text doesn't scream 'disability' in the
 * parameters."): "twotone" the default (since 351), "warm" the option that was the
 * default before, "cool" the blue-and-orange one the switch turns on. The names in the code stay as they were.
 * linkPalette.test.ts holds every name and value a link can carry to a denylist.
 */
export const PALETTE_LINK_NAMES = { blended: "warm", twotone: "twotone", cvd: "cool" };

/**
 * A link's palette value as the palette it names: the names above, and the older
 * values (`blended`, `cvd`) still read, silently, so a link already shared still works.
 * Nothing writes the older values.
 */
function paletteOfLinkValue(value) {
  const named = Object.entries(PALETTE_LINK_NAMES).find(([, name]) => name === value)?.[0];
  if (named) return named;
  return Object.hasOwn(PALETTES, value) ? value : null;
}

/**
 * The address's query with an older palette value (`blended`, `cvd`) renamed to its
 * neutral name (`warm`, `cool`), or null where there is nothing to rename. The page
 * writes it back into the address bar on load, so a rider who opens an old link and
 * copies the address does not pass the old value on (321: "any existing link flags of
 * this kind are renamed the same way"; the release re-check's S4).
 */
export function neutralPaletteSearch(search) {
  const match = /(^|[?&])palette=([a-z]+)/.exec(search ?? "");
  if (!match || !Object.hasOwn(PALETTE_LINK_NAMES, match[2])) return null;
  const name = PALETTE_LINK_NAMES[match[2]];
  if (name === match[2]) return null;
  return search.slice(0, match.index) + `${match[1]}palette=${name}` + search.slice(match.index + match[0].length);
}

/** The palette an address's query string names (`?palette=twotone`), or the default. */
export function paletteFrom(search) {
  return queryPalette(search) ?? DEFAULT_PALETTE;
}

/** The palette the accessibility switch turns on (OWNER-DECISIONS 208, 211). */
export const ACCESSIBILITY_PALETTE = "cvd";

/** Where the switch is remembered, per browser: "on" or "off". */
export const ACCESSIBILITY_STORAGE_KEY = "routemaker.accessibility";

/** With the switch on, each line is this much wider (pixels), and its casing this much wider than that. */
export const STRONG_WIDTH_EXTRA = 0.5;
export const STRONG_CASING_EXTRA_PX = 3;

/** The palette an address names (`?palette=cool`), or null when it names none this page has. */
export function queryPalette(search) {
  const match = /(?:^|[?&])palette=([a-z]+)/.exec(search ?? "");
  return match ? paletteOfLinkValue(match[1]) : null;
}

/** The browser's localStorage, or null where reaching it throws (blocked site data, some embedded views). */
function browserStorage() {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
}

/**
 * The palette to start with: the address's (`?palette=`), else the
 * colour-blind-friendly one when the accessibility switch is on, else the
 * default.
 */
export function resolvePalette(search, accessibility = false) {
  return queryPalette(search) ?? (accessibility ? ACCESSIBILITY_PALETTE : DEFAULT_PALETTE);
}

/**
 * A casing pushed to its extreme: black under a dark one, white under a light
 * one - for the calm tiers, whose casing is a halo against the park greens.
 * A busy tier's casing (LTS 3 and up, `keep`) is left as it is: it is what
 * shows in the tier's dash gaps, and black there is the harshness the owner
 * asked to be rid of (OWNER-DECISIONS 292; black under LTS 3 would make its
 * gaps harsher than LTS 4's white ones), while Avoid's is a colour of its own
 * (the default palette's red, OWNER-DECISIONS 274; the colour-blind-friendly
 * palette's light yellow, the a11y review's SF5), where black would put the
 * near-black line on black and white would give up the cue. The switch still
 * widens every line and casing.
 */
function strongerCasing(hex, keep = false) {
  if (keep) return hex;
  return relativeLuminance(hex) < 0.5 ? "#000000" : "#ffffff";
}

/**
 * How harsh a tier's dash gaps are: the share of the line that is gap, times
 * the contrast between the casing that shows in the gaps and the line
 * (OWNER-DECISIONS 292). 0 for a solid line.
 */
export function gapHarshness(tier) {
  if (!tier.dash) return 0;
  const gaps = tier.dash.filter((_, i) => i % 2 === 1).reduce((a, b) => a + b, 0);
  const all = tier.dash.reduce((a, b) => a + b, 0);
  return (gaps / all) * contrastRatio(tier.gap ?? tier.casing, tier.color);
}

/** Below this a casing is dark (a near-black), dark enough to be a faint line's edge. */
const DARK_CASING_LUMINANCE = 0.05;

/**
 * The tiers, with a palette's colours. With `strong` (the accessibility
 * switch) they are drawn stronger: lines half a pixel wider, the calm tiers'
 * casings black or white, and every casing a pixel wider again. Each tier
 * carries the casing's extra width (`casingExtra`) and whether it is drawn
 * strong (`strong`, which also widens the painted-lane rail), which the layers
 * and the legend read.
 */
/** The half step above `tier` in its own colours, the calm one's casing pushed with the switch as its level's is; null where it has none. */
function halfColours(palette, tier, strong) {
  const own = HALF_DASHED.has(palette) ? null : HALF_PALETTES[palette]?.[tier];
  if (!own) return null;
  return { ...own, casing: strong ? strongerCasing(own.casing, tier >= 2) : own.casing, ring: own.ring ?? null };
}

export function tiersFor(palette, strong = false, dark = false) {
  const tiers = TIER_SHAPES.map((shape) => {
    const colours = PALETTES[palette][shape.tier];
    const unpaved = UNPAVED_PALETTES[palette][shape.tier];
    // A busy tier's casing is kept by the switch (292), and so is LTS 2's blue edge (356: "a blue instead of black").
    const keep = shape.tier >= BUSY_MIN_TIER || shape.tier === 2;
    const casing = strong ? strongerCasing(colours.casing, keep) : colours.casing;
    const unpavedCasing = strong ? strongerCasing(unpaved.casing, keep) : unpaved.casing;
    const gravel = GRAVEL_PALETTES[palette][shape.tier];
    const gravelCasing = strong ? strongerCasing(gravel.casing, keep) : gravel.casing;
    return {
      ...shape,
      ...colours,
      casing,
      // What the dash's gaps show: the tier's own gap colour (356), else its casing.
      gap: colours.gap ?? casing,
      // The unpaved brown for this tier, the casing under it (OWNER-DECISIONS 302) and its gaps' colour.
      unpavedColor: unpaved.color,
      unpavedCasing,
      unpavedGap: unpaved.gap ?? unpavedCasing,
      // The gravel grey for this tier (GRAVEL_PALETTES), its casing and its gaps' colour.
      gravelColor: gravel.color,
      gravelCasing,
      gravelGap: gravel.gap ?? gravelCasing,
      // The outline on the half step above this level's dash, where it needs one (458b).
      halfOutline: HALF_OUTLINES[palette]?.[shape.tier] ?? null,
      // The half step above this level in colours of its own, or null where it is drawn as a dash (HALF_PALETTES).
      half: halfColours(palette, shape.tier, strong),
      ...(strong
        ? { width: shape.width + STRONG_WIDTH_EXTRA, casingExtra: STRONG_CASING_EXTRA_PX, strong: true }
        : { casingExtra: CASING_EXTRA_PX, strong: false }),
    };
  });
  return dark ? tiers.map(onDarkMap) : tiers;
}

/**
 * THE DARK MAP. The owner, 2026-11-01: battery audit: the base map is the Protomaps dark flavour in the dark theme,
 * and in a ride or Roam between civil dusk and dawn (lib/mapFlavour.ts), to save screen power on OLED phones. The
 * light-map colours stay exactly as they are; where one is under 3:1 on the dark map's surfaces it has a dark-map
 * variant here, used only while the dark map shows (darkMapTest.test.ts holds every one):
 *
 * - `topSurface`: the dark flavour's lightest surface a line can lie over (its motorway grey), the worst case;
 * - `casing`: a tier whose line and casing are both under 3:1 on it (the default palette's LTS 4 red on its dark
 *   red casing; the colour-blind-friendly palette's LTS 3 orange on navy) is cased in white instead, as Avoid is;
 * - `redCasing`: LTS 4 (and 4.5's ring) in a pale red instead (the owner, 2026-12-24: "I like all of these"): white
 *   around red, and in its gaps, read as a closed road. The deepest that is still 3:1 from the line inside it;
 * - `edge`: a faint line's edge is light instead of near black, at the same opacity (FAINT).
 * The mountain-bike trails' white edge and their signs' white outline (MTB_SIGN) need no variant.
 */
export const DARK_MAP = { topSurface: "#474747", casing: "#ffffff", redCasing: "#ffc4b8", edge: "#e7e5e4" };

/** A tier as the dark map draws it: a white casing where neither its line nor its casing stands 3:1 off the dark map, and a light faint edge. */
function onDarkMap(tier) {
  const unseen = (colour) => contrastRatio(colour, DARK_MAP.topSurface) < 3;
  const casing = tier.tier === 4 ? DARK_MAP.redCasing : DARK_MAP.casing;
  // The gaps show the casing, so the key's do too; LTS 2 keeps its own gap line (gapLayers).
  // A half step the same way, by its ring where it has one (the default's 4.5: dark red on red in a near-black ring).
  const half = tier.half && unseen(tier.half.color) && unseen(tier.half.casing) ? { ...tier.half, ...(tier.half.ring ? { ring: casing } : { casing }) } : tier.half;
  return { ...tier, darkMap: true, half, ...(unseen(tier.color) && unseen(tier.casing) ? { casing, ...(hasGapLayer(tier.tier) ? {} : { gap: casing }) } : {}) };
}

/**
 * LTS 2's edge and gaps (OWNER-DECISIONS 356, 2026-10-04: "For Lts 2 maybe use a
 * blue instead of black. Especially unpaved, LTS2 can almost be harsher than
 * LTS3."). A dash's gaps used to show the tier's casing, and LTS 2's was a
 * near-black (#17301f) under a mid green, so its gaps were harsher than the
 * busier tiers' (0.90 against two-tone LTS 3's 0.24). LTS 2 now has a dark
 * slate-blue edge (#1a2638, the halo that keeps it 3:1 on the base map) and a
 * steel-blue gap (#7a8fa3, drawn as its own solid line between the casing and
 * the dashes, `gap`; the colour-blind-friendly palette's is a pale grey-blue,
 * #a7b4c1, beside its blue line), paved and unpaved. The 292 rule now runs from
 * LTS 1 up: harshness never falls as stress rises, paved and unpaved, in every
 * palette, plain and strong (stressSalience.test.ts, unpavedBrown.test.ts). The
 * blues stay clear of the route's #1d4ed8: 23.8 CIEDE2000 and 24 L* darker for
 * the edge, 22.6 and 19 L* lighter for the gap. A tier with no `gap` shows its
 * casing in its gaps, as before. The trade: LTS 2's green and its steel-blue
 * gaps are close in lightness (1.06:1), so in greyscale its dashes are faint and
 * LTS 2 is told from LTS 1 by its width and edge more than by its dash.
 */
/**
 * Whether a tier has a gap colour of its own in some palette (only LTS 2, 356). Every dashed tier has a gap layer: a busy
 * one's, in its casing's colour, fills the ring its casing is at every zoom (casingPaint).
 */
export function hasGapLayer(tier) {
  return [PALETTES, UNPAVED_PALETTES, GRAVEL_PALETTES].some((ps) => Object.values(ps).some((p) => p[tier].gap));
}

export function gapLayers(sourceId = "stress", when = DEFAULT_WHEN, tiers = currentTiers()) {
  const filters = stressFilters(when);
  return tiers
    .filter((tier) => tier.dash)
    .map((tier) => {
      const busy = tier.tier >= BUSY_MIN_TIER;
      return {
        id: `stress-gap-${tier.tier}`,
        type: "line",
        source: sourceId,
        "source-layer": STRESS_TILE_LAYER,
        ...(busy ? { minzoom: SOLID_MIN_ZOOM } : {}),
        filter: filters[`stress-gap-${tier.tier}`],
        paint: {
          // Solid, the line's width, under the dashes: what shows between them. Not drawn where the line is
          // faint (the casing is then a ring, FAINT), so a faint road is as it was.
          "line-color": byUnpaved(tier.unpavedGap, tier.gap, tier.gravelGap),
          "line-width": lineWidth(tier),
          "line-opacity": byZoom(1, 0, busy),
        },
      };
    });
}

/**
 * UNPAVED ROADS AND TRAILS (OWNER-DECISIONS 302): "For unpaved, instead of the
 * stress colors we have earlier, just go with brown for everything, with darker
 * shades for more traffic stress and the same dashes." One brown ramp per
 * palette, light to dark from LTS 1 to Avoid; each tier keeps its own dash and
 * width (283), so the stress level still reads without colour, and the dotted
 * centre mark (UNPAVED_DASH, in the tier's unpaved casing) stays as the cue
 * that is not colour at all.
 *
 * The ramp is a lightness ladder: every step is 1.5:1 or more darker than the
 * last (greyscale print keeps the order) and 10 or more CIEDE2000 from it under
 * normal vision and each simulated deficiency - the most a five-step single-hue
 * ladder between a line light enough for a dark casing and one dark enough to
 * stand alone allows; the dashes and widths carry the rest. The light browns
 * (LTS 1, 2) sit on a dark brown casing, the dark ones (LTS 3 up) on a cream one,
 * so every line is 3:1 or more from its casing and every tier 3:1 from the base
 * map, and the gaps' harshness (292) still rises from LTS 3 to LTS 4 to Avoid.
 *
 * - blended: a sepia, the low-chroma earth browns of a sepia print, from a
 *   pale linen (#ebddd1) to a near-black umber. OWNER-DECISIONS 350 ("LTS3
 *   looks unpaved"): the warm tans before (#d9b98c to #33200d) were 10.4 and
 *   14.3 CIEDE2000 from the paved LTS 3 amber at LTS 2 and 3; the sepia is 20
 *   or more from it at every step under normal vision.
 * - twotone (the default): greyer browns (taupe), because that palette's paved
 *   LTS 3 is a yellow (#f3c81a since 371, #f2c21b before) a warm tan would sit
 *   on (6 CIEDE2000 under deuteranopia). Its LTS 1 is a pale taupe (#e6dad4; 350, 371): #d4bba6 was 9.1
 *   from the yellow under tritanopia. Every step is 22 or more from the yellow
 *   under normal vision and 15 or more under every vision.
 * - cvd: an ochre-olive ramp on the yellow side of the blue-yellow axis all
 *   three deficiencies keep: 30 or more CIEDE2000 from that palette's blue calm
 *   tiers under every vision, with the widest steps of the three (1.6:1 and up).
 *   Its LTS 3 is a duller brown (#7a6046; 350): the ochre #7e6028 was 4.5
 *   CIEDE2000 from the palette's paved LTS 3 orange under protanopia, and this
 *   is 12.5.
 *
 * stressSalience.test.ts holds all of this; the figures are in its diagnostics.
 */
export const UNPAVED_PALETTES = {
  blended: {
    1: { color: "#ebddd1", casing: "#3b2410" },
    2: { color: "#ac9888", casing: "#1a2638", gap: "#7a8fa3" },
    3: { color: "#7b6250", casing: "#f6ead2" },
    4: { color: "#543e2c", casing: "#f6ead2" },
    5: { color: "#2e2118", casing: "#f6ead2" },
  },
  twotone: {
    1: { color: "#e6dad4", casing: "#33231a" },
    // A shade lighter than #ac8b73 (the release re-check's SF-A): paved and unpaved LTS 2 were
    // one colour to a deuteranope (2.1); now 10.5 apart under every vision.
    2: { color: "#c2a698", casing: "#1a2638", gap: "#7a8fa3" },
    3: { color: "#7d604b", casing: "#f6ead2" },
    4: { color: "#53392a", casing: "#f6ead2" },
    5: { color: "#2b1c14", casing: "#f6ead2" },
  },
  cvd: {
    1: { color: "#e0c68a", casing: "#2a200c" },
    2: { color: "#bc9a52", casing: "#2a200c", gap: "#7a8fa3" },
    3: { color: "#7a6046", casing: "#f6ead2" },
    4: { color: "#544018", casing: "#f6ead2" },
    5: { color: "#2a200c", casing: "#f6ead2" },
  },
};

/**
 * GRAVEL GREY (the owner, 2026-10-21: "Maybe make natural surface trails brown and gravel grey?", after a gravel path
 * and a dirt trail looked identical on the map). An unpaved way the tiles do not call rough (their "rough": a natural
 * surface, or a rutted track or bad smoothness; `routemaker.stress.is_rough`) is gravel, compacted or a firm unpaved
 * surface, and is drawn in this grey ramp in place of the brown one, with the same dashes, widths and dotted mark;
 * brown is kept for natural surfaces. One ramp in every palette: greys are the same to every colour vision. Like the
 * brown ramp, every step is 1.5:1 or more darker than the last and 10 or more CIEDE2000 from it under every vision;
 * the light greys sit on a near-black edge (LTS 2 on its slate-blue one, 356), the dark ones on a pale grey edge.
 */
const GRAVEL_RAMP = {
  1: { color: "#bbbfc5", casing: "#1c1f23" },
  2: { color: "#92979d", casing: "#1a2638", gap: "#7a8fa3" },
  3: { color: "#60666d", casing: "#f4f5f6" },
  4: { color: "#3f4449", casing: "#f4f5f6" },
  5: { color: "#1e2124", casing: "#f4f5f6" },
};
export const GRAVEL_PALETTES = { blended: GRAVEL_RAMP, twotone: GRAVEL_RAMP, cvd: GRAVEL_RAMP };

/**
 * Whether a feature is an unpaved natural surface (the tiles' "unpaved" and "rough"): brown; other unpaved is gravel grey.
 * The tiles carry "rough" on every table built since NO-BIKE-PATHS (290, 291); on an older one, without the column, every
 * unpaved way draws grey here while the route line, which has no `rough` then, draws it brown.
 */
const isNatural = ["all", ["==", ["get", "unpaved"], true], ["==", ["get", "rough"], true]];

/**
 * A colour by surface: `natural` on an unpaved natural surface, `gravel` on any other unpaved way, else `paved`.
 * With no `gravel` (a caller that has one colour for every unpaved way) both unpaved kinds take `natural`.
 */
const byUnpaved = (natural, paved, gravel = natural) =>
  gravel === natural ? ["case", ["==", ["get", "unpaved"], true], natural, paved] : ["case", isNatural, natural, ["==", ["get", "unpaved"], true], gravel, paved];

/**
 * A path or trail whose surface OpenStreetMap does not give (OWNER-DECISIONS 376, A, from
 * PARK-TRAILS-investigation.md): a trail-class feature (the tiles' "trail") with no "unpaved"
 * at all, which the tiles leave out when the surface is unknown ("true" is unpaved, "false"
 * is paved). Park trails with no surface tag were drawn like a paved path, with a path's
 * rails and a dark edge; they may be either. It is a style only: nothing is closed.
 * Roads with no surface tag (nearly every street) are not this; they draw as they always did.
 * Nor is a trail beside a road (the tiles' "roadside", OWNER-DECISIONS 403: "Most trails near
 * a road are paved. There are minor exceptions."): it keeps the paved path's look, rails and all.
 */
const surfaceUnknown = ["all", ["==", ["get", "trail"], true], ["!", ["has", "unpaved"]], ["!=", ["get", "roadside"], true]];

/**
 * The surface-unknown line's shape (no colour in it): short, even dashes, a dash as long as
 * 0.8 of its gap (2 on, 1.5 off, in line widths), which no tier has (LTS 2 is long dashes
 * with short gaps, LTS 3 almost solid) and the unpaved mark is not (a dotted line drawn over
 * a solid brown one). It is drawn in LTS 1's own colours, as the line it is, with a dashed
 * edge of the same length, and with no path rails.
 */
export const UNKNOWN_SURFACE_DASH = [2, 1.5];

/**
 * What this browser remembers of the accessibility switch: true (on), false
 * (off, chosen), or null where nothing is stored, the value is not one this
 * page wrote, or storage throws.
 */
export function storedAccessibility(storage = browserStorage()) {
  try {
    const value = storage?.getItem(ACCESSIBILITY_STORAGE_KEY);
    return value === "on" ? true : value === "off" ? false : null;
  } catch {
    return null;
  }
}

/**
 * Whether the switch starts on: what the browser remembers, else whether the
 * system asks for more contrast, else off. The rider's own choice, on or off,
 * always wins; it is not the general default.
 */
export function resolveAccessibility(stored, contrastRequested = false) {
  return stored ?? contrastRequested;
}

/** Remember the switch for this browser; false when storage refused (it then lasts the visit). */
export function rememberAccessibility(on, storage = browserStorage()) {
  try {
    if (!storage) return false;
    storage.setItem(ACCESSIBILITY_STORAGE_KEY, on ? "on" : "off");
    return true;
  } catch {
    return false;
  }
}

// What the page is drawn in, which a rider can change without a reload: the
// accessibility switch, and the palette it and the address decide between.
// Nothing may keep the tiers from import time: read currentTiers() when
// drawing, and subscribePalette() to draw again (the source scan in
// lib/accessibilitySwitch.test.ts fails a module that imports a fixed list, or
// calls currentTiers(), furthTiers(), routeClasses() or legend() at its top
// level).
const locationSearch = typeof location === "undefined" ? "" : location.search;
const pinnedByAddress = queryPalette(locationSearch) !== null;
/** The rider's own choice of the switch (stored, or made this visit): null while there is none, and the system's request decides. */
let chosen = storedAccessibility();
let contrastMore = false;
let accessibility = resolveAccessibility(chosen, contrastMore);
let active = resolvePalette(locationSearch, accessibility);
/** Whether the base map is the dark flavour now (lib/mapFlavour.ts sets it): the overlay's dark-map variants (DARK_MAP). */
let darkMap = false;
/** @type {Map<string, ReturnType<typeof tiersFor>>} */
const tiersByStyle = new Map();
/** @type {Set<(name: string) => void>} */
const listeners = new Set();

function tell() {
  for (const listener of [...listeners]) listener(active);
}

/** The palette this page is using now. */
export function currentPalette() {
  return active;
}

/** Whether the accessibility switch is on. */
export function accessibilityOn() {
  return accessibility;
}

/** What the switch's state is down to: "chosen" by the rider, "contrast" (the system asks for more), or "default" (off). */
export function accessibilitySource() {
  if (chosen !== null) return "chosen";
  return contrastMore ? "contrast" : "default";
}

/** Whether the address (`?palette=`) chose the palette, which the switch does not override. */
export function paletteSetByAddress() {
  return pinnedByAddress;
}

/** A key that changes whenever what the tiers look like does: the palette, or the switch. */
export function styleKey() {
  return `${active}|${accessibility ? "strong" : "plain"}${darkMap ? "|dark" : ""}`;
}

/** Whether the base map is the dark flavour (DARK_MAP). */
export function darkMapOn() {
  return darkMap;
}

/** The base map went dark or light (lib/mapFlavour.ts): the overlay is drawn again in place, as for the switch. */
export function setDarkMap(on) {
  if (on === darkMap) return;
  darkMap = on;
  tell();
}

/** The tiers, in the palette and strength in use. The same array until one of them changes. */
export function currentTiers() {
  const key = styleKey();
  let tiers = tiersByStyle.get(key);
  if (!tiers) {
    tiers = tiersFor(active, accessibility, darkMap);
    tiersByStyle.set(key, tiers);
  }
  return tiers;
}

/** The Furth tiers (1-4), the ones ordered by luminance for greyscale print, in the palette in use. */
export function furthTiers() {
  return currentTiers().filter((t) => t.tier <= 4);
}

/**
 * Turn the accessibility switch on or off now and tell the subscribers; with
 * `remember` (the default) it is kept for this browser, and storage that
 * refuses leaves it set for the visit. On, the stress colours are the
 * colour-blind-friendly palette and the lines are drawn stronger; an address
 * that names a palette still decides the palette. `remember: false` is a
 * trial that leaves what is stored, and the system's say, alone.
 */
export function setAccessibility(on, { remember = true, storage } = {}) {
  const next = on === true;
  if (remember) {
    rememberAccessibility(next, storage);
    chosen = next;
  }
  apply(next);
}

function apply(next) {
  if (next === accessibility) return;
  accessibility = next;
  active = resolvePalette(locationSearch, accessibility);
  tell();
}

/** The media query for a request for more contrast: where the switch starts, until the rider chooses. */
export const CONTRAST_MEDIA = "(prefers-contrast: more)";

/** The parts of a `MediaQueryList` that are used. */
/** @typedef {{ matches: boolean, addEventListener?: Function, removeEventListener?: Function, addListener?: Function, removeListener?: Function }} MediaQuery */

let stopWatching = () => {};

/**
 * Follow the system's request for more contrast, now and as it changes (the
 * rider turns it on in the system's settings with the page open): with no
 * choice of the rider's own, the switch follows it. Returns the way to stop.
 * Called once at load with the window's own matchMedia; a test passes a
 * stand-in. A matchMedia that is missing or throws means no request.
 *
 * @param {((query: string) => MediaQuery) | null} [matchMediaImpl]
 */
export function watchContrast(matchMediaImpl = typeof matchMedia === "function" ? matchMedia : null) {
  stopWatching();
  stopWatching = () => {};
  /** @type {MediaQuery | null} */
  let query = null;
  try {
    query = matchMediaImpl ? matchMediaImpl(CONTRAST_MEDIA) : null;
  } catch {
    query = null;
  }
  const follow = (more) => {
    contrastMore = more === true;
    if (chosen === null) apply(contrastMore);
  };
  follow(query?.matches);
  if (!query) return stopWatching;
  const q = query;
  const onChange = (event) => follow(typeof event?.matches === "boolean" ? event.matches : q.matches);
  if (typeof q.addEventListener === "function") {
    q.addEventListener("change", onChange);
    stopWatching = () => q.removeEventListener?.("change", onChange);
  } else if (typeof q.addListener === "function") {
    q.addListener(onChange); // older Safari
    stopWatching = () => q.removeListener?.(onChange);
  }
  return stopWatching;
}

watchContrast();

/** Call `listener(name)` whenever the palette, or the strength the tiers are drawn at, changes; returns the way to stop. */
/** @param {(name: string) => void} listener */
export function subscribePalette(listener) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** WCAG relative luminance of a hex colour, 0 (black) to 1 (white). */
export function relativeLuminance(hex) {
  const channels = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const [r, g, b] = channels.map((c) =>
    c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4,
  );
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** Contrast ratio between two hex colours, per WCAG 2.x. */
export function contrastRatio(a, b) {
  const [hi, lo] = [relativeLuminance(a), relativeLuminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

/** The basemap, served from a local PMTiles file rather than a tile provider. */
//
// The path is the one Caddy serves the archive at (Caddyfile, /basemap/*;
// docs/OPERATIONS.md, "The base map"). It is relative on purpose: the pmtiles
// protocol fetches it on the page's own thread, so the browser resolves it
// against the page and sends the same-origin Referer that the edge's hotlinking
// guard requires. The archive's embedded attribution names OpenStreetMap only,
// so the credit is stated here rather than read from it.
export const BASEMAP = {
  // Range requests against one file on our own disk: no third party sees which
  // routes are being looked at, which matters when some of them are for
  // unpermitted rides.
  protocol: "pmtiles",
  path: "/basemap/region.pmtiles",
  url: "pmtiles:///basemap/region.pmtiles",
  // Brief (OWNER-DECISIONS 306), and the first two of lib/credits.json as the
  // attribution control joins them, so MapLibre folds this into its one entry.
  attribution: '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a> (ODbL) | Protomaps',
};

/**
 * THE STREET NAMES. The owner, 2026-10-20: "Is there a way to make the street names on the map more clear? they
 * seem to disappear over the colored lanes". The base map's road names (@protomaps/basemaps `roads_labels_major`
 * and `roads_labels_minor`) are already drawn over the stress lines (lib/mapGlue.ts, addStressOverlay), but as
 * light grey (#938a8d, 3.4:1 on white) 12 px Regular with a 1 px halo, which a 5-6.5 px coloured line shows
 * through. Here they are 15 px (the owner, 2026-10-20: "a point or two up" on 13) in Atkinson Hyperlegible Next
 * SemiBold (the owner's pick, 2026-10-20; bundled, lib/mapGlyphs.ts), dark grey (9.1:1 on the white halo; near-black,
 * 17:1, with the accessibility switch) on a 3.5 px white halo (5 px with the switch, the most MapLibre draws at the
 * 20 px the switch gives them, lib/rideLabelSize.ts), so each name sits on its own white band over any line. The names are on the canvas, out of a screen
 * reader's reach as before; the road panel says a road's name in words.
 *
 * On the dark map (lib/mapFlavour.ts; the owner, 2026-11-01: battery audit) the halo is the Protomaps dark flavour's
 * own label halo (its earth, #1f1f1f) and the text light grey, so a name is not a white band on an unlit screen.
 * Protomaps' own dark label greys (#525252, #666666) are under 3:1 on that halo, so the text keeps this app's bars
 * instead: 7:1 plain, 15:1 with the switch (roadLabels.test.ts, darkMap.test.ts).
 */
export const ROAD_LABEL_LAYER_IDS = ["roads_labels_major", "roads_labels_minor"];
export const ROAD_LABEL = {
  // Bundled with the app, not the base map (lib/mapGlyphs.ts, MAP_LABEL_FONT).
  font: "Atkinson Hyperlegible Next SemiBold",
  size: 15,
  /** In a ride, at either text size (the owner, 2026-10-20: "20 pt for road names regardless of size choice for ride mode";
   *  "When riding you want to be able to see quickly"). */
  rideSize: 20,
  color: "#4d4749",
  strongColor: "#1c1a1b",
  halo: "#ffffff",
  haloWidth: 3.5,
  strongHaloWidth: 5,
  haloBlur: 0,
  /** On the dark map: Protomaps dark's roads_label halo, and light text on it. */
  darkHalo: "#1f1f1f",
  darkColor: "#c8c8c8",
  darkStrongColor: "#ffffff",
};

// The street names shortened, in a ride since 2026-10-20 and everywhere since 2026-12-24 (roadLabelField), as on the cue card (lib/cueShown.ts, shortStreets): "R Street Northwest" as "R St NW"
// (the owner, 2026-10-20: fewer words, larger text). A style expression has no regex, so only a trailing quadrant and
// the street type before it (or at the end) are shortened, as the cue card does; the name is the English one, else the
// local one; a name in another script keeps the base map's own field.
const RIDE_QUADRANTS = [["Northwest", "NW"], ["Northeast", "NE"], ["Southwest", "SW"], ["Southeast", "SE"]];
const RIDE_TYPES = [
  ["Avenue", "Ave"], ["Street", "St"], ["Road", "Rd"], ["Boulevard", "Blvd"], ["Drive", "Dr"], ["Parkway", "Pkwy"],
  ["Place", "Pl"], ["Terrace", "Ter"], ["Lane", "Ln"], ["Court", "Ct"], ["Trail", "Trl"], ["Highway", "Hwy"],
  ["Circle", "Cir"], ["Square", "Sq"], ["Bridge", "Br"],
];
const endsWith = (v, tail, more = 0) => [
  "all",
  [">=", ["length", v], tail.length + more],
  ["==", ["slice", v, ["-", ["length", v], tail.length]], tail],
];
const cut = (v, n) => ["slice", v, 0, ["-", ["length", v], n]];
/**
 * @param {unknown} [base] the base map's own text-field, for names in another script
 * @param {unknown} [name] the name to shorten: the base map's English name, else its local one (a trail's is its own)
 */
export function rideRoadLabelField(base = null, name = ["coalesce", ["get", "name:en"], ["get", "pgf:name"], ["get", "name"], ""]) {
  const n = ["var", "n"];
  const q = ["var", "q"];
  const b = ["var", "b"];
  const short = [
    "let",
    "n",
    name,
    [
      "let",
      "q",
      [
        "case",
        ...RIDE_QUADRANTS.flatMap(([long, short]) => [endsWith(n, ` ${long}`, 1), ` ${short}`, endsWith(n, ` ${short}`, 1), ` ${short}`]),
        "",
      ],
      [
        "let",
        "b",
        // Every quadrant word is 9 letters, so " Northwest" and the rest are 10 characters to cut; " NW" and the rest 3.
        ["case", ["==", q, ""], n, ["==", ["slice", n, ["-", ["length", n], 3]], q], cut(n, 3), cut(n, 10)],
        [
          "concat",
          ["case", ...RIDE_TYPES.flatMap(([long, short]) => [endsWith(b, ` ${long}`, 1), ["concat", cut(b, long.length), short]]), b],
          q,
        ],
      ],
    ],
  ];
  // A name in another script, with no English one, keeps the base map's own field and its fonts (Atkinson has no glyphs for it).
  return base === null ? short : ["case", ["all", ["!", ["has", "name:en"]], ["has", "script"]], base, short];
}

/**
 * The street names in Plan and Go too: short (the owner, 2026-12-24), so more of them fit their block. A path's name
 * stays as written, and one in another script the base map's own field, with its English name where it has one.
 */
export function roadLabelField(base) {
  return ["case", ["any", ["==", ["get", "kind"], "path"], ["has", "script"]], base, rideRoadLabelField()];
}

/** The blazed trails the tiles on the map name, each color's names ({ orange: ["Orange Trail"] }; lib/blazeNames.ts). */
let blazedPaths = {};
export const setBlazedPaths = (names) => void (blazedPaths = names);
/** The blaze of a base map path, whose own tiles have none, by its name; "" for none. */
const pathBlaze = () => ["match", ["case", ["==", ["get", "kind"], "path"], ["coalesce", ["get", "name"], ""], ""], ...Object.entries(blazedPaths).flatMap(([blaze, names]) => [names, blaze]), ""];

/** The street names' paint, plain or with the accessibility switch on, on the light map or the dark. The base map names
 *  every path too from zoom 15 (its `path` kind): a blazed trail's in its blaze, as our own trail names are, so a trail
 *  reads as one (Stephen, 2026-12-25: "It mixes blaze colors and black"). */
export function roadLabelPaint(strong = accessibilityOn(), dark = darkMapOn()) {
  const street = dark ? (strong ? ROAD_LABEL.darkStrongColor : ROAD_LABEL.darkColor) : strong ? ROAD_LABEL.strongColor : ROAD_LABEL.color;
  const halo = dark ? ROAD_LABEL.darkHalo : ROAD_LABEL.halo;
  const blazed = Object.keys(blazedPaths).length > 0;
  return {
    "text-color": blazed ? blazeTextColor(street, dark, pathBlaze()) : street,
    "text-halo-color": blazed ? blazeHaloColor(halo, dark, pathBlaze()) : halo,
    "text-halo-width": strong ? ROAD_LABEL.strongHaloWidth : ROAD_LABEL.haloWidth,
    "text-halo-blur": ROAD_LABEL.haloBlur,
  };
}

/**
 * THE NEIGHBOURHOOD AND TOWN NAMES. The owner, 2026-10-21, of the base map's thin, spaced grey capitals ("GLEN
 * HAVEN", "SLIGO WOODS") and its light town names ("Kemp Mill Estates"): "Make the neighborhood names also in bold
 * an with the same font so they are readable. Cities too."; then, "Maybe change the font yo a bolder one from the
 * same family or use small caps so it stands out". The base map's `places_subplace` (neighbourhoods) and
 * `places_locality` (cities and towns) are drawn here in the street names' family at a heavier weight (Atkinson
 * Hyperlegible Next ExtraBold, bundled, lib/mapGlyphs.ts), dark on the street names' white halo. A town is in mixed
 * case; a neighbourhood in capitals at a smaller size with a little spacing (MapLibre has no true small caps), so it
 * reads apart from a street name and below a town. A town reads above a neighbourhood (larger, darker), and both stay
 * under the station names' 18 px (v0.11.0, lib/railLayer.ts), the key wayfinders. A neighbourhood is 11 px at zoom
 * 12, 13 px at 14, 14 px from 17; a town 13 px at zoom 8, 15 px at 11, 16 at 14, 17 from 17; a large one (the base
 * map's population_rank 9 or more: Silver Spring, Wheaton) 15 px at 8 and 17 px from 11, as the base map draws it
 * larger too. The sizes do not change in a ride (the
 * street names are what a rider reads there).
 * Only the style changes: the names are the base map's, the spots nobody lives in apart (SPOT_NAME_MIN_ZOOM), and the
 * towns are placed ahead of the water, restroom and repair icons (lib/rideLabelOrder.ts, raiseNames).
 */
export const SPOT_LAYER_ID = "places_spots";
export const PLACE_LABEL_LAYER_IDS = ["places_subplace", "places_locality", SPOT_LAYER_ID];
export const PLACE_LABEL = {
  font: "Atkinson Hyperlegible Next ExtraBold",
  neighbourhood: {
    size: ["interpolate", ["linear"], ["zoom"], 12, 11, 14, 13, 17, 14],
    transform: "uppercase",
    letterSpacing: 0.04,
    color: "#5c5658",
    strongColor: "#1c1a1b",
  },
  town: {
    transform: "none",
    letterSpacing: 0,
    size: ["interpolate", ["linear"], ["zoom"], 8, 13, 11, 15, 14, 16, 17, 17],
    /** A large town's (population_rank LARGE_TOWN_RANK or more). */
    largeSize: ["interpolate", ["linear"], ["zoom"], 8, 15, 11, 17],
    color: "#2e2a2b",
    strongColor: "#000000",
  },
  largeTownRank: 9,
  halo: "#ffffff",
  haloWidth: 2.5,
  /** With the switch the names are a third larger too (lib/rideLabelSize.ts); in a ride they are not, and MapLibre draws a quarter of 13 px. */
  strongHaloWidth: 3.25,
  /**
   * On the dark map (the owner, 2026-11-01: battery audit): the street names' dark halo, the text light, a town lighter
   * than a neighbourhood as it is darker on the light map; white with the switch.
   */
  dark: { neighbourhood: "#bdbdbd", town: "#e5e5e5", strong: "#ffffff" },
};

/**
 * A named spot or farm with no town (the tiles' kind_detail "locality" and "farm": "Elizabeths Delight", "Red Rock")
 * looked like one, so it waits for this zoom (the owner, 2026-12-24; the zoom is our default, unmeasured), in a layer
 * of its own under the landmarks (`pois`): "Capitol Hill" took the place of "United States Capitol".
 */
export const SPOT_NAME_MIN_ZOOM = 13;
const isSpot = ["in", ["get", "kind_detail"], ["literal", ["locality", "farm"]]];
const townFilter = (id) => ["all", ["==", ["get", "kind"], "locality"], id === SPOT_LAYER_ID ? isSpot : ["!", isSpot]];

/**
 * A town's size: its ramp, or a large town's. MapLibre allows one zoom ramp, at the top, so the rank is a case at
 * each zoom of the two ramps' stops together, each ramp read there as MapLibre reads it (linear between stops).
 */
export function townLabelSize(town, largeTownRank) {
  const ramp = (size) => size.slice(3);
  const at = (stops, zoom) => {
    if (zoom <= stops[0]) return stops[1];
    for (let k = 2; k < stops.length; k += 2) if (zoom <= stops[k]) return stops[k - 1] + ((stops[k + 1] - stops[k - 1]) * (zoom - stops[k - 2])) / (stops[k] - stops[k - 2]);
    return stops[stops.length - 1];
  };
  const small = ramp(town.size);
  const large = ramp(town.largeSize);
  const zooms = [...new Set([...small, ...large].filter((_, k) => k % 2 === 0))].sort((a, b) => a - b);
  const isLarge = [">=", ["coalesce", ["get", "population_rank"], 0], largeTownRank];
  return ["interpolate", ["linear"], ["zoom"], ...zooms.flatMap((zoom) => [zoom, ["case", isLarge, at(large, zoom), at(small, zoom)]])];
}

/**
 * Restrooms and drinking water come only from the Water and restrooms layer (lib/waterRestrooms.ts), which leaves out
 * private ones (the owner, 2026-12-25). The base map draws every one mapped, golf clubs' too, with that layer off or on.
 */
const NOT_OUR_KINDS = ["!", ["in", ["get", "kind"], ["literal", ["toilets", "drinking_water"]]]];

/** A place name layer's paint (PLACE_LABEL), plain or with the accessibility switch on, on the light map or the dark. */
export function placeLabelPaint(id, strong = accessibilityOn(), dark = darkMapOn()) {
  const town = id !== "places_subplace";
  const kind = town ? PLACE_LABEL.town : PLACE_LABEL.neighbourhood;
  const darkColor = strong ? PLACE_LABEL.dark.strong : town ? PLACE_LABEL.dark.town : PLACE_LABEL.dark.neighbourhood;
  return {
    "text-color": dark ? darkColor : strong ? kind.strongColor : kind.color,
    "text-halo-color": dark ? ROAD_LABEL.darkHalo : PLACE_LABEL.halo,
    "text-halo-width": strong ? PLACE_LABEL.strongHaloWidth : PLACE_LABEL.haloWidth,
    "text-halo-blur": 0,
  };
}

/**
 * THE BASE MAP'S OTHER LABELS. The owner, 2026-10-21, of the labels the base map still drew small, light and thin:
 * "All into stret name style. See if it gets too crowded." Park and place names (`pois`), water names (rivers and
 * streams, lakes, the bay), islands and house numbers are drawn in the street names' face (Atkinson Hyperlegible
 * Next SemiBold) on their white halo, each in a dark shade of the colour the base map gives it, 7:1 or more on the
 * halo, so a park still reads green and a creek blue. Place names are the street names' 15 px; house numbers, one
 * on every house at zoom 18, 13 px so they do not crowd each other out; the base map's italics and letter spacing go.
 * The route numbers in their shields are 12 px (the base map's 8) with the shield drawn 1.5 times as large (1.2 for
 * its 0.8), so the number still fits it. The names, filters and zooms are the base map's own, but for the motorways (HIGHWAY_LABEL_MIN_ZOOM) and the shields (SHIELD_MIN_ZOOM).
 *
 * The route numbers are quiet: the owner, 2026-11-04, "In dark mode all the route numbers are hard to see" and "they
 * aren't really that important. They are mostly roads we won't use". So a mid grey, legible and no more: 7.6:1 on
 * the light map's white shield, and on the dark map's black shield (the dark sprite's) a light grey, 8.3:1, where
 * the light map's dark grey was 1.4:1 and could not be read.
 */
export const OTHER_LABEL = {
  font: ROAD_LABEL.font,
  size: ROAD_LABEL.size,
  addressSize: 13,
  halo: "#ffffff",
  haloWidth: ROAD_LABEL.haloWidth,
  addressHaloWidth: 3,
  /** The base map's colour for a kind of place, darkened: green parks, blue transit, violet public places, teal shops, brown food, plum sights; any other kind grey. */
  poiColors: [
    [["beach", "forest", "marina", "park", "peak", "zoo", "garden", "bench"], "#166534"],
    [["aerodrome", "station", "bus_stop", "ferry_terminal"], "#1e40af"],
    [["stadium", "university", "library", "school", "animal", "toilets", "drinking_water", "post_office", "building", "townhall"], "#4b3f72"],
    [["supermarket", "convenience", "books", "beauty", "electronics", "clothes"], "#0c4a6e"],
    [["restaurant", "fast_food", "cafe", "bar"], "#7c2d12"],
    [["attraction", "museum", "theatre", "artwork"], "#831843"],
  ],
  poiOther: ROAD_LABEL.color,
  water: "#1e3a8a",
  island: ROAD_LABEL.color,
  address: "#57534e",
  shield: { size: 12, iconSize: 1.2, color: "#57534e", darkColor: "#a8a29e" },
  /**
   * On the dark map (the owner, 2026-11-01: battery audit): the street names' dark halo, and a light tint of each
   * colour, 7:1 or more on it, so a park still reads green and a creek blue. The shields keep their own paint; the
   * number in one is shield.darkColor.
   */
  dark: {
    poiColors: ["#86efac", "#93c5fd", "#c4b5fd", "#7dd3fc", "#fdba74", "#f9a8d4"],
    poiOther: ROAD_LABEL.darkColor,
    water: "#93c5fd",
    island: ROAD_LABEL.darkColor,
    address: "#d6d3d1",
  },
};
/**
 * THE MOTORWAYS' NAMES. The owner, 2026-10-21: "Seeing the map zoomed out, having those huge highway names are silly,
 * bikes don't use highways. Only show when zoomed further in." A motorway (the base map's road kind "highway": OSM's
 * motorway and motorway_link, the interstates; a trunk road such as a parkway is a "major_road") is named, and its route shield drawn, only from HIGHWAY_LABEL_MIN_ZOOM,
 * the zoom every road is drawn solid at, where a rider can need it as a landmark beside a street. Every other road's
 * name (a US or state route on a major or trunk road, which a rider may use) is as the base map has it; its shield waits for SHIELD_MIN_ZOOM.
 */
export const HIGHWAY_LABEL_MIN_ZOOM = 14;
const notMotorwayYet = ["any", ["!=", ["get", "kind"], "highway"], [">=", ["zoom"], HIGHWAY_LABEL_MIN_ZOOM]];
/** The base map writes some filters in the legacy form, ["in", "kind", ...], which cannot sit in an expression. */
const asExpression = (filter) =>
  Array.isArray(filter) && filter[0] === "in" && typeof filter[1] === "string" ? ["in", ["get", filter[1]], ["literal", filter.slice(2)]] : filter;
/** A base map road-label layer's filter, its motorways left out below HIGHWAY_LABEL_MIN_ZOOM. */
const laterMotorways = (filter) => ["all", asExpression(filter), notMotorwayYet];

/**
 * THE ROUTE NUMBERS. The owner, 2026-11-04: "they aren't really that important. They are mostly roads we won't use";
 * and of the opening view, 2026-11-07: "it very much looks messsy". Every route shield, a US or state route's too,
 * waits for SHIELD_MIN_ZOOM, a zoom past the opening view where the streets are drawn and a number can help find one.
 * A motorway's still waits for HIGHWAY_LABEL_MIN_ZOOM.
 */
export const SHIELD_MIN_ZOOM = 13;

export const OTHER_LABEL_LAYER_IDS = ["pois", "water_waterway_label", "water_label_ocean", "water_label_lakes", "earth_label_islands", "address_label", "roads_shields"];

/** One of the base map's other label layers (OTHER_LABEL) as this app draws it, on the light map or the dark. */
function clearOtherLabel(layer, dark = false) {
  const L = OTHER_LABEL;
  const D = L.dark;
  const named = (color, size = L.size, halo = L.haloWidth) => ({
    ...layer,
    layout: { ...layer.layout, "text-font": [L.font], "text-size": size, "text-letter-spacing": 0 },
    paint: { ...layer.paint, "text-color": color, "text-halo-color": dark ? ROAD_LABEL.darkHalo : L.halo, "text-halo-width": halo, "text-halo-blur": 0 },
  });
  switch (layer.id) {
    case "pois":
      return named([
        "case",
        ...L.poiColors.flatMap(([kinds, color], i) => [["in", ["get", "kind"], ["literal", kinds]], dark ? D.poiColors[i] : color]),
        dark ? D.poiOther : L.poiOther,
      ]);
    case "earth_label_islands":
      return named(dark ? D.island : L.island);
    case "address_label":
      return named(dark ? D.address : L.address, L.addressSize, L.addressHaloWidth);
    case "roads_shields":
      return {
        ...layer,
        minzoom: Math.max(layer.minzoom ?? 0, SHIELD_MIN_ZOOM),
        filter: laterMotorways(layer.filter),
        layout: { ...layer.layout, "text-font": [L.font], "text-size": L.shield.size, "icon-size": L.shield.iconSize },
        paint: { ...layer.paint, "text-color": dark ? L.shield.darkColor : L.shield.color },
      };
    default:
      return named(dark ? D.water : L.water);
  }
}

/**
 * THE STATE AND COUNTY LINES. The owner, 2026-10-27: "Add state and county lines to the map." The base map already
 * carries them: Protomaps' `boundaries` tile layer holds OpenStreetMap's administrative boundaries with the OSM
 * admin_level as `kind_detail` (4 a state, and the District of Columbia, which OSM maps at the state level; 6 a
 * county, and an independent city such as Baltimore or Alexandria, which OSM maps at the county level; 8 a town or
 * city), so no tile is rebuilt. The base map drew all of them alike in one layer, 0.4 px of light grey (#adadad)
 * finely dashed, too faint to find. Here that layer is split in three: a state line is a darker, wider dash, a county line
 * a lighter, narrower one, and a town line keeps the base map's own look. All are grey, under the stress overlay
 * among the base map's roads and narrower than an LTS 1 street at every zoom (thinned zoomed out too, ZOOMED_OUT_WIDTHS),
 * so none competes with a stress line. Dashes are in line widths, as MapLibre draws them.
 */
export const BOUNDARY_LAYER_ID = "boundaries";
export const BOUNDARY_LINE = {
  state: {
    id: "boundaries_state",
    level: 4,
    color: "#6e7080",
    width: ["interpolate", ["linear"], ["zoom"], 7, 1, 10, 1.2, 11, 1.35, 14, 2.1, 17, 2.4],
    dash: [4, 2],
  },
  county: {
    id: "boundaries_county",
    level: 6,
    color: "#868894",
    width: ["interpolate", ["linear"], ["zoom"], 7, 0.7, 10, 0.9, 14, 1.4, 17, 1.6],
    dash: [3, 2],
  },
};

/** The base map's `boundaries` layer as three: its other lines as given, then the county lines and state lines over them (BOUNDARY_LINE). */
export function boundaryLayers(layer) {
  const level = (line) => ({
    ...layer,
    id: line.id,
    filter: ["==", ["get", "kind_detail"], line.level],
    paint: { ...layer.paint, "line-color": line.color, "line-width": line.width, "line-dasharray": ["literal", line.dash] },
  });
  const { state, county } = BOUNDARY_LINE;
  // The base map's own filter (above a country's level), less the two drawn above it.
  const kind = ["get", "kind_detail"];
  const others = ["all", [">", kind, 2], ["!=", kind, state.level], ["!=", kind, county.level]];
  return [{ ...layer, filter: others }, level(county), level(state)];
}

/**
 * The base map's layers with the street names (ROAD_LABEL), place names (PLACE_LABEL), other labels (OTHER_LABEL) and
 * state and county lines (BOUNDARY_LINE) restyled; every other layer as given. `dark`: the layers are the dark
 * flavour's, so the street, place and other names take their dark halo and light text (lib/mapFlavour.ts).
 * The Gulf's and the Atlantic's names are added over the base map's own water names (lib/seaNames.ts).
 */
export function withClearRoadLabels(layers, strong = accessibilityOn(), dark = false) {
  const pois = layers.find((layer) => layer.id === "pois");
  const towns = layers.find((layer) => layer.id === "places_locality");
  const withSpots = layers.flatMap((layer) => (layer === pois && towns ? [{ ...towns, id: SPOT_LAYER_ID, minzoom: SPOT_NAME_MIN_ZOOM }, layer] : layer));
  const drawn = withSpots.flatMap((layer) => {
    if (layer.id === BOUNDARY_LAYER_ID) return boundaryLayers(layer);
    // The one-way arrows, drawn from z16, grow with the lines under them (ZOOMED_OUT_WIDTHS).
    if (layer.id === "roads_oneway") return { ...layer, layout: { ...layer.layout, "icon-size": ["interpolate", ["linear"], ["zoom"], 16, 1, 18, 1.44] } };
    if (ROAD_LABEL_LAYER_IDS.includes(layer.id)) {
      return {
        ...layer,
        ...(layer.id === "roads_labels_major" ? { filter: laterMotorways(layer.filter) } : {}),
        layout: { ...layer.layout, "text-field": roadLabelField(layer.layout["text-field"]), "text-font": [ROAD_LABEL.font], "text-size": ROAD_LABEL.size },
        paint: { ...layer.paint, ...roadLabelPaint(strong, dark) },
      };
    }
    if (PLACE_LABEL_LAYER_IDS.includes(layer.id)) {
      const { town, neighbourhood, largeTownRank } = PLACE_LABEL;
      const kind = layer.id === "places_subplace" ? neighbourhood : town;
      const size = kind === town ? townLabelSize(town, largeTownRank) : neighbourhood.size;
      return {
        ...layer,
        // As expressions, so lib/railLayer.ts can add its own to them.
        filter: kind === town ? townFilter(layer.id) : asExpression(layer.filter),
        layout: { ...layer.layout, "text-font": [PLACE_LABEL.font], "text-size": size, "text-transform": kind.transform, "text-letter-spacing": kind.letterSpacing },
        paint: { ...layer.paint, ...placeLabelPaint(layer.id, strong, dark) },
      };
    }
    if (layer.id === "pois") return clearOtherLabel({ ...layer, filter: ["all", layer.filter ?? true, ["!", PARK_NAME_FILTER], NOT_OUR_KINDS] }, dark);
    if (layer.id === "water_label_ocean") {
      const ocean = clearOtherLabel(layer, dark);
      return [ocean, seaNameLayer(ocean)];
    }
    if (OTHER_LABEL_LAYER_IDS.includes(layer.id)) return clearOtherLabel(layer, dark);
    return layer;
  });
  if (!pois) return drawn;
  // Just over the neighbourhood names, which then give way to a park; still under the towns.
  const at = drawn.findIndex((layer) => layer.id === "places_subplace");
  const parks = parkNameLayer(pois.source, dark);
  return at < 0 ? [...drawn, parks] : [...drawn.slice(0, at + 1), parks, ...drawn.slice(at + 1)];
}

/**
 * THE BIG PARKS' NAMES. The owner, 2026-11-12: "Rock Creek Park isn't labeled, but the neighborhoods are", and
 * "public areas too should show up a bit higher, like the pautuxet research refuge, or Greenbelt Park". The base
 * map's place layer (`pois`) drew only `park`, never `national_park` or `nature_reserve`, which is what Rock Creek
 * Park and Greenbelt Park are (Protomaps' kinds, min_zoom 10 and 11 on the live tiles), and it sat under the
 * neighbourhood names, which took the space first. So the parks and reserves (and, since 2026-11-13, every named green
 * place: below) get a layer of their own, just over the neighbourhood names so a neighbourhood
 * gives way to them (a town's name still wins), from the tiles' own min_zoom, a little larger, the bigger park first, and moved aside rather than
 * dropped where a trail's name or a station sits on its spot (Rock Creek Park at zoom 12.5). The `pois` layer leaves
 * them out, so a name is drawn once.
 */
export const PARK_NAME_LAYER_ID = "park_names";
/**
 * The owner, 2026-11-13: "Some parks, like druid hill aren't marked too. Treat large parks and cemeteries like
 * neighborhoods", "Also golf courses. but at a lower level. Essentially anywhere there's a bunch of green, explain
 * why", and of cemeteries: "Otherwise they look like big blank spots with roads." So every named green place the
 * tiles carry (these kinds) is named here, from the tiles' own min_zoom (Protomaps sets it by size: Rock Creek Park 10,
 * Druid Hill Park and Glenwood Cemetery 13, a small square 15), over the neighbourhood names, the bigger
 * first; a golf course only from GOLF_NAME_MIN_ZOOM, close in. Our defaults, unmeasured: the kinds, the golf zoom, the
 * size and greens (the base map's park green, OTHER_LABEL.poiColors).
 */
export const PARK_NAME_KINDS = [
  "national_park",
  "nature_reserve",
  "park",
  "protected_area",
  "forest",
  "wood",
  "garden",
  "recreation_ground",
  "cemetery",
  "golf_course",
];
export const GOLF_NAME_MIN_ZOOM = 15;
export const PARK_NAME_FILTER = ["in", ["get", "kind"], ["literal", PARK_NAME_KINDS]];
export const PARK_NAME = { size: ["interpolate", ["linear"], ["zoom"], 9, 14, 13, 16, 16, 17], color: "#166534", darkColor: "#86efac" };

export function parkNameLayer(source, dark = false) {
  return {
    id: PARK_NAME_LAYER_ID,
    type: "symbol",
    source,
    "source-layer": "pois",
    filter: [
      "all",
      PARK_NAME_FILTER,
      [">=", ["zoom"], ["get", "min_zoom"]],
      ["any", ["!=", ["get", "kind"], "golf_course"], [">=", ["zoom"], GOLF_NAME_MIN_ZOOM]],
    ],
    layout: {
      "text-field": ["get", "name"],
      "text-font": [OTHER_LABEL.font],
      "text-size": PARK_NAME.size,
      "text-max-width": 8,
      "text-letter-spacing": 0,
      // A big park's label point is often under a trail's name or a station: the name moves aside rather than drop.
      "text-variable-anchor": ["center", "top", "bottom", "left", "right"],
      "text-radial-offset": 0.8,
      "symbol-sort-key": ["get", "min_zoom"],
    },
    paint: {
      "text-color": dark ? PARK_NAME.darkColor : PARK_NAME.color,
      "text-halo-color": dark ? ROAD_LABEL.darkHalo : OTHER_LABEL.halo,
      "text-halo-width": OTHER_LABEL.haloWidth,
      "text-halo-blur": 0,
    },
  };
}

/**
 * THE MAJOR TRAILS' NAMES. The owner, 2026-10-21: "Major off road bike trails like the Metropolitan Branch Trail
 * should be named on the map." The tiles carry `trail_name` on the long trails the zoomed-out map keeps (a path on
 * a regional-or-larger bicycle route or a long walking route, or in a named run of 2.5 mi or more, 5 mi unpaved;
 * core/stress_tiles.py, trail_name_rule), so "major" is the rule the map already draws by, not a list; and, since
 * the owner's "and the major corridors" (2026-10-23), a way of the top popular class carries its corridor's name
 * (Q Street, the 15th Street lane) in the same field, drawn the same way. The name is
 * drawn along the line from TRAIL_LABEL_MIN_ZOOM (zoom 10 since the owner's "label the long ones"), in the
 * street names' face, size and white halo (ROAD_LABEL; 20 px and shortened in a ride, as they are), in the trail's
 * blaze color or the street names' own (TRAIL_LABEL). From zoom 15 the base map names every path too, in the
 * same colors (roadLabelPaint). The
 * name is on the canvas, out of a screen reader's reach; the road panel says it.
 *
 * MORE OF THEM. The owner, 2026-11-04, of the route numbers: "they aren't really that important. They are mostly roads
 * we won't use", and "If anything more labeling on the longer distance trails". Measured on the live tiles over seven
 * views of z10-13 (Rock Creek, the Metropolitan Branch, Sligo Creek, the Mount Vernon and Capital Crescent trails),
 * no trail name was drawn in any, for three reasons, each fixed here:
 * - the stress layer's lines come cut into a piece per segment and a feature per class, too short for a name: the
 *   names come from a layer of their own, TRAIL_NAME_TILE_LAYER, a joined and smoothed line per name
 *   (core/stress_tiles.py, TRAIL_NAME_LAYER);
 * - a name could bend only 30 degrees along a trail's curves: maxAngle is MapLibre's own 45;
 * - the layer was under all of the base map's labels, so every street name, route number, park and neighbourhood
 *   took its place first: it is now over them (lib/mapGlue.ts addStressOverlay), and the base map's labels give way
 *   to a trail's name. The app's own marks (stations, the route, its stops) stay over it. In a ride the street names
 *   are lifted over it as before (lib/rideLabelOrder.ts), and the climbs go under the lowest name (MapView).
 * Together, 22 names in those seven views.
 */
export const TRAIL_LABEL_LAYER_ID = "trail-name";
/** The stress tiles' layer of the trails' names (core/stress_tiles.py, TRAIL_NAME_LAYER). */
export const TRAIL_NAME_TILE_LAYER = "trail_names";
// From zoom 10 (the owner, 2026-10-21: "And futher out obviously label the long ones" ... "Basically
// anything long"): the zoomed-out tiles carry the long trails' names too (core/stress_tiles.py).
export const TRAIL_LABEL_MIN_ZOOM = 10;
// A trail with no blaze is named as a street is (the owner, 2026-12-21: "No blaze should get the standard black on
// white"); a blaze colors the name (BLAZE_LABEL). Until then trail names were violet.
export const TRAIL_LABEL = {
  color: ROAD_LABEL.color,
  strongColor: ROAD_LABEL.strongColor,
  darkColor: ROAD_LABEL.darkColor,
  darkStrongColor: ROAD_LABEL.darkStrongColor,
  // MapLibre's own spacing, so a name finds a place between the street and station names; MapLibre's own bend, so a
  // name can follow a creek trail's curves (2026-11-04: 30 placed almost none).
  spacing: 250,
  maxAngle: 45,
  padding: 6,
};

/** A trail name's colour, plain or with the switch, on the light map or the dark. */
function trailLabelColor(strong, dark) {
  if (dark) return strong ? TRAIL_LABEL.darkStrongColor : TRAIL_LABEL.darkColor;
  return strong ? TRAIL_LABEL.strongColor : TRAIL_LABEL.color;
}

/**
 * THE BLAZES. Stephen, 2026-12-21: "the trails have names and blazes ... Is there an easy way to show the blaze color for
 * navigation, but also keep difficulty shown", then "make the text of the trail in the blaze color". A named trail's
 * tile feature carries `blaze`, one of these words, where OpenStreetMap records its paint (core/stress_tiles.py,
 * BLAZE_PROPERTY; pipeline/trail_routes.py, way_blaze), and its name is drawn in that color; the line and the mountain-bike
 * signs stay as they are. With no blaze the name is a street name's (TRAIL_LABEL). Each shade is 4.5:1 or more on its halo (the
 * mountain-bike names' bar): the normal white halo, a dark one under a light blaze (white, yellow); on the dark map,
 * lighter shades on its dark halo, and a black blaze on a light one (the shades: our default). The switch widens the halo,
 * as for every name.
 */
export const BLAZE_LABEL = {
  light: {
    red: "#c62828",
    orange: "#c2410c",
    yellow: "#facc15",
    green: "#15803d",
    blue: "#1d4ed8",
    purple: "#7e22ce",
    white: "#ffffff",
    black: "#1c1917",
    brown: "#8b4513",
    pink: "#be185d",
  },
  dark: {
    red: "#f87171",
    orange: "#fb923c",
    yellow: "#facc15",
    green: "#4ade80",
    blue: "#60a5fa",
    purple: "#c084fc",
    white: "#ffffff",
    black: "#1c1917",
    brown: "#d2a679",
    pink: "#f472b6",
  },
  /** The light map's halo under a light blaze. */
  darkHalo: "#3f3a33",
  lightBlazes: ["white", "yellow"],
  /** The dark map's halo under a black blaze. */
  lightHalo: "#d6d3d1",
};

/** A name's color: its `blaze`'s shade (BLAZE_LABEL), else `fallback`, the name's own color or expression. */
export function blazeTextColor(fallback, dark = false, blaze = ["get", "blaze"]) {
  const shades = dark ? BLAZE_LABEL.dark : BLAZE_LABEL.light;
  return ["match", blaze, ...Object.entries(shades).flat(), fallback];
}

/** A name's halo: `halo`, the dark one under a light blaze on the light map, the light one under black on the dark. */
export function blazeHaloColor(halo, dark = false, blaze = ["get", "blaze"]) {
  if (dark) return ["match", blaze, "black", BLAZE_LABEL.lightHalo, halo];
  return ["match", blaze, BLAZE_LABEL.lightBlazes, BLAZE_LABEL.darkHalo, halo];
}

/** The trail names' paint, plain or with the accessibility switch on, on the street names' halo for the map. */
export function trailLabelPaint(strong = accessibilityOn(), dark = darkMapOn()) {
  return {
    "text-color": blazeTextColor(trailLabelColor(strong, dark), dark),
    "text-halo-color": blazeHaloColor(dark ? ROAD_LABEL.darkHalo : ROAD_LABEL.halo, dark),
    "text-halo-width": strong ? ROAD_LABEL.strongHaloWidth : ROAD_LABEL.haloWidth,
    "text-halo-blur": ROAD_LABEL.haloBlur,
  };
}

/** A ride's trail names: shortened as the street names are ("Rock Creek Trl"). */
export function rideTrailLabelField() {
  return rideRoadLabelField(null, ["get", "trail_name"]);
}

/** The trail names' layer (2026-10-21): along each major trail, from zoom 10. */
export function trailLabelLayers(sourceId = "stress", when = DEFAULT_WHEN, strong = accessibilityOn()) {
  return [
    {
      id: TRAIL_LABEL_LAYER_ID,
      type: "symbol",
      source: sourceId,
      "source-layer": TRAIL_NAME_TILE_LAYER,
      minzoom: TRAIL_LABEL_MIN_ZOOM,
      filter: stressFilters(when)[TRAIL_LABEL_LAYER_ID],
      layout: {
        "symbol-placement": "line",
        "symbol-spacing": TRAIL_LABEL.spacing,
        "text-field": ["get", "trail_name"],
        "text-font": [ROAD_LABEL.font],
        "text-size": ROAD_LABEL.size,
        "text-max-angle": TRAIL_LABEL.maxAngle,
        "text-padding": TRAIL_LABEL.padding,
      },
      paint: trailLabelPaint(strong),
    },
  ];
}

// The stress tiles' layer and property, per the SHARED API CONTRACT for
// /tiles/stress/{z}/{x}/{y}.pbf: one layer named "stress", a "tier" of 1-5 or
// null on each feature (5 is "legal but avoid", added 2026-09-27).
export const STRESS_TILE_LAYER = "stress";

/**
 * Roads closed to motor traffic at set times (the tiles' "car_free", or
 * "car_free_only" in a zoomed-out tile, which carries such a road for those
 * times alone: core/stress_tiles.py). The owner, 2026-09-29: "One note:
 * Car-free roads should be regarded the same as an off-road path on a map."
 * and, for the weekend closures, "Path on weekends only" - so in one of those
 * ride times the road draws exactly as an off-road path, tier 1, and in any
 * other with its own stress, and a zoomed-out tile's road is not drawn then.
 * A road closed for good is a path in the tiles already. `when` is the ride
 * time the map follows: "weekend", "weekday_rush", "weekday_offpeak" or "night".
 */
const carFreeNow = (when) => [
  "in",
  when,
  ["coalesce", ["get", "car_free"], ["get", "car_free_only"], ""],
];

/** The tier a feature draws at in the ride time `when`. */
export const tierAt = (when) => ["case", carFreeNow(when), 1, ["get", "tier"]];

/** The bike facility a feature draws as in the ride time `when`. */
export const facilityAt = (when) => ["case", carFreeNow(when), "path", ["get", "facility"]];

/** Whether a feature is drawn at all in the ride time `when`. */
export const drawnAt = (when) => [
  "any",
  ["!", ["has", "car_free_only"]],
  ["in", when, ["get", "car_free_only"]],
];

/**
 * THE SIDEWALKS, LEFT TO THE ROUTE. The owner, 2026-11-30: "Sidewalks should generally only be shown when routed on"
 * (after "for sidewalks rated higher, don't show the LTS colors", first built as a grey line, #1501). A sidewalk a
 * bicycle may ride (the tiles' "sidewalk": one ridden as a last resort, or a "sidewalk beside" a street;
 * core/stress_tiles.py, SIDEWALK_RULE) is not drawn on the stress map at any level; a route that rides it draws it
 * in its own line, and routing keeps its level. The tiles never mark a sidewalk run that is the only link between two
 * trails (the St. Elizabeths side path, `facility.trail_link_sidewalks`, `trail_link`), so a trail does not stop dead.
 * Nor is one that carries a trail's name left out (2026-12-24): Key Bridge's two had no line across the river.
 */
export const hiddenSidewalk = ["==", ["get", "sidewalk"], true];

/** The surfaces a path's rails are drawn on: not an unpaved way with no trail name, nor a trail of unknown surface. */
const railSurface = ["all", ["any", ["!=", ["get", "unpaved"], true], ["has", "trail_name"]], ["!", surfaceUnknown]];
/** Whether a feature has a path's rails in the ride time `when`. */
const hasPathRails = (when) => ["all", ["any", carFreeNow(when), ["==", ["get", "facility"], "path"]], railSurface];

/** Until the map knows the ride time; App gives it at once (lib/rideTime.ts). */
export const DEFAULT_WHEN = "weekday_offpeak";

/** A road whose bike facility is mapped as a way of its own beside it (the tiles' "separate_bikeway"). */
const besideBikeway = ["==", ["get", "separate_bikeway"], true];

/**
 * The busy roads - LTS 3, LTS 4 and Avoid - are background.
 * The owner, 2026-09-29: "The high LTS roads aren't that important because you
 * aren't going to route around them." - "Show them faintly" (OWNER-DECISIONS
 * 76) - then "Make solid at 14" (77): faint at z12-13, where the tiles first
 * carry them, and solid from SOLID_MIN_ZOOM. One beside a separately mapped
 * bike facility (15th Street NW beside its cycle track) is not drawn until
 * BESIDE_ROAD_MIN_ZOOM and then faint at every zoom, so the facility is the
 * main line: "In that case, don't show the road, perhaps hide it until zoom
 * 15-16. The bike lane should show up as the main." (73) and "Keep it faint if
 * it parallels a protected bike path." (78). 15 of the owner's 15-16: at 15 a
 * street and its cycle track are 10-15 px apart on screen, room for both.
 */
export const BUSY_MIN_TIER = 3;
export const SOLID_MIN_ZOOM = 14;
export const BESIDE_ROAD_MIN_ZOOM = 15;

/**
 * THE ZOOMED-OUT WIDTHS (OWNER-DECISIONS 375, 2026-10-04: "Also zoomed out, can we
 * stick to mostly the longer trails, it's getting messy."). Since 2026-12-24 (the owner, of the map look audit:
 * "I like all of these"; before it a path's color was 26% of its line, in steps that jumped at z12) the color takes
 * more of the line, and every width grows smoothly to its full one at z14. A row is a zoom, the color's share of its
 * full width, then px a side: a path's dark edge, and the path, protected and painted rails. Only a path's edge is
 * slimmed: its solid rail, 3:1 on the ground too, carries on the edge. A protected lane's rail has gaps, a painted
 * lane's is dots and other lines have none, so their edge stays a whole pixel (accessibility; the audit slimmed the
 * protected lane's too). Below z10 a path's rail alone is that pixel, and the other rails are gone.
 * The rails at z11 to z13 are a little heavier than the audit's: blurred as at 20/60, a path kept 1.7:1 with those, 2.7 before.
 * The accessibility switch, which more contrast turns on, keeps the edges and rails it had (`railAt`), over the wider
 * color. ZOOMED_OUT_NEAR_ZOOM is where the server's z11 level starts (`core.stress_tiles.TRAILS_NEAR_MIN_ZOOM`) and
 * FULL_WIDTH_MIN_ZOOM where every color line is full width (`STRESS_ZOOMS.quiet`); tests hold both.
 */
export const FULL_WIDTH_MIN_ZOOM = 12;
export const ZOOMED_OUT_NEAR_ZOOM = 11;
export const ZOOMED_OUT_WIDTHS = [
  [7, 0.7, 0, 1, 0, 0],
  [8, 0.73, 0, 1, 0, 0],
  [9, 0.77, 0, 1, 0, 0],
  [10, 0.8, 0.5, 1, 1.25, 1],
  [11, 0.9, 0.5, 1.5, 2, 1],
  [12, 1, 0.75, 2, 2.75, 1],
  [13, 1, 0.875, 2.25, 3.5, 1],
  [14, 1, 1, 2.5, 4, 1],
  [15, 1, 1, 2.5, 4, 1],
  // Closer in all of it grows (the owner, 2026-12-24: "I like all of these"): the ground doubles a zoom, the lines did not.
  [16, 1.25, 1.25, 3.125, 5, 1.25],
  [17, 1.5, 1.5, 3.75, 6, 1.5],
  [18, 1.8, 1.8, 4.5, 7.2, 1.8],
];
/** How much wider than at z15 a row draws everything. */
const closeness = (row) => Math.max(1, row[1]);
/** The narrowest a rail (with the switch) or the unpaved mark is drawn zoomed out. */
export const ZOOMED_OUT_MIN_PX = 1;
/** A width by zoom, straight between the table's zooms: `at` gives it for a row. */
const smoothWidth = (at, from = 0) => ["interpolate", ["linear"], ["zoom"], ...ZOOMED_OUT_WIDTHS.slice(from).flatMap((row) => [row[0], at(row)])];
/**
 * A width from z15 as the streets grow there: a number, or an expression without the zoom. The route's lines grow by it too.
 * @returns {any}
 */
export const closeIn = (width) => smoothWidth((row) => (typeof width === "number" ? width * row[1] : ["*", width, row[1]]), 8);

/**
 * `opacity` and `widthScale` keep the line faint, as the owner chose. A faint
 * line alone is 1.1-2.6:1 against the earth (the amber, the red and the dark
 * red of the busy tiers, blended 40% into it), under WCAG 1.4.11's 3:1 for a
 * graphic a rider needs, so it also carries a second cue that does not depend
 * on its colour: a thin dark edge (`edgePx` wide each side, `edgeOpacity` of
 * `edge`, or of the tier's own casing when that is dark), drawn as a ring
 * around the line (line-gap-width) rather than as a band under it, so the
 * tier's colour inside it is not muddied. 60% of a near black is at least
 * 3.7:1 on every surface of the base map (stressContrast.test.ts); the trade
 * is that a faint road reads as a hairline outline, not as nothing, and is not
 * the heavy line it becomes at SOLID_MIN_ZOOM. No tier's line alone reaches
 * 3:1 at 40% (1.1:1 to 2.6:1 on the earth); only a darker or heavier line
 * would, which is what the owner asked it not to be.
 */
export const FAINT = { opacity: 0.4, widthScale: 0.6, edge: "#1c1917", edgeOpacity: 0.65, edgePx: 1 };

/** The colour of a tier's faint edge: its casing when that is a near-black, else FAINT.edge (Avoid's red casing is not dark enough to be an edge); on the dark map, DARK_MAP.edge. */
export function faintEdgeColour(tier) {
  if (tier.darkMap) return DARK_MAP.edge;
  return relativeLuminance(tier.casing) < DARK_CASING_LUMINANCE ? tier.casing : FAINT.edge;
}

/** An alley (the tiles' "alley"). */
const isAlley = ["==", ["get", "alley"], true];

/**
 * Alleys draw only from ALLEY_MIN_ZOOM, faint, as context: "Alley cut
 * throughs should only be used if the roads are very problematic nearby. Cut
 * down on showing them, and only use them if nessicary. Because people don't
 * think of these as intersections, alley dodging is dangerous." (the owner,
 * 2026-09-29; OWNER-DECISIONS 100). 16: close enough that an alley reads as
 * the lane behind the houses it is, not as a street.
 */
export const ALLEY_MIN_ZOOM = 16;

/**
 * The routable layers' cut (stressFiltersOf): an alley only from ALLEY_MIN_ZOOM. Below it `byZoom` draws an alley at
 * nought width and opacity anyway; filtered out, the tile worker does not lay it out in every layer at z14-15 for
 * nothing (review fe-perf-5).
 */
const alleyDrawn = ["any", ["!", isAlley], [">=", ["zoom"], ALLEY_MIN_ZOOM]];

/**
 * A line's `full` value (opacity or color) by zoom: an alley not drawn below
 * ALLEY_MIN_ZOOM and faint from it; a busy road faint, or not drawn, where the
 * rules above say; any other line as it is.
 */
function byZoom(full, faint, busy, hidden = 0) {
  const at = (zoom) => {
    const alley = zoom >= ALLEY_MIN_ZOOM ? faint : hidden;
    const road = !busy
      ? full
      : ["case", besideBikeway, zoom >= BESIDE_ROAD_MIN_ZOOM ? faint : hidden, zoom >= SOLID_MIN_ZOOM ? full : faint];
    return ["case", isAlley, alley, road];
  };
  // In a city grid at z12 and z13 only the ways the city ladder has reached are drawn (CITY_LADDER).
  const ladder = (zoom) => ["case", cityShown(zoom, busy), at(zoom), hidden];
  return [
    "step",
    ["zoom"],
    ladder(CITY_LADDER.major),
    CITY_LADDER.lane,
    ladder(CITY_LADDER.lane),
    SOLID_MIN_ZOOM,
    at(SOLID_MIN_ZOOM),
    BESIDE_ROAD_MIN_ZOOM,
    at(BESIDE_ROAD_MIN_ZOOM),
    ALLEY_MIN_ZOOM,
    at(ALLEY_MIN_ZOOM),
  ];
}

/**
 * A line's width by zoom (ZOOMED_OUT_WIDTHS): a calm one's `at` its row, a busy one's faint until SOLID_MIN_ZOOM, and an
 * alley's and a street's beside its cycle track faint at every zoom. Where a line is not drawn its opacity hides it.
 */
function widthByZoom(at, faint, busy, dead = null) {
  return smoothWidth((row) => {
    const thin = faint * closeness(row);
    if (row[0] < SOLID_MIN_ZOOM) return busy ? thin : at(row);
    const full = !busy && dead !== null && row[0] < DEAD_END_FULL_ZOOM ? ["case", isDeadEnd, dead, at(row)] : at(row);
    return ["case", busy ? ["any", isAlley, besideBikeway] : isAlley, thin, full];
  });
}

/**
 * THE POPULAR BIKE CORRIDORS (the owner, 2026-10-21: "use the Cabi heatmap if you can, and make those
 * streets show more pronounced than other roads"). The tiles' `popular`, 1 to 3 (core/stress_tiles.py: the
 * Capital Bikeshare model and the owner's named corridors), draws no layer of its own: a band under them made
 * the map look busy (the owner, 2026-10-23: "The blue just makes things look busy / just prioritize those
 * streets in view"). Instead a street of class POPULAR_PRIORITY_MIN_CLASS or more is drawn from z12 in a city
 * grid, with the paths and protected lanes, busy or not (CITY_LADDER), and class 1 from z13 with the painted lanes;
 * every class sorts over the lines of its tier (`drawPriority`).
 */
export const POPULAR_PRIORITY_MIN_CLASS = 2;

/**
 * THE CITY LADDER. In a city grid (a feature the tiles mark `dense` at z12-13, core/stress_tiles.py DENSE_RULE) the
 * ways a rider looks for come in first, as a car map draws the interstates, then the arterials, then the side
 * streets (the owner, 2026-10-23: "Kind of like how you'd see interstate highways at highest zoom, then arterial
 * roads, then collector roads, then the neighborhood streets for cars. For bikes, we want something similar." and
 * "At this zoom, the goal is to see the major cycling corridors" ... "there should be some obvious routes to
 * connect the bike lanes together"). CITY_LADDER is the zoom each kind of way first draws at there:
 * - from z10 (the zoomed-out tiles): the long trails and the major corridors, as everywhere;
 * - z12 (`major`): an off-road path or a protected lane, a popular corridor of POPULAR_PRIORITY_MIN_CLASS or more, a
 *   long calm street (`calm`, the links between the lanes), a named major trail, a road closed to cars at set times;
 * - z13 (`lane`): a painted lane, a street of the lowest popular class;
 * - z14 (`street`): every other street, sidewalk and footway, busy or not, and every on- and off-ramp (`link`), in a
 *   city grid or not.
 * A rural way, and every way in a tile drawn before the server marked them, draws as before at every zoom (the
 * owner, 2026-10-21: "City only"). The base map draws the streets the ladder leaves out.
 */
export const CITY_LADDER = { major: 12, lane: 13, street: 14 };
const isDense = ["==", ["get", "dense"], true];
// A slip road, an on- or off-ramp (the tiles' `link`), climbs the ladder wherever it is (the owner, 2026-10-23: "the
// various onramps and offramps aren't needed at this level").
const isLink = ["==", ["get", "link"], true];
const outsideLadder = ["all", ["!", isDense], ["!", isLink]];
const cityMajor = [
  "any",
  ["match", ["coalesce", ["get", "facility"], "none"], ["path", "protected"], true, false],
  [">=", ["to-number", ["get", "popular"], 0], POPULAR_PRIORITY_MIN_CLASS],
  ["==", ["get", "calm"], true],
  ["has", "trail_name"],
  ["has", "car_free"],
  ["has", "car_free_only"],
];
const cityLane = ["any", ["==", ["get", "facility"], "lane"], [">=", ["to-number", ["get", "popular"], 0], 1]];
// The bike network's shape at z12-13 (the tiles' `overview`, pipeline/bike_network.py): 1 a calm street or crossing
// that joins two bits of it, 4 a way joining the trails (both drawn from z12, busy or not: "connect the lanes across
// roads", "make connections across from the MBT to Rock Creek trail"); 2 a bit of it joined to nothing ("If it
// doesn't connect to anything, don't include it") and 3 a dead end off it ("all these cul-de-sacs. They aren't useful
// for transportation"), both left to z14, in a city grid or not. A ramp waits for z14 all the same.
const overview = ["to-number", ["get", "overview"], 0];
const isJoin = ["all", ["match", overview, [1, 4], true, false], ["!", isLink]];
const isOrphan = ["==", overview, 2];
const isSpur = ["==", overview, 3];
/**
 * A calm dead end with nothing for a bicycle and no trail's name, slim at z14 and z15 (2026-12-24, the owner's yes to the
 * map look audit: downtown was scattered with bright green sticks, driveways and parking entries): its color thinner and
 * softer, no half step's color, its edge a whole pixel as dark as ever, so it is still 3:1 on the ground (accessibility; the audit
 * faded the edge). As it was with the accessibility switch, which more contrast turns on. Sizes are our default (unmeasured).
 */
const isDeadEnd = ["all", isSpur, ["match", ["coalesce", ["get", "facility"], "none"], "none", true, false], ["!", ["any", ["has", "trail_name"], ["has", "popular"], ["has", "car_free"], ["has", "car_free_only"]]]];
export const DEAD_END_FULL_ZOOM = 16;
export const DEAD_END = { widthScale: 0.6, edgePx: 1, opacity: 0.6 };
const deadEndLine = (tier) => (tier.strong ? null : tier.width * DEAD_END.widthScale);
/** A calm line's opacity: 1, but `dead` on a dead end at z14 and z15 and `alley` on an alley. */
const calmOpacity = (tier, dead, alley) => {
  const full = byZoom(1, alley, false);
  if (tier.strong) return full;
  return full.map((v, i) => (full[i - 1] === SOLID_MIN_ZOOM || full[i - 1] === BESIDE_ROAD_MIN_ZOOM ? ["case", isDeadEnd, dead, v] : v));
};

/**
 * Whether a way is drawn at `zoom` (12 or 13) by the city ladder: always outside a city grid, but for a slip road. A busy road (LTS 3 and
 * above, `busy`) and its rails wait for z14 there unless it is a popular corridor (2026-10-21: "major cycling lanes,
 * metro stops, etc. beat more notice about high-speed roads we wouldn't use"). A join comes in at z12; an orphan, and
 * a dead end the ladder would not draw anyway, wait for z14 (`overview`).
 */
export function cityShown(zoom, busy = false) {
  const popular = [">=", ["to-number", ["get", "popular"], 0], POPULAR_PRIORITY_MIN_CLASS];
  const ladder = busy ? popular : zoom >= CITY_LADDER.lane ? ["any", cityMajor, cityLane] : cityMajor;
  // A dead end shows early only for a bike way of its own: a cul-de-sac in a long calm network is `calm` too.
  const shown = ["any", ladder, outsideLadder];
  const spur = ["all", ["!=", ["get", "calm"], true], ladder];
  return ["all", ["!", isOrphan], ["any", isJoin, ["case", isSpur, spur, shown]]];
}

/** The ladder as a line's opacity below z14: 1 where `cityShown`, else 0. */
function ladderOpacity(busy = false) {
  const at = (zoom) => ["case", cityShown(zoom, busy), 1, 0];
  return ["step", ["zoom"], at(CITY_LADDER.major), CITY_LADDER.lane, at(CITY_LADDER.lane), CITY_LADDER.street, 1];
}

/** A tier's color width at a row of ZOOMED_OUT_WIDTHS. */
export const zoomedOutLine = (tier, row) => tier.width * row[1];

/** A tier's dark edge there, px a side: a path's (`path`) slimmer, but with the accessibility switch. */
const edgeAt = (tier, row, path = false) => (path && !tier.strong ? row[2] : ((tier.casingExtra ?? CASING_EXTRA_PX) / 2) * closeness(row));

/** A facility's rail there, px a side; with the switch, the share of its full one it had before 2026-12-24. */
function railAt(facility, tier, row) {
  if (!tier.strong) return row[3 + FACILITIES.indexOf(facility)];
  return Math.max(ZOOMED_OUT_MIN_PX, railWidth(facility, true) * (row[0] < ZOOMED_OUT_NEAR_ZOOM ? 0.4 : row[0] < FULL_WIDTH_MIN_ZOOM ? 0.6 : closeness(row)));
}

/** A line's paint, faint and late as byZoom says. */
function linePaint(color, tier) {
  const busy = tier.tier >= BUSY_MIN_TIER;
  return {
    "line-color": color,
    "line-width": lineWidth(tier),
    "line-opacity": busy ? byZoom(1, FAINT.opacity, true) : calmOpacity(tier, DEAD_END.opacity, FAINT.opacity),
  };
}
const lineWidth = (tier) => widthByZoom((row) => zoomedOutLine(tier, row), tier.width * FAINT.widthScale, tier.tier >= BUSY_MIN_TIER, deadEndLine(tier));

/**
 * Whether the map is the Mass Ride's (OWNER-DECISIONS 325): set by App from the ride type. The
 * stress layers - LTS colours, facility rails, trails and the Avoid style - are not drawn then, at
 * any zoom (417, 417a; lib/mapGlue.ts hides them), and massStyle.js's layers are, from the Mass
 * Ride tiles. Their filters also take out any feature with a capacity (`massHides`).
 */
let massRide = false;

export function massRideOn() {
  return massRide;
}

export function setMassRide(on) {
  massRide = on;
}

/**
 * THE MOUNTAIN-BIKE TRAILS (OWNER-DECISIONS 452, 452a). The stress tiles mark a trail in the
 * mountain-bike class with `mtb` (true, or left out: core/stress_tiles.py, from the segment's
 * `mtb_only`, which `pipeline.trail_closures.MTB_ONLY` writes for `routemaker.trailaccess.MTB`).
 * Routing closes them for every ride type but Gravel and Mountain Goat (the off-road graph).
 * 452 hid them; 452a, the owner: "I want people to know where the trails are, but make them
 * clear that it's not routing." So none of the routable layers (stress, unpaved,
 * surface-unknown, ring, gap, facility) draws one (`mtbHides`), and they have a look of their
 * own instead (`mtbTrailLayers`, MTB_TRAIL): first a thin mid-grey line of fine dots with no casing; since
 * v0.6.0 (the owner, 2026-10-12: "Mountain bike trails seem plotted but don't show up very well") a 3 px
 * line on a white edge (MTB_HALO), no rails and no stress colour, under every routable layer, from MTB_MIN_ZOOM (the
 * zoom the tiles carry them from, as before). Since v0.45.0 the line is solid and small trail signs along it say
 * what it is (MTB_SIGN, `mtb-trail-signs`): a green circle, blue square, black diamond, red double diamond, or a
 * brown ring for an unrated trail. They replace the dashes and dark cross-ticks (the owner, 2026-12-20: "The dashes
 * in the mtb trails look a bit clunky. Let's see if we can find some other straight markers that show easier.";
 * option B, "solid line + trail signs"). No routable line has a sign. In the Mountain Bike ride type the trails up to the rider's level draw as routable
 * (slice 6) and only the harder ones in this look. This supersedes 290(b)'s "draw them
 * faint" (FOLLOWUP-MTB-FAINT). Since 454 the line is an optional map layer, off until the rider
 * turns it on (mtbTrailsOn, below; lib/mapGlue.ts overlayLayerShown). Not the tiles' `rough`: that is a rough surface (`is_rough`,
 * paved cobbles among them, 440), not this class: an unpaved rough way draws brown and any other unpaved one gravel grey
 * (GRAVEL_PALETTES), whether or not it is a mountain-bike trail.
 *
 * MTB_TRAILS_ROUTABLE is the switch for a future mountain-bike mode: true draws them as any
 * other trail, in the routable layers, and the not-for-routes layer draws nothing (and the
 * legend drops its row, lib/stressLegend.ts). Such a mode would pass `routableMtb` to
 * stressFilters rather than flip this for every ride type.
 */
export const MTB_TRAILS_ROUTABLE = false;

/**
 * The Mountain Bike ride type (docs/MTB-TOPO-PLAN.md, slice 6) is that mode. Its graph opens every
 * mountain-bike trail a bicycle may use, and the rider chooses the hardest level (1 to 4) the plan
 * may use, so `routableMtb` may also be that level: the trails at or below it (an unrated one
 * counted as level 2, `mtbWithin`) draw in the routable layers, as any other trail, and the harder
 * ones keep the not-for-routes look of their level. Set by App from the ride type and the level;
 * null on every other ride type. MapView sets the filters again in place when it changes.
 */
let routableMtb = null;
const routableMtbListeners = new Set();

/** The level the routable layers draw mountain-bike trails up to, or null (not the Mountain Bike ride type). */
export function routableMtbLevel() {
  return routableMtb;
}

export function setRoutableMtb(level) {
  const next = Number.isInteger(level) && level >= 1 && level <= 4 ? level : null;
  if (routableMtb === next) return;
  routableMtb = next;
  routableMtbListeners.forEach((listener) => listener());
}

export function subscribeRoutableMtb(listener) {
  routableMtbListeners.add(listener);
  return () => {
    routableMtbListeners.delete(listener);
  };
}

/** An unrated mountain-bike trail counts as this level (`routemaker.mtbmode.UNRATED_LEVEL`). */
export const MTB_UNRATED_LEVEL = 2;

/** A mountain-bike trail at or below `level`: its `mtb_level`, an unrated one as MTB_UNRATED_LEVEL. */
export function mtbWithin(level) {
  return ["<=", ["coalesce", ["get", "mtb_level"], MTB_UNRATED_LEVEL], level];
}

/** The filter that takes the mountain-bike trails (the tiles' `mtb`) out of a routable layer. */
export const mtbHides = ["!=", ["get", "mtb"], true];

/** A mountain-bike trail (the tiles' `mtb`). */
export const isMtbTrail = ["==", ["get", "mtb"], true];

/** A mountain-bike trail shared with ATVs and dirt bikes (the tiles' `atv`, core/stress_tiles.py ATV_RULE). */
export const isAtvTrail = ["==", ["get", "atv"], true];

/**
 * The unrated trails' look: a solid brown line (until 2026-10-21 mid-grey, #5f6368; dashed until v0.45.0) on the white
 * edge every mountain-bike trail has (MTB_HALO), with a small brown ring for its sign (MTB_SIGN).
 * Until v0.6.0 this was a 1.5 px line of fine dots with no edge, which the owner could hardly
 * see (2026-10-12: "Mountain bike trails seem plotted but don't show up very well"); it is now as
 * wide as a level's line. #7a5536 is 3.8:1 or more from every surface of the light base map (the
 * lowest, water, 3.83:1; parks' 3.86:1; white roads 6.60:1; mtbTrail.test.ts holds 3:1)
 * and 6.60:1 on its white edge, and it is not a stress colour in any palette. With the
 * accessibility switch on (`strong`) the line is wider and darker (#5e3f26, 5.49:1 or more). The legend's swatch draws it on the base map's earth colour
 * (`legendGround`), so it reads as on the map in a dark panel too.
 */
export const MTB_TRAIL = {
  // Brown since 2026-10-21 (GRAVEL_PALETTES: "natural surface trails brown and gravel grey"): a dirt trail is brown
  // like every natural surface, and no longer the grey of a gravel path. Darker with the switch.
  color: "#7a5536",
  strongColor: "#5e3f26",
  width: 3,
  strongWidth: 4,
  legendGround: "#e2dfda",
};

/**
 * The white edge under every mountain-bike trail's line (v0.6.0, the owner's report of 2026-10-12): `px` each
 * side of the line, `strongPx` with the accessibility switch. It lifts the line off park green, woods and the
 * contour lines. Every line colour is 4.5:1 or more against it (mtbLevels.test.ts). A white edge alone is not the
 * not-for-routes mark (LTS 4's casing is white in the default and accessible palettes): the signs are (MTB_SIGN).
 */
export const MTB_HALO = { color: "#ffffff", px: 1.5, strongPx: 2 };

/**
 * The edge and the signs' outline of a trail shared with ATVs and dirt bikes, in place of the white (the owner,
 * 2026-12-26: "have that white be a caution yellow"). Every line and sign color is 3:1 or more on it, and the yellow is
 * never the only cue: the trail's cards say what it is shared with. The shade is our default, unmeasured.
 */
export const MTB_ATV_EDGE = "#ffd60a";

/** The trails' edge color on the map: white, or caution yellow on a trail shared with ATVs. */
export const mtbEdgeColor = ["case", isAtvTrail, MTB_ATV_EDGE, MTB_HALO.color];

/** The white edge's width under a line `width` px wide, plain or with the accessibility switch. */
function mtbHaloWidth(width, strong) {
  return width + 2 * (strong ? MTB_HALO.strongPx : MTB_HALO.px);
}

/** The zoom the not-for-routes line draws from: where the tiles carry the trails (STRESS_ZOOMS.quiet, held equal by a test; the plan: "MTB trails from zoom 12-13"). */
export const MTB_MIN_ZOOM = 12;

/**
 * THE TRAILS ZOOMED OUT, in the Mountain Bike ride type alone (the owner, 2026-10-28: "When on Mountain bike mode, you
 * should generally show the mountain bike trails at any zoom so people can see them."). The tiles carry every
 * mountain-bike trail from the map's widest zoom, STRESS_ZOOMS.min (core/stress_tiles.py, ZOOMED_OUT_MTB; a test holds
 * MTB_MODE_MIN_ZOOM equal to it). Below MTB_MIN_ZOOM they draw in a look of their own, one thin solid line in their
 * level's colour (an unrated trail's brown) with no white edge, sign or casing: drawn full width, Patapsco's and
 * Columbia's singletrack merged into dark blobs at z10 (the reason 375 took them out). The routable layers leave the
 * trails to it there, and from MTB_MIN_ZOOM every layer draws them as before. Every other ride type draws none of them
 * below MTB_MIN_ZOOM, as before (its filter is false).
 */
export const MTB_MODE_MIN_ZOOM = 7;
export const MTB_OVERVIEW_LAYER_ID = "mtb-trail-overview";
/** The overview line's width, in px, at z7 and at z11 (and with the accessibility switch). */
export const MTB_OVERVIEW = { width: [0.75, 1.75], strongWidth: [1.25, 2.5] };

/** The zoom mountain-bike trails show from: every zoom in the Mountain Bike ride type (`routableMtb` set), else MTB_MIN_ZOOM. */
export function mtbMinZoom(level = routableMtb) {
  return level !== null && level !== undefined ? MTB_MODE_MIN_ZOOM : MTB_MIN_ZOOM;
}

/** The overview line's paint: its level's colour (an unrated trail's dark brown), thin, widening a little to z11; wider with the switch. */
export function mtbOverviewPaint(strong = accessibilityOn()) {
  const [low, high] = strong ? MTB_OVERVIEW.strongWidth : MTB_OVERVIEW.width;
  return {
    // The darker brown in both strengths: the plain one is the contour lines' (lib/topoLines.ts), which Mountain Bike turns on.
    "line-color": mtbLevelColor(true),
    "line-width": ["interpolate", ["linear"], ["zoom"], MTB_MODE_MIN_ZOOM, low, MTB_MIN_ZOOM - 1, high],
  };
}

/** The unrated trails' line: colour and width, solid, plain or with the accessibility switch on. */
export function mtbTrailPaint(strong = accessibilityOn()) {
  return {
    "line-color": strong ? MTB_TRAIL.strongColor : MTB_TRAIL.color,
    "line-width": strong ? MTB_TRAIL.strongWidth : MTB_TRAIL.width,
  };
}

/** The unrated trails' white edge (MTB_HALO), solid, under the line. */
export function mtbTrailHaloPaint(strong = accessibilityOn()) {
  const width = strong ? MTB_TRAIL.strongWidth : MTB_TRAIL.width;
  return { "line-color": MTB_HALO.color, "line-width": mtbHaloWidth(width, strong) };
}

/** The not-for-routes layer's id: since 456 the unrated mountain-bike trails' brown line; and their white edge. */
export const MTB_TRAIL_LAYER_ID = "mtb-trail";
export const MTB_TRAIL_CASING_LAYER_ID = "mtb-trail-casing";

/**
 * THE MOUNTAIN-BIKE LEVELS (OWNER-DECISIONS 456, 456a-c; docs/MTB-TOPO-PLAN.md, slice 2). The tiles
 * carry a rated mountain-bike trail's difficulty as `mtb_level`, 1 to 4 (core/stress_tiles.py, from
 * `segment.mtb_level`: the higher of `mtb:scale` and `mtb:scale:imba`, S1-S3 to 1-3, S4-S6 to 4; a
 * rating of 0 is a gravel trail and no level, 456b). The mountain-bike layer draws each level in its
 * colour (the owner's starting values: green, blue, black, red), as a solid line on the shared white edge, with a
 * trail sign of its own shape along it (`sign`, MTB_SIGN: the trail-sign shapes riders know, a circle, a square, a
 * diamond and a double diamond), so the colour is never the only cue; the legend and the road panel name the level
 * in words (`name`, core/segment_info.py MTB_LEVEL_COLOURS, held equal by a test), and `pattern` is the sign in words.
 * 452a asks the not-for-routes look to be "clearly unlike any routable trail or road": no routable line has a sign.
 * Each colour is 3:1 or more from every surface of the light base map (mtbLevels.test.ts, as MTB_TRAIL's) and 4.5:1
 * or more on the white edge; the green is #28702c, darker than the starting #2e7d32, which was 3.0009:1 on the
 * base map's scrub (review of slice 2). Until v0.45.0 dashed over ticks.
 * An unrated mountain-bike trail is brown (`mtb-trail`, MTB_TRAIL), with a brown ring for its sign.
 */
export const MTB_LEVELS = [
  { level: 1, name: "green", color: "#28702c", sign: "circle", pattern: "circle sign", scale: "S1 or IMBA 1" },
  { level: 2, name: "blue", color: "#1565c0", sign: "square", pattern: "square sign", scale: "S2 or IMBA 2" },
  { level: 3, name: "black", color: "#1c1917", sign: "diamond", pattern: "diamond sign", scale: "S3 or IMBA 3" },
  { level: 4, name: "red", color: "#c62828", sign: "double-diamond", pattern: "double diamond sign", scale: "S4 or above, or IMBA 4 or above" },
];

/**
 * The levels' look, shared by all four: the line's width, plain and with the accessibility switch on
 * (`strong`), in pixels (as wide as the unrated trails' line), drawn solid on the white edge (MTB_HALO, the
 * "casing" layer).
 */
export const MTB_LEVEL = { width: 3, strongWidth: 4 };

/**
 * THE TRAIL SIGNS (v0.45.0): a sign per level (MTB_LEVELS `sign`) or a brown ring for an unrated trail, in a white outline,
 * sizes in CSS px (lib/mtbSigns.ts draws them); `spacing` by zoom, closer zoomed in (our default, not measured).
 */
export const MTB_SIGN = {
  outline: 2,
  outlineColor: "#ffffff",
  circle: { px: 14 },
  square: { px: 12.5 },
  diamond: { px: 16 },
  "double-diamond": { px: 16, gap: 14 },
  ring: { px: 10, stroke: 2.5 },
  spacing: ["interpolate", ["linear"], ["zoom"], 12, 350, 16, 120],
  padding: 8,
  strongScale: 1.25,
};
export const MTB_SIGN_LAYER_ID = "mtb-trail-signs";
/**
 * The map image of a level's sign, or of the unrated trails' ring (`level` null); `strong`, the accessibility switch's,
 * drawn larger (not scaled up, so it stays sharp) and with the ring in its darker brown.
 */
export const mtbSignImageId = (level, strong = false, atv = false) => `mtb-sign-${level ?? "u"}${atv ? "-atv" : ""}${strong ? "-strong" : ""}`;
/**
 * Every sign the map draws, plain or with the switch: each level's shape and colour, then the unrated ring; outlined in
 * white, or (`atv`) in the yellow of a trail shared with ATVs.
 */
export function mtbSigns(strong = accessibilityOn(), atv = false) {
  const look = { outline: atv ? MTB_ATV_EDGE : MTB_SIGN.outlineColor, scale: mtbSignSize(strong) };
  return [
    ...MTB_LEVELS.map((l) => ({ id: mtbSignImageId(l.level, strong, atv), level: l.level, shape: l.sign, color: l.color, ...look })),
    { id: mtbSignImageId(null, strong, atv), level: null, shape: "ring", color: strong ? MTB_TRAIL.strongColor : MTB_TRAIL.color, ...look },
  ];
}

/** A level's layer ids: its line and its casing. */
export const mtbLevelLayerId = (level) => `mtb-level-${level}`;
export const mtbLevelCasingLayerId = (level) => `mtb-level-casing-${level}`;

/**
 * The mountain-bike trail layer's lines (454, 456), bottom first: every white edge (the unrated trails', then each
 * level's), then every line, so no edge covers another trail's line where two meet.
 */
export const MTB_LINE_LAYER_IDS = [
  MTB_TRAIL_CASING_LAYER_ID,
  ...MTB_LEVELS.map((l) => mtbLevelCasingLayerId(l.level)),
  MTB_TRAIL_LAYER_ID,
  ...MTB_LEVELS.map((l) => mtbLevelLayerId(l.level)),
];

/**
 * THE MOUNTAIN-BIKE TRAIL NAMES. The owner, 2026-10-10: "Also, for mountain bikes, try to make sure trail names
 * are added in if they are available." The tiles carry an `mtb` trail's name as `name` (core/stress_tiles.py, from
 * `segment.mtb_name`: the OSM `name`, else `mtb:name`, else `ref`; left out where none is mapped). The label layer
 * draws it along the line, from MTB_LABEL_MIN_ZOOM, over every routable line, on this map layer only (it follows
 * the layer's switch with the lines). MapLibre's collision drops a label that would overlap another, and
 * `text-padding` and `symbol-spacing` thin them further; `text-max-angle` is 45 (not the 30 the Mass Ride labels
 * use), so a name still fits along curvy singletrack at z15-16. The text is the line's own colour - its level's, or the
 * unrated trails' grey - on a white halo: each is 4.5:1 or more against the halo (green 6.10:1, blue 5.75:1, black
 * 17.49:1, red 5.62:1, grey 6.05:1; mtbLevels.test.ts), where the base map's path-label grey is not (3.5:1). The
 * name is text a screen reader cannot reach on the canvas; the road panel says it in words (core/segment_info.py).
 */
export const MTB_LABEL_LAYER_ID = "mtb-trail-label";
export const MTB_LABEL_MIN_ZOOM = 15;
// The street names' size and halo (the owner, 2026-10-21: "All into stret name style"); its face is already theirs (lib/mapGlyphs.ts).
export const MTB_LABEL = { font: "Noto Sans Medium", size: 15, halo: "#ffffff", haloWidth: 3.5, padding: 8, spacing: 300, maxAngle: 45 };

/**
 * THE TRAIL AREAS ZOOMED OUT (the owner, 2026-12-20: "When zoomed out and mtb is shown, maybe put an icon where the
 * trails are, so people can zoom to them."; then "Given the sparsity, maybe something to indicate the number and
 * difficulty of trails in the area too."). Below MTB_MIN_ZOOM, where no trail's line or sign draws (but in Mountain
 * Bike's thin overview line), a badge marks each trail area: the trails the tiles carry in view, measured within their
 * own tile and joined into areas by distance (lib/mtbAreas.ts, `joinM`, our default), so a park's trails are one badge
 * whatever the zoom. The badge is a brown rounded square with two white peaks, and under it, in the same white outline,
 * a bar split by the area's trail length at each difficulty in the levels' colours (an unrated trail's brown first),
 * wider for a longer area (Stephen, 2026-12-20: "Also make the bar wider if there's more trails. If the area is named,
 * include that."); beside it the area's park's name, where the base map names one, over its length ("14 mi", "23 km"
 * in metric). Darker and larger with the accessibility switch.
 * The badges are drawn from a GeoJSON source of their own (MTB_AREA_SOURCE_ID) over the base map's labels, which give
 * way to them, and never hide each other: where two would overlap at the zoom shown, the longer area's stays
 * (lib/mtbAreas.ts thinAreas); an area under `minM` is left out below `smallZoom` (our defaults). A tap on a badge
 * fits the map to its area, from `zoom` (where the trails and their signs draw) to `maxZoom` (lib/mapGlue.ts
 * zoomToMtbArea). Same trails as the signs; every one in Mountain Bike.
 */
export const MTB_AREA_LAYER_ID = "mtb-trail-areas";
export const MTB_AREA_SOURCE_ID = "mtb-trail-areas";
export const MTB_AREA = {
  px: 20,
  radius: 5,
  // The bar under the badge, in CSS px from the badge's middle: its coloured part `width` by `height`, `top` down, with
  // a white `gap` between two levels (their colours are all dark). Its width grows with the area's length on a log
  // scale, from `width` at `fromM` (2 mi) or less to `maxWidth` at `toM` (40 mi) or more, in even pixels so it stays
  // centred under the badge (lib/mtbAreas.ts mtbAreaBarWidth). Our defaults, unmeasured.
  bar: { width: 20, maxWidth: 48, fromM: 3219, toM: 64374, height: 5, top: 13, radius: 2, minPx: 2, gap: 1 },
  // The words: the park's name wrapped at `nameChars` letters a line, at most `nameLines` lines, over the length.
  text: { size: 13, strongSize: 15, haloWidth: 2, gap: 3, nameChars: 20, nameLines: 2 },
  // An area is named for the smallest named park, reserve or forest the base map has that holds this share of its trails.
  nameShare: 0.5,
  joinM: 600,
  minM: 805,
  smallZoom: 10,
  zoom: MTB_MIN_ZOOM + 1,
  maxZoom: 15,
};

/** The trails the areas count, for the tiles' query: the ones the signs mark, or in Mountain Bike every one, as the overview line. */
export function mtbAreaTrailFilter(when = fadeWhen, routable = routableMtb ?? MTB_TRAILS_ROUTABLE) {
  const off = typeof routable === "number" ? [] : routable ? [["boolean", false]] : [];
  return ["all", drawnAt(when), isMtbTrail, ...off];
}

/**
 * The badges' layout, plain or with the accessibility switch: each badge's own image (`image`), its words (`label`: a
 * name's lines, then the length) and its image's half-width in CSS px (`half`: the wider of the badge and its bar), the
 * words starting `text.gap` past it.
 */
export function mtbAreaLayout(strong = accessibilityOn()) {
  const scale = strong ? MTB_SIGN.strongScale : 1;
  const { bar, text } = MTB_AREA;
  const half = MTB_AREA.px / 2 + MTB_SIGN.outline;
  const size = strong ? text.strongSize : text.size;
  // The words' offset in ems, [x, 0], from the feature's `half`: an interpolation is how an expression makes an array.
  const ems = ["/", ["+", ["*", ["coalesce", ["get", "half"], half], scale], text.gap], size];
  return {
    "icon-image": ["get", "image"],
    // The image runs from the badge's top to the bar's foot: moved down so the badge's middle is on the trail.
    "icon-offset": [0, ((bar.top + bar.height + MTB_SIGN.outline - half) / 2) * scale],
    "icon-allow-overlap": true,
    "icon-ignore-placement": false,
    "icon-rotation-alignment": "viewport",
    "icon-pitch-alignment": "viewport",
    "text-field": ["get", "label"],
    "text-font": [MTB_LABEL.font],
    "text-size": size,
    "text-anchor": "left",
    "text-offset": ["interpolate", ["linear"], ems, 0, ["literal", [0, 0]], 100, ["literal", [100, 0]]],
    "text-justify": "left",
    // Wide enough that MapLibre never wraps again what lib/mtbAreas.ts wrapped (mtbAreaName).
    "text-max-width": 30,
    "text-allow-overlap": true,
    "text-ignore-placement": false,
    "text-pitch-alignment": "viewport",
    "text-rotation-alignment": "viewport",
  };
}

/** The badges' text: the trails' brown (darker with the switch) on a white halo, 4.5:1 or more (mtbAreas.test.ts). */
export function mtbAreaTextPaint(strong = accessibilityOn()) {
  return {
    "text-color": strong ? MTB_TRAIL.strongColor : MTB_TRAIL.color,
    "text-halo-color": "#ffffff",
    "text-halo-width": MTB_AREA.text.haloWidth * (strong ? MTB_SIGN.strongScale : 1),
  };
}

/** The badges' features only: every one carries its image. */
const MTB_AREA_FILTER = ["has", "image"];

/** The trail areas' layer: z7-11, a badge per area (lib/mtbAreas.ts fills its source). */
export function mtbAreaLayers(_sourceId = "stress", _when = DEFAULT_WHEN, strong = accessibilityOn()) {
  return [
    {
      id: MTB_AREA_LAYER_ID,
      type: "symbol",
      source: MTB_AREA_SOURCE_ID,
      minzoom: MTB_MODE_MIN_ZOOM,
      maxzoom: MTB_MIN_ZOOM,
      filter: MTB_AREA_FILTER,
      layout: mtbAreaLayout(strong),
      paint: mtbAreaTextPaint(strong),
    },
  ];
}

/** Every layer of the mountain-bike trail map layer (454): its lines, the Mountain Bike ride type's zoomed-out line, the trail areas' badges, its signs, then its names. */
export const MTB_LAYER_IDS = [...MTB_LINE_LAYER_IDS, MTB_OVERVIEW_LAYER_ID, MTB_AREA_LAYER_ID, MTB_SIGN_LAYER_ID, MTB_LABEL_LAYER_ID];

/** Whether a layer id is one of the mountain-bike trail layer's (MTB_LAYER_IDS). */
export function isMtbLayerId(id) {
  return MTB_LAYER_IDS.includes(id);
}

/** A level's line and its white edge (the `casing` layer), plain or with the accessibility switch on. */
export function mtbLevelPaint(level, strong = accessibilityOn()) {
  const shape = MTB_LEVELS.find((l) => l.level === level);
  const width = strong ? MTB_LEVEL.strongWidth : MTB_LEVEL.width;
  return {
    line: { "line-color": shape.color, "line-width": width },
    casing: { "line-color": MTB_HALO.color, "line-width": mtbHaloWidth(width, strong) },
  };
}

/** A trail's level colour, or the unrated trails' brown (darker with the accessibility switch): the overview line's. */
export function mtbLevelColor(strong = accessibilityOn()) {
  return ["match", ["get", "mtb_level"], ...MTB_LEVELS.flatMap((l) => [l.level, l.color]), strong ? MTB_TRAIL.strongColor : MTB_TRAIL.color];
}

/**
 * The names' text colour: the trail's blaze (BLAZE_LABEL), else the street names' color (darker with the accessibility
 * switch, as theirs). Not the level's colour: the levels are green, blue, black and red like the blazes, so an unblazed
 * blue trail's name would read as a blue blaze. The line and sign still show the level.
 */
export function mtbLabelColor(strong = accessibilityOn()) {
  return blazeTextColor(strong ? ROAD_LABEL.strongColor : ROAD_LABEL.color);
}

/** The names' layer (2026-10-10): along each named mountain-bike trail, from zoom 15, thinned by collision. */
export function mtbLabelLayers(sourceId = "stress", when = DEFAULT_WHEN, strong = accessibilityOn()) {
  return [
    {
      id: MTB_LABEL_LAYER_ID,
      type: "symbol",
      source: sourceId,
      "source-layer": STRESS_TILE_LAYER,
      minzoom: MTB_LABEL_MIN_ZOOM,
      filter: stressFilters(when)[MTB_LABEL_LAYER_ID],
      layout: {
        "symbol-placement": "line",
        "symbol-spacing": MTB_LABEL.spacing,
        "text-field": ["get", "name"],
        "text-font": [MTB_LABEL.font],
        "text-size": MTB_LABEL.size,
        "text-max-angle": MTB_LABEL.maxAngle,
        "text-padding": MTB_LABEL.padding,
      },
      paint: { "text-color": mtbLabelColor(strong), "text-halo-color": blazeHaloColor(MTB_LABEL.halo), "text-halo-width": MTB_LABEL.haloWidth },
    },
  ];
}

/**
 * The trail signs' layer (MTB_SIGN): along every trail the line layers draw (their filter), from MTB_MIN_ZOOM, its
 * level's sign (the unrated ring without one). Its images are the map's (lib/mtbSigns.ts, added with the overlay).
 */
export function mtbSignLayers(sourceId = "stress", when = DEFAULT_WHEN, strong = accessibilityOn()) {
  return [
    {
      id: MTB_SIGN_LAYER_ID,
      type: "symbol",
      source: sourceId,
      "source-layer": STRESS_TILE_LAYER,
      minzoom: MTB_MIN_ZOOM,
      filter: stressFilters(when)[MTB_SIGN_LAYER_ID],
      layout: {
        "symbol-placement": "line",
        "symbol-spacing": MTB_SIGN.spacing,
        "icon-image": mtbSignImage(strong),
        "icon-rotation-alignment": "viewport",
        "icon-keep-upright": false,
        "icon-allow-overlap": false,
        "icon-padding": MTB_SIGN.padding,
      },
      paint: {},
    },
  ];
}

/** The signs' layer's `icon-image`: each level's sign, else the ring, in the switch's set, yellow-edged on an ATV trail (mtbSignImageId). */
export function mtbSignImage(strong = accessibilityOn()) {
  const set = (atv) => ["match", ["get", "mtb_level"], ...MTB_LEVELS.flatMap((l) => [l.level, mtbSignImageId(l.level, strong, atv)]), mtbSignImageId(null, strong, atv)];
  return ["case", isAtvTrail, set(true), set(false)];
}

/** The signs' scale: larger with the accessibility switch (drawn so in the map's images and the legend's swatches). */
export function mtbSignSize(strong = accessibilityOn()) {
  return strong ? MTB_SIGN.strongScale : 1;
}

/**
 * The mountain-bike trail layer (452a, 454, 456): every white edge (the unrated trails', then each level's), then
 * the unrated trails' brown line and every level's line, all solid. Over the base map's park and land fills and the contour
 * lines (lib/mapGlue.ts adds the overlay under the base map's labels; lib/topoLines.ts puts the contours under its
 * roads), under every routable layer, and the route over all of it.
 */
export function mtbTrailLayers(sourceId = "stress", when = DEFAULT_WHEN, strong = accessibilityOn()) {
  const filters = stressFilters(when);
  const base = { type: "line", source: sourceId, "source-layer": STRESS_TILE_LAYER, minzoom: MTB_MIN_ZOOM };
  return [
    { id: MTB_TRAIL_CASING_LAYER_ID, ...base, filter: filters[MTB_TRAIL_CASING_LAYER_ID], paint: { ...mtbTrailHaloPaint(strong), "line-color": mtbEdgeColor } },
    ...MTB_LEVELS.map(({ level }) => ({ id: mtbLevelCasingLayerId(level), ...base, filter: filters[mtbLevelCasingLayerId(level)], paint: { ...mtbLevelPaint(level, strong).casing, "line-color": mtbEdgeColor } })),
    { id: MTB_TRAIL_LAYER_ID, ...base, filter: filters[MTB_TRAIL_LAYER_ID], paint: mtbTrailPaint(strong) },
    ...MTB_LEVELS.map(({ level }) => ({ id: mtbLevelLayerId(level), ...base, filter: filters[mtbLevelLayerId(level)], paint: mtbLevelPaint(level, strong).line })),
  ];
}

/** The Mountain Bike ride type's zoomed-out line (MTB_OVERVIEW_LAYER_ID), z7-11 only, over the trail layer's lines (none draw there) and under every routable layer. */
export function mtbOverviewLayers(sourceId = "stress", when = DEFAULT_WHEN, strong = accessibilityOn()) {
  return [
    {
      id: MTB_OVERVIEW_LAYER_ID,
      type: "line",
      source: sourceId,
      "source-layer": STRESS_TILE_LAYER,
      minzoom: MTB_MODE_MIN_ZOOM,
      maxzoom: MTB_MIN_ZOOM,
      layout: { "line-cap": "round", "line-join": "round" },
      filter: stressFilters(when)[MTB_OVERVIEW_LAYER_ID],
      paint: mtbOverviewPaint(strong),
    },
  ];
}

/**
 * Each overlay layer's filter in the ride time `when`, by layer id. Each routable layer
 * excludes the mountain-bike trails, which the not-for-routes layers (MTB_LAYER_IDS) draw,
 * unless `routableMtb` (MTB_TRAILS_ROUTABLE, above), when the routable layers draw them and
 * those draw nothing. In the Mass Ride map (`mass`) each also excludes the features
 * that carry a capacity (massStyle.js, massHides), but the mountain-bike layers, a map layer of their own (454).
 * `mtbLayer`: whether that layer is on.
 */
export function stressFilters(when = DEFAULT_WHEN, showHighLanes = highStressLanesOn(), mass = massRide, routable = routableMtb ?? MTB_TRAILS_ROUTABLE, mtbLayer = mtbTrails) {
  const filters = stressFiltersOf(when, showHighLanes, routable, mtbLayer);
  if (!mass) return filters;
  // The mountain-bike trails' layers keep their own filters: their layer shows in every ride type (454), and nearly
  // every trail row carries a capacity (`rpm`, a path's default width), so `massHides` would draw none of them.
  return Object.fromEntries(Object.entries(filters).map(([id, filter]) => [id, isMtbLayerId(id) ? filter : ["all", filter, massHides]]));
}

/**
 * THE OPENING VIEW (the owner, 2026-11-07, of the map at OPENING_ZOOM over DC: "While it's great that there's a lot
 * of bikeable roads in DC, it very much looks messsy"). Below OPENING_MESH_MAX_ZOOM a street of the z11 tiles' lower
 * popular class (POPULAR_PRIORITY_MIN_CLASS, the busier bikeshare streets downtown) that is neither an off-road path
 * nor a protected lane nor a named corridor waits for z12, where the city ladder draws it with the rest of the grid
 * (CITY_LADDER.major). Every way of another popular class (none, 1 or 3), an off-road path, a protected lane, a named
 * corridor and a road closed to cars at set times stays; a calm road or trail connector that is also such a street
 * waits with it. Front end only: the z11 tiles still carry those streets.
 *
 * Further out than LONG_TRAILS_MAX_ZOOM (2026-12-24, the owner's yes to the map look audit) only the named trails, the
 * top popular class and the roads closed to cars at set times draw: the rest was hundreds of scraps under 40 px.
 */
export const OPENING_MESH_MAX_ZOOM = 12;
export const LONG_TRAILS_MAX_ZOOM = 10;
// A road closed to cars at set times draws as a path in those times, as the city ladder keeps it (cityMajor).
const longWays = [["has", "trail_name"], ["has", "car_free"], ["has", "car_free_only"]];
const popularClass = ["to-number", ["get", "popular"], 0];
export const openingViewKeeps = [
  "all",
  [
    "any",
    [">=", ["zoom"], OPENING_MESH_MAX_ZOOM],
    ["!=", popularClass, POPULAR_PRIORITY_MIN_CLASS],
    ["match", ["coalesce", ["get", "facility"], "none"], ["path", "protected"], true, false],
    ...longWays,
  ],
  ["any", [">=", ["zoom"], LONG_TRAILS_MAX_ZOOM], ["==", popularClass, 3], ...longWays],
];

function stressFiltersOf(when, showHighLanes, routableMtb, mtbLayer) {
  const filters = {};
  // Every routable filter is ["all", drawnAt(when), <the mountain-bike cut, unless routableMtb>, ...its own clauses].
  // A level (the Mountain Bike ride type, slice 6): the trails up to it are routable, the harder ones are not.
  const upTo = typeof routableMtb === "number" ? routableMtb : null;
  // Below MTB_MIN_ZOOM the overview line draws them (MTB_OVERVIEW_LAYER_ID), so no routable layer does.
  // Nor a trail shared with ATVs, whose yellow edge is only in the trails' own look (2026-12-26), ATV trails on or off.
  const hidden = upTo !== null ? [["any", mtbHides, ["all", mtbWithin(upTo), ["!", isAtvTrail], [">=", ["zoom"], MTB_MIN_ZOOM]]]] : routableMtb ? [] : [mtbHides];
  // The not-for-routes lines: the mountain-bike trails, or nothing once they are routable (or, at a level,
  // only the trails above it and those shared with ATVs). The signs mark every one of them; the brown line and its white edge
  // the unrated ones (no `mtb_level`), and each level's white edge and line the trails of that level (456).
  // With the trail layer off, Mountain Bike still shows (mapGlue.ts overlayLayerShown) the shared trails up to the
  // level, as it shows its other trails to ride, and no harder one.
  const off = upTo !== null ? (mtbLayer ? [["any", ["!", mtbWithin(upTo)], isAtvTrail]] : [mtbWithin(upTo), isAtvTrail]) : routableMtb ? [["boolean", false]] : [];
  // The overview line: every mountain-bike trail, in the Mountain Bike ride type alone (its layer's zooms are z7-11).
  filters[MTB_OVERVIEW_LAYER_ID] = upTo !== null ? ["all", drawnAt(when), isMtbTrail] : ["boolean", false];
  filters[MTB_SIGN_LAYER_ID] = ["all", drawnAt(when), isMtbTrail, ...off];
  // The trail areas' badges: their own features (lib/mtbAreas.ts), the trails' filter having picked what they count.
  filters[MTB_AREA_LAYER_ID] = MTB_AREA_FILTER;
  // The national routes' one line carries nothing (spineLayers).
  filters[SPINE_LAYER_ID] = ["!", ["has", "tier"]];
  filters[MTB_TRAIL_LAYER_ID] = ["all", drawnAt(when), isMtbTrail, ["!", ["has", "mtb_level"]], ...off];
  filters[MTB_TRAIL_CASING_LAYER_ID] = filters[MTB_TRAIL_LAYER_ID];
  for (const { level } of MTB_LEVELS) {
    const filter = ["all", drawnAt(when), isMtbTrail, ["==", ["get", "mtb_level"], level], ...off];
    filters[mtbLevelCasingLayerId(level)] = filter;
    filters[mtbLevelLayerId(level)] = filter;
  }
  // The names (2026-10-10): every mountain-bike trail with one, rated or not.
  // At a level (slice 6) every trail keeps its name, routable or not.
  filters[MTB_LABEL_LAYER_ID] = ["all", drawnAt(when), isMtbTrail, ["has", "name"], ...(upTo !== null ? [] : off)];
  // The major trails' names (2026-10-21): every way that carries one (never a mountain-bike trail, which the
  // tiles name as `name`; the cut is the routable layers' all the same).
  filters[TRAIL_LABEL_LAYER_ID] = ["all", drawnAt(when), ...hidden, ["has", "trail_name"]];
  // A sidewalk is left to the route, but for a named trail's (hiddenSidewalk).
  const notSidewalk = ["any", ["!", hiddenSidewalk], ["has", "trail_name"]];
  for (const tier of TIER_SHAPES) {
    const filter = ["all", drawnAt(when), ...hidden, alleyDrawn, openingViewKeeps, notSidewalk, ["==", tierAt(when), tier.tier]];
    // LTS 1's line and edge leave the surface-unknown trails to their own layers.
    const own = tier.tier === 1 ? [...filter, ["!", surfaceUnknown]] : filter;
    filters[`stress-${tier.tier}`] = own;
    filters[`stress-casing-${tier.tier}`] = own;
    if (tier.tier === 1) filters["stress-unknown"] = filters["stress-unknown-casing"] = [...filter, surfaceUnknown];
    if (tier.dash) filters[`stress-gap-${tier.tier}`] = filter;
    if (hasRingLayer(tier.tier)) filters[`stress-ring-${tier.tier}`] = [...filter, ["!=", ["get", "unpaved"], true]];
    filters[`stress-unpaved-${tier.tier}`] = [...filter, ["==", ["get", "unpaved"], true]];
    if (tier.tier < 5) {
      // A half step's dash (441r-441v, 458): the feature's own tier is this one (not a road closed to cars
      // now, which draws as a path at 1, even one whose own tier is 1: the router drops its half then, review
      // CH-5) and it carries the half.
      // LTS 1's leaves the surface-unknown trails to their own dashed look (`own`, 376), as its line does.
      const half = [...own, ["==", ["get", "tier"], tier.tier], ["!", carFreeNow(when)], isHalfStep];
      filters[`stress-half-ring-${tier.tier}`] = half;
      filters[`stress-half-outline-${tier.tier}`] = half;
      filters[`stress-half-${tier.tier}`] = half;
    }
  }
  for (const facility of FACILITIES) {
    const filter = ["all", drawnAt(when), ...hidden, alleyDrawn, openingViewKeeps, notSidewalk, ["==", facilityAt(when), facility.facility]];
    // An unpaved trail is not given a path's rails (OWNER-DECISIONS 290: the
    // Lake Accotink singletrack read as "protected bike paths"): it draws as its
    // tier's line and the unpaved mark. A missing "unpaved" is an unknown
    // surface, which keeps its rails on a road that is not a trail, and not on
    // a trail.
    //
    // 376, A: a trail whose surface is not mapped has none either (surfaceUnknown): it may be
    // either, and drawn like a paved path it read as one.
    // Since 2026-12-24 (the owner's yes to the map look audit) a named one has the rails, its brown or grey line
    // and dots inside them: the C&O towpath was fainter than the farm roads beside it.
    if (facility.facility === "path") filter.push(railSurface);
    // A painted lane is not drawn on LTS 4 and Avoid unless the rider asked
    // (a missing tier counts as 0, which draws it, as a rating-less road
    // has no stress to be high). The tile's own tier: a road closed to cars
    // is a path in this ride time, and is not in this layer at all.
    const cut = facility.facility === "lane" && !showHighLanes ? [["<", ["to-number", ["get", "tier"], 0], HIGH_STRESS_LANE_MIN_TIER]] : [];
    // The rails in two layers, by the drawing priority (2026-10-21, `drawPriority`): a busy road's under every
    // calmer line, a calm way's over every busy one, so a path's rails are not cut by the road it crosses.
    // A rating-less road (no tier) counts as calm.
    const tier = ["case", carFreeNow(when), 1, ["to-number", ["get", "tier"], 0]];
    filters[facilityLayerId(facility.facility)] = [...filter, ["<", tier, BUSY_MIN_TIER], ...cut];
    filters[facilityLayerId(facility.facility, true)] = [...filter, [">=", tier, BUSY_MIN_TIER], ...cut];
  }
  // The zoomed-out look (FAR_MAX_ZOOM): the calm ways in one layer each, a main path and a protected lane in their own.
  const calm = ["all", drawnAt(when), ...hidden, alleyDrawn, openingViewKeeps, notSidewalk, ["<", ["case", carFreeNow(when), 1, ["to-number", ["get", "tier"], 0]], BUSY_MIN_TIER]];
  const isProtected = ["==", facilityAt(when), "protected"];
  filters["stress-far"] = filters["stress-casing-far"] = [...calm, ["match", tierAt(when), [1, 2], true, false], ["!", isMainPath(when)], ["!", isProtected]];
  // Both kinds are in the city ladder from z12, so what it leaves out (an orphan, a spur) is left out here.
  filters["facility-path-far"] = [...calm, isMainPath(when), cityShown(CITY_LADDER.major)];
  filters["facility-protected-far"] = [...calm, isProtected, cityShown(CITY_LADDER.major)];
  return filters;
}

/**
 * THE DRAWING PRIORITY (the owner, 2026-10-21: "When the roads get crowded with zoom, go in this
 * rough priority: Off road path, protected bike lane, painted bike lane, then the long calm streets
 * that don't have to keep waiting at semi-controlled intersections", and "In general they tend to
 * follow this pattern anyway"). The overlay draws its tiers calmest on top (`calmestOnTop`), so a busy road no
 * longer paints over the path that crosses it ("basically showing where not to cycle"); within a
 * tier each layer sorts its lines by this key, higher on top: the facility first, then a long
 * calm street (the tiles' `calm`), then the popular class (`popular`).
 */
export const FACILITY_PRIORITY = { path: 30, protected: 20, lane: 10 };
export const CALM_STREET_PRIORITY = 5;
export const drawPriority = (when = DEFAULT_WHEN) => [
  "+",
  ["match", facilityAt(when), "path", FACILITY_PRIORITY.path, "protected", FACILITY_PRIORITY.protected, "lane", FACILITY_PRIORITY.lane, 0],
  ["case", ["==", ["get", "calm"], true], CALM_STREET_PRIORITY, 0],
  ["to-number", ["get", "popular"], 0],
];

/**
 * THE ZOOMED-OUT LOOK (2026-12-27, the owner: "this keeps looking like a jumbled mess", "Other dense areas too"; he chose
 * "Yes, both parts" on the pictures). Below FAR_MAX_ZOOM a line is one line: a main off-road path (`isMainPath`) solid in
 * the path rail's violet, a calm protected lane solid in its rail's color, any other calm way a solid line of its level,
 * and the ways that only fill in (`isQuiet`) thin and pale with no edge. Rails, dashes, half steps and surface marks come
 * at FAR_MAX_ZOOM, a clean step: the map can only blend a width or a fade that differs by street from one whole zoom to the next.
 * The path stays 1.4 times or more as wide as the lane, the cue that is not color (violet and teal are 9 CIEDE2000 apart to a protanope).
 * With the accessibility switch none of it draws, and the map is as it was at every zoom (`farLook`).
 */
export const FAR_MAX_ZOOM = 13.5;
export const FAR_WIDTHS = { path: [7, 3, 10, 3.5, 11, 3.85, 12, 4.2, 13.5, 5], protected: [7, 2, 10, 2.5, 11, 2.75, 12, 3, 13.5, 3.5] };
/** The light map's protected lane there: its rail's #115e59 is 11 CIEDE2000 from the thin lines' green; this is 21, 34 from LTS 2, and 3:1 on land, park and water. */
export const FAR_PROTECTED_LIGHT = "#0e7490";
/** A quiet way: its share of the width, and of its color over the land's (`ink`: LTS 1, LTS 2, and the light map's dark green), 3:1 on the land. */
export const QUIET = { widthScale: 0.55, ink: [0.6, 0.8], lightInk: 0.85, land: ["#e2dfda", "#2a2c30"], busy: 0.5, busyEdge: 0.55 };

/** A path drawn as a main one: named, marked `main` by the map build, closed to cars now, or a popular one of known paved surface (290, 376). */
const isMainPath = (when) => ["all", ["==", facilityAt(when), "path"], ["any", ["has", "trail_name"], ["==", ["get", "main"], true], carFreeNow(when), ["all", [">=", popularClass, 1], railSurface]]];
/** A way that only fills in: any other path, a lower popular class, a join, and a plain street outside a city grid. Never one closed to cars at set times, nor a mountain-bike trail, which only Mountain Bike draws here, to ride. */
const isQuiet = [
  "all",
  ["!", ["any", ["has", "trail_name"], ["has", "car_free"], ["has", "car_free_only"], isMtbTrail]],
  [
    "case",
    ["==", ["get", "facility"], "path"],
    ["!", isMainPath(DEFAULT_WHEN)],
    ["==", ["get", "facility"], "protected"],
    false,
    ["==", popularClass, 3],
    false,
    ["any", [">=", popularClass, 1], ["match", overview, [1, 4], true, false], ["all", ["!", isDense], ["==", ["coalesce", ["get", "facility"], "none"], "none"], ["!=", ["get", "calm"], true]]],
  ],
];

/** A color at `ink` of its strength over the land: opaque, so the round ends of a pale line's pieces do not show as beads. */
function overLand(color, ink, dark) {
  const at = (hex, i) => parseInt(hex.slice(i, i + 2), 16);
  return "#" + [1, 3, 5].map((i) => Math.round(at(color, i) * ink + at(QUIET.land[+dark], i) * (1 - ink)).toString(16).padStart(2, "0")).join("");
}

/** A facility's one line zoomed out, its color and width at FAR_MAX_ZOOM, for the map and its key; null where it has none (a painted lane, or with the accessibility switch). */
export function farLine(facility) {
  const widths = FAR_WIDTHS[facility.facility];
  if (!widths || accessibilityOn()) return null;
  return { color: facility.facility === "protected" && !darkMapOn() ? FAR_PROTECTED_LIGHT : facilityColour(facility), width: widths.at(-1) };
}

/** The zoomed-out look's four layers, over the detailed calm ones they stand in for. */
export function farLayers(sourceId = "stress", when = DEFAULT_WHEN, tiers = currentTiers()) {
  const filters = stressFilters(when);
  const dark = !!tiers[0].darkMap;
  const byTier = (of) => ["match", tierAt(when), 2, of(tiers[1], 1), of(tiers[0], 0)];
  // On the light map a pale line with no edge vanishes, so a quiet way takes LTS 1's edge color, by surface.
  const pale = dark
    ? byTier((t, i) => byUnpaved(...[t.unpavedColor, t.color, t.gravelColor].map((c) => overLand(c, QUIET.ink[i], dark))))
    : byUnpaved(...[tiers[0].unpavedCasing, tiers[0].casing, tiers[0].gravelCasing].map((c) => overLand(c, QUIET.lightInk, dark)));
  const clear = "rgba(0, 0, 0, 0)";
  const width = (extra) => smoothWidth((row) => byTier((t) => ["+", extra, ["*", ["case", isQuiet, QUIET.widthScale, 1], zoomedOutLine(t, row)]]));
  const layer = (id, paint, sort) => ({
    id,
    type: "line",
    source: sourceId,
    "source-layer": STRESS_TILE_LAYER,
    ...(tiers[0].strong ? { minzoom: 24 } : { maxzoom: FAR_MAX_ZOOM }),
    filter: filters[id],
    layout: { "line-cap": "round", "line-join": "round", ...(sort && { "line-sort-key": ["+", ["case", isQuiet, -100, 0], ["*", -50, tierAt(when)], drawPriority(when)] }) },
    paint,
  });
  const solid = (name) => {
    const facility = FACILITIES.find((f) => f.facility === name);
    return layer(`facility-${name}-far`, { "line-color": (farLine(facility) ?? facility).color, "line-width": ["interpolate", ["linear"], ["zoom"], ...FAR_WIDTHS[name]], "line-opacity": 1 });
  };
  return [
    // No edge on the dark map, where each line is 3:1 on the land alone.
    layer("stress-casing-far", { "line-color": ["case", isQuiet, clear, dark ? clear : byTier((t) => byUnpaved(t.unpavedCasing, t.casing, t.gravelCasing))], "line-width": width(CASING_EXTRA_PX), "line-opacity": ladderOpacity() }, true),
    layer("stress-far", { "line-color": ["case", isQuiet, pale, byTier((t) => byUnpaved(t.unpavedColor, t.color, t.gravelColor))], "line-width": width(0), "line-opacity": ladderOpacity() }, true),
    solid("protected"),
    solid("path"),
  ];
}

/**
 * THE WIDEST VIEW (Stephen, 2027-01-02: "We can put the spines of the Nationwide routes at the highest level"). Below
 * zoom 7, where the trails start, the tiles carry only the national bike routes (core/stress_tiles.py SPINES), drawn
 * in the off-road paths' violet, wider with the accessibility switch.
 */
export const SPINE_TILE_LAYER = "spines";
export const SPINE_LAYER_ID = "facility-spines";
export const SPINE_WIDTHS = [2, 1.5, 4, 2, 7, 3];
export function spineLayers(sourceId = "stress", tiers = currentTiers()) {
  const wider = tiers[0].strong ? 1 : 0;
  return [
    {
      id: SPINE_LAYER_ID,
      type: "line",
      source: sourceId,
      "source-layer": SPINE_TILE_LAYER,
      maxzoom: ZOOMED_OUT_WIDTHS[0][0],
      filter: stressFilters()[SPINE_LAYER_ID],
      layout: { "line-cap": "round", "line-join": "round" },
      paint: {
        "line-color": facilityColour(FACILITIES[0]),
        "line-width": ["interpolate", ["linear"], ["zoom"], ...SPINE_WIDTHS.map((v, i) => (i % 2 ? v + wider : v))],
        "line-opacity": 1,
      },
    },
  ];
}

/** A busy road's line or edge until SOLID_MIN_ZOOM: a quiet one slimmer, its color fainter and its edge lighter but still 3:1 (FAINT). */
function quietBusy(layer) {
  const edge = layer.id.startsWith("stress-casing-");
  if (!edge && !/^stress-\d$/.test(layer.id)) return layer;
  const scaled = (curve, scale, from) => curve.map((v, i) => (i >= from && (i - from) % 2 === 0 && (curve[i + 1] ?? 99) <= SOLID_MIN_ZOOM ? ["case", isQuiet, ["*", scale, v], v] : v));
  const width = edge ? "line-gap-width" : "line-width";
  return {
    ...layer,
    paint: { ...layer.paint, "line-opacity": scaled(layer.paint["line-opacity"], edge ? QUIET.busyEdge / FAINT.edgeOpacity : QUIET.busy, 2), [width]: scaled(layer.paint[width], QUIET.widthScale, 4) },
  };
}

/** The busy layers, then the calm ones, as the zoomed-out look has them: a calm way's, and every painted lane's dots, from FAR_MAX_ZOOM. */
function farLook(busy, calm, tiers) {
  if (tiers[0].strong) return [...busy, ...calm];
  const near = (layer) => ({ ...layer, minzoom: Math.max(FAR_MAX_ZOOM, layer.minzoom ?? 0) });
  return [...busy.map((layer) => (layer.id === "facility-lane-busy" ? near(layer) : quietBusy(layer))), ...calm.map(near)];
}

/** The tier a per-tier layer (`stress-<kind>-<tier>`) draws. */
const tierOfLayer = (layer) => Number(layer.id.match(/-(\d)$/)?.[1] ?? 0);

/** A group of per-tier layers bottom first for drawing: Avoid lowest, LTS 1 on top. */
export function calmestOnTop(layers) {
  return [...layers].sort((a, b) => tierOfLayer(b) - tierOfLayer(a));
}

/** The busy tiers' layers of a group (LTS 3 and above), or with `calm` the calm tiers' (LTS 1-2), calmest on top. */
function tierGroup(layers, calm = false) {
  return calmestOnTop(layers.filter((layer) => (tierOfLayer(layer) < BUSY_MIN_TIER) === calm));
}


export function stressLayers(sourceId = "stress", when = DEFAULT_WHEN, tiers = currentTiers()) {
  const filters = stressFilters(when);
  return tiers.map((tier) => ({
    id: `stress-${tier.tier}`,
    type: "line",
    source: sourceId,
    "source-layer": STRESS_TILE_LAYER,
    filter: filters[`stress-${tier.tier}`],
    layout: { "line-sort-key": drawPriority(when) },
    paint: { ...linePaint(byUnpaved(tier.unpavedColor, tier.color, tier.gravelColor), tier), ...(tier.dash ? { "line-dasharray": tier.dash } : {}) },
  }));
}

/**
 * The surface-unknown trails (OWNER-DECISIONS 376, A): LTS 1's line and edge, both dashed
 * (UNKNOWN_SURFACE_DASH) so the line does not read as a solid, paved path, with no rails and
 * no dark continuous edge: the edge is the dashes' own, so a gap shows the base map. The
 * edge's dash is the line's in its own width, which differs from the line's by zoom, so it
 * follows the zoom (`unknownEdgeDashByZoom`). A tier other than 1 is drawn as it is (an
 * override on a trail), by its own layers.
 */
/** The edge's dash by zoom, for the map: a step a whole zoom, whose width MapLibre measures a dash in. */
export function unknownEdgeDashByZoom(tier) {
  const steps = ZOOMED_OUT_WIDTHS.slice(0, 8).flatMap((row) => {
    const line = zoomedOutLine(tier, row);
    return [row[0], ["literal", UNKNOWN_SURFACE_DASH.map((d) => (d * line) / (line + 2 * edgeAt(tier, row)))]];
  });
  return ["step", ["zoom"], ...steps.slice(1)];
}

export function unknownSurfaceLayers(sourceId = "stress", when = DEFAULT_WHEN, tiers = currentTiers()) {
  const filters = stressFilters(when);
  const tier = tiers[0];
  return [
    {
      id: "stress-unknown-casing",
      type: "line",
      source: sourceId,
      "source-layer": STRESS_TILE_LAYER,
      filter: filters["stress-unknown-casing"],
      paint: { ...casingPaint(tier, when), "line-dasharray": unknownEdgeDashByZoom(tier) },
    },
    {
      id: "stress-unknown",
      type: "line",
      source: sourceId,
      "source-layer": STRESS_TILE_LAYER,
      filter: filters["stress-unknown"],
      paint: { ...linePaint(tier.color, tier), "line-dasharray": UNKNOWN_SURFACE_DASH },
    },
  ];
}

/**
 * The surface mark (OWNER-DECISIONS 279, 280): a road or trail the tiles say
 * is unpaved (their "unpaved", true or left out) is drawn with a dotted
 * centre line over its tier's line, in the tier's casing colour (which is
 * chosen to stand apart from the line), so a gravel trail does not read as a
 * smooth path. Shape, not colour: a dot pattern no tier or facility has. Not
 * drawn where the line is faint or hidden (z12-13 busy roads, alleys).
 * Its colour follows the line's: the brown's casing on a natural surface, the grey's on gravel (GRAVEL_PALETTES).
 */
export const UNPAVED_DASH = [1, 1.2];

/** The unpaved mark's width for a tier: a little under half the line, at least 1.5 px. */
export function unpavedWidth(tier) {
  return Math.max(1.5, tier.width * 0.4);
}

/**
 * The mark's width by zoom: three fifths of the thinned line, so it stays inside it, but never under
 * ZOOMED_OUT_MIN_PX (the mark is the cue that does not depend on color: accessibility review SF1 of
 * ZOOMED-TRAILS) nor over `unpavedWidth`.
 */
function unpavedWidthByZoom(tier) {
  return smoothWidth((row) => Math.min(unpavedWidth(tier) * closeness(row), Math.max(ZOOMED_OUT_MIN_PX, zoomedOutLine(tier, row) * 0.6)));
}

export function unpavedLayers(sourceId = "stress", when = DEFAULT_WHEN, tiers = currentTiers()) {
  const filters = stressFilters(when);
  return tiers.map((tier) => ({
    id: `stress-unpaved-${tier.tier}`,
    type: "line",
    source: sourceId,
    "source-layer": STRESS_TILE_LAYER,
    filter: filters[`stress-unpaved-${tier.tier}`],
    paint: {
      // The dots in the unpaved casing, which stands apart from the brown line (OWNER-DECISIONS 302); on gravel the grey's.
      "line-color": byUnpaved(tier.unpavedCasing, tier.gravelCasing, tier.gravelCasing),
      "line-width": unpavedWidthByZoom(tier),
      "line-opacity": byZoom(1, 0, tier.tier >= BUSY_MIN_TIER),
      "line-dasharray": UNPAVED_DASH,
    },
  }));
}

/**
 * A tier's casing paint: the band under the line at full strength; where the
 * line is faint, a thin dark ring around it (FAINT) as the second cue.
 */
function casingPaint(tier, when) {
  const busy = tier.tier >= BUSY_MIN_TIER;
  const edge = faintEdgeColour(tier);
  const full = byUnpaved(tier.unpavedCasing, tier.casing, tier.gravelCasing);
  return {
    "line-color": byZoom(full, edge, busy, full),
    // A busy road's is a ring at every zoom, half a pixel under its line, so one width grows into the next: the map
    // blends a street's widths from one whole zoom to the next, and a band under the line was a blot halfway to a ring.
    "line-width": widthByZoom(
      (row) => {
        if (busy) return edgeAt(tier, row) + closeness(row) / 2;
        const width = (path) => zoomedOutLine(tier, row) + 2 * edgeAt(tier, row, path);
        return tier.strong ? width() : ["case", hasPathRails(when), width(true), width()];
      },
      FAINT.edgePx,
      busy,
      tier.strong ? null : deadEndLine(tier) + 2 * DEAD_END.edgePx,
    ),
    "line-gap-width": widthByZoom((row) => (busy ? (tier.width - 1) * closeness(row) : 0), tier.width * FAINT.widthScale, busy),
    "line-opacity": byZoom(1, FAINT.edgeOpacity, busy),
  };
}

/** The casing under each tier's line, drawn first so the tier sits on it. */
export function stressCasingLayers(sourceId = "stress", when = DEFAULT_WHEN, tiers = currentTiers()) {
  const filters = stressFilters(when);
  return tiers.map((tier) => ({
    id: `stress-casing-${tier.tier}`,
    type: "line",
    source: sourceId,
    "source-layer": STRESS_TILE_LAYER,
    filter: filters[`stress-casing-${tier.tier}`],
    layout: { "line-sort-key": drawPriority(when) },
    paint: casingPaint(tier, when),
  }));
}

/**
 * The two-tone default's outer ring (OWNER-DECISIONS 371, on the final preview: the
 * "thin near-black outer ring" proposed for 351's 3:1 break). Two-tone LTS 3 (yellow on
 * orange) and LTS 4 (orange on red) are not 3:1 from the light base map, line or edge;
 * a near-black ring a pixel wide outside the edge is (13:1 and more from every surface,
 * and 3:1 or more from the orange and red edges it rings), and keeps both of the owner's
 * colours. Drawn on the map (`ringLayers`, under everything else of the overlay, so a
 * facility rail still shows over it), round the route's sections (`route-ring`) and in
 * the legend's swatches. Paved roads only: an unpaved one is the brown or the gravel grey ramp, each 3:1
 * on its own casing. Not drawn where the line is faint (z12-13), which keeps its own edge.
 * A tier with no `ring` has its ring layer drawn transparent, so a palette flip needs no
 * new layer.
 *
 * `legendRing`: the same idea for the legend alone, where Avoid's red on its near-black
 * edge is 2.76:1 on the dark theme's soft panel (351's last 3:1 break): a mid-grey ring
 * round the Avoid swatch (5.7:1 from that panel, 7.4:1 from the edge). The map is light,
 * and Avoid's edge is already 3:1 there, so the map has no such ring.
 */
export const RING_COLOUR = "#1c1917";
export const LEGEND_RING_COLOUR = "#9aa0a6";

/** A ring's width: a pixel each side of the casing. */
export function ringWidth(tier) {
  return casingWidth(tier) + 2;
}

/** Whether a tier has a ring in some palette: only those get a ring layer. */
export function hasRingLayer(tier) {
  return Object.values(PALETTES).some((p) => p[tier].ring);
}

export function ringLayers(sourceId = "stress", when = DEFAULT_WHEN, tiers = currentTiers()) {
  const filters = stressFilters(when);
  return tiers
    .filter((tier) => hasRingLayer(tier.tier))
    .map((tier) => ({
      id: `stress-ring-${tier.tier}`,
      type: "line",
      source: sourceId,
      "source-layer": STRESS_TILE_LAYER,
      filter: filters[`stress-ring-${tier.tier}`],
      paint: {
        "line-color": tier.ring ?? "rgba(0, 0, 0, 0)",
        "line-width": closeIn(ringWidth(tier)),
        "line-opacity": byZoom(1, 0, tier.tier >= BUSY_MIN_TIER),
      },
    }));
}

/**
 * HALF STEPS (OWNER-DECISIONS 441i-441v, 458, 458a, 458b, 460.1). The tiles carry a half step as its
 * lower `tier` plus `half: true` (core/stress_tiles.py), so below HALF_STEP_MIN_ZOOM a half step draws
 * exactly as its lower level (460.1: "The level below makes more sense"; 1.5 looks like LTS 1). From
 * HALF_STEP_MIN_ZOOM, in a palette with half-step colours (HALF_PALETTES, 2026-10-30/31: the default and
 * the warm one), a paved half step is drawn in its own line colour and casing over its lower level's width
 * and pattern; an unpaved one keeps its level's brown or grey. In the colour-blind-friendly palette
 * (HALF_DASHED) it keeps the lower level's whole look - base colour, casing, width and its own
 * pattern (441v) - and over it goes a dash in the NEXT level's base colour (441u: "Basically the dash
 * would be the next one up's base color"), Option A of the mock-up (458), sparse blocks:
 *
 * - 1.5, 2.5, 3.5: HALF_STEP_DASH [1.5, 4.5] at the lower level's full line width, in the base colour of
 *   LTS 2, 3 or 4 (1.5's is LTS 2's green #57a06c on the default palette and blue on the colour-blind
 *   one, 458a);
 * - 4.5: Avoid's dash-dot [5, 1, 0.5, 1] at LTS 4's width in Avoid's base colour (441s). It is never
 *   drawn as Avoid (441k).
 *
 * One dash is too close to its line (458b, "yes add them"): the colour-blind palette's 4.5 (Avoid's
 * blue-black on LTS 4's dark red, about 1.6:1; the default palette's 3.5 had one too, before its half
 * steps had colours of their own). It gets a thin outline on the dash only (HALF_OUTLINES):
 * a pixel each side, drawn under the dash with the same pattern scaled to its own width, in a colour at
 * least 3:1 from both the dash and the line (HALF_OUTLINE_MIN_CONTRAST; halfSteps.test.ts and the
 * browser a11y suite hold it). Every other half step's outline layer is drawn transparent, so a palette
 * flip needs no new layer. Colour is not the only cue: the dash's shape is one no whole level uses, and
 * the road panel says the exact step in words (441k).
 *
 * Not drawn where the line itself is faint or hidden (a busy road beside a separate bikeway, an alley):
 * the dash follows the line's own `byZoom` opacity, at nothing where the line is faint.
 */
export const HALF_STEP_MIN_ZOOM = 15;
export const HALF_STEP_DASH = [1.5, 4.5];
/** 4.5's dash: Avoid's own dash-dot (441s), never Avoid's look (441k). */
export const HALF_STEP_TOP_DASH = [5, 1, 0.5, 1];
export const HALF_OUTLINE_PX = 1;
export const HALF_OUTLINE_MIN_CONTRAST = 3;
const isHalfStep = ["==", ["get", "half"], true];

/**
 * The half step above `tier` (1-4). In a palette with half-step colours (HALF_PALETTES) it is `solid`: its
 * own line colour over the lower level's pattern and width, its own casing (`outline`, the lower level's
 * casing width) and ring. Else (HALF_DASHED) its dash colour (the next level's), pattern and width, and
 * its outline (or null).
 */
export function halfStep(tier, tiers = currentTiers()) {
  const lower = tiers.find((t) => t.tier === tier);
  const upper = tiers.find((t) => t.tier === tier + 1);
  if (!lower || !upper || tier >= 5) return null;
  if (lower.half) {
    return {
      tier,
      step: tier + 0.5,
      solid: true,
      color: lower.half.color,
      // What its dash's gaps show: the lower level's gap line where it has one (2.5), else its own edge.
      gap: hasGapLayer(tier) ? lower.gap : lower.half.casing,
      line: lower.color,
      width: lower.width,
      dash: lower.dash ?? SOLID_DASH,
      outline: lower.half.casing,
      outlineWidth: casingWidth(lower),
      ring: lower.half.ring,
    };
  }
  const dash = tier === 4 ? HALF_STEP_TOP_DASH : HALF_STEP_DASH;
  return {
    tier,
    step: tier + 0.5,
    solid: false,
    color: upper.color,
    line: lower.color,
    width: lower.width,
    dash,
    outline: lower.halfOutline ?? null,
    outlineWidth: lower.width + 2 * HALF_OUTLINE_PX,
    ring: null,
  };
}

/** A solid line as a dash array: the half-step layers carry one either way, so a palette flip needs no new layer. */
export const SOLID_DASH = [1, 0];

/** A dash pattern in a wider line's units, so its blocks fall where the narrower line's do. */
export function scaledDash(dash, width, wider) {
  return dash.map((part) => Math.round(((part * width) / wider) * 1000) / 1000);
}

/**
 * A half step's own ring (HALF_PALETTES: 3.5's and 4.5's in the default), a pixel each side of its edge, from
 * HALF_STEP_MIN_ZOOM; transparent where it has none, and on an unpaved way. Its own layer, as the level below
 * may have no ring (LTS 4 under 4.5), and drawn with the rings, under the facility rails, so a 3.5 road still
 * shows its painted lane (461a; stressOverlayLayers).
 */
export function halfRingLayers(sourceId = "stress", when = DEFAULT_WHEN, tiers = currentTiers()) {
  const filters = stressFilters(when);
  return tiers
    .filter((t) => t.tier < 5)
    .map((tier) => {
      const half = halfStep(tier.tier, tiers);
      const ring = half.ring ? ["case", ["==", ["get", "unpaved"], true], "rgba(0, 0, 0, 0)", half.ring] : "rgba(0, 0, 0, 0)";
      return {
        id: `stress-half-ring-${tier.tier}`,
        type: "line",
        source: sourceId,
        "source-layer": STRESS_TILE_LAYER,
        minzoom: HALF_STEP_MIN_ZOOM,
        filter: filters[`stress-half-ring-${tier.tier}`],
        paint: {
          "line-color": ring,
          "line-width": closeIn(half.outlineWidth + 2),
          "line-opacity": byZoom(1, 0, tier.tier >= BUSY_MIN_TIER),
        },
      };
    });
}

export function halfStepLayers(sourceId = "stress", when = DEFAULT_WHEN, tiers = currentTiers()) {
  const filters = stressFilters(when);
  const layers = [];
  for (const tier of tiers.filter((t) => t.tier < 5)) {
    const half = halfStep(tier.tier, tiers);
    const busy = tier.tier >= BUSY_MIN_TIER;
    const outlineWidth = half.outlineWidth;
    const opacity = busy ? byZoom(1, 0, true) : calmOpacity(tier, 0, 0);
    // 2.5's edge leaves its middle open, so LTS 2's gap line shows between its dashes, not near-black beads (2026-12-24).
    const open = half.solid && hasGapLayer(tier.tier);
    // A half step in its own colours is paved only: an unpaved one keeps its level's brown or grey and dots.
    const paved = (colour) => (half.solid ? ["case", ["==", ["get", "unpaved"], true], "rgba(0, 0, 0, 0)", colour] : colour);
    layers.push({
      id: `stress-half-outline-${tier.tier}`,
      type: "line",
      source: sourceId,
      "source-layer": STRESS_TILE_LAYER,
      minzoom: HALF_STEP_MIN_ZOOM,
      filter: filters[`stress-half-outline-${tier.tier}`],
      paint: {
        "line-color": half.outline ? paved(half.outline) : "rgba(0, 0, 0, 0)",
        "line-width": closeIn(open ? (outlineWidth - half.width) / 2 : outlineWidth),
        "line-gap-width": closeIn(open ? half.width : 0),
        "line-opacity": opacity,
        "line-dasharray": half.solid ? SOLID_DASH : scaledDash(half.dash, half.width, outlineWidth),
      },
    });
    layers.push({
      id: `stress-half-${tier.tier}`,
      type: "line",
      source: sourceId,
      "source-layer": STRESS_TILE_LAYER,
      minzoom: HALF_STEP_MIN_ZOOM,
      filter: filters[`stress-half-${tier.tier}`],
      paint: {
        "line-color": paved(half.color),
        "line-width": closeIn(half.width),
        "line-opacity": opacity,
        "line-dasharray": half.dash,
      },
    });
  }
  return layers;
}

/** How much wider a casing is than its tier's line: a pixel on each side. */
export const CASING_EXTRA_PX = 2;

/** A tier's casing width: its line and the casing's extra (wider with the accessibility switch on). */
export function casingWidth(tier) {
  return tier.width + (tier.casingExtra ?? CASING_EXTRA_PX);
}

/**
 * Bike facilities (owner request of 2026-09-27: off-road paths, then protected
 * lanes, well above painted lanes, above ordinary streets; sharrows count as
 * nothing). The tiles carry a "facility" of path, protected, lane or none once
 * the segment table has it (core/stress_tiles.py), and nothing before.
 *
 * Each is drawn as a pair of rails either side of the stress line - a wider
 * line under the tier's casing - so the tier's own colour and dash stay
 * readable on the same street and the route's blue is not reused. A path's
 * rails are left off an unpaved trail (stressFilters; OWNER-DECISIONS 290),
 * and are 2.5 px, not the protected lane's 4: a trail network drawn with two
 * 4 px dark rails a line read as "double-outlined", heavier than the streets
 * around it, and the solid line, not its weight, is what says "path". The owner,
 * on three violets that were hard to tell apart (OWNER-DECISIONS 276), and
 * that "paint isn't protection and lots of maps overemphasize it" (277): shape
 * comes first and colour second. A path's rails are solid; a
 * protected lane's are bold and broken into blocks like a row of curbs;
 * a painted lane's are the thinnest line on the map, a sparse dotted rail in
 * the palest colour that is still 3:1 from the base map, and drawn under the
 * other two. The colours are spread in hue and lightness as well (dark
 * indigo, dark teal, light violet), clear of every stress colour and the
 * route's blue (stressContrast.test.ts holds the separation). "none"
 * (sharrows included) draws nothing. FACILITIES is in the legend's order
 * (the real infrastructure first, painted last); FACILITY_DRAW_ORDER is the
 * map's, bottom first.
 */
export const FACILITIES = [
  // Its `darkColor` (2026-12-24): the deep violet was 1.1:1 on the dark map. A pale violet, 5.7:1 or more there and 8.8
  // CIEDE2000 or more from the route's blue, the protected and painted rails, Avoid and LTS 1 under every vision; #a78bfa is the route's blue to a deuteranope (0.3).
  { facility: "path", short: "Path", label: "Off-road", color: "#4c1d95", darkColor: "#e6bdff", rail: 2.5, dash: null },
  // A beta tester, 2026-12-15: the violet-magenta rail (#a21caf, [0.3, 0.3]) read like Avoid's magenta and its fine
  // dash as a fuzz. A dark teal (16.4 CIEDE2000 from Avoid under every vision; 5.5 before) in longer curb blocks,
  // the route's own lane marks' [1.2, 0.8]; drawn 60%, so a path's solid rail still has the more ink.
  // `darkColor`: on the dark map the dark teal all but vanished (about 2:1 on its earth), so the rails there are a light
  // cyan-teal, 6:1 on it and 14 CIEDE2000 or more from LTS 1 and Avoid under every vision but tritanopia's 1.5 (5.8).
  { facility: "protected", short: "Protected", label: "Separated from traffic", color: "#115e59", darkColor: "#22b8cf", rail: 4, dash: [1.2, 0.8] },
    // `strongRail`: the painted rail with the accessibility switch on (a pixel
  // of 0.9 px dots fades to far under its colour's 3.26:1 once antialiased;
  // SF6 of the salience review). Still the thinnest rail; the default is the
  // weakest of all.
  { facility: "lane", short: "Painted", label: "No separation", color: "#9370f0", rail: 1, strongRail: 1.5, dash: [0.14, 0.4] },
];

/**
 * A rail's dashes zoomed out (z10-11), in line widths. The dashes are measured in the rails' whole width, which
 * is thinned there (ZOOMED_OUT_WIDTHS), so the protected lane's short posts shrank to about a pixel and the rail
 * read as a fuzz along the line (the owner, 2026-10-23: "protected bike lanes tend to get a strange 'feathered
 * look'"). Zoomed out its posts are longer, so they still read as posts; the painted lane's dots keep their own.
 */
export const ZOOMED_OUT_FACILITY_DASH = { protected: [2, 1] };

/** A facility rail's `line-dasharray`: ZOOMED_OUT_FACILITY_DASH at z10-11, its own dashes from z12. */
export function facilityDashByZoom(facility) {
  const out = ZOOMED_OUT_FACILITY_DASH[facility.facility];
  if (!out) return facility.dash;
  return ["step", ["zoom"], ["literal", out], FULL_WIDTH_MIN_ZOOM, ["literal", facility.dash]];
}

/** A rail's colour on the map in use: its `darkColor` on the dark map where it has one, else its colour. */
export function facilityColour(facility) {
  return darkMapOn() && facility.darkColor ? facility.darkColor : facility.color;
}

/** The rails' drawing order, bottom first: painted under protected under path. */
export const FACILITY_DRAW_ORDER = ["lane", "protected", "path"];

/**
 * Painted lanes (the tiles' facility "lane") on roads of this stress tier or
 * above - LTS 4 and Avoid - are not drawn, on the map or counted in the route
 * panel, unless the rider turns "Show bike lanes on high-stress roads" on
 * (OWNER-DECISIONS 275, the owner's words: "Kenilworth avenue is hillarious at
 * having a bike lane on it.").
 * Protected lanes and paths are drawn at every tier, and the stress ratings
 * and the data are untouched.
 */
export const HIGH_STRESS_LANE_MIN_TIER = 4;

/** Where the switch is remembered, per browser: "on" or "off". */
export const HIGH_STRESS_LANES_STORAGE_KEY = "routemaker.highStressLanes";

/** What this browser remembers of the lane switch: true, false, or null (nothing, a value this page did not write, or storage throws). */
export function storedHighStressLanes(storage = browserStorage()) {
  try {
    const value = storage?.getItem(HIGH_STRESS_LANES_STORAGE_KEY);
    return value === "on" ? true : value === "off" ? false : null;
  } catch {
    return null;
  }
}

/** Remember the lane switch for this browser; false when storage refused. */
export function rememberHighStressLanes(on, storage = browserStorage()) {
  try {
    if (!storage) return false;
    storage.setItem(HIGH_STRESS_LANES_STORAGE_KEY, on ? "on" : "off");
    return true;
  } catch {
    return false;
  }
}

/**
 * THE MAP KEY AS A FILTER (beta feedback, 2026-12-15: "could you add a toggle (or slider) for the LTS levels? ... I
 * want to toggle to see all the protected routes as a map trace without seeing anything else highlighted"). Since the
 * owner's "Instead of hidden, reduce the alpha so the rest pop out" (2026-12-15), a row turned off is FADED, not
 * removed: its features draw at FADED_OPACITY of their own opacity, so the rows left on stand out and the faded roads
 * stay as context. Since v0.42.1 (the owner, 2026-12-16: "clicking on the 2.5 doesn't seem to work ... LTS, road
 * surface, bike infrastructure, etc. should all be separate filters, with a clear reset/show all button") the keys are
 * four groups, each its own filter with its own Show all (FILTER_KEYS):
 * - `levels`: Plan's Traffic stress rows, each level and each half step (1.5 to 4.5) on its own. A level fades its
 *   whole-level features, a half step only the features rated that half step (as the half layers draw them). Go's key
 *   has whole levels only, and fades a level and its half step together.
 * - `surfaces`: Paved, Gravel, Dirt (isNatural) and Surface unknown (surfaceUnknown).
 * - `facilities`: Paths, Protected, Painted and None (a way with no bike facility): a facility's rails and the stress
 *   lines of the ways that carry it (facilityAt), so "only Protected" is the tester's protected routes alone.
 * - `mtb`: the mountain-bike trails' difficulties (the owner, 2026-12-15: "Do this for MTB trails"; MTB_UNRATED_KEY for
 *   the unrated ones), in every layer that draws them: line, white edge, sign, name, the zoomed-out line and, in
 *   Mountain Bike, the routable lines.
 * A road or trail is faded if any group fades it, in every layer that draws it (its line, casing, gap, ring, half step,
 * surface marks and rails). Done with paint opacity (fadeOverlayLayer), never with the filters, which stay as they were.
 * Shared by Go and Plan and kept for this visit only, never stored, so a reload never leaves roads or trails faded
 * unseen; each ride starts with everything at full strength (RideMode.tsx). The route's own line is never faded. While
 * nothing is faded every layer is exactly as before.
 */
/** The mountain-bike key's unrated trails (no `mtb_level`) in `mtb`, beside the levels 1 to 4. */
export const MTB_UNRATED_KEY = 0;

/** Each group's rows, in the keys' order. */
export const FILTER_KEYS = Object.freeze({
  levels: [1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5],
  surfaces: ["paved", "gravel", "dirt", "unknown"],
  facilities: ["path", "protected", "lane", "none"],
  mtb: [MTB_UNRATED_KEY, 1, 2, 3, 4],
});
const NOTHING_FADED = Object.freeze({ levels: [], surfaces: [], facilities: [], mtb: [] });
/** @type {{ levels: readonly number[], surfaces: readonly string[], facilities: readonly string[], mtb: readonly number[] }} */
let levelFilter = NOTHING_FADED;
/** @type {Set<() => void>} */
const levelFilterListeners = new Set();
/** The ride time the map shows (lib/mapGlue.ts setStressWhen): a road closed to cars then is a path, with no half step. */
let fadeWhen = DEFAULT_WHEN;

/**
 * A faded row's features, as a share of their own opacity: our default (unmeasured, 2026-12-15), low enough that the
 * rows left on pop out and high enough that the faded roads still read as the streets around them.
 */
export const FADED_OPACITY = 0.2;

/** What is faded on the map now, by group (FILTER_KEYS); the same object until one changes. */
export function mapLevelFilter() {
  return levelFilter;
}

/** Whether a group (FILTER_KEYS) has a row faded: its Show all shows while it has. */
export const anyFaded = (group, state = levelFilter) => state[group].length > 0;

const same = (a, b) => a.join() === b.join();
const notify = () => {
  for (const listener of [...levelFilterListeners]) listener();
};

function setLevelFilter(changes) {
  const next = { ...levelFilter, ...changes };
  if (Object.keys(FILTER_KEYS).every((g) => same(next[g], levelFilter[g]))) return;
  // Each group in its keys' order.
  for (const g of Object.keys(FILTER_KEYS)) next[g] = Object.freeze(FILTER_KEYS[g].filter((k) => next[g].includes(k)));
  levelFilter = Object.values(next).some((l) => l.length) ? Object.freeze(next) : NOTHING_FADED;
  notify();
}

/** Show a group's row (or rows: Go's level and its half step) at full strength on the map, or fade it. */
export function setShown(group, keys, shown) {
  const these = [].concat(keys);
  const rest = levelFilter[group].filter((k) => !these.includes(k));
  setLevelFilter({ [group]: shown ? rest : [...rest, ...these] });
}

export const setLevelShown = (level, shown) => setShown("levels", level, shown);
export const setFacilityShown = (facility, shown) => setShown("facilities", facility, shown);
export const setMtbLevelShown = (level, shown) => setShown("mtb", level, shown);

/**
 * "Show only this" (the owner, 2026-12-15: "a control click or something to 'only select this'"; Ctrl- or Cmd-click,
 * a hold on touch, Shift+Enter): only that row of its group at full strength, the group's others faded, the other
 * groups left as they are. Again on the row that is already the only one shown, the group shows whole again.
 */
export function showOnly(group, keys) {
  const these = [].concat(keys);
  const others = FILTER_KEYS[group].filter((k) => !these.includes(k));
  setLevelFilter({ [group]: same(levelFilter[group], others) ? [] : others });
}

/** A group's Show all: its rows at full strength again, the other groups left as they are. */
export const showAllIn = (group) => setLevelFilter({ [group]: [] });

/** Everything at full strength again (as each ride starts, RideMode.tsx). */
export const showAllOnMap = () => setLevelFilter(NOTHING_FADED);

/** The map's ride time for the fade (lib/mapGlue.ts setStressWhen); the map's opacities are set again if it matters. */
export function setFadeRideTime(when) {
  if (when === fadeWhen) return;
  fadeWhen = when;
  if (levelFilter.levels.length || levelFilter.facilities.length) notify();
}

/** Call `listener()` whenever a row is faded or shown again; returns the way to stop. */
export function subscribeMapLevelFilter(listener) {
  levelFilterListeners.add(listener);
  return () => {
    levelFilterListeners.delete(listener);
  };
}

const isZoom = (e) => Array.isArray(e) && e.length === 1 && e[0] === "zoom";
/** A zoom curve: MapLibre allows ["zoom"] only as the input of the outermost step or interpolate. */
const isZoomCurve = (v) => Array.isArray(v) && ((v[0] === "step" && isZoom(v[1])) || (String(v[0]).startsWith("interpolate") && isZoom(v[2])));
const scaledOpacity = (value) => (typeof value === "number" ? Math.round(value * FADED_OPACITY * 1000) / 1000 : ["*", FADED_OPACITY, value]);

/**
 * An opacity with the faded features at FADED_OPACITY of it: `faded` true for the whole layer, or a filter expression
 * for the features it fades (the others keep `value`). A zoom curve keeps its zoom outermost, each stop's output
 * faded in it. `value` undefined is the default 1. Unchanged while `faded` is null.
 */
export function fadedOpacity(value, faded) {
  if (!faded) return value;
  const one = (out) => (faded === true ? scaledOpacity(out) : ["case", faded, scaledOpacity(out), out]);
  const base = value ?? 1;
  if (!isZoomCurve(base)) return one(base);
  // step: [step, zoom, out, z, out, ...]; interpolate: [interpolate, how, zoom, z, out, z, out, ...].
  const head = base[0] === "step" ? [base[0], base[1], one(base[2])] : base.slice(0, 3);
  const stops = base.slice(head.length).map((v, i) => (i % 2 === 1 ? one(v) : v));
  return [...head, ...stops];
}

/**
 * Every layer that draws a road or trail of the stress map: a tier's, a half step's, the surface-unknown lines and the rails.
 * Not the national routes' (SPINE_LAYER_ID): their tiles carry no level, surface or facility to fade by.
 */
const ROAD_LAYER = /^(?!facility-spines$)(?:stress-(?:(?:casing|gap|ring|unpaved|half-ring|half-outline|half)-)?\d|stress-unknown(?:-casing)?|stress-(?:casing-)?far|facility-[a-z]+(?:-busy|-far)?)$/;
const MTB_LEVEL_LAYER = /^mtb-level-(?:casing-)?(\d)$/;

/** Whether a feature's value is one of `keys` (a filter expression); null for none. */
const oneOf = (value, keys) => (keys.length ? ["match", value, keys, true, false] : null);
/** A feature's surface row: Surface unknown, Dirt, Gravel, else Paved. */
const SURFACE_OF = ["case", surfaceUnknown, "unknown", isNatural, "dirt", ["==", ["get", "unpaved"], true], "gravel", "paved"];

/**
 * What the level, surface and bike facility rows fade of a layer of the stress map's roads and trails: true, an
 * expression, or null. A tier's layer (`tier`, its `half` step's or its own) only reads the rows it can draw; `also`
 * is what else fades in it. A `whole` layer (the surface-unknown lines, which the half layers leave out) draws its
 * half steps as its level, so only that level's row fades it.
 */
function roadFade(state, when, tier, half, also, whole) {
  const carFree = carFreeNow(when);
  // A level row's key, doubled to whole numbers for `match`: the tier a feature draws at, and one more for its half step
  // (never on a road closed to cars now, which draws as a path at 1, as the half layers' own filters say).
  const level = ["+", ["case", carFree, 2, ["*", 2, ["to-number", ["get", "tier"], 0]]], ["case", ["all", isHalfStep, ["!", carFree]], 1, 0]];
  const { facilities } = state;
  const facility = ["case", carFree, "path", ["coalesce", ["get", "facility"], "none"]];
  // None: every way without one of the drawn facilities.
  const shownFacilities = FILTER_KEYS.facilities.filter((f) => f !== "none" && !facilities.includes(f));
  const drawn = whole ? [tier] : tier ? FILTER_KEYS.levels.filter((l) => (half ? l === tier + 0.5 : Math.floor(l) === tier)) : FILTER_KEYS.levels;
  const levels = state.levels.filter((l) => drawn.includes(l));
  const parts = [
    levels.length === drawn.length || oneOf(level, levels.map((l) => l * 2)),
    state.surfaces.length === FILTER_KEYS.surfaces.length || oneOf(SURFACE_OF, [...state.surfaces]),
    facilities.includes("none") ? !shownFacilities.length || ["!", oneOf(facility, shownFacilities)] : oneOf(facility, [...facilities]),
    also,
  ].filter(Boolean);
  if (parts.includes(true)) return true;
  return parts.length > 1 ? ["any", ...parts] : parts[0] ?? null;
}

/**
 * What the keys fade in an overlay layer: true (all of it), a filter expression (those of its features), null
 * (nothing now), or undefined for a layer the key never fades (the Mass Ride's). The major trails' names (their tiles
 * carry no level or facility, core/stress_tiles.py TRAIL_NAME_LAYER) fade with LTS 1 or the paths, which draw them.
 */
function fadedIn(id, state = levelFilter, routable = routableMtb ?? MTB_TRAILS_ROUTABLE, when = fadeWhen) {
  const mtbFaded = state.mtb.length > 0 ? ["all", isMtbTrail, ["match", ["coalesce", ["get", "mtb_level"], MTB_UNRATED_KEY], [...state.mtb], true, false]] : null;
  if (ROAD_LAYER.test(id)) {
    // In Mountain Bike (`routable`) the routable layers draw the trails up to the rider's level too.
    const unknown = id.startsWith("stress-unknown");
    const tier = Number(/^stress-(?:[a-z-]+-)?(\d)$/.exec(id)?.[1] ?? +unknown);
    return roadFade(state, when, tier, id.includes("half"), typeof routable === "number" || routable === true ? mtbFaded : null, unknown);
  }
  const mtbLevel = MTB_LEVEL_LAYER.exec(id)?.[1];
  if (mtbLevel) return state.mtb.includes(Number(mtbLevel)) || null;
  if (id === MTB_TRAIL_LAYER_ID || id === MTB_TRAIL_CASING_LAYER_ID) return state.mtb.includes(MTB_UNRATED_KEY) || null;
  if (id === MTB_SIGN_LAYER_ID || id === MTB_OVERVIEW_LAYER_ID || id === MTB_LABEL_LAYER_ID) return mtbFaded;
  // A trail area's badge stands for its trails: faded when every difficulty it has is (lib/mtbAreas.ts `has_` properties).
  if (id === MTB_AREA_LAYER_ID) return state.mtb.length > 0 ? ["all", ...FILTER_KEYS.mtb.filter((k) => !state.mtb.includes(k)).map((k) => ["!", ["get", `has_${k}`]])] : null;
  if (id === TRAIL_LABEL_LAYER_ID) return state.levels.includes(1) || state.facilities.includes("path") || null;
  return undefined;
}

/** The opacity property the key fades in a layer: a line's, a sign's icon, or a name's text. */
export const opacityProperty = (layer) => (layer.type !== "symbol" ? "line-opacity" : layer.layout?.["icon-image"] ? "icon-opacity" : "text-opacity");
/** Every opacity property the key fades in a layer: as opacityProperty, and a badge's text with its icon. */
export const opacityProperties = (layer) => (layer.type === "symbol" && layer.layout?.["icon-image"] && layer.layout?.["text-field"] ? ["icon-opacity", "text-opacity"] : [opacityProperty(layer)]);

/** An overlay layer with what the key faded in it at FADED_OPACITY (paint opacity only); the same layer while nothing is. */
export function fadeOverlayLayer(layer, state = levelFilter) {
  const faded = fadedIn(layer.id, state);
  if (!faded) return layer;
  const paint = { ...layer.paint };
  for (const name of opacityProperties(layer)) paint[name] = fadedOpacity(layer.paint?.[name], faded);
  return { ...layer, paint };
}

/**
 * Each fadeable overlay layer's opacity now, as [id, property, value] (value undefined: MapLibre's default), for
 * lib/mapGlue.ts setStressWhen to set in place when a row is faded or shown again.
 */
export function overlayOpacities(when = DEFAULT_WHEN) {
  return stressOverlayLayers("stress", when)
    .filter((layer) => fadedIn(layer.id) !== undefined)
    .flatMap((layer) => opacityProperties(layer).map((name) => [layer.id, name, layer.paint?.[name]]));
}

/** Off unless the rider turned it on: the default hides painted lanes on LTS 4 and Avoid. */
let highStressLanes = storedHighStressLanes() === true;
/** @type {Set<(on: boolean) => void>} */
const laneListeners = new Set();

/** Whether painted lanes on LTS 4 and Avoid roads are shown. */
export function highStressLanesOn() {
  return highStressLanes;
}

/** Turn the lane switch on or off now and tell the subscribers; kept for this browser unless `remember` is false. */
export function setHighStressLanes(on, { remember = true, storage } = {}) {
  const next = on === true;
  if (remember) rememberHighStressLanes(next, storage);
  if (next === highStressLanes) return;
  highStressLanes = next;
  for (const listener of [...laneListeners]) listener(next);
}

/** Call `listener(on)` whenever the lane switch changes; returns the way to stop. */
export function subscribeHighStressLanes(listener) {
  laneListeners.add(listener);
  return () => {
    laneListeners.delete(listener);
  };
}

/**
 * The "Mountain-bike trails" map layer (OWNER-DECISIONS 454): one of the optional layers every
 * ride type has, signed in or out, off until the rider turns it on. It shows or hides the
 * not-for-routes line (`mtb-trail`, 452a), its signs and names, and the zoomed-out badges where trails are
 * (`mtb-trail-areas`, 2026-12-20), and nothing else: the routable layers never draw these
 * trails either way, and routing is unchanged. Kept per browser like the lane switch: "on" or "off".
 */
export const MTB_TRAILS_STORAGE_KEY = "routemaker.mtbTrails";

/** What this browser remembers of the layer: true, false, or null (nothing, a value this page did not write, or storage throws). */
export function storedMtbTrails(storage = browserStorage()) {
  try {
    const value = storage?.getItem(MTB_TRAILS_STORAGE_KEY);
    return value === "on" ? true : value === "off" ? false : null;
  } catch {
    return null;
  }
}

/** Remember the layer for this browser; false when storage refused. */
export function rememberMtbTrails(on, storage = browserStorage()) {
  try {
    if (!storage) return false;
    storage.setItem(MTB_TRAILS_STORAGE_KEY, on ? "on" : "off");
    return true;
  } catch {
    return false;
  }
}

/** Off until the rider turns it on (454). */
let mtbTrails = storedMtbTrails() === true;
/** @type {Set<(on: boolean) => void>} */
const mtbListeners = new Set();

/** Whether the mountain-bike trail layer is on. */
export function mtbTrailsOn() {
  return mtbTrails;
}

/** Turn the layer on or off now and tell the subscribers; kept for this browser unless `remember` is false. */
export function setMtbTrails(on, { remember = true, storage } = {}) {
  const next = on === true;
  if (remember) rememberMtbTrails(next, storage);
  if (next === mtbTrails) return;
  mtbTrails = next;
  for (const listener of [...mtbListeners]) listener(next);
}

/** Call `listener(on)` whenever the layer is turned on or off; returns the way to stop. */
export function subscribeMtbTrails(listener) {
  mtbListeners.add(listener);
  return () => {
    mtbListeners.delete(listener);
  };
}

/** How far a facility's rail shows beyond each side of the casing: its `strongRail` with the accessibility switch on, where it has one. */
export function railWidth(facility, strong = false) {
  return strong && facility.strongRail ? facility.strongRail : facility.rail;
}

/** A facility's rails: wide enough to show its rail (railWidth) beyond each side of the casing. */
export function facilityWidth(facility, tierWidth, casingExtra = CASING_EXTRA_PX, strong = false) {
  return tierWidth + casingExtra + 2 * railWidth(facility, strong);
}

/**
 * A facility's rail width, by the tier its feature draws at in `when`, in the
 * tiers' widths and casings in use (the accessibility switch makes both
 * stronger, and the rails sit outside the casing). A tier the style has no
 * entry for (one added later) is drawn at LTS 1's width.
 */
export function facilityWidthAt(facility, when = DEFAULT_WHEN, tiers = currentTiers()) {
  const path = facility.facility === "path";
  const width = (tier, row) => zoomedOutLine(tier, row) + 2 * (edgeAt(tier, row, path) + railAt(facility, tier, row));
  return smoothWidth((row) => ["match", tierAt(when), ...tiers.flatMap((tier) => [tier.tier, width(tier, row)]), width(tiers[0], row)]);
}

/**
 * The length of a legend swatch's line, in pixels: long enough to show at least
 * one whole dash cycle of every tier and rail, plain and strong (the a11y review's
 * SF5: at 40 px the strong LTS 4 [8, 1] x 5.5 px = 49.5 px and Avoid's
 * [5, 1, 0.5, 1] x 7 px = 52.5 px each drew as a plain solid line, so the
 * dash-dot that tells Avoid apart never showed). stressSalience.test.ts holds
 * every dash period times its line's width to it.
 */
export const LEGEND_SWATCH_PX = 64;

/**
 * The panel legend's stroke widths, as the map draws the same lines: each
 * tier's line and casing, and for the bike-facility legend (drawn on LTS 1's
 * line) the casing and each facility's rails. With the accessibility switch
 * on, the casings and rails are wider; the legend reads them here so it
 * cannot fall out of step with the map.
 */
export function legendWidths(tiers = currentTiers()) {
  const base = tiers[0];
  return {
    tiers: tiers.map((tier) => ({ tier: tier.tier, line: tier.width, casing: casingWidth(tier), ring: ringWidth(tier) })),
    facilityCasing: casingWidth(base),
    rails: Object.fromEntries(FACILITIES.map((facility) => [facility.facility, facilityWidth(facility, base.width, base.casingExtra, base.strong)])),
  };
}

/** The zoom a busy road's rails show from in a city grid, popular corridors aside (`facilityLayers`, CITY_LADDER). */
export const BUSY_RAILS_MIN_ZOOM = CITY_LADDER.street;

/** A facility's rails' layer id: on the calm tiers (LTS 1-2), or with `busy` on LTS 3 and above. */
export function facilityLayerId(facility, busy = false) {
  return `facility-${facility}${busy ? "-busy" : ""}`;
}

export function facilityLayers(sourceId = "stress", when = DEFAULT_WHEN, showHighLanes = highStressLanesOn(), busy = false) {
  const filters = stressFilters(when, showHighLanes);
  const ordered = FACILITY_DRAW_ORDER.map((name) => FACILITIES.find((f) => f.facility === name));
  return ordered.map((facility) => {
    const paint = {
      "line-color": facilityColour(facility),
      "line-width": facilityWidthAt(facility, when),
    };
    if (facility.dash) paint["line-dasharray"] = facilityDashByZoom(facility);
    // In a city grid the rails come in with their line (CITY_LADDER, `cityShown`): a painted lane's at z13, a busy
    // road's at z14 unless it is a popular corridor (the owner, 2026-10-21: "see what we can do to declutter
    // certain views"). A rural road keeps them ("this is the same exact zoom in a rural area. Here it looks fine").
    paint["line-opacity"] = ladderOpacity(busy);
    return {
      id: facilityLayerId(facility.facility, busy),
      type: "line",
      source: sourceId,
      "source-layer": STRESS_TILE_LAYER,
      filter: filters[facilityLayerId(facility.facility, busy)],
      paint,
    };
  });
}

/**
 * The overlay's layers in the order they are added to the map, bottom first:
 * the facility rails, every casing, then every tier. A casing drawn after a
 * tier would paint over it, solid, wherever the two meet - including its own
 * tier, which would then vanish under its casing; rails drawn over a casing
 * would do the same to the whole line.
 */
export function stressOverlayLayers(sourceId = "stress", when = DEFAULT_WHEN, tiers = currentTiers()) {
  // A level, facility or trail difficulty faded from a map key draws at FADED_OPACITY (fadeOverlayLayer); while none
  // is, every layer is as it was.
  return [
    // The mountain-bike trails' layer (452a, 454, 456), under every routable layer; zoomed out, the Mountain Bike ride type's line.
    ...mtbTrailLayers(sourceId, when),
    ...mtbOverviewLayers(sourceId, when),
    // The drawing priority (2026-10-21, `drawPriority`): the busy roads (LTS 3, LTS 4, Avoid) whole, rails, casings,
    // lines and marks, then the calm ways (LTS 1-2) whole over them, each group calmest on top, so a busy road
    // does not paint over the path or the calm street that crosses it.
    // The rings, the half steps' with them (halfRingLayers), under the rails.
    ...calmestOnTop([...ringLayers(sourceId, when, tiers), ...halfRingLayers(sourceId, when, tiers)]),
    ...farLook(
      [
        ...facilityLayers(sourceId, when, highStressLanesOn(), true),
        ...tierGroup(stressCasingLayers(sourceId, when, tiers)),
        ...tierGroup(gapLayers(sourceId, when, tiers)),
        ...tierGroup(stressLayers(sourceId, when, tiers)),
        ...tierGroup(unpavedLayers(sourceId, when, tiers)),
        ...tierGroup(halfStepLayers(sourceId, when, tiers)),
      ],
      [
        ...facilityLayers(sourceId, when),
        ...tierGroup(stressCasingLayers(sourceId, when, tiers), true),
        ...tierGroup(gapLayers(sourceId, when, tiers), true),
        ...unknownSurfaceLayers(sourceId, when, tiers),
        ...tierGroup(stressLayers(sourceId, when, tiers), true),
        ...tierGroup(unpavedLayers(sourceId, when, tiers), true),
        // Half steps' dashes from street level (441r-441v, 458), over their lower level's line.
        ...tierGroup(halfStepLayers(sourceId, when, tiers), true),
      ],
      tiers,
    ),
    // Zoomed out, the calm ways in one line each (2026-12-27).
    ...farLayers(sourceId, when, tiers),
    // Further out still, the national routes alone (2027-01-02).
    ...spineLayers(sourceId, tiers),
    // The major trails' names (2026-10-21), over every line.
    ...trailLabelLayers(sourceId, when),
    // The mountain-bike trails' signs (v0.45.0), then their names (2026-10-10), over every routable line, so a route
    // does not hide them; a name, the higher, wins a place over a sign.
    ...mtbAreaLayers(sourceId, when),
    ...mtbSignLayers(sourceId, when),
    ...mtbLabelLayers(sourceId, when),
    // The Mass Ride map's own layers, over these, from its own tiles (core/mass_tiles.py): drawn
    // only in that mode, where every layer above is hidden (lib/mapGlue.ts; OWNER-DECISIONS 417a).
    ...massLayers(MASS_SOURCE_ID, STRESS_TILE_LAYER, accessibilityOn()),
  ].map((layer) => fadeOverlayLayer(layer));
}

/** Legend entries, which carry the label the colour alone cannot. */
export function legend(tiers = currentTiers()) {
  return tiers.map(({ tier, short, label, color, dash, width, casing, gap, ring, legendRing }) => ({
    tier,
    short,
    label,
    color,
    dash,
    width,
    casing,
    gap,
    ring,
    legendRing,
  }));
}
