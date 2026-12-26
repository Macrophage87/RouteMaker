// Go's Repair list as the rider sees it (PlacesSheets.tsx).
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "../testSupport/render.ts";
import { PlacesSheet, RepairSheet } from "./PlacesSheets.tsx";
import { parsePlaces, type SightPlace } from "../lib/places.ts";
import { sightSpotPlaces } from "../lib/spotNearby.ts";
import { stopCardElement } from "../lib/stopCard.ts";
import { sightWords } from "../lib/stopWords.ts";
import type { SheetNav } from "./Sheets.tsx";

test("a Repair row says a fact a line, and its details describe its Ride here", async () => {
  const nav = { view: "repair", back() {}, backLabel: () => "Back" } as unknown as SheetNav;
  const items = [{ place: { id: "a", kind: "stand" as const, lon: 0, lat: 0, name: "Union Station", kit: "pt", fee: "no" as const }, metres: 500 }];
  const screen = await render(<RepairSheet nav={nav} status="" items={items} at={new Date()} onPick={() => {}} onRide={() => {}} />);
  const row = screen.container.querySelector(".repair-list li")!;
  assert.deepEqual([...row.querySelectorAll(".row-line")].map((l) => l.textContent?.trim()), ["Pump and tools.", "Free.", "0.3 mi (0.5 km) away."]);
  const ride = screen.button("Ride here: Repair stand, Union Station");
  assert.equal(document.getElementById(ride.getAttribute("aria-describedby")!)?.textContent?.trim(), "Pump and tools. Free.");
});

const [BOTH, ARTICLE, NEITHER] = parsePlaces({
  points: [
    { id: "n1", x: 0, y: 0, k: "museum", n: "Rail Museum", web: "https://example.org/", w: "Rail Museum (Ohio & Erie)" },
    { id: "n2", x: 0, y: 0, k: "nature", n: "High Rock", w: "High Rock" },
    { id: "n3", x: 0, y: 0, k: "historic", n: "Smith & Sons", c: "Harpers Ferry" },
  ],
}) as SightPlace[];

const linksIn = (root: Element) =>
  [...root.querySelectorAll("a")].map((a) => {
    assert.deepEqual([a.target, a.rel], ["_blank", "noopener noreferrer"]);
    return [a.textContent, a.getAttribute("aria-label"), a.href];
  });
const EXPECTED = [
  [
    ["Website", "Website: Rail Museum (opens in a new tab)", "https://example.org/"],
    ["Wikipedia", "Wikipedia: Rail Museum (opens in a new tab)", "https://en.wikipedia.org/wiki/Rail_Museum_(Ohio_%26_Erie)"],
  ],
  [["Wikipedia", "Wikipedia: High Rock (opens in a new tab)", "https://en.wikipedia.org/wiki/High_Rock"]],
  [["Search the web", "Search the web: Smith & Sons (opens in a new tab)", "https://duckduckgo.com/?q=Smith%20%26%20Sons%20Harpers%20Ferry"]],
];

test("every place to see's card links its website and Wikipedia article, or with neither a web search", () => {
  const cards = [BOTH, ARTICLE, NEITHER].map((place) => linksIn(stopCardElement(sightWords(place, new Date()), null, () => {})));
  assert.deepEqual(cards, EXPECTED);
});

test("Plan's Places to see list has the same links as the cards", async () => {
  const nav = { view: "places", back() {}, backLabel: () => "Back" } as unknown as SheetNav;
  const items = [BOTH, ARTICLE, NEITHER].map((place) => ({ place, metres: 500 }));
  const none = () => {};
  const screen = await render(<PlacesSheet nav={nav} go={false} status="" items={items} total={3} onMore={none} filter="all" onFilter={none} canAddStop={false} onShow={none} onShowAll={none} onAddStop={none} onGoPick={none} onGoRide={none} />);
  assert.deepEqual([...screen.container.querySelectorAll(".places-list li")].map(linksIn), EXPECTED);
});

const [TOLD, FALLS, STATUE] = parsePlaces({
  points: [
    { id: "n4", x: 0, y: 0, k: "nature", n: "High Falls", c: "Luray", d: "An 86-foot waterfall on Falls Run.", h: "Mo-Su 00:00-24:00" },
    { id: "n5", x: 0, y: 0, k: "nature", n: "Low Falls", c: "Luray" },
    { id: "n6", x: 0, y: 0, k: "historic", t: "statue", n: "The Rider" },
  ],
}) as SightPlace[];

test("a place to see's card says what it is, then its brief description, or with none the town", () => {
  const lines = (place: SightPlace) => [...stopCardElement(sightWords(place, new Date()), null, () => {}).querySelectorAll("p")];
  const told = lines(TOLD);
  assert.deepEqual(told.slice(0, 2).map((p) => [p.textContent, p.lang]), [["Waterfall.", ""], ["An 86-foot waterfall on Falls Run.", "en"]]);
  assert.equal(told.length, 3, "then the hours");
  assert.deepEqual(lines(FALLS).map((p) => p.textContent), ["Waterfall near Luray."]);
  assert.deepEqual(lines(STATUE).map((p) => p.textContent), ["Statue."]);
});

test("Go's card for a place near a tapped spot has the description too", () => {
  const [spot] = sightSpotPlaces([TOLD]);
  assert.equal(spot.kindText, "Waterfall");
  assert.deepEqual([...stopCardElement(spot.words("0.1 mi away.", new Date()), null, () => {}).querySelectorAll("p")].map((p) => p.textContent), ["Waterfall.", "An 86-foot waterfall on Falls Run.", "0.1 mi away."]);
});
