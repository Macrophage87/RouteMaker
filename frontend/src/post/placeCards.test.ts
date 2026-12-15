// A Network and advocacy post's ranked places: cards that open each place beside the map (post/placeCards.ts), on the
// page as the server draws it (core/network_posts.py _card).
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { click, nameOf, press, renderHtml } from "../testSupport/render.ts";
import { enhancePlaces } from "./placeCards.ts";

interface Place {
  id: string;
  marker: string;
  name: string;
  level?: string;
  chips?: string[];
  trips?: string;
  /** Where its Street View link looks (`viewpoint=...`), drawn at the top of its words when it has a shape. */
  look?: string;
  body: string;
}

const PLACES: Place[] = [
  { id: "florida-ave-nw", marker: "1", name: "Florida Ave NW", level: "3.5 to 4", chips: ["4 lanes", "25 mph"], trips: "+684 trips", body: "<p>Four lanes and no bike lane.</p>" },
  { id: "calvert-st-nw-bridge", marker: "2", name: "Calvert St NW bridge", trips: "+423 trips", look: "38.92300,-77.05000&amp;heading=90", body: "<p>The only way across the valley.</p>" },
  { id: "ri-ave-at-nj-ave", marker: "A", name: "R.I. Ave at N.J. Ave", body: "<p>A wide crossing.</p>" },
];

/** The page as core/network_posts.py draws it: each place a closed <details>, and a fold after the list. */
function page(places: Place[] = PLACES): string {
  const card = (p: Place) => {
    const look = p.look
      ? `<p><a class="street-view" href="https://www.google.com/maps/@?api=1&amp;map_action=pano&amp;viewpoint=${p.look}" ` +
        `target="_blank" rel="noopener noreferrer" aria-label="Street View of ${p.name} (Google, opens in a new tab)">Street View</a></p>`
      : "";
    const chips = [...(p.level ? [`<span class="fact level">LTS ${p.level}</span>`] : []), ...(p.chips ?? []).map((c) => `<span class="fact">${c}</span>`)];
    return (
      `<li class="place" id="${p.id}"><details><summary class="place-btn"><span class="mark">${p.marker}</span> ` +
      `<span class="place-main"><span class="place-title">${p.name}</span>${chips.length ? ` <span class="facts">${chips.join(" ")}</span>` : ""}</span>` +
      `${p.trips ? ` <span class="trips">${p.trips}</span>` : ""}</summary><div class="place-body">${look}${p.body}</div></details></li>`
    );
  };
  return (
    '<div id="overview" class="network-layout"><div class="map-side"></div><section class="places" aria-labelledby="places-h">' +
    `<h2 id="places-h">The places, ranked</h2><ol class="place-list">${places.map(card).join("")}</ol></section></div>` +
    '<details class="post-fold" id="how-we-measured-it"><summary><h2>How we measured it</h2></summary><p>Counted.</p></details>'
  );
}

/** Lets a history step (Back) deliver its popstate. */
const settle = () => new Promise((resolve) => setTimeout(resolve, 20));

afterEach(async () => {
  window.history.replaceState(null, "", "/network/dc");
});

async function open(html = page()) {
  window.history.replaceState(null, "", "/network/dc");
  const screen = await renderHtml(html);
  const chosen: (string | null)[] = [];
  const cards = enhancePlaces(document, (id) => chosen.push(id));
  return { screen, chosen, cards };
}

test("each place is a button with its marker, name, level, facts and trips, and its words wait unseen", async () => {
  const { screen } = await open();
  const card = screen.button(/^1 Florida Ave NW/);
  assert.equal(nameOf(card), "1 Florida Ave NW LTS 3.5 to 4 4 lanes 25 mph +684 trips");
  assert.equal(card.getAttribute("aria-expanded"), "false");
  assert.equal(screen.all("button", /^\d|^A /).length, 3);
  assert.equal(screen.all("region").length, 0);
  assert.ok(!screen.all("button").some((b) => b.closest("details")), "no card is left in a <details>");
});

