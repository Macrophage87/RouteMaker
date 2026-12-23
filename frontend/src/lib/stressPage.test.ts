// The rider-facing page on how traffic-stress ratings work (OWNER-DECISIONS 461): a static page in
// public/, served by both edges at STRESS_PAGE. Its structure is held here; the browser a11y suite
// (scripts/a11y/check.mjs) checks it at 320 px.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { STRESS_PAGE } from "./stressLegend.ts";

// The road panel's words for each level (src/core/segment_info.py, TIER_WORDS; OWNER-DECISIONS 441l).
const PANEL_WORDS = [
  "Comfortable for everyone",
  "Fine for adults",
  "For experienced cyclists",
  "High stress: busy, fast traffic",
  "Avoid",
];

const page = readFileSync(new URL(`../../public${STRESS_PAGE}`, import.meta.url), "utf8");
const text = page.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
// The Sources list (a numbered <ol> from v0.43.0's citation registry, docs/generator/sources.py; a <ul> before),
// and the page without it: the citations may link their sources, the page's own text may not.
const SOURCES_LIST = /<h2 id="sources">Sources<\/h2>\s*<(ul|ol)[^>]*>([\s\S]*?)<\/\1>/;
const sourcesList = page.match(SOURCES_LIST)?.[2] ?? "";
const body = page.replace(SOURCES_LIST, "");

test("the page is a whole document in English, with a title and a viewport", () => {
  assert.match(page, /^<!doctype html>\n<html lang="en">/);
  assert.match(page, /<title>[^<]+<\/title>/);
  assert.match(page, /<meta name="viewport" content="width=device-width, initial-scale=1">/);
});

// The one link off the site: the full sources page on GitHub (the owner, r4), at the release the
// page describes. Following a link is a navigation, which the content security policy does not
// govern; nothing is loaded from it.
const LITERATURE_URL = /^https:\/\/github\.com\/Macrophage87\/RouteMaker\/blob\/v\d+\.\d+\.\d+\/docs\/stress\/literature\.md$/;

