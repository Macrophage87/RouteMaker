import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { campsiteIcon, campsiteNearestPlaces, campsiteWords, loadCampsites, parseCampsites, CAMPSITE_COLOUR, type Campsite } from "./campsites.ts";
import { readCampsitesLayer, saveCampsitesLayer } from "./campsitesPref.ts";

const NOON = new Date("2026-07-01T16:00:00Z");
const site = (facts: Partial<Campsite> = {}): Campsite => ({ id: "n1", x: -77.24, y: 39.03, k: "u", ...facts });
const lines = (facts: Partial<Campsite>) => campsiteWords(site(facts), NOON).lines;

test("a hiker-biker site on the canal: what it is, its water and season, and its limits", () => {
  const words = campsiteWords(site({ k: "h", n: "Turtle Run", hb: 1, fee: "n", r: "n", w: "t", ws: "c", t: "y", nt: 1, mi: 34.4, web: "https://www.nps.gov/x" }), NOON);
  assert.deepEqual(words, {
    title: "Turtle Run",
    lines: ["Hiker-biker. Free. First come.", "Treat the water. Toilets.", "Water off mid-Nov to mid-April.", "Mile 34.4. One night."],
    website: "https://www.nps.gov/x",
  });
});

test("out of the canal's season the card says its water is off, and claims none", () => {
  const canal = { k: "h", hb: 1, fee: "n", r: "n", w: "t", ws: "c", t: "y" } as const;
  const on = (day: string, facts: Partial<Campsite> = canal) => campsiteWords(site(facts), new Date(`${day}T17:00:00Z`)).lines.slice(1);
  assert.deepEqual(on("2026-11-14"), ["Treat the water. Toilets.", "Water off mid-Nov to mid-April."]);
  assert.deepEqual(on("2026-11-15"), ["Water off until mid-April. Toilets."]);
  assert.deepEqual(on("2027-01-10", { ...canal, w: "p" }), ["Water off until mid-April. Toilets."]);
  assert.deepEqual(on("2027-04-14"), ["Water off until mid-April. Toilets."]);
  assert.deepEqual(on("2027-04-15"), ["Treat the water. Toilets.", "Water off mid-Nov to mid-April."]);
  assert.deepEqual(on("2027-01-10", { fee: "n", w: "p", ws: "s" }), ["Drinking water.", "Water in season only."], "another trail's season is its own");
});

test("the months a campsite is open are said in full", () => {
  assert.equal(campsiteWords(site({ fee: "y", h: "Mar 30-Nov 30" }), NOON).lines[2], "Hours: Mar 30-Nov 30.");
});

test("each kind's first line says what is known, and what is not is said to be unknown", () => {
  const first = (facts: Partial<Campsite>) => lines(facts)[0];
  assert.equal(first({ k: "f", fee: "n" }), "Free.");
  assert.equal(first({ k: "p", fee: "y", r: "n" }), "Paid. First come.");
  assert.equal(first({ k: "r", fee: "y", r: "y" }), "Paid. Reservation required.");
  assert.equal(first({ k: "r", r: "y" }), "Reservation required. Fee unknown.");
  assert.equal(first({ fee: "y", r: "a" }), "Paid. Takes reservations.");
  assert.equal(first({ fee: "y" }), "Paid. Reservations unknown.");
  assert.equal(first({ r: "a" }), "Takes reservations. Fee unknown.");
  assert.equal(first({ k: "h", hb: 1 }), "Hiker-biker. Details unknown.");
});

test("a site nobody describes is one line; missing water is said, missing toilets and showers are left out", () => {
  assert.deepEqual(campsiteWords(site(), NOON), { title: "Campsite", lines: ["Details unknown."], website: undefined });
  assert.deepEqual(lines({ t: "n", s: "y" }), ["Details unknown.", "Water unknown. No toilets. Showers."]);
  assert.deepEqual(lines({ fee: "y", w: "n" }).slice(1), ["No water."]);
});

test("limits and a rounded point are said", () => {
  assert.deepEqual(lines({ fee: "y", r: "y", w: "p", ws: "s", g: 1, pm: 1, nt: 2, ap: 1 }).slice(1), ["Drinking water.", "Water in season only.", "Groups only. Permit needed. Two nights.", "Pin is approximate."]);
});

