// "Go riding fixes" (v0.7.0 plan, Stephen 2026-10-15) as the page wires them: track-up by default, the
// always-visible End with Undo, and 311 in one tap with the note after. The words and the engine are
// tested in navigate.test.ts, rideOutput.test.ts and report311.test.ts; this holds the wiring.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const source = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");
const app = source("../App.tsx");
const ride = source("../RideMode.tsx");
const map = source("../MapView.tsx");
const css = source("../styles.css");

test("1. track-up by default, the compass's choice remembered on this device", () => {
  assert.match(app, /const \[headingUp, setHeadingUpState\] = useState\(\(\) => readHeadingUp\(\)\);/);
  assert.match(app, /writeHeadingUp\(on\);\s*setHeadingUpState\(on\);/);
  // The one control: the compass on the map (Stephen 2026-11-03: "Turn the map to my heading is already established
  // with the compass"); the settings popup's switch is gone.
  assert.doesNotMatch(ride, /Turn the map to my heading"\)/);
  assert.match(ride, /className="ride-compass" aria-pressed=\{!headingUp\}[^>]*onClick=\{\(\) => onHeadingUp\(!headingUp\)\}/);
  // Until a heading comes, the phone's compass (lib/compassHeading.ts) or else north-up; north-up again once the ride is over.
  assert.match(map, /props\.headingUp && compassDeg\.current !== null\s*\? compassDeg\.current\s*: props\.headingUp && following\.current\s*\? map\.getBearing\(\)\s*: 0/);
  assert.match(map, /if \(following\.current && map\.getBearing\(\) !== 0\) map\.easeTo\(\{ bearing: 0, padding: NO_PADDING, duration: 0 \}\)/);
  // Turning the map never moves the keyboard focus: the follow camera calls no focus().
  const follow = map.slice(map.indexOf("// Ride mode's \"you\" marker and the follow camera."), map.indexOf("// A pan or a turn of the map by hand"));
  assert.ok(follow.length > 100);
  assert.doesNotMatch(follow, /\.focus\(/);
});

// End ride (a slide, then Done), the ride's summary and Keep riding: rendered in endRide.test.tsx and goLeaveRoute.test.tsx.
test("6. End ride stays in view and the ride's summary fits the screen (styles.css, which a DOM in Node does not lay out)", () => {
  // Kept in view as the card scrolls, at every size and in Large text.
  assert.match(css, /\.ride-top \{\s*position: sticky;\s*\/\*[^*]*\*\/\s*top: -10px;/);
  assert.doesNotMatch(css, /\.ride-big \.ride-(top|end)[^{]*\{[^}]*display: none/);
  // Fits the screen (the owner, 2026-10-20: "scaled to fill the page, not go over"): a max height of the screen, the
  // figures scrolling only inside it. Plain vh first, for WebViews without dvh (Android 7 and up).
  assert.match(css, /\.ride-summary \{[^}]*max-height: calc\(100dvh - 16px - env\(safe-area-inset-top\) - env\(safe-area-inset-bottom\)\);[^}]*display: flex;/);
  assert.match(css, /\.ride-summary \{[^}]*max-height: calc\(100vh - 16px\);\s*max-height: calc\(100dvh/);
  assert.match(css, /\.ride-summary-body \{[^}]*min-height: 0;\s*overflow-y: auto;/);
  // Large text always (the owner, 2026-10-20: "Just use large for everything"), its small print never under 16 pt.
  assert.match(css, /\.ride-summary-figures dt,[^{]*\{\s*font-size: 16pt;/);
});

test("3. 311: one tap logs the pick (and sends it where the server has DC's key); no note in a ride (2026-10-21)", () => {
  const pick = ride.slice(ride.indexOf("const pick311 = (kind: ReportKind) => {"), ride.indexOf("// An answer the rider asked for"));
  assert.ok(pick.length > 100);
  assert.match(pick, /const entry = report311Log\(\)\.add\(kind, place\);/);
  assert.match(pick, /if \(serverOn311 && entry\.where === "dc"\)/);
  assert.match(pick, /sendReport311\(window\.location\.origin, kind, place, entryText\(entry\)\)/);
  assert.match(pick, /if \(result === "sent"\) report311Log\(\)\.setReported\(entry\.id, true\);/);
  // DC's answer lost (dc311_unknown): the rider is told to check, never invited to send it again.
  assert.match(pick, /result === "maybe_sent" \? REPORT_MAYBE_SENT : loggedSaid\(entry\)/);
  assert.match(pick, /tell311\(loggedSaid\(entry\)\)/);
  assert.doesNotMatch(ride, /smsHref|sms:/, "no text message: DC's text line answers only Welcome (2026-10-20)");
  // The confirmation line under the button, and nothing to type: a rider is riding (Stephen, 2026-10-21).
  // Review F4: the line clears after SAID_311_MS, held while focused or hovered (the spread handlers).
  assert.match(ride, /<div className="ride-311-said" \{\.\.\.said311Timer\.hold\}>\s*\{\/\*[^*]*\*\/\}\s*<p>\{said311\}<\/p>\s*<\/div>/);
  assert.doesNotMatch(ride, /Add a note|Note311|setNote/);
});

test("F1. Start unlocks the voice synchronously in the press, before the closure check's await", () => {
  const start = app.slice(app.indexOf("const startRideNoted = (note: string) => {"), app.indexOf("// An opened file is checked at once"));
  assert.ok(start.length > 100);
  // The handler itself is not async: nothing it does before the unlock can yield the gesture.
  assert.doesNotMatch(start, /const startRideNoted = async/);
  assert.match(app, /const startRideChecked = \(\) => sameRideFirst\(\(\) => startRideNoted\(""\), false, undefined, true\);/);
  const prime = start.indexOf("primeRideVoice(ridePrefs)");
  assert.ok(prime > 0, "Start unlocks the voice itself");
  assert.ok(prime < start.indexOf("checkThen("), "the unlock comes before the check");
  assert.doesNotMatch(start.slice(0, prime), /await/);
  // The unlock is silent; "Ride started." is said by the ride that does start, after the check or
  // "Ride it anyway" (re-check: never said before a closure is found, always said for the ride).
  // (primeRideVoice's silent unlock: src/rideStart.test.ts.)
  assert.match(start, /startRide\(false\)/);
  assert.doesNotMatch(start, /startRideGesture/);
  assert.match(app, /if \(!unlocked\) startRideGesture\(prefs, walksLine\(route\), route\.preset === "run"\);/);
  // A slow check is said politely.
  assert.match(start, /window\.setTimeout\(\(\) => announce\(CHECKING_CLOSURES\), CLOSURE_SLOW_MS\)/);
});

test("Ride settings in reach: More at the end of the side buttons opens them just under the top row (the owner, 2026-10-18; More 2026-10-24)", () => {
  const top = ride.slice(ride.indexOf("<div ref={topRef} className="), ride.indexOf("{docking ? (\n          <RebalanceDockCard"));
  // The top row: End ride, then Road closed ahead (the owner, 2026-10-19: "switch end ride and road closed"); Settings is no longer there.
  assert.doesNotMatch(top, /RIDE_SETTINGS_TEXT/);
  assert.ok(top.indexOf("endName") > 0 && top.indexOf("endName") < top.indexOf("ROAD_CLOSED_NAME"));
  assert.match(top, /\{!walking && !ride\.arrived && \(\s*<button type="button" className="secondary ride-road-closed" onClick=\{roadClosed\} aria-label=\{ROAD_CLOSED_NAME\} title=\{ROAD_CLOSED_NAME\}>/);
  // Road closed keeps its words at every size (the owner, 2026-10-20: "make everything have the big button").
  assert.match(top, /<span className="ride-top-label">\{ROAD_CLOSED_TEXT\}<\/span>/);
  // No size query hides it: none of the @container blocks (the Plan bar's, Load route's) names a ride's control.
  assert.doesNotMatch(css, /\.ride-top-label \{\s*position: absolute;/);
  const blocks = [...css.matchAll(/@container[^{]*\{((?:[^{}]*\{[^}]*\})+)\s*\}/g)].map((m) => m[1]);
  assert.ok(blocks.length > 0);
  assert.ok(blocks.every((block) => !/\.ride-/.test(block)));
  // The settings are a popup, not in the card's scroll (Stephen 2026-11-03: "Settings should be a popup, not in a
  // scroll"): the platform's modal <dialog>, outside the top row, its heading taking the focus as it opens.
  assert.doesNotMatch(top, /settingsPanel|RideSettingsFields/);
  const dialog = ride.slice(ride.indexOf("<dialog\n        ref={settingsPanel}"), ride.indexOf("</dialog>", ride.indexOf("ref={settingsPanel}")));
  assert.match(dialog, /className="ask-dialog ride-settings-dialog"\s+aria-labelledby=\{`\$\{settingsId\}-settings-title`\}\s+data-idle-close\s+onClose=\{settingsClosed\}/);
  assert.match(ride, /if \(settingsOpen && !dialog\.open\) \{\s*dialog\.showModal\?\.\(\);\s*settingsTitle\.current\?\.focus\(\);\s*\} else if \(!settingsOpen && dialog\.open\) dialog\.close\(\);/);
  // Two pickers (what each level says behind an (i)), so it fits a phone; Done, a tap outside, Escape or the screen left
  // alone close it, and the focus goes back to the Settings bubble (or to More, the bubbles closed).
  assert.match(dialog, /<RideSettingsFields prefs=\{prefs\} onChange=\{onPrefs\} idBase=\{settingsId\} compact \/>/);
  // Colors and Units too, the same pickers as Settings > Display (Stephen 2026-11-03: "switch to metric or dark modes
  // from these settings"); Units saves to the account first, as there, and in a ride switches at once with no reload
  // ("Change should happen immediately"), the cue's words turned round and the page reloaded once the ride is done.
  assert.match(dialog, /<ThemeSetting idBase=\{`\$\{settingsId\}-display`\} \/>\s*<ContrastRow idBase=\{`\$\{settingsId\}-contrast`\} \/>\s*<UnitsSetting idBase=\{`\$\{settingsId\}-display`\} saveNow=\{saveSettingsNow\} inRide \/>/);
  assert.match(source("../DisplaySettings.tsx"), /const on = useSyncExternalStore\(subscribePalette, accessibilityOn\);/);
  assert.match(source("../DisplaySettings.tsx"), /if \(inRide\) \{\s*void switchUnitsInRide\(next, saveNow\)/);
  assert.match(ride, /const unitsNow = useSyncExternalStore\(subscribeUnits, units\);/);
  assert.match(ride, /const cueShown = \{ \.\.\.cueWords, head: unitsFirst\(cueWords\.head\), rest: unitsFirst\(cueWords\.rest\) \};/);
  assert.match(ride, /const fitKey = `\$\{unitsNow\}\|/);
  assert.match(source("../App.tsx"), /\} else backToRideOpener\(\);\s*(\/\/[^\n]*\n\s*)+reloadIfUnitsOwed\(\);/);
  assert.match(source("../App.tsx"), /onPrefs=\{changeRidePrefs\}\s+saveSettingsNow=\{saveSettingsNow\}/);
  assert.match(dialog, /if \(event\.target === event\.currentTarget\) event\.currentTarget\.close\(\);/);
  // Its contents fill it (the padding is theirs), so only a tap on the dim map around it is the dialog's own.
  assert.match(css, /\.ask-dialog\.ride-settings-dialog \{[^}]*padding: 0;/);
  assert.match(css, /\.ride-settings-body \{\s*padding: 16px;/);
  // The screen behind is inert while it shows: the cues are said from inside it, a cue said before it opened not again.
  assert.match(dialog, /<div className="ride-settings-body">\s*\{settingsOpen && <PopupLiveRegions polite=\{polite\} assertive=\{assertive\} \/>\}/);
  assert.match(ride, /const fresh = \(said: \{ text: string; count: number \}, was: number\) => \(said\.count === was \? \{ text: "", count: said\.count \} : said\);/);
  assert.match(dialog, /onClick=\{\(\) => settingsPanel\.current\?\.close\(\)\}>\s*\{t\("Done"\)\}/);
  assert.match(ride, /settingsBubble\.current\?\.focus\(\);\s*if \(document\.activeElement !== settingsBubble\.current\) settingsButton\.current\?\.focus\(\);/);
  // More: the last side button, a disclosure of its bubbles; the last bubble, Settings, opens its popup.
  const rail = ride.slice(ride.indexOf("<div ref={railRef} className={`ride-rail"), ride.indexOf("{/* The bottom panel"));
  assert.match(rail, /ref=\{settingsButton\}\s+className="ride-round ride-settings-button"\s+aria-label=\{RIDE_MORE_NAME\}\s+title=\{RIDE_SETTINGS_TEXT\}\s+aria-expanded=\{moreOpen\}\s+aria-controls=\{`\$\{settingsId\}-more`\}/);
  assert.match(rail, /ref=\{settingsBubble\}\s+className="ride-round ride-settings-bubble"\s+aria-label=\{RIDE_SETTINGS_TITLE\}\s+title=\{RIDE_SETTINGS_TITLE\}\s+aria-haspopup="dialog"\s+aria-controls=\{`\$\{settingsId\}-settings`\}/);
  assert.match(rail, /<Icon name="gear" size=\{24\} \/>\s*<span className="ride-word" aria-hidden="true">\{t\("Settings"\)\}<\/span>\s*<\/button>(\s*<\/div>){4}\s*$/);
  assert.match(ride, /export const RIDE_SETTINGS_TEXT = t\("More"\);/);
  assert.doesNotMatch(rail, /ride-round ride-road-closed/);
  // One copy of the settings: the fold at the bottom is gone.
  assert.equal(ride.match(/<RideSettingsFields prefs=\{prefs\}/g)?.length, 1);
  assert.doesNotMatch(ride, /<summary>Ride settings<\/summary>/);
  // One line (the owner, 2026-10-20): where the corner does not fit beside the buttons, measured, it is hidden from
  // view (kept for screen readers) and the light times show just under the row.
  assert.match(css, /\.ride-top \{[^}]*flex-wrap: nowrap;/);
  assert.match(css, /\.ride-top\.ride-corner-tight \.ride-heading \{\s*position: absolute;/);
  assert.match(ride, /setCornerFits\(need <= room\);/);
  // "Ride mode" itself is never shown, only said (the owner, 2026-10-20: "People know it's ride mode anyway").
  assert.match(ride, /className=\{`\$\{light && cornerFits \? "ride-top" : "ride-top ride-corner-tight"\}/);
  // Then the two buttons share the whole row (the owner, 2026-10-20).
  assert.match(css, /\.ride-top\.ride-corner-tight \.ride-top-actions > \* \{\s*flex: 1 1 auto;\s*min-width: min-content;/);
  // End ride and Go round on one line (the owner, 2026-10-31: "end ride and go around should share a line"): the
  // row never wraps, the words wrap inside each button, and only a word wider than its button stacks them, measured.
  assert.match(css, /\.ride-top-actions \{\s*display: flex;\s*flex-wrap: nowrap;/);
  assert.match(css, /\.ride-top\.ride-corner-tight \.ride-slide-text \{\s*white-space: normal;/);
  assert.match(css, /\.ride-top\.ride-top-stack \.ride-top-actions \{\s*flex-wrap: wrap;/);
  assert.match(ride, /const overflows = over\(\);/);
  // A word too wide for its half makes the words smaller, a step at a time to half size, before they stack (the
  // owner, 2026-10-31: "Reduce the font size in that case").
  assert.match(ride, /for \(let fit = 1; over\(\) && fit > least \+ 0\.001; \) \{\s*fit = Math\.max\(least, Math\.round\(\(fit - TOP_FIT_STEP\) \* 100\) \/ 100\);\s*top\.style\.setProperty\("--ride-top-fit", String\(fit\)\);/);
  assert.match(ride, /shrink\(TOP_FIT_MIN\);/);
  assert.match(ride, /const TOP_FIT_MIN = 0\.5;/);
  assert.match(css, /font-size: calc\(1\.2rem \* var\(--ride-top-fit, 1\)\);/);
  assert.match(css, /font-size: calc\(1rem \* var\(--ride-top-fit, 1\)\);/);
  assert.match(ride, /setStacked\(overflows\);/);
  assert.match(ride, /\$\{stacked \? " ride-top-stack" : ""\}/);
  assert.match(ride, /\{light && !cornerFits && \(\s*<p className="ride-light-below" aria-hidden="true">/);
});

test("End ride in Plan keeps the plan and its routes; part way it starts where the rider is, and Undo takes that back", () => {
  const endRide = app.slice(app.indexOf("const endRide = useCallback("), app.indexOf("const undoEndRide = () => {"));
  // Nothing about the plan is cleared: the points, the answer and its routes stay for the planner shown again.
  assert.doesNotMatch(endRide, /setPoints\(|setAnswer\(|forgetDrawn\(|setChoice\(/);
  // Part way: one edit of the points (re-planned as any edit is), a loop turned off as its finish is now a point.
  // In Go nothing is set up again (the owner, 2026-10-20): only Plan's ride moves the plan's start.
  assert.match(endRide, /if \(endedIn !== "go" && after && after !== "no-fix" && after\.points\.length >= 2 && start\?\.route\.preset !== "rebalance"\) \{/);
  assert.match(endRide, /commit\(from, ride\.dials\.loop \? \{ \.\.\.ride, dials: \{ \.\.\.ride\.dials, loop: false \} \} : undefined\);/);
  // The ride's own fix (planAfterEnd), never a trip's riding leg; the ride's figures with it.
  // Without a loop's shape point, which the rider never placed (withoutShapes; the hunt, 2026-11-08, V1).
  assert.match(ride, /onEnd\(trip && !trip\.asPlanned \? null : withoutShapes\(planAfterEnd\(modelRef\.current, rideRef\.current, plan\.current\.points, plan\.current\.loop, Date\.now\(\)\)\), statsRef\.current, dockChosen\.current \? \{ name: dockChosen\.current, route: routeRef\.current, points: plan\.current\.points \} : null, riding\);/);
  assert.match(app, /if \(ended\.from && pointsRef\.current === ended\.from\) edits\.retract\(\);/);
});

test("ride card: fewer words on screen, the whole of them for screen readers (the owner, 2026-10-20)", () => {
  const ride = source("../RideMode.tsx");
  assert.match(ride, /<span className="visually-hidden">\{t\("In"\)\} <\/span>/, "\"In\" before the distance stays for screen readers");
  // One TimeToGo for both to-go times (the next stop and the end, lib/arrival.ts), its "about" and "arriving about" read.
  assert.equal((ride.match(/<span className="visually-hidden">\{t\("about"\)\} <\/span>/g) ?? []).length, 1, "\"about\" before the to-go time stays for screen readers");
  assert.equal((ride.match(/<TimeToGo seconds=/g) ?? []).length, 2, "both to-go times");
  // The full stop goes from the shown head only and the whole sentence is read: rendered in RideNextStop.test.tsx ("the end
  // with no side known").
});

test("Broadcast from a ride (Stephen 2026-10-24: \"Let people broadcast from a ride\"): a side button, Share ride's link, the ride going on", () => {
  // The button is made once (in the rail, or in More when the rail is short of room, v0.22.0).
  const rail = ride.slice(ride.indexOf("const broadcastButton = ("), ride.indexOf("{/* The bottom panel"));
  // A round side button as Roam's, on while this rider leads; not once arrived.
  assert.match(rail, /const broadcastButton = \(\s*<button\s+type="button"\s+className=\{`ride-round broadcast-hold\$\{broadcasting \? " ride-round-on" : ""\}`\}\s+onClick=\{broadcastInMore \? \(\) => fromMore\(\(\) => void broadcast\(\)\) : \(\) => void broadcast\(\)\}/);
  assert.match(rail, /\{onBroadcast && !ride\.arrived && !broadcastInMore && broadcastButton\}/);
  assert.match(rail, /<Icon name="broadcast" size=\{riders === null \? 24 : 20\} \/>/);
  // The count of riders, the leader included, is part of Broadcast (Stephen 2026-10-27), said in its name too.
  assert.match(rail, /\{riders !== null && \(\s*<span className="ride-round-count" aria-hidden="true">/);
  assert.match(rail, /\$\{riders === null \? "" : `\. \$\{countText\(riders\)\}`\}/);
  // The share sheet opens inside the press: nothing awaited before onBroadcast.
  assert.match(ride, /broadcastBusy\.current = true;\s*try \{\s*const said = await onBroadcast\(\);/);
  // App: Share ride's link (shareRoute(true)), the rider its leader; no new ride started.
  const fromRide = app.slice(app.indexOf("const broadcastFromRideNow = async"), app.indexOf("// Broadcast held beside Start"));
  assert.match(fromRide, /await shareRoute\(true, broadcastNav\)/);
  assert.doesNotMatch(fromRide, /startRide/);
  // Only the plan's own route, never Ride the rest's or a detour from Roam; one following another's link passes theirs
  // on (Stephen 2026-10-26: "allow participants to share that same code as well").
  assert.match(app, /onBroadcast=\{rideCanBroadcast \? broadcastFromRide : null\}/);
  // RideGroup's count goes to Broadcast, its own riders chip left out while riding; More > Riders opens its panel.
  assert.match(app, /riders=\{rideCanBroadcast && rideBroadcast && rideGroupLine \? rideRiders : null\}/);
  // The panel opened from More closes by its own Close, which the idle timer presses too.
  assert.match(source("../RideGroup.tsx"), /\{ridersElsewhere && \(\s*<button type="button" className="secondary ride-riders-close" data-idle-close aria-expanded=\{ridersOpen\}/);
  // Where the count is not on Broadcast (Roam, Plan) the riders chip is the person icon and a number, its words in its name only.
  assert.match(source("../RideGroup.tsx"), /className="chip ride-riders" aria-label=\{countText\(riders, !noLine\)\}.*\n\s*<Icon name="user" size=\{20\} \/>\s*<span aria-hidden="true">\{riders\}<\/span>/);
  // The chip is left out only while the count is on Broadcast: a Group Ride not broadcasting keeps its chip, so its
  // riders panel (who is where, Show me as a dot) can still be opened.
  assert.match(app, /onRiders=\{setRideRiders\}\s*ridersElsewhere=\{riding && rideCanBroadcast && rideBroadcast !== null\}\s*ridersAsk=\{ridersAsk\}/);
  assert.match(fromRide, /const followed = followedInRide\(\);\s*if \(followed\) return \(await passOn\(followed, broadcastNav\)\)\.said;/);
  assert.match(app, /const followedInRide = \(\) => followedLink\(\) \?\? rideStart\?\.passOn \?\? null;/);
  assert.match(app, /broadcasting=\{rideBroadcast\?\.leading === true\}/);
});

test("More on the ride screen (Stephen 2026-10-26): the route's changes and Settings as bubbles beside it, none in the settings", () => {
  // The settings holding none of the route's changes, the bubbles hidden until More is pressed (a disclosure), and a
  // press closing them with the focus on More: rendered in RideNextStop.test.tsx (2026-12-13).
  const rail = ride.slice(ride.indexOf("<div ref={railRef} className={`ride-rail"), ride.indexOf("{/* The bottom panel"));
  const bubbles = rail.slice(rail.indexOf('className="ride-more-bubbles"'));
  // Instead of stop N stays with the nearest places.
  assert.match(rail, /onClick=\{\(\) => changeStop\(nextStop, item\.place\)\}/);
  // More closed closes the settings too.
  assert.match(ride, /setMoreOpen\(false\);\s*setSettingsOpen\(false\);\s*if \(held\) settingsButton\.current\?\.focus\(\);/);
  // More alone is closed by the idle close (lib/idleRecentre.ts), so the Settings bubble is not pressed again after More
  // shut it.
  assert.equal(bubbles.match(/data-idle-close/g), null);
  // One side menu at a time: Detour, dock or 311 opened closes More's bubbles, and More opened closes them.
  assert.match(ride, /setMenu311\(which === "311"\);\s*if \(which\) \{\s*setMoreOpen\(false\);\s*setSettingsOpen\(false\);/);
  assert.match(ride, /if \(!moreOpen\) \{\s*openMenu\(null\);\s*setMoreOpen\(true\);/);
  // Bubbles hidden by the attribute even with their own display.
  assert.match(css, /\.ride-more-bubbles\[hidden\] \{\s*display: none;/);
});

test("Topo lines from More (Stephen 2026-10-26: \"allow topo lines to be toggled on and off during a ride\"): a bubble, icon only, Map layers' own switch", () => {
  const rail = ride.slice(ride.indexOf("<div ref={railRef} className={`ride-rail"), ride.indexOf("{/* The bottom panel"));
  const bubbles = rail.slice(rail.indexOf('className="ride-more-bubbles"'));
  // Always a bubble (it changes the map, not the route): not behind fixed or arrived, before Settings; a toggle with its full name.
  assert.match(bubbles, /className="ride-round ride-topo"\s+onClick=\{\(\) => fromMore\(\(\) => void toggleTopo\(\)\)\}\s+aria-label=\{TOPO_LINES_LABEL\}\s+aria-pressed=\{topoOn\}[\s\S]*?<Icon name="topo"[\s\S]*?ref=\{settingsBubble\}/);
  // The same state as Map layers' switch (lib/topoLines.ts); on only once the server has the contours, the reason said otherwise.
  assert.match(ride, /const topoOn = useTopoLines\(\);/);
  const toggle = ride.slice(ride.indexOf("const toggleTopo = async"), ride.indexOf("const ease = async"));
  assert.match(toggle, /if \(topoOn\) \{\s*setTopoLines\(false\);\s*answer\(RIDE_TOPO_OFF\);/);
  assert.match(toggle, /if \(ended\.current\) return;/, "nothing said after the ride ended");
  assert.match(toggle, /answer\(found === "offline" \? RIDE_TOPO_OFFLINE : TOPO_LINES_ROW_UNAVAILABLE\)/);
  assert.ok(toggle.indexOf("setTopoLines(true)") > toggle.indexOf('found !== "yes"'), "turned on only once found");
});