test("it runs no script and loads nothing from another host (the app's content security policy)", () => {
  assert.doesNotMatch(page, /<script/i);
  assert.doesNotMatch(page, /\bsrc="(https?:)?\/\//i);
  // url(#...) is an SVG marker inside the page itself; nothing else may be fetched by CSS.
  assert.doesNotMatch(page, /@import|url\(\s*['"]?(?!#)/i);
  const external = [...body.matchAll(/\bhref="((?:https?:)?\/\/[^"]*)"/gi)].map((m) => m[1]);
  assert.equal(external.length, 1, "outside the Sources list, one external href: the sources page on GitHub");
  assert.match(external[0], LITERATURE_URL);
});

test("the GitHub link opens in the same tab and says where it goes, not the bare address", () => {
  const links = [...body.matchAll(/<a\b([^>]*)>([\s\S]*?)<\/a>/g)].filter((m) => m[1].includes("/docs/stress/literature.md"));
  assert.equal(links.length, 1);
  const [, attrs, inner] = links[0];
  assert.match(attrs.trim(), /^href="[^"]+"$/, "an <a> with only its href: no target, no title");
  assert.match(attrs.trim().slice(6, -1), LITERATURE_URL);
  const name = inner.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
  assert.equal(name, "Traffic stress: our sources and where we differ");
  assert.match(body, /literature\.md">Traffic stress: our sources and where we differ<\/a> \(on GitHub\)/, "where it goes, after the link");
  assert.doesNotMatch(name, /https?:|github\.com|\.md\b/i, "the name is words, not a URL or a file path");
});

test("one h1, and no heading skips a level", () => {
  const levels = [...page.matchAll(/<h([1-6])[\s>]/g)].map((m) => Number(m[1]));
  assert.equal(levels.filter((l) => l === 1).length, 1);
  assert.equal(levels[0], 1);
  for (let i = 1; i < levels.length; i++) assert.ok(levels[i] <= levels[i - 1] + 1, `h${levels[i - 1]} then h${levels[i]}`);
});

test("it has the landmarks a screen reader moves by, and a skip link to the content", () => {
  for (const tag of ["header", "nav", "main", "footer"]) assert.match(page, new RegExp(`<${tag}[\\s>]`), tag);
  assert.match(page, /<a class="skip" href="#main">/);
  assert.match(page, /<main id="main">/);
  for (const [, id] of page.matchAll(/href="#([^"]+)"/g)) assert.match(page, new RegExp(`id="${id}"`), `#${id}`);
});

// Each level's map colors in words, pinned verbatim (the mutation re-check's N6b).
const MAP_WORDS = [
  "On the map: a thin, solid pale aqua line with a dark green edge.",
  "On the map: long green dashes with a dark blue edge.",
  "On the map: short yellow dashes on orange, with a black edge.",
  "On the map: very long red dashes on a dark red edge, in a wider line.",
  "On the map: magenta dashes and dots on a white edge with a black ring, the widest line, so no red means Avoid.",
];

test("every swatch is hidden from a screen reader, and each level is named in the road panel's words beside it", () => {
  // The levels' swatches; the page's diagrams are images with a title and a description instead.
  const levels = page.match(/<ul class="levels">[\s\S]*?<\/ul>/)?.[0] ?? "";
  const swatches = [...levels.matchAll(/<svg[^>]*>/g)].map((m) => m[0]);
  assert.equal(swatches.length, 5);
  for (const svg of swatches) assert.match(svg, /aria-hidden="true"/);
  for (const words of PANEL_WORDS) assert.ok(text.includes(words), words);
});

test("each level is said whole, with a stop after its name and its map color in words", () => {
  const items = [...page.matchAll(/<li>\s*<svg[\s\S]*?<\/svg>\s*<span>([\s\S]*?)<\/span>\s*<\/li>/g)].map((m) => m[1]);
  assert.equal(items.length, 5);
  items.forEach((item, i) => {
    const name = item.match(/^<strong>([^<]+)<\/strong> /)?.[1] ?? "";
    assert.ok(name.endsWith(`${PANEL_WORDS[i]}.`), name);
    // The legend now uses the road panel's words (stressStyle.js TIER_SHAPES), so none is quoted apart.
    assert.doesNotMatch(item, /Map legend:/);
    // The accessibility review's SF2: the color of each swatch in words, for a pilot's "the orange one".
    assert.ok(item.endsWith(MAP_WORDS[i]), `${i}: ${item}`);
    assert.match(item, /On the map: [^.]*\b(green|blue|yellow|orange|red|black|magenta)\b[^.]*\.$/, item);
  });
  assert.match(text, /The High contrast switch/, "the control's own label (accessibilitySwitch.ts)");
  assert.doesNotMatch(text, /accessibility switch/i, "Accessibility mode (455) does not change the colors");
});

test("closed ways: mountain-bike trails open on Mountain Bike, and green or unrated ones on Gravel and Mountain Goat (the owner, 2026-10-19)", () => {
  assert.doesNotMatch(text, /rated mountain-bike singletrack/);
  assert.match(text, /Mountain-bike trails are closed on most ride types\. Mountain Bike rides them up to the hardest level you choose[^.]*\. Gravel and Mountain Goat ride unrated and Green \(level 1\) ones\./);
  assert.doesNotMatch(text, /mountain-bike-only trails/);
});

test("the cost table: one short-named region, a short caption, and LTS 1 and 2 said once above it", () => {
  assert.doesNotMatch(page, /<section [^>]*aria-labelledby/, "plain sections: the h2s give the headings, not 10 more regions");
  // One region per wide table, each named by its caption; the cost table's name is kept short.
  const regions = [...page.matchAll(/<div [^>]*role="region"[^>]*>/g)].map((m) => m[0]);
  assert.ok(regions.includes('<div class="table-wrap" tabindex="0" role="region" aria-label="Cost table, scrolls sideways">'), regions.join(" | "));
  for (const r of regions) assert.match(r, /^<div class="table-wrap" tabindex="0" role="region" aria-label="[^"]{3,90}">$/);
  assert.match(page, /<caption>Calm miles per mile, at each ride type's starting slider<\/caption>/);
  assert.match(text, /Their level adds nothing at LTS 1 or 2, except on Trailmaxxing, Cargo with passengers, Tandem and Novice and Nervous, where low-stress streets \(LTS 2\) count a little extra\. A quiet street counts as 1\./);
  assert.match(text, /Traffic-free paths and protected bike lanes count for less, and painted bike lanes a little less \(except on Mass Ride\)/);
  assert.doesNotMatch(text, /always count as about 1/);
  // The LTS 4 hold is one combined figure against the router's first route (the spec re-check's R2).
  assert.match(text, /more LTS 4, Avoid and very high stress crossings, counted together, than the router's own first route/);
  assert.doesNotMatch(page, /<th scope="col">LTS 1 and 2<\/th>/);
  // FOLLOWUP-LTS2-WEIGHT (OWNER-DECISIONS 240 (A)): the quarter weight, in plain words. Tandem (#1070) has
  // the not-in-control weights too.
  assert.match(text, /On Trailmaxxing, Cargo Bike with passengers and Tandem, a mile of LTS 2 also costs a quarter of what a mile of LTS 3 adds, so those routes lean toward LTS 1 streets\. Like LTS 3's extra cost, it fades to nothing at the slider's busiest end\./);
  // FOLLOWUP-KIDS-PRESET (240 (B)): every place ride types are listed names it.
  // Riding with kids became Novice and Nervous (v0.7.0), which reads every road one level busier.
  assert.match(page, /<tr><th scope="row">Trailmaxxing, Novice and Nervous<\/th><td>6<\/td>/);
  assert.match(text, /Novice and Nervous reads every road and junction one level busier than it is/);
  assert.match(text, /Trailmaxxing, Cargo Bike with passengers, Tandem and Novice and Nervous never pick a route/);
  assert.doesNotMatch(text, /Riding with kids/);
});

test("it says where it differs from the literature, and links the full list", () => {
  assert.match(page, /<h2 id="why-differ">Why our ratings differ from the studies<\/h2>/);
  assert.match(page, /<li><a href="#why-differ">Why our ratings differ from the studies<\/a><\/li>/);
  // The accessibility re-check's SF1: one heading starting "Sources", not two.
  const h2s = [...page.matchAll(/<h2[^>]*>([^<]+)<\/h2>/g)].map((m) => m[1]);
  assert.equal(h2s.filter((h) => /^Sources/.test(h)).length, 1, h2s.join(" | "));
  assert.doesNotMatch(page, /<code>docs\/stress\/literature\.md<\/code>/);
  assert.match(text, /Adds Avoid and half steps/);
  // The rush-hour change is built (OWNER-DECISIONS 468a, 469c-469e), so it is no longer "planned".
  assert.match(text, /Rush hour Peak stress about 1\.75 times off-peak, a small sample \( \d+ \) x1\.25 Milder, because the sample is small/);
  assert.doesNotMatch(text, /planned rush-hour|planned crossing costs/);
});

test("the sources list: one list under Sources, one item for each source, links only as titles", () => {
  assert.ok(sourcesList, "a list straight under the Sources heading");
  assert.equal((page.match(/<h2 id="sources">/g) ?? []).length, 1);
  // A citation may link its source (the owner, 2026-12-16: "proper citations with links"), by its title in words.
  for (const [, attrs, inner] of sourcesList.matchAll(/<a\b([^>]*)>([\s\S]*?)<\/a>/g)) {
    assert.match(attrs.trim(), /^href="https:\/\/[^"]+"$/, "an https link with only its href");
    assert.doesNotMatch(inner, /https?:|^[\w.-]+\.(org|gov|com|edu)$/i, "the link's words are a title, not an address");
  }
  const items = [...sourcesList.matchAll(/<li[^>]*>([\s\S]*?)<\/li>/g)].map((m) => m[1].replace(/<[^>]+>/g, "").replace(/\s+/g, " "));
  for (const source of [
    /Mekuria, Furth and Nixon[.,] "?Low-Stress Bicycling and Network Connectivity/,
    /Furth[.,] Level of Traffic Stress criteria/,
    /Oregon Department of Transportation[.,] Analysis Procedures Manual/,
    /Montgomery County Planning Department[.,] Bicycle Master Plan, Appendix D/,
    /Broach, Dill and Gliebe[.,] "?Where do cyclists ride\?/,
    /Zimmermann, Mai and Frejinger[.,] "?Bike route choice/,
    /Skov-Petersen, Barkow, Lundhede and Jacobsen[.,] "?How do cyclists make their way/,
    /Caviedes and Figliozzi[.,] "?Modeling the impact/,
  ]) {
    assert.ok(items.some((i) => source.test(i)), String(source));
  }
  assert.equal(new Set(items).size, items.length, "no source listed twice");
  // Every citation marker's number ([n], or (n) from v0.43.0) is the number the reader sees: a numbered list, or (before v0.43.0) ids.
  for (const [, n] of body.matchAll(/href="#ref-(\d+)"/g)) assert.match(sourcesList, new RegExp(`<li id="ref-${n}">`), `[${n}]`);
});

test("the Census credit names the dataset (docs/SOURCES.md: TIGER/Line 2024, 2020 Urban Areas)", () => {
  assert.match(text, /U\.S\. Census Bureau[,.] TIGER\/Line Shapefiles(?: \(2024\), 2020 Urban Areas|, 2020 Urban Areas \(2024\))\./);
  assert.doesNotMatch(page, /<abbr/);
});

test("US units first, metric in brackets", () => {
  assert.match(text, /1 mile \[1\.6 km\]/);
  // Junction costs are in calm miles first, then [km; ft] (OWNER-DECISIONS 467; option C, 468).
  assert.match(text, /Cross an LTS 3 road from a stop sign 0\.30 \[0\.49 km; 1,600 ft\]/);
  // The red junction threshold, `RED_MIN_FT` (3,100 ft since 2026-10-10; it was 2,900).
  assert.match(text, /\(red marker\): 0\.59 calm miles \[0\.94 km; 3,100 ft\] or more/);
  assert.doesNotMatch(text, /\b\d+ (m|km)\b(?![^[]*\])/, "a metric figure outside brackets");
  // And every US figure has its metric (the accessibility review's N6): "20 mph" alone fails.
  // Junction costs in calm miles count too (a rate, "calm miles per mile", has no metric).
  // A diagram's drawn labels (an axis's "2" beside its "calm miles") are not sentences.
  const prose = page.replace(/<text\b[^>]*>[\s\S]*?<\/text>/g, " ").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
  const figures = [
    ...prose.matchAll(/\b\d[\d,.]*(?: to \d[\d,.]*)? (?:extra )?(?:mph|feet|miles?)\b(.{0,2})/g),
    ...prose.matchAll(/\b\d[\d,.]*(?: to \d[\d,.]*)? calm miles\b(?! per)(.{0,2})/g),
  ];
  assert.ok(figures.length >= 8, String(figures.length));
  for (const m of figures) assert.equal(m[1], " [", `metric missing after "${m[0]}"`);
});

test("US spelling, as the app's own text", () => {
  assert.doesNotMatch(text, /colour|neighbour|behaviour|centre|metre/i);
});

test("the sources are credited in text", () => {
  for (const credit of [
    "OpenStreetMap contributors",
    "DC Open Data",
    "VDOT",
    "Montgomery County Planning Department",
    "Open Baltimore",
    "City of Alexandria",
    "U.S. Census Bureau",
    "Furth",
    "Broach, Dill and Gliebe",
    "Eugene",
    "Mass Ride model (src/routemaker/flow.py)",
  ]) {
    assert.ok(text.includes(credit), credit);
  }
});

// Half steps are built (v0.8.0), so they are in the present tense, under their old anchor for old
// links. The crossing costs and their time bands (OWNER-DECISIONS 467, 468, 468a, 469c-469e) are
// built too, described under Junction warnings.
test("nothing built is marked planned", () => {
  assert.match(page, /<h2 id="planned">Half steps<\/h2>/);
  assert.doesNotMatch(text, /Planned, not built yet|[Pp]lanned:/);
  assert.match(text, /A half step costs halfway between its two levels/);
  assert.doesNotMatch(page, /<h3>Crossing costs<\/h3>/);
  const junctions = page.match(/<h2 id="junctions">[\s\S]*?<\/section>/)?.[0].replace(/\s+/g, " ") ?? "";
  const junctionText = junctions.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
  assert.match(junctionText, /Weekday rush, 7 to 10 AM and 4 to 7 PM x1\.25 .* Weekend daytime x0\.85 Night, 9 PM to 7 AM, in a city or suburb x0\.5 Night, outside them x0\.85/);
  // Night is x0.85 everywhere until the rebuild brings the urban flag, then x0.5 in town
  // (469d, 469e): the page claims neither "less again" than the weekend nor "most in towns".
  assert.doesNotMatch(junctions, /less again|most of all in towns/);
  // Each junction's own cost in calm miles (467), and the ride time in words (468a).
  assert.match(junctions, /own cost in calm miles, for example "Costs 0\.74 calm mi \(1\.19 calm km\), more at rush hour"/);
  assert.doesNotMatch(junctions, /[Pp]lanned|will cost/);
  assert.doesNotMatch(text, /proposed but not yet confirmed|proposed rush-hour/);
  assert.doesNotMatch(text, /Its details are still to be confirmed|single setting/);
});

// The rolling stress chart is built (PR #34; OWNER-DECISIONS 460.12, 461d, 461e): the page says so,
// outside the planned section, and no longer calls it planned.
test("the stress chart is described as built, not planned", () => {
  assert.match(page, /<li><a href="#stress-chart">The stress chart<\/a><\/li>/);
  assert.match(page, /<h2 id="stress-chart">The stress chart<\/h2>/);
  const chart = page.match(/<h2 id="stress-chart">[\s\S]*?<\/section>/)?.[0] ?? "";
  assert.doesNotMatch(chart, /[Pp]lanned|will show/, "the built chart is in the present tense");
  assert.match(chart, /calm miles per mile/);
  assert.match(chart, /1 mile \[1\.6 km\]|mile \[1\.6 km\]/, "US units first, metric in brackets");
  assert.match(chart, /except Mass Ride/);
  // Each road at its own routing cost (stress-number.md section 4): the page says so, and calls the
  // figure an estimate only where a road's details were missing.
  assert.match(chart, /by its own speed, lanes and bike lane/);
  assert.doesNotMatch(chart, /For now the figure is an estimate|not yet by its own speed/);
  assert.doesNotMatch(text, /stress chart \(planned\)|A stress number and a rolling stress chart/);
});

// The page names the app's own controls (accessibility review r5, SF2): the chart's slider and the
// tables' disclosure. StressPageControls.test.tsx renders the chart and checks it still uses both names,
// so a rename there breaks a test rather than leaving a blind rider looking for a control that is no longer called that.
const CHART_CONTROL_NAMES = ["Elevation and rolling stress along the route", "Climbs and rolling stress as tables"];

test("the stress chart's control names on the page are the app's own", () => {
  const chart = (page.match(/<h2 id="stress-chart">[\s\S]*?<\/section>/)?.[0] ?? "").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
  for (const name of CHART_CONTROL_NAMES) assert.ok(chart.includes(`"${name}"`), `the page quotes "${name}"`);
  assert.match(chart, /slider named "Elevation and rolling stress along the route"/);
  assert.match(chart, /Tab to it and use the arrow keys/);
  assert.match(chart, /every half mile \[0\.8 km\]/);
  assert.doesNotMatch(chart, /the road,/, "the slider reads the stretch's stress, not a road name");
});
