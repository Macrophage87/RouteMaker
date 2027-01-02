// OWNER-DECISIONS 301 ("sources need citing") and 306 ("keep it brief and put the full
// information in documentation. Sort of like how you'd cite in a paragraph."): every source
// a rider sees the work of is cited on the map by a short name, from credits.json, whose
// texts tests/test_credits.py holds to docs/SOURCES.md's full references; and the
// comparison data used only inside the project (Arlington's) is named nowhere a rider sees.
// Alexandria's Transport Streets left that list on 2026-10-16 (CC0, the city's OpenData
// portal) and is credited "City of Alexandria".
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { BASEMAP } from "../stressStyle.js";
import { CREDITS, MAP_ATTRIBUTION, MAP_CREDITS, buildStyle } from "./mapStyle.ts";

const DATA = JSON.parse(readFileSync(new URL("./credits.json", import.meta.url), "utf8")) as Array<{ text: string; html: string }>;
const strip = (html: string) => html.replace(/<[^>]+>/g, "");

test("the credits are short source names, exactly these, OpenStreetMap first (OWNER-DECISIONS 306)", () => {
  assert.deepEqual(
    DATA.map((c) => c.text),
    [
      "© OpenStreetMap contributors (ODbL)",
      "Protomaps",
      "DC Open Data (CC BY 4.0, adapted)",
      "VDOT",
      "Open Baltimore",
      "City of Alexandria",
      "Montgomery County Planning Department",
      // v0.8.0: the Scenic layer's byways (Maryland iMAP's terms: derived data acknowledges the State of Maryland).
      "State of Maryland (MDOT SHA)",
      "USGS 3DEP",
      "U.S. Census Bureau",
      // Southwest Florida, on for riders since 2026-12-08: FDOT's roadway inventory and Florida DEP's trail uses.
      "FDOT",
      "Florida DEP (Office of Greenways and Trails)",
      // v0.44.0: Pennsylvania's speeds, lanes, shoulders, surfaces and counts (agency_roads.parse_penndot).
      "PennDOT",
      // v0.52.0: Delaware's and West Virginia's speeds, lanes, surfaces and counts (agency_roads.parse_deldot, parse_wvdoh).
      "DelDOT",
      "WVDOH",
      // v0.53.0: New Jersey's counts (state_layers "njdot-aadt"), and two Florida counties' speeds (parse_fl_county).
      "NJDOT",
      "Lee County, Florida",
      "Sarasota County, Florida",
      // v0.40.0: which park roads are open to cars, for 36 CFR 4.30 (pipeline.nps_roads).
      "National Park Service, National Capital Region",
      // v0.48.0: the Campsites layer (scripts/build_campsites.py), Recreation.gov's in the words it asks for.
      "Data Source: Recreation.gov",
      "National Park Service, C&O Canal",
      "Great Allegheny Passage Conservancy",
      "Montour Trail Council",
      // The Wilderness areas (scripts/build_wilderness.py), credited as they ask.
      "Wilderness Connect, University of Montana",
      "Photon",
      "Capital Bikeshare",
      // v0.45.0: POGOH's docks in Pittsburgh (CC BY 4.0, the owner 2026-12-19), linked to the licence.
      "POGOH (CC BY 4.0)",
      // v0.53.0: Philadelphia's; Richmond's docks are OpenStreetMap's, credited above.
      "Indego",
      // v0.53.0: the docks of the smaller systems with no feed (public domain).
      "Bureau of Transportation Statistics",
      // DC's closures (v0.7.0 plan, "DC closures source"), the DDOT credit in the words the plan gives it.
      "Road closures: DDOT (TOPS permits), CC BY 4.0",
      "MPD traffic advisories",
      // v0.12.4: DDOT project traffic advisories, read by hand (routemaker.ddot_advisories).
      "DDOT project traffic advisory",
      "NPS alerts",
      "AlertDC (HSEMA)",
      // v0.13.0: the Purple Line's construction updates, read by hand (routemaker.purple_line).
      "Purple Line construction update",
      // v0.22.0: the Fairfax County Park Authority's Park Alerts, read by hand (routemaker.fcpa).
      "Fairfax County Park Authority park alerts",
      // v0.17.0: Maryland's counties' and towns' closures, routed round (routemaker.md_closures).
      "Maryland Road Closure Reporter (MDOT SHA)",
      // v0.26.0: Montgomery County DOT's own road closures (routemaker.md_closures, source moco).
      "Montgomery County DOT road closures",
      // v0.26.0: NOVA Parks, NPS C&O Canal and Anne Arundel's trail alerts, read by hand (routemaker.park_alerts).
      "Park agency trail alerts",
      // v0.57.0: the trails' opening hours, read by hand (routemaker.trail_hours).
      "Posted trail hours",
    ],
  );
  for (const credit of DATA) {
    assert.equal(strip(credit.html), credit.text, "the text is the html without its links");
    assert.ok(credit.text.length <= 48, `brief: ${credit.text}`);
  }
  // Links only where they are the citation's own: OpenStreetMap's copyright page and the CC BY licence.
  const links = DATA.flatMap((c) => [...c.html.matchAll(/href="([^"]+)"/g)].map((m) => m[1]));
  assert.deepEqual(links, [
    "https://www.openstreetmap.org/copyright",
    "https://creativecommons.org/licenses/by/4.0/",
    "https://creativecommons.org/licenses/by/4.0/",
    "https://creativecommons.org/licenses/by/4.0/",
  ]);
});

test("the map's attribution is credits.json, in its order, then the software licences", () => {
  assert.deepEqual(CREDITS, DATA);
  assert.deepEqual(MAP_CREDITS, DATA.map((c) => c.html));
  assert.equal(
    MAP_ATTRIBUTION,
    [...DATA.map((c) => c.html), '<a href="/about/acknowledgements.html">Acknowledgements</a>', '<a href="/licenses.txt">Software licences</a>'].join(" | "),
  );
  // The base map source's own credit is folded into the one entry (MapLibre drops a part of a longer one).
  assert.ok(MAP_ATTRIBUTION.startsWith(BASEMAP.attribution), BASEMAP.attribution);
  assert.equal((buildStyle("https://x.example", []).sources.protomaps as { attribution: string }).attribution, BASEMAP.attribution);
  assert.doesNotMatch(MAP_ATTRIBUTION, /Stress tiers use|Street speeds|Roadway Block|komoot/, "no long descriptions: those are docs/SOURCES.md's");
});

test("Arlington's comparison data, internal only, is named nowhere a rider sees", async () => {
  const { readdirSync, readFileSync, statSync } = await import("node:fs");
  const { join } = await import("node:path");
  const root = new URL("..", import.meta.url).pathname;
  const offenders: string[] = [];
  const walk = (dir: string) => {
    for (const name of readdirSync(dir)) {
      const path = join(dir, name);
      if (statSync(path).isDirectory()) {
        walk(path);
        continue;
      }
      // The code and the page, where a credit would be written; the data files hold place names (a station called Arlington Cemetery).
      if (/\.test\./.test(name) || !/\.(ts|tsx|js|mjs|css|html)$/.test(name)) continue;
      // The 311 checklist's websites (report311Sites.ts, read by report311Log.ts) name Arlington County as a place to report to, not as a data source.
      if (name === "report311Log.ts" || name === "report311Sites.ts" || name === "report311Ids.ts") continue;
      if (/Arlington|Bike Comfort Index/i.test(readFileSync(path, "utf8"))) offenders.push(path);
    }
  };
  walk(root);
  assert.deepEqual(offenders, []);
  assert.doesNotMatch(MAP_ATTRIBUTION, /Arlington|Bike Comfort Index/i);
  // Alexandria's cleared layers are cited, by the city's name.
  assert.match(MAP_ATTRIBUTION, /City of Alexandria/);
});
