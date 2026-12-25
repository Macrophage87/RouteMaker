// The ride screen's labelled buttons, short notices and steady cue card (the UI review, 2026-10-28): the plain parts.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { cueParts } from "./cueShown.ts";
import { GAP_PX, ICON_GAP_PX, PILL_PX, ROUND_PX, WORD_PX, barOverlap, railFit } from "./railFit.ts";
import { RIDE_ICONS_KEY, WAKE_LOST, WAKE_SHORT, WAKE_STEPS, WAKE_UNAVAILABLE, phoneKind, readRideIconsOnly, wakeSaid, writeRideIconsOnly } from "./rideOutput.ts";
import { ROAD_CLOSED_NAME, ROAD_CLOSED_TEXT } from "./roadClosed.ts";
import { detourRowShown, type Nearby } from "./nearest.ts";
import { RESUME_HEADING, resumeHeading } from "./rideResume.ts";

const source = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");
const ride = source("../RideMode.tsx");
const roam = source("../RoamMode.tsx");
const css = source("../styles.css");
const sheets = source("../app/Sheets.tsx");

test("Go round: shown words that say what the press does, which start its name (WCAG 2.5.3)", () => {
  assert.equal(ROAD_CLOSED_TEXT, "Go round");
  assert.equal(ROAD_CLOSED_NAME, "Go round: road closed ahead");
  assert.ok(ROAD_CLOSED_NAME.startsWith(ROAD_CLOSED_TEXT));
});

test("the cue's big line names a street: a turn without one takes the next named turn after it", () => {
  assert.deepEqual(cueParts("Right, then immediately right onto Union Station Drive Northeast."), {
    head: "Right, then right onto Union Station Dr NE",
    rest: "",
  });
  assert.deepEqual(
    cueParts("Bear left onto the path, then immediately left onto Corregidor Street Northwest, then immediately right onto N Street Northwest."),
    { head: "Bear left onto the path, then left onto Corregidor St NW", rest: "Then right onto N St NW." },
  );
  // A named turn keeps its line; a "then" with no name stays in the small print; other small print is left as it is.
  assert.deepEqual(cueParts("Right onto 6th Street, then immediately bear left onto Rhode Island Avenue."), {
    head: "Right onto 6th St",
    rest: "Then bear left onto Rhode Island Ave.",
  });
  assert.deepEqual(cueParts("Right, then immediately left."), { head: "Right", rest: "Then left." });
  assert.deepEqual(cueParts("Busy crossing, signal."), { head: "Busy crossing", rest: "Signal." });
});

