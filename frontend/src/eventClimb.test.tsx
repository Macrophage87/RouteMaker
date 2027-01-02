// A climb closed to bikes except at events (climb-data/event-climbs.json; the owner, 2027-01-02, of the Mount Washington
// Auto Road: "put that HC climb on there, but mark it as a seasonal closure with a message to the specific dates").
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { cellSite } from "./testSupport/cellSite.ts";
import { ES } from "./i18n/es.ts";
import { setCatalogForTest, setLanguageForTest } from "./lib/i18n.ts";
import { ClimbCardView } from "./lib/climbCard.ts";
import { climbHoverWords } from "./lib/featureHover.ts";
import { climbClosedWords, climbIcon, climbLines, climbNamedLabel, climbSummits, parseClimbs } from "./lib/climbs.ts";

const DATES = [{ day: "2027-06-19", rain: "2027-06-20" }, { day: "2027-07-11" }];
const ROW = { id: "7b8c558f88", c: "HC", l: 11998, r: 1430, g: 11.9, x: -71.30311, y: 44.26994, line: [[-71.22832, 44.28955], [-71.30311, 44.26994]], n: "Mount Washington Auto Road", open: DATES, url: "https://example.org/dates" };
const [road] = parseClimbs([ROW]);
const at = (day: string) => new Date(`${day}T16:00:00Z`);

test("the squares hold the Auto Road beside the built climbs, zoomed out too", async () => {
  const { site, store } = cellSite("climbs-far");
  const { rows } = await store().rows(["climbs-far"], [-71.31, 44.26, -71.3, 44.28]);
  const [found] = parseClimbs(rows).filter((c) => c.name === "Mount Washington Auto Road");
  assert.equal(found.category, "HC");
  assert.ok(found.event && found.event.days.length > 0);
  assert.equal(site.asked.length, 1);
});

test("the words: the days to come, a rain date until it has passed, then that the next are not out", () => {
  assert.equal(climbClosedWords(road, at("2027-01-02")), "Closed to bikes except at events: June 19 (rain date June 20) and July 11, 2027");
  assert.match(climbClosedWords(road, at("2027-06-20")), /June 19 \(rain date June 20\)/);
  // Still June 20 in New York.
  assert.match(climbClosedWords(road, new Date("2027-06-21T02:00:00Z")), /June 19/);
  assert.equal(climbClosedWords(road, at("2027-06-21")), "Closed to bikes except at events: July 11, 2027");
  assert.equal(climbClosedWords(road, at("2027-07-12")), "Closed to bikes except at events. Next dates not out yet");
  const [twoYears] = parseClimbs([{ ...ROW, open: [{ day: "2027-07-11" }, { day: "2028-06-17" }] }]);
  assert.match(climbClosedWords(twoYears, at("2027-01-02")), /: July 11, 2027 and June 17, 2028$/);
  setCatalogForTest("es", ES);
  setLanguageForTest("es");
  try {
    assert.equal(climbClosedWords(road, at("2027-01-02")), "Cerrado a bicicletas salvo en eventos: 19 de junio (si llueve, 20 de junio) y 11 de julio de 2027");
  } finally {
    setLanguageForTest("en");
  }
});

test("the card says it is closed, links to the event and offers no ride; an open climb's card is as it was", async () => {
  const closed = await render(<ClimbCardView climb={road} state={{ kind: "none" }} uid="a" onRide={() => assert.fail("no ride")} />);
  assert.match(closed.text(), /Closed to bikes except at events.*No riding down\./);
  assert.equal(closed.get("link", "Event details").getAttribute("href"), "https://example.org/dates");
  assert.equal(closed.all("button").length, 0);
  const open = await render(<ClimbCardView climb={{ ...road, event: undefined }} state={{ kind: "none" }} uid="b" onRide={() => {}} />);
  assert.doesNotMatch(open.text(), /Closed/);
  assert.ok(open.button("Ride this climb"));
});

test("its label, its hover card and its look on the map say closed", () => {
  assert.match(climbNamedLabel(road), /^Mount Washington Auto Road, .* at 11\.9%\. Closed to bikes/);
  assert.match(climbHoverWords(road).detail, /Closed to bikes/);
  assert.equal(climbSummits([road]).features[0].properties.s, "closed");
  assert.equal(climbLines([road]).features[0].properties.s, "closed");
  assert.notDeepEqual(climbIcon("diamond", 2, 24, "closed").data, climbIcon("diamond", 2, 24, "road").data);
});

test("a row whose days or link cannot be read is not drawn as an open climb", () => {
  for (const bad of [{ open: "June" }, { open: [{ day: "June 19" }] }, { open: [{ day: "2027-06-19", rain: 20 }] }, { url: "http://example.org" }]) {
    assert.deepEqual(parseClimbs([{ ...ROW, ...bad }]), []);
  }
});