test("a tap on a card opens its place beside the map, says which, and moves focus into it", async () => {
  const { screen, chosen } = await open();
  const card = screen.button(/^2 Calvert/);
  await click(card);
  const panel = screen.get("region", "Calvert St NW bridge");
  assert.match(panel.textContent ?? "", /The only way across the valley\./);
  assert.match(panel.textContent ?? "", /\+423 trips/);
  assert.match(panel.textContent ?? "", /2 of 3/);
  assert.equal(card.getAttribute("aria-expanded"), "true");
  assert.ok(document.activeElement === screen.get("heading", "Calvert St NW bridge"), `focus is on ${nameOf(document.activeElement!)}`);
  assert.deepEqual(chosen, ["calvert-st-nw-bridge"]);
  assert.equal(window.location.hash, "#calvert-st-nw-bridge");
  // Focus on its heading reads it: the live region stays quiet rather than say it twice.
  assert.equal(screen.container.querySelector("[aria-live]")?.textContent, "");
  // Its words are in the panel only, not twice on the page.
  assert.equal(screen.text().split("The only way across the valley.").length, 2);
});

test("an opened place links to Google Street View there, in a new tab, named for the place", async () => {
  const { screen } = await open();
  // Closed, its link waits unseen with its words.
  assert.equal(screen.all("link", /Street View/).length, 0);
  await click(screen.button(/^2 Calvert/));
  const panel = screen.get("region", "Calvert St NW bridge");
  const link = screen.get("link", "Street View of Calvert St NW bridge (Google, opens in a new tab)");
  assert.ok(panel.contains(link));
  assert.equal(link.textContent, "Street View");
  assert.equal(link.getAttribute("href"), "https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=38.92300,-77.05000&heading=90");
  assert.equal(link.getAttribute("target"), "_blank");
  assert.equal(link.getAttribute("rel"), "noopener noreferrer");
  // A place with no shape has nowhere to look from.
  await click(screen.button("Next ›"));
  assert.equal(screen.all("link", /Street View/).length, 0);
});

test("Next and Previous walk the ranking, and stop at its ends", async () => {
  const { screen, chosen } = await open();
  await click(screen.button(/^1 Florida/));
  assert.ok(screen.button("‹ Previous").hasAttribute("disabled"));
  // As a keyboard presses it: focused, then pressed. Focus stays on it, for the next press.
  screen.button("Next ›").focus();
  await click(screen.button("Next ›"));
  assert.ok(screen.get("region", "Calvert St NW bridge"));
  assert.ok(document.activeElement === screen.button("Next ›"), `focus is on ${nameOf(document.activeElement!)}`);
  // Focus stayed on Next, so the live region says where it went.
  assert.equal(screen.container.querySelector("[aria-live]")?.textContent, "Calvert St NW bridge, 2 of 3");
  await click(screen.button("Next ›"));
  const last = screen.get("region", "R.I. Ave at N.J. Ave");
  assert.match(last.textContent ?? "", /3 of 3/);
  assert.ok(screen.button("Next ›").hasAttribute("disabled"));
  // The disabled button cannot hold focus: the place's heading has it.
  assert.ok(document.activeElement === screen.get("heading", "R.I. Ave at N.J. Ave"), `focus is on ${nameOf(document.activeElement!)}`);
  await click(screen.button("‹ Previous"));
  assert.ok(screen.get("region", "Calvert St NW bridge"));
  assert.equal(screen.button(/^1 Florida/).getAttribute("aria-expanded"), "false");
  assert.equal(screen.button(/^2 Calvert/).getAttribute("aria-expanded"), "true");
  assert.deepEqual(chosen, ["florida-ave-nw", "calvert-st-nw-bridge", "ri-ave-at-nj-ave", "calvert-st-nw-bridge"]);
});