test("the cue card keeps its height: a two-line slot for the instruction, one line after it, a long street shrunk to fit", () => {
  assert.match(css, /\.ride \.cue-next \.cue-text \{\s*height: 3\.75rem;/);
  assert.match(css, /\.ride \.cue-next \.cue-text > \[aria-hidden\] \{[^}]*-webkit-line-clamp: 2;/);
  assert.match(css, /\.ride \.cue-next \.cue-more \{\s*min-height: 1\.25em;[^}]*-webkit-line-clamp: 1;/);
  // Large text fits the instruction to the card itself, unclamped.
  assert.match(css, /\.ride-large \.cue-next \.cue-text \{\s*height: auto;\s*display: block;/);
  assert.match(css, /\.ride-large \.cue-next \.cue-text > \[aria-hidden\] \{\s*display: inline;\s*overflow: visible;/);
  // Never under the ride's 20 px for street names (the owner, 2026-10-20), the small print and the weak-GPS rows too.
  assert.match(ride, /const CUE_TEXT_MIN_PX = 20;/);
  assert.match(css, /\.ride \.cue-more \{\s*font-size: 20px;\s*\}/);
  assert.match(css, /\.cue-sheet-list li \{[^}]*font-size: max\(20px, 1em\);/);
  assert.match(css, /\.cue-sheet-list li\.cue-sheet-next \{\s*font-size: max\(24px, 1\.2em\);/);
  assert.match(ride, /for \(let px = Math\.floor\(parseFloat\(getComputedStyle\(line\)\.fontSize\)\) - 1; px >= CUE_TEXT_MIN_PX; px -= 1\)/);
  // The small print is always there, empty too, so the card does not change height between cues: rendered in
  // RideNextStop.test.tsx ("the end with no side known").
});

test("the side buttons' words: under the round buttons where they fit, else 44 px pills, one column either way", () => {
  // Six buttons under: 6 x (56 + 18) + 5 x 6 = 474 px.
  assert.equal(railFit(474, 6), "under");
  assert.equal(railFit(473, 6), "pill");
  // The 311 and dock buttons are 4 px taller.
  assert.equal(railFit(474, 6, 1), "pill");
  assert.equal(railFit(0, 0), "under");
  assert.ok(PILL_PX >= 44 && ROUND_PX >= 44 && WORD_PX > 0 && GAP_PX > 0);
  // One column, in order, at every size: no wrap into a second column (Large text did that before).
  assert.match(css, /\.ride-rail \{[^}]*flex-direction: column;\s*flex-wrap: nowrap;/);
  assert.doesNotMatch(css, /wrap-reverse/);
  assert.match(css, /\.ride \.ride-rail-pill \.ride-round,\s*\.ride \.ride-rail-pill \.ride-311-button \{[^}]*height: 44px;/);
  // Each button's word, its name unchanged; Roam's three too, and no button added to Roam.
  for (const word of ["Locate", "Text", "Share live", "Detour", "Dock", "Topo", "Settings"]) {
    assert.match(ride, new RegExp(`<span className="ride-word" aria-hidden="true">\\{(?:t|railWord)\\("${word}"\\)\\}</span>`), word);
  }
  assert.match(ride, /<span className="ride-word" aria-hidden="true">\{RIDE_SETTINGS_TEXT\}<\/span>/);
  assert.match(ride, /<span className="ride-word" aria-hidden="true">\{EASE_WORD\[which\]\}<\/span>/);
  assert.match(ride, /aria-label=\{follow \|\| everyone\?\.on \? t\("Where am I\?"\) : t\("Where am I\? The map stopped following you"\)\}/);
  assert.equal(roam.match(/className="ride-word"/g)?.length, 3);
  assert.equal(roam.match(/className=\{`ride-round/g)?.length ?? 0, 2);
  // More's bubbles: a column going up from More, not a row along the foot.
  assert.match(css, /\.ride-more-bubbles \{[^}]*flex-direction: column-reverse;/);
});

test("icons only on the side buttons (Stephen 2026-10-29): off by default, kept on this device, the names unchanged", () => {
  const kept = new Map<string, string>();
  const store = { getItem: (key: string) => kept.get(key) ?? null, setItem: (key: string, value: string) => void kept.set(key, value) };
  assert.equal(readRideIconsOnly(store), false);
  writeRideIconsOnly(true, store);
  assert.equal(kept.get(RIDE_ICONS_KEY), "1");
  assert.equal(readRideIconsOnly(store), true);
  writeRideIconsOnly(false, store);
  assert.equal(readRideIconsOnly(store), false);
  assert.equal(readRideIconsOnly(null), false);
  // Without words the buttons stay round longer: six round ones need 6 x 56 + 5 x 12 = 396 px, else 44 px circles.
  assert.equal(railFit(396, 6, 0, true), "under");
  assert.equal(railFit(395, 6, 0, true), "pill");
  assert.equal(railFit(396, 6), "pill");
  assert.ok(ICON_GAP_PX >= GAP_PX);
  // Ride and Roam mark the rail; the words go from the screen only, each button keeps its aria-label.
  assert.match(roam, /const railFit = useRailFit\(railRef, iconsOnly\);/);
  assert.match(ride, /const \{ fit: railFit, moved: railMoved \} = useRailFitMoves\(railRef, iconsOnly, railMovable\);/);
  for (const mode of [ride, roam]) {
    assert.match(mode, /\$\{iconsOnly \? " ride-rail-icons" : ""\}/);
  }
  assert.match(css, /\.ride \.ride-rail-icons \.ride-word \{\s*display: none;\s*\}/);
  assert.match(css, /\.ride-rail-icons\.ride-rail-under \{[^}]*gap: 12px;/);
  assert.match(css, /\.ride \.ride-rail-icons\.ride-rail-pill \.ride-round,[^{]*\{[^}]*width: 44px;[^}]*border-radius: 50%;/);
  // One switch in Settings > Display.
  assert.match(sheets, /<IconsOnlyRow \/>/);
  assert.match(sheets, /writeRideIconsOnly\(!on\)/);
});

test("toasts across the map's top, over the side buttons, never cut behind them; their lines kept", () => {
  assert.match(css, /\.ride-toast \{\s*top: 8px;\s*right: 12px;\s*bottom: auto;\s*left: 12px;\s*z-index: 2;/);
  assert.match(css, /\.ride-toast p \{\s*margin: 0;\s*white-space: pre-line;/);
  assert.match(ride, /shown: whereAmIShown\(modelRef\.current, state, milesRef\.current, arrivingAt\)/);
  assert.match(ride, /showToast\(walk \? walk\.shown : where!\.shown\.join\("\\n"\)\)/);
});

test("the screen-on note: one line, the steps for the rider's own phone, the whole of it said", () => {
  assert.equal(WAKE_SHORT, "Screen may sleep: keep it on.");
  assert.equal(phoneKind({ userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)" }), "ios");
  assert.equal(phoneKind({ userAgent: "Mozilla/5.0 (Macintosh)", platform: "MacIntel", maxTouchPoints: 5 }), "ios");
  assert.equal(phoneKind({ userAgent: "Mozilla/5.0 (Linux; Android 14; Pixel 8)" }), "android");
  assert.equal(phoneKind({ userAgent: "Mozilla/5.0 (X11; Linux x86_64)" }), "other");
  assert.equal(phoneKind(undefined), "other");
  assert.doesNotMatch(WAKE_STEPS.android, /iPhone/);
  // The menu names show in bold; the voice and screen readers get them without the marks.
  assert.match(WAKE_STEPS.ios, /\*\*Auto-Lock\*\*, \*\*Never\*\*/);
  assert.equal(wakeSaid(WAKE_UNAVAILABLE, "ios"), `${WAKE_UNAVAILABLE} On an iPhone: Settings, Display & Brightness, Auto-Lock, Never.`);
  assert.equal(wakeSaid(WAKE_LOST, "android"), `${WAKE_LOST} On Android: Settings, Display, Screen timeout, the longest time.`);
  assert.equal(wakeSaid("", "ios"), "");
  // Ride mode and Roam show it the same way.
  assert.match(ride, /<ScreenSleepNote note=\{wakeNote\} kind=\{phone\} \/>/);
  assert.match(roam, /<ScreenSleepNote note=\{wakeNote\} kind=\{phone\} \/>/);
  const note = source("../ScreenSleepNote.tsx");
  assert.match(note, /<span aria-hidden="true">\{WAKE_SHORT\}<\/span>\s*<span className="visually-hidden">\{wakeSaid\(note, kind\)\}<\/span>/);
  assert.match(note, /<MenuStep text=\{WAKE_STEPS\[kind\]\} \/>/);
  assert.match(note, /aria-expanded=\{open\}\s+aria-controls=\{stepsId\}\s+aria-label=\{t\("How to keep the screen on"\)\}/);
});

test("detour rows: the place's own name, how far, ahead or behind; the kind's buttons give way once one is picked", () => {
  const item = (name: string | undefined, title: string): Nearby => ({
    place: { id: "n1", kind: "water", point: [0, 0], title, ...(name ? { name } : {}), details: ["Bottle filler."] },
    distanceM: 805,
    timeS: 300,
    byBike: true,
  });
  assert.equal(detourRowShown(item("Peirce Mill", "Drinking water, Peirce Mill"), "behind"), "Peirce Mill · 0.5 mi (0.8 km) behind");
  assert.equal(detourRowShown(item(undefined, "Drinking water"), "ahead"), "Drinking water · 0.5 mi (0.8 km) ahead");
  assert.equal(detourRowShown(item("Peirce Mill", "Drinking water, Peirce Mill"), null), "Peirce Mill · 0.5 mi (0.8 km)");
  assert.match(ride, /\{detourKind === null \? \(\s*<div className="actions nearest-kinds" ref=\{detourKinds\}>/);
  assert.match(ride, /aria-label=\{t\("Change what to find"\)\}/);
  // The help line is for screen readers only now; each row's whole line too.
  assert.match(ride, /<p className="visually-hidden">\{DETOUR_HELP\}<\/p>/);
  assert.match(ride, /<span className="visually-hidden">\{nearbyText\(item\)\}<\/span>/);
});

test("the ride's settings: one line on the risk in view, the rest under About Ride mode", () => {
  assert.match(ride, /<p className="hint">\{RIDE_SAFETY_SHORT\}<\/p>\s*<details className="ride-safety-more">\s*<summary>\{t\("About Ride mode"\)\}<\/summary>\s*<ul className="hint setting-info-list">\s*\{RIDE_SAFETY\.map/);
  assert.match(ride, /export const RIDE_SAFETY_SHORT = t\("Ride with care: the route can have mistakes\."\);/);
});

test("Resume names the ride where it can, and its buttons are full-size targets", () => {
  assert.equal(resumeHeading("Union Station"), "Resume your ride to Union Station?");
  assert.equal(resumeHeading(null), RESUME_HEADING);
  assert.match(css, /\.resume-ride-dialog \.closure-choices button,\s*\.same-ride-dialog \.closure-choices button \{\s*min-height: 44px;/);
  // Start first and a closure come up ahead too (the v0.26.0 accessibility review): their buttons were 35 px.
  assert.match(css, /\.start-first-dialog \.closure-choices button,\s*\.sudden-closure-dialog \.closure-choices button,\s*\.resume-ride-dialog[^{]*\{\s*min-height: 44px;/);
});

test("the rail starts below the ride group's bar where the bar is over it, so Send alert never covers its top button", () => {
  const rail = { top: 200, bottom: 760, left: 322, right: 378 };
  // The 390 px case from the v0.15.2 end-to-end pass: Send alert at y 230-294 over the rail's right column.
  assert.equal(barOverlap(rail, { top: 230, bottom: 294, left: 180, right: 378 }), 94);
  // No bar, a bar above the rail, or a bar left of it: nothing to clear.
  assert.equal(barOverlap(rail, null), 0);
  assert.equal(barOverlap(rail, { top: 120, bottom: 190, left: 180, right: 378 }), 0);
  assert.equal(barOverlap(rail, { top: 230, bottom: 294, left: 10, right: 300 }), 0);
  // A hidden bar measures nothing.
  assert.equal(barOverlap(rail, { top: 0, bottom: 0, left: 0, right: 0 }), 0);
  // The rail's room shrinks by the overlap, so a full column turns to pills rather than reaching under the bar.
  const src = readFileSync(new URL("./railFit.ts", import.meta.url), "utf8");
  assert.match(src, /const available = element\.clientHeight - clear;\s*\/\/[^\n]*\n\s*const buttons = items\.length \+ Math\.min\(movedShown\.current, movable\);\s*const fitNow = railFit\(available, buttons, large, iconsOnly\);/);
  // A card that grows (Large text) moves the bars by a property on the page: measured again (v0.22.0).
  assert.match(src, /cardMoved\?\.observe\(app!, \{ attributes: true, attributeFilter: \["style"\] \}\);/);
  // Every group bar counts, and one that comes after the rail is measured too.
  assert.match(src, /document\.querySelectorAll\("\.ride-group-bar"\)/);
  assert.match(src, /barsChanged\?\.observe\(element\.closest\("\.app"\) \?\? document\.body, \{ childList: true, subtree: true \}\);/);
});

test("short of room even for pills, Text then Share live move into More, so the rest keep 44 px (Stephen 2026-11-07)", async () => {
  const { railMoves, railLeastPx } = await import("./railFit.ts");
  // A Mass Ride with Large text at 360x640: 232 px under Send alert for six buttons (294 px as pills).
  assert.equal(railLeastPx(6), 294);
  assert.equal(railMoves(294, 6, 2), 0);
  assert.equal(railMoves(232, 6, 2), 2);
  assert.equal(railMoves(244, 6, 2), 1);
  // Only Text can move (no Share live): one moves, even where the rest still do not fit.
  assert.equal(railMoves(100, 6, 1), 1);
  assert.equal(railMoves(100, 6, 0), 0);
  const ride = readFileSync(new URL("../RideMode.tsx", import.meta.url), "utf8");
  assert.match(ride, /const railMovable = onBroadcast && !ride\.arrived \? 2 : 1;/);
  assert.match(ride, /\{!textInMore && textButton\}/);
  assert.match(ride, /\{onBroadcast && !ride\.arrived && !broadcastInMore && broadcastButton\}/);
  // In More, first, beside the button that opens it.
  assert.match(ride, /className="ride-more-bubbles" role="group" aria-label=\{RIDE_MORE_NAME\} hidden=\{!moreOpen\}>\s*\{textInMore && textButton\}\s*\{onBroadcast && !ride\.arrived && broadcastInMore && broadcastButton\}/);
});