test("as a ride's detour: its kind and water in a line, groups-only sites left out, and which are not for tonight", () => {
  const places = (facts: Partial<Campsite>, day = "2026-07-01") => campsiteNearestPlaces([site(facts)], new Date(`${day}T17:00:00Z`));
  const canal = { k: "h", n: "Marble Quarry", hb: 1, fee: "n", r: "n", w: "t", ws: "c", t: "y" } as const;
  assert.deepEqual(places(canal), [{ id: "n1", kind: "water", point: [-77.24, 39.03], title: "Marble Quarry", details: ["Hiker-biker. Free. First come.", "Treat the water."], hikerBiker: true }]);
  assert.deepEqual(places(canal, "2026-12-23")[0].details, ["Hiker-biker. Free. First come.", "Water off until mid-April."]);
  assert.deepEqual(places({ g: 1 }), []);
  assert.deepEqual([places({})[0].title, places({})[0].details, places({})[0].notTonight], ["Campsite", ["Details unknown."], undefined]);
  assert.deepEqual([places({ k: "r", fee: "y", r: "y" })[0].details, places({ r: "y" })[0].notTonight], [["Paid. Reservation required.", "Water unknown."], "Reservation required."]);
  assert.deepEqual([places({ pm: 1 })[0].details, places({ pm: 1 })[0].notTonight], [["Details unknown.", "Permit needed."], "Permit needed."]);
  assert.equal(places({ r: "a" })[0].notTonight, undefined, "takes reservations, needs none");
  const seasons = (h: string) => ["2026-03-29", "2026-03-30", "2026-07-01", "2026-11-30", "2026-12-01"].map((day) => places({ h }, day)[0].notTonight === "Closed now.");
  assert.deepEqual(seasons("Mar 30-Nov 30"), [true, false, false, false, true]);
  assert.deepEqual(seasons("Apr-Oct"), [true, true, false, true, true]);
  assert.deepEqual(seasons("by request"), [false, false, false, false, false], "hours that cannot be read claim nothing");
});

test("closed for the season it says so, on the card and in the detour's row", () => {
  const apr = site({ fee: "y", h: "Apr-Oct" });
  const said = (day: string) => [campsiteWords(apr, new Date(`${day}T17:00:00Z`)).lines.at(-1), campsiteNearestPlaces([apr], new Date(`${day}T17:00:00Z`))[0].details.at(-1)];
  assert.ok(said("2026-12-23").every((s) => /^Closed now\. .*Apr.*Oct/.test(s ?? "")), String(said("2026-12-23")));
  assert.ok(said("2026-07-01").every((s) => /^(?!Closed).*Apr.*Oct/.test(s ?? "")), String(said("2026-07-01")));
});

test("the file is read, a broken row or file is not", async () => {
  assert.equal(parseCampsites({}), null);
  assert.deepEqual(parseCampsites({ points: [null, { id: "a" }, { ...site(), k: "z" }, site()] }), [site()]);
  assert.equal(await loadCampsites("/x", async () => ({ ok: false, json: async () => ({}) })), null);
  assert.equal(await loadCampsites("/x", () => Promise.reject(new Error("offline"))), null);
});

test("every committed campsite can be shown", () => {
  const doc = JSON.parse(readFileSync(new URL("../amenity-data/campsites.json", import.meta.url), "utf8")) as { points: unknown[] };
  const campsites = parseCampsites(doc)!;
  assert.equal(campsites.length, doc.points.length);
  assert.ok(campsites.length > 200);
  for (const c of campsites) {
    const words = campsiteWords(c, NOON);
    assert.ok(words.title && words.lines.length > 0 && words.lines.length <= 6, c.id);
  }
});

test("the tent has a dark body inside a white edge, nothing outside it", () => {
  const icon = campsiteIcon(2);
  const at = (x: number, y: number) => [...icon.data.slice((Math.round(y * icon.width) * icon.width + Math.round(x * icon.width)) * 4)].slice(0, 4);
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(CAMPSITE_COLOUR.slice(i, i + 2), 16));
  assert.deepEqual(at(0.5, 0.35), [r, g, b, 255], "the tent");
  assert.deepEqual(at(0.5, 0.8), [255, 255, 255, 255], "its door");
  assert.deepEqual(at(0.5, 0.9), [255, 255, 255, 255], "its edge");
  assert.equal(at(0.05, 0.1)[3], 0, "clear beside it");
});

test("the switch is off until turned on, and kept", () => {
  const kept = new Map<string, string>();
  const store = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v) };
  assert.equal(readCampsitesLayer(store), false);
  saveCampsitesLayer(true, store);
  assert.equal(readCampsitesLayer(store), true);
  saveCampsitesLayer(false, store);
  assert.equal(readCampsitesLayer(store), false);
});