test("Esc closes the place, the map shows them all again, and focus goes back to the card", async () => {
  const { screen, chosen } = await open();
  const card = screen.button(/^1 Florida/);
  await click(card);
  await click(screen.button("Next ›"));
  await press(document.activeElement!, "Escape");
  await settle();
  assert.equal(screen.all("region").length, 0);
  const second = screen.button(/^2 Calvert/);
  assert.ok(document.activeElement === second, `focus is on ${nameOf(document.activeElement!)}`);
  assert.equal(second.getAttribute("aria-expanded"), "false");
  assert.equal(chosen.at(-1), null);
  assert.equal(window.location.hash, "");
  // Its words went back with it: open again, they are there.
  await click(second);
  assert.match(screen.get("region", "Calvert St NW bridge").textContent ?? "", /across the valley/);
});

test("✕ and the phone's Back close it too", async () => {
  const { screen } = await open();
  await click(screen.button(/^A R\.I\./));
  await click(screen.button("Close"));
  await settle();
  assert.equal(screen.all("region").length, 0);
  assert.ok(document.activeElement === screen.button(/^A R\.I\./), `focus is on ${nameOf(document.activeElement!)}`);
  await click(screen.button(/^1 Florida/));
  window.history.back();
  await settle();
  assert.equal(screen.all("region").length, 0);
  assert.ok(document.activeElement === screen.button(/^1 Florida/), `focus is on ${nameOf(document.activeElement!)}`);
});

test("Esc pressed twice steps back once, staying on the page", async () => {
  const { screen } = await open();
  const before = window.history.length;
  await click(screen.button(/^1 Florida/));
  assert.equal(window.history.length, before + 1);
  await press(document.activeElement!, "Escape");
  await press(document.activeElement!, "Escape");
  await settle();
  assert.equal(window.location.pathname, "/network/dc");
  assert.equal(window.location.hash, "");
  assert.equal(screen.all("region").length, 0);
  // Back then is the page before: the place stays closed.
  assert.ok(document.activeElement === screen.button(/^1 Florida/), `focus is on ${nameOf(document.activeElement!)}`);
});

test("a link in the page to a place opens it, and Back closes it", async () => {
  const { screen } = await open();
  window.location.hash = "#ri-ave-at-nj-ave";
  await settle();
  assert.ok(screen.get("region", "R.I. Ave at N.J. Ave"));
  window.history.back();
  await settle();
  assert.equal(screen.all("region").length, 0);
});

test("a tap on the map opens a place; a link to a place opens it, and a link to a fold opens the fold", async () => {
  const { screen, cards } = await open();
  cards!.select("ri-ave-at-nj-ave");
  assert.ok(screen.get("region", "R.I. Ave at N.J. Ave"));
  cards!.select("no-such-place");
  assert.ok(screen.get("region", "R.I. Ave at N.J. Ave"));
  await screen.unmount();

  window.history.replaceState(null, "", "/network/dc#calvert-st-nw-bridge");
  const linked = await renderHtml(page());
  const chosen: (string | null)[] = [];
  enhancePlaces(document, (id) => chosen.push(id));
  assert.ok(linked.get("region", "Calvert St NW bridge"));
  assert.deepEqual(chosen, ["calvert-st-nw-bridge"]);
  // Closing it leaves the address bare, on this page.
  await click(linked.button("Close"));
  assert.equal(linked.all("region").length, 0);
  assert.equal(window.location.pathname, "/network/dc");
  assert.equal(window.location.hash, "");
  await linked.unmount();

  window.history.replaceState(null, "", "/network/dc#how-we-measured-it");
  const folded = await renderHtml(page());
  enhancePlaces(document);
  assert.equal((folded.container.querySelector("#how-we-measured-it") as HTMLDetailsElement).open, true);
});

test("a page with no places is left as the server drew it", async () => {
  const screen = await renderHtml('<details class="post-fold" id="a"><summary><h2>A</h2></summary></details>');
  assert.equal(enhancePlaces(document), null);
  assert.equal(screen.all("region").length, 0);
});
