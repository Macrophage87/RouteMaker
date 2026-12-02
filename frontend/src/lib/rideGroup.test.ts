// Mass Ride and Group Ride links: dots, freshness, sharing and alerts (v0.7.0 plan; lib/rideGroup.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import type { LonLat } from "./geo.ts";
import { loadLanguage, t } from "./i18n.ts";
import {
  ANSWERED_HERE_KEY,
  DWELL_M,
  DWELL_PAUSE_MS,
  HOME_PAUSE_M,
  answeredHere,
  forgetAnsweredHere,
  dotHeldBack,
  markAnsweredHere,
  nextDwell,
  ALERT_LABEL,
  ALERT_KINDS,
  ROAM_ALERT_KINDS,
  CONSENT_KEY,
  CONSENT_QUESTION,
  CONSENT_SHORT,
  RIDE_ROLES,
  ageWords,
  alertRefusal,
  alertText,
  awayWords,
  consentFor,
  countText,
  riderTotal,
  dotName,
  dotSaid,
  freshness,
  isRideLink,
  keepConsent,
  newAlerts,
  speakAlert,
  nearRoute,
  newToken,
  POST_EVERY_MS,
  POST_SLACK_MS,
  MIN_POST_GAP_MS,
  SLOWEST_PACE_MS,
  FASTEST_PACE_MS,
  postDue,
  paceMs,
  postSoonAfter,
  project,
  readRide,
  rideOf,
  ridersSaid,
  roleKey,
  roleOf,
  sendAlert,
  sendPosition,
  sendPositionRead,
  backoffMs,
  groupReads,
  readCovered,
  RETRY_MAX_MS,
  shareStop,
  shownDots,
  type RideAlert,
  type RideRole,
  meCounted,
  NOT_SENT,
  DOT_SHOWN_S,
} from "./rideGroup.ts";
import { newRideSecret, openValue, rideSeal, sealValue } from "./rideSeal.ts";
import {
  ALERT,
  DOT,
  DOTS_LAYER,
  HOLE,
  LEAD_LAYER,
  PULSE_LAYER,
  RIDER_LAYERS,
  ROLE_COLOURS,
  ROLE_SHAPES,
  dotFeatures,
  dotImage,
  dotImageId,
  dotImages,
  dotsLayers,
  insideBy,
  roleSwatchPoints,
  showRideDots,
} from "./rideDotsLayer.ts";
import { PALETTES, contrastRatio } from "../stressStyle.js";
import { baseSurfaces } from "../testSupport/baseSurfaces.ts";
import { VISIONS, deltaE2000, simulate } from "../testSupport/colourVision.ts";
import { readFileSync } from "node:fs";

// Spanish's catalog is fetched on choosing it (lib/i18n.ts loadLanguage), as the app does before it starts.
await loadLanguage("es");

// An east-west route about 3.4 km long.
const LINE: LonLat[] = Array.from({ length: 21 }, (_, i) => [-77.04 + i * 0.002, 38.9] as LonLat);

class Memory {
  map = new Map<string, string>();
  getItem(key: string) {
    return this.map.get(key) ?? null;
  }
  setItem(key: string, value: string) {
    this.map.set(key, value);
  }
}

test("only a Mass Ride or Group Ride link with a route is a ride", () => {
  assert.equal(isRideLink("mass-ride", LINE.slice(0, 2)), true);
  assert.equal(isRideLink("group-ride", LINE.slice(0, 2)), true);
  assert.equal(isRideLink("default", LINE.slice(0, 2)), false);
  assert.equal(isRideLink("mass-ride", LINE.slice(0, 1)), false);
});

test("everyone on the same link is on the same ride; another link is another", async () => {
  const secret = newRideSecret();
  const a = (await rideOf(secret))!.id;
  assert.match(a, /^[0-9a-f]{64}$/);
  assert.equal((await rideOf(secret))!.id, a);
  assert.notEqual((await rideOf(newRideSecret()))!.id, a);
  assert.match(newToken(), /^[0-9a-f]{32}$/);
  assert.notEqual(newToken(), newToken());
});

test("the answer is asked once per ride, kept with a token, and asked again after 12 hours", () => {
  const store = new Memory();
  const now = 1_000_000_000;
  assert.equal(consentFor("r1", now, store), null);
  const kept = keepConsent("r1", "yes", now, store);
  assert.equal(consentFor("r1", now + 1000, store)?.answer, "yes");
  // Turning it off keeps the same token and start.
  const off = keepConsent("r1", "no", now + 5000, store);
  assert.equal(off.token, kept.token);
  assert.equal(off.since, now);
  assert.equal(consentFor("r1", now + 12 * 3600_000, store), null);
  // A new ride after that: a new token.
  const again = keepConsent("r1", "yes", now + 13 * 3600_000, store);
  assert.notEqual(again.token, kept.token);
  assert.equal(CONSENT_QUESTION, "Show me as a dot to others on this ride?");
});

test("freshness: solid under 30 s, faded to 90 s, a ring to 2 min, then gone", () => {
  assert.equal(freshness(0), "fresh");
  assert.equal(freshness(29), "fresh");
  assert.equal(freshness(30), "faded");
  assert.equal(freshness(89), "faded");
  assert.equal(freshness(90), "ring");
  assert.equal(freshness(120), "ring");
  assert.equal(freshness(121), "gone");
});

test("ages are said in words", () => {
  assert.equal(ageWords(3), "just now");
  assert.equal(ageWords(44), "40 s ago");
  assert.equal(ageWords(61), "1 min ago");
  assert.equal(ageWords(185), "3 min ago");
  assert.equal(dotSaid(40), "Seen 40 s ago.");
});

test("dots are drawn within a quarter mile of the route only, aged since the poll", () => {
  const dots = [
    { lon: -77.03, lat: 38.9, age_s: 3 }, // newer than one poll (5 s): pulses
    { lon: -77.03, lat: 38.9025, age_s: 40 }, // about 280 m off
    { lon: -77.03, lat: 38.906, age_s: 5 }, // about 670 m off
    { lon: -77.02, lat: 38.9, age_s: 118 },
  ];
  assert.equal(nearRoute(LINE, [-77.03, 38.9025]), true);
  const shown = shownDots(LINE, dots, 0);
  assert.equal(shown.length, 3);
  assert.deepEqual(shown.map((d) => d.freshness), ["fresh", "faded", "ring"]);
  assert.equal(shown[0].pulse, true);
  assert.equal(shown[1].pulse, false);
  // Five seconds on, the 118 s dot is gone and the new one no longer pulses.
  const later = shownDots(LINE, dots, 5);
  assert.equal(later.length, 2);
  assert.equal(later[0].pulse, false);
});

test("the count and the nearest rider ahead are said on request", () => {
  assert.equal(countText(0), "No riders on the route yet");
  assert.equal(countText(0, false), "No riders yet");
  assert.equal(countText(1, false), "1 rider");
  assert.equal(countText(1), "1 rider on the route");
  assert.equal(countText(23), "23 riders on the route");
  const shown = shownDots(LINE, [
    { lon: -77.03, lat: 38.9, age_s: 12 },
    { lon: -77.01, lat: 38.9, age_s: 50 },
  ]);
  const me = project(LINE, [-77.034, 38.9]).alongM;
  const said = ridersSaid(shown, me);
  assert.match(said, /^2 riders on the route\. Nearest rider ahead, 0\.2 mi \(0\.3 km\), seen 10 s ago\.$/);
  // This rider counted too where the others see them (Stephen 2026-10-27: "include the leader").
  assert.match(ridersSaid(shown, me, null, true), /^3 riders on the route\. /);
});

test("the rider count takes in everyone on the ride: a leader alone is 1", () => {
  assert.equal(riderTotal([], true), 1);
  assert.equal(riderTotal([], false), 0);
  const shown = shownDots(LINE, [{ lon: -77.03, lat: 38.9, age_s: 12, leader: true }]);
  assert.equal(riderTotal(shown, true), 2);
  assert.equal(countText(riderTotal([], true)), "1 rider on the route");
});

test("Send alert is its name, in Spanish too", () => {
  assert.equal(ALERT_LABEL, "Send alert");
  assert.equal(t("Send alert", undefined, "es"), "Enviar alerta");
  assert.equal(t("{n} riders on the route", { n: 3 }, "es"), "3 ciclistas en la ruta");
});

test("sharing stops when turned off, after 10 minutes off the route, or 12 hours after the start", () => {
  const base = { on: true, since: 0, lastNearAt: 0, startedAt: 0 };
  assert.equal(shareStop(base, 60_000), null);
  assert.equal(shareStop({ ...base, on: false }, 1), "off");
  assert.equal(shareStop(base, 10 * 60_000), "left-route");
  assert.equal(shareStop({ ...base, lastNearAt: 12 * 3600_000 - 1 }, 12 * 3600_000), "ride-over");
});

test("a dot is shown at the meetup and through a regroup stop, and held back after an hour in one spot", () => {
  const dupont: LonLat = [-77.0434, 38.9096];
  let dwell = nextDwell(null, dupont, 0);
  // Waiting at the meetup for 50 minutes, drifting a few metres: shown the whole time.
  const drift: LonLat = [dupont[0] + 0.0003, dupont[1]];
  dwell = nextDwell(dwell, drift, 50 * 60_000);
  assert.equal(dwell.since, 0, "a few metres is the same stay");
  assert.equal(dotHeldBack(dwell, drift, 50 * 60_000, null), false);
  assert.equal(dotHeldBack(dwell, drift, DWELL_PAUSE_MS, null), false, "an hour is fine");
  assert.equal(dotHeldBack(dwell, drift, DWELL_PAUSE_MS + 1, null), true, "over an hour in one spot is held back");
  // Moving on starts a new stay, and the dot is sent again.
  const onTheRoad: LonLat = [dupont[0] + (DWELL_M * 3) / (111_195 * Math.cos((dupont[1] * Math.PI) / 180)), dupont[1]];
  dwell = nextDwell(dwell, onTheRoad, DWELL_PAUSE_MS + 60_000);
  assert.equal(dwell.since, DWELL_PAUSE_MS + 60_000);
  assert.equal(dotHeldBack(dwell, onTheRoad, DWELL_PAUSE_MS + 60_000, null), false);
});

test("a dot is held back at the rider's saved Home, but not at a start elsewhere", () => {
  const home: LonLat = [-77.02, 38.92];
  const nearHome: LonLat = [-77.021, 38.92];
  const kx = 111_195 * Math.cos((38.92 * Math.PI) / 180);
  const pastHome: LonLat = [-77.02 - (HOME_PAUSE_M + 20) / kx, 38.92];
  assert.equal(dotHeldBack(nextDwell(null, home, 0), home, 0, home), true);
  assert.equal(dotHeldBack(nextDwell(null, nearHome, 0), nearHome, 0, home), true);
  assert.equal(dotHeldBack(nextDwell(null, pastHome, 0), pastHome, 0, home), false);
  assert.equal(dotHeldBack(nextDwell(null, home, 0), home, 0, null), false, "no saved Home, nothing held back at the start");
});

test("a Yes counts only in the tab it was given in: opening the link again elsewhere asks again", () => {
  const box = new Map<string, string>();
  const store = { getItem: (k: string) => box.get(k) ?? null, setItem: (k: string, v: string) => void box.set(k, v) };
  assert.equal(answeredHere("ride-a", store), false);
  markAnsweredHere("ride-a", true, store);
  assert.equal(answeredHere("ride-a", store), true);
  assert.equal(answeredHere("ride-b", store), false);
  // The ride ended: the next ride on the page asks again.
  markAnsweredHere("ride-a", false, store);
  assert.equal(answeredHere("ride-a", store), false);
  // A ride ended with its page already gone (Plan): App forgets them all.
  markAnsweredHere("ride-b", true, store);
  forgetAnsweredHere(store);
  assert.equal(answeredHere("ride-b", store), false);
  // Anything else under the key is no answer.
  box.set(ANSWERED_HERE_KEY, "{not json");
  assert.equal(answeredHere("ride-a", store), false);
});

test("the alert lists are the plan's, and Medical emergency or crash and Crash ask first", () => {
  assert.deepEqual(
    ALERT_KINDS["mass-ride"].map((k) => k.label),
    ["Extensive rider spread", "Emergency vehicle coming through", "Aggressive person", "Medical emergency or crash", "Rerouting, road closed", "Lost, separated from the ride", "Other"],
  );
  assert.deepEqual(ALERT_KINDS["group-ride"].map((k) => k.label), ["Rider off the back", "Crash", "Mechanical or flat, stopping", "Wrong turn", "Lost, separated from the group", "Wait up, regroup", "Other"]);
  const asks = [...ALERT_KINDS["mass-ride"], ...ALERT_KINDS["group-ride"]].filter((k) => k.confirm).map((k) => k.id);
  assert.deepEqual(asks, ["medical", "crash"]);
});

test("Roam's broadcast has its own alerts: no route, so no Wrong turn or Rider off the back (review N3)", () => {
  assert.deepEqual(ROAM_ALERT_KINDS.map((k) => k.label), ["Lost, separated from the group", "Wait up, regroup", "Mechanical or flat, stopping", "Crash", "Other"]);
  // The Group Ride's own kinds (the server takes them for that ride type), Crash still asking first and calling 911.
  for (const kind of ROAM_ALERT_KINDS) assert.ok(ALERT_KINDS["group-ride"].includes(kind));
  assert.deepEqual(ROAM_ALERT_KINDS.filter((k) => k.call911).map((k) => k.id), ["crash"]);
  const group = readFileSync(new URL("../RideGroup.tsx", import.meta.url), "utf8");
  assert.match(group, /\{\(broadcast\?\.roam \? ROAM_ALERT_KINDS : ALERT_KINDS\[type\]\)\s*\.filter\(/);
});

test("Alert's choices, Speak, Send and Cancel are ride-sized, larger again, with no list bullets (review S3; 2026-10-30)", () => {
  const css = readFileSync(new URL("../styles.css", import.meta.url), "utf8");
  assert.match(css, /\.ride-alert-kinds \{\s*list-style: none;\s*padding: 0;\s*\}/);
  assert.match(css, /\.ride-alert-panel button \{\s*min-height: 56px;\s*font-size: 18px;/);
  // Speak, the panel's first press, is the largest; the quick alerts fill two columns, each cell all press.
  assert.match(css, /\.ride-alert-panel \.ride-speak \{[^}]*width: 100%;[^}]*min-height: 64px;/);
  assert.match(css, /\.ride-alert-panel \.ride-alert-kinds \{\s*display: grid;\s*grid-template-columns: repeat\(2, minmax\(0, 1fr\)\);/);
  assert.match(css, /\.ride-alert-kinds button \{\s*width: 100%;\s*height: 100%;/);
  // Send and Cancel ruled off from the quick alerts, and the quick alerts in their own colour (2026-10-30).
  assert.match(css, /\.ride-alert-other \{[^}]*border-bottom: 2px solid var\(--text\);/);
  assert.match(css, /\.ride-alert-panel \.ride-alert-kinds button\.secondary \{\s*background: #fff3bf;\s*color: #1a1a1a;/);
  const group = readFileSync(new URL("../RideGroup.tsx", import.meta.url), "utf8");
  // Every Alert button is inside the panel: its kinds, the confirm, and Other's form.
  const panel = group.slice(group.indexOf('className="ride-alert-panel"'), group.indexOf("{alerts.length > 0 && ("));
  assert.match(panel, /className="ride-speak"/);
  assert.match(panel, /<button type="submit">\{t\("Send"\)\}<\/button>/);
  assert.match(panel, /className="ride-alert-kinds"/);
});

test("the alert panel says the spot goes to everyone on the ride, seen and heard alike, before the rider sends", async () => {
  const mod = await import("./rideGroup.ts");
  assert.equal(mod.ALERT_SPOT_NOTE, "Sends your spot to everyone on this ride.");
  // One line for everyone: no shorter seen line that a screen reader does not hear.
  assert.equal("alertNote" in mod, false);
  assert.equal("ALERT_NOTE" in mod, false);
  const group = readFileSync(new URL("../RideGroup.tsx", import.meta.url), "utf8");
  assert.match(group, /<p id=\{`\$\{alertPanel\}-note`\} className="hint">\s*\{ALERT_SPOT_NOTE\}\s*<\/p>/);
  // The Alert button's description is that same line.
  assert.match(group, /aria-describedby=\{`\$\{alertPanel\}-note`\}/);
  assert.doesNotMatch(group, /note\.seen|note\.heard/);
});

test("the dot question's full note says positions are encrypted, not rounded (every ride sealed, sent exact)", async () => {
  const { CONSENT_NOTE, BROADCAST_CONSENT_NOTE } = await import("./rideGroup.ts");
  for (const note of [CONSENT_NOTE, BROADCAST_CONSENT_NOTE]) {
    assert.match(note, /No name; positions are encrypted and gone after 2 minutes\.$/);
    assert.doesNotMatch(note, /rounded/);
  }
  // Each of DC's languages has both notes as written (they go through t() when shown, as a variable, so the catalogs'
  // own test does not see them); none keeps the old rounded wording's key.
  for (const lang of ["es", "am", "ar", "bn", "yue", "fa", "fr", "ht", "hi", "id", "ja", "ko", "zh", "ps", "pt", "ru", "th", "ti", "tr", "vi"]) {
    const catalog = readFileSync(new URL(`../i18n/${lang}.ts`, import.meta.url), "utf8");
    for (const note of [CONSENT_NOTE, BROADCAST_CONSENT_NOTE]) assert.ok(catalog.includes(JSON.stringify(note)), `${lang}: ${note}`);
    assert.doesNotMatch(catalog, /positions are rounded/, lang);
  }
  assert.match(t(CONSENT_NOTE, undefined, "es"), /cifradas/);
  assert.match(t(BROADCAST_CONSENT_NOTE, undefined, "es"), /cifradas/);
});

test("a followed ride link without its key says so and asks for no dot", async () => {
  const { BROADCAST_NO_KEY, followsWithoutKey } = await import("./rideGroup.ts");
  assert.equal(BROADCAST_NO_KEY, "This link is missing its ride key. Ask the leader to send it again.");
  // A follower of a broadcast or Roam link with no k=: an old v0.14 link, or one a chat app cut short.
  assert.equal(followsWithoutKey({ leading: false, secret: null }), true);
  assert.equal(followsWithoutKey({ leading: false }), true);
  assert.equal(followsWithoutKey({ leading: false, secret: "" }), true);
  // The leader's own page, a follower with the key, and a Group or Mass Ride plan link (no broadcast) are not.
  assert.equal(followsWithoutKey({ leading: true, secret: null }), false);
  assert.equal(followsWithoutKey({ leading: false, secret: "a".repeat(43) }), false);
  assert.equal(followsWithoutKey(null), false);
  const group = readFileSync(new URL("../RideGroup.tsx", import.meta.url), "utf8");
  // No ride of its own is made for it, so there is no dot question and nothing is read or sent.
  assert.match(group, /const keyless = followsWithoutKey\(broadcast\);/);
  // A keyed follow turned keyless (a pasted link) keeps nothing of the ride it was: no stale ride, key, answer or dots.
  assert.match(
    group,
    /useEffect\(\(\) => \{\s*if \(keyless\) \{\s*\/\/[^\n]*\n\s*setRide\(null\);\s*setSeal\(null\);\s*setConsent\(null\);\s*setAsked\(false\);\s*setShareOn\(false\);\s*setRead\(\{ dots: \[\], alerts: \[\], paceMs: POLL_EVERY_MS \}\);\s*return;\s*\}\s*let live = true;\s*void rideOf\(rideSecret\)/,
  );
  // No ride, so no Send alert; Call 911 stays reachable where Send alert sits, a ride-sized link (64 px, past the 44 px floor).
  const none = group.slice(group.indexOf("if (!ride) {"), group.indexOf("<ConsentDialog open={askNow}"));
  assert.match(none, /if \(!keyless \|\| !controls\) return joinSheet;/);
  assert.match(none, /<div className="ride-group">\s*<div className="ride-group-bar">\s*<a className="chip ride-alert-button" href=\{CALL_911_HREF\}>\s*<Icon name="warn" size=\{18\} \/>\s*\{CALL_911\}\s*<\/a>\s*<\/div>\s*<\/div>/);
  assert.doesNotMatch(none, /ALERT_LABEL|<button/);
  const css = readFileSync(new URL("../styles.css", import.meta.url), "utf8");
  assert.match(css, /\.ride-group-bar \.ride-alert-button \{\s*min-height: 64px;/);
  assert.match(css, /a\.chip \{\s*text-decoration: none;\s*\}/);
  // A plan link without one still rides under a new key of its own.
  assert.match(group, /const rideSecret = \(broadcast \? broadcast\.secret : secret\) \?\? ownSecret;/);
  const app = readFileSync(new URL("../App.tsx", import.meta.url), "utf8");
  // Said in place of Following the leader live, on a shared route's ride and in Roam alike, and as the join sheet's title.
  assert.match(app, /startRideNoted\(keyless \? BROADCAST_NO_KEY : BROADCAST_FOLLOWING\);/);
  assert.match(app, /announce\(keyless \? BROADCAST_NO_KEY : BROADCAST_FOLLOWING\)/);
  // No join sheet for it: it would say the same, and mark the ride's sheet shown, so the leader's link sent again with
  // its key would open without one.
  assert.match(app, /if \(!keyless && sharedOpen\?\.id && sharedOpen\.lead\) offerJoin\(joinKey\(sharedOpen\.id, sharedOpen\.lead\), sharedOpen\.answer, sharedOpen\.name\);/);
  assert.match(app, /const offerJoin = \(key: string, route: RouteResponse, name: string \| undefined\) => \{/);
  assert.match(app, /title: joinTitle\(name\), line: joinLine\(route\)/);
  assert.doesNotMatch(app, /keyless \? BROADCAST_NO_KEY : joinTitle/);
  // Never passed on: Ride mode's Broadcast is not offered, Go's says the link is missing its key, and Roam's is not offered.
  assert.match(app, /const passesOn =\s*onShared !== null && !onShared\.own && !!onShared\.lead && SHARED_LINK !== null && onShared\.id === SHARED_ID && !followsWithoutKey\(\{ leading: false, secret: onShared\.secret \}\);/);
  assert.match(app, /const followedNoKey = \(\) => followedLink\(\) !== null && followsWithoutKey\(\{ leading: false, secret: sharedOpenNow\.current\?\.secret \}\);/);
  for (const name of ["broadcastRideNow", "broadcastQrNow"]) {
    assert.match(app, new RegExp(String.raw`const ${name} = \(\) => \{\s*if \(followedNoKey\(\)\) \{\s*setBroadcastNote\(\(n\) => \(\{ text: BROADCAST_NO_KEY, count: n\.count \+ 1 \}\)\);\s*return;`), name);
  }
  for (const name of ["broadcastFromRideNow", "broadcastQrFromRideNow"]) {
    assert.match(app, new RegExp(String.raw`const ${name} = async \(\): Promise<string> => \{\s*if \(followedNoKey\(\)\) return BROADCAST_NO_KEY;`), name);
  }
  assert.match(app, /const roamKeyless = followsWithoutKey\(roamBroadcast\);/);
  assert.match(app, /if \(roamBroadcast && !roamBroadcast\.leading\) \{\s*\/\/[^\n]*\n\s*if \(roamKeyless\) return BROADCAST_NO_KEY;\s*const done = await shareLink/);
  assert.match(app, /onBroadcast=\{roamKeyless \? null : \(\) => broadcastRoam\(\)\}\s*onBroadcastHold=\{roamKeyless \? null : broadcastRoamQr\}/);
  // Where the link does not open into Ride mode (a computer watching), shown as the plan's note and said politely.
  assert.match(app, /if \(keyless\) \{\s*setSharedNote\(BROADCAST_NO_KEY\);\s*announce\(BROADCAST_NO_KEY\);\s*\}/);
});

test("one alert a minute and ten a ride per device", () => {
  assert.equal(alertRefusal([], 0), null);
  assert.match(alertRefusal([0], 30_000) ?? "", /in 30 s/);
  assert.equal(alertRefusal([0], 60_000), null);
  assert.match(alertRefusal(Array.from({ length: 10 }, (_, i) => i * 70_000), 10_000_000) ?? "", /10 alerts/);
});

const alert = (over: Partial<RideAlert> = {}): RideAlert => ({
  id: "a1",
  kind: "off_back",
  label: "Rider off the back",
  text: "",
  lon: -77.0325,
  lat: 38.9,
  age_s: 2,
  count: 1,
  mine: false,
  call_911: false,
  ...over,
});

test("an alert says what, where along the route and how long ago, live", () => {
  const me = project(LINE, [-77.028, 38.9]).alongM;
  assert.equal(alertText(alert(), LINE, me), "Rider off the back, 0.2 mi (0.4 km) behind you, just now.");
  assert.equal(alertText(alert({ count: 2 }), LINE, me, 60), "Rider off the back, 0.2 mi (0.4 km) behind you, 1 min ago. 2 riders reported.");
  assert.match(alertText(alert({ kind: "other", label: "Other", text: "Glass" }), LINE, null), /^Other: Glass, 0\.\d mi \(\d\.\d km\) along the route, just now\.$/);
  // New to this rider: announced; one's own, or one already said, is not.
  assert.deepEqual(newAlerts([], [alert(), alert({ id: "a2", mine: true })]).map((a) => a.id), ["a1"]);
  assert.deepEqual(newAlerts([alert()], [alert()]), []);
  assert.deepEqual(newAlerts([alert()], [alert({ count: 2 })]).map((a) => a.count), [2]);
});

test("the API sends the token in a header and positions only in bodies", async () => {
  let url = "";
  let init: RequestInit | undefined;
  const seal = (await rideSeal(newRideSecret()))!;
  const dot = await sealValue(seal, "dot", { lon: -77, lat: 38.9, role: "participant" });
  const fake = (async (u: string, i?: RequestInit) => {
    url = u;
    init = i;
    return new Response(JSON.stringify({ dots: [{ sealed: dot, age_s: 3 }], alerts: [] }), { status: 200 });
  }) as unknown as typeof fetch;
  const read = await readRide("https://x.test", seal.ride, "1".repeat(32), fake, null, seal);
  assert.equal(read?.dots.length, 1);
  assert.doesNotMatch(url, /\?/);
  assert.equal((init?.headers as Record<string, string>)["X-Ride-Token"], "1".repeat(32));
  const refused = (async () => new Response(JSON.stringify({ error: "One alert a minute; try again shortly." }), { status: 429 })) as unknown as typeof fetch;
  const sent = await sendAlert("https://x.test", seal.ride, "1".repeat(32), "group-ride", "crash", "", [-77, 38.9], refused, seal);
  assert.deepEqual(sent, { ok: false, message: "One alert a minute; try again shortly." });
});

test("F12. a faded mark keeps its fill opaque (3:1 or more on every map surface) and shows its age by a white hole", () => {
  const at = (r: ReturnType<typeof dotImage>, x: number, y: number) => Array.from(r.data.slice((y * r.width + x) * 4, (y * r.width + x) * 4 + 4));
  for (const role of Object.keys(ROLE_COLOURS) as RideRole[]) {
    const fresh = dotImage(role, "fresh", 1);
    const faded = dotImage(role, "faded", 1);
    const ring = dotImage(role, "ring", 1);
    const c = Math.floor(fresh.width / 2);
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(ROLE_COLOURS[role].slice(i, i + 2), 16));
    // Fresh: the role's colour, opaque; faded: the white hole, opaque; ring: nothing in the middle.
    assert.deepEqual(at(fresh, c, c), [r, g, b, 255], `${role} fresh`);
    assert.deepEqual(at(faded, c, c), [255, 255, 255, 255], `${role} faded`);
    assert.equal(at(ring, c, c)[3], 0, `${role} ring`);
    // The faded mark's fill is still the full colour around its hole, never a paler one.
    let full = false;
    for (let i = 0; i < faded.data.length; i += 4) if (faded.data[i] === r && faded.data[i + 1] === g && faded.data[i + 2] === b && faded.data[i + 3] === 255) full = true;
    assert.ok(full, `${role} faded keeps its colour`);
  }
  const layers = dotsLayers() as { id: string; paint?: Record<string, unknown> }[];
  const pin = layers.find((l) => l.id === "ride-alerts-pin")!;
  assert.deepEqual(pin.paint?.["circle-opacity"], ["match", ["get", "freshness"], "fresh", 1, "faded", 1, 0]);
  // The fills against every light-map surface they can sit on, and the hole against each fill.
  for (const [name, surface] of Object.entries(baseSurfaces())) {
    for (const [role, colour] of Object.entries(ROLE_COLOURS)) assert.ok(contrastRatio(colour, surface) >= 3, `${role} on ${name}: ${contrastRatio(colour, surface).toFixed(2)}:1`);
    assert.ok(contrastRatio(ALERT, surface) >= 3, `the alert on ${name}: ${contrastRatio(ALERT, surface).toFixed(2)}:1`);
  }
  for (const colour of [...Object.values(ROLE_COLOURS), ALERT]) assert.ok(contrastRatio(HOLE, colour) >= 3, `the hole shows on ${colour}`);
  assert.equal(DOT, ROLE_COLOURS.participant);
});

test("each role has its own colour, apart under every colour vision, and its own shape", () => {
  const colours = Object.entries(ROLE_COLOURS);
  for (let i = 0; i < colours.length; i += 1) {
    for (let j = i + 1; j < colours.length; j += 1) {
      for (const v of VISIONS) {
        const d = deltaE2000(simulate(colours[i][1], v), simulate(colours[j][1], v));
        assert.ok(d >= 15, `${colours[i][0]} and ${colours[j][0]} under ${v}: ${d.toFixed(1)}`);
      }
    }
  }
  // Apart from the alert pin's red as well (which is also a larger circle).
  for (const [role, colour] of colours) for (const v of VISIONS) assert.ok(deltaE2000(simulate(colour, v), simulate(ALERT, v)) >= 7, `${role} and the alert under ${v}`);
  assert.deepEqual(ROLE_SHAPES, { participant: "dot", lead: "chevron", sweep: "square", corker: "diamond" });
  // A square's corner is no diamond's; a diamond's tip is no square's; the chevron's notch is open.
  assert.ok(insideBy("square", 0.65, 0.65) > 0 && insideBy("diamond", 0.65, 0.65) < 0);
  assert.ok(insideBy("diamond", 0, 0.95) > 0 && insideBy("square", 0, 0.95) < 0);
  assert.ok(insideBy("chevron", 0, 0.6) < 0 && insideBy("chevron", 0, -0.8) > 0 && insideBy("diamond", 0, 0.6) > 0);
  // The participant's dot is the smallest mark.
  const widths = Object.fromEntries((Object.keys(ROLE_COLOURS) as RideRole[]).map((r) => [r, dotImage(r, "fresh", 1).width]));
  for (const r of ["lead", "sweep", "corker"]) assert.ok(widths.participant < widths[r], `${r} is larger than a participant`);
  assert.equal(roleSwatchPoints("participant"), "");
  assert.notEqual(roleSwatchPoints("sweep"), roleSwatchPoints("corker"));
  assert.equal(dotImages(1).length, 12);
});

test("the map draws each role's mark by age, the lead line's chevron turned along the route, the pulse in the role's colour", () => {
  const shown = shownDots(LINE, [
    { lon: -77.03, lat: 38.9, age_s: 1 },
    { lon: -77.02, lat: 38.9, age_s: 100, role: "lead" },
    { lon: -77.01, lat: 38.9, age_s: 40, role: "corker" },
  ]);
  const features = dotFeatures(shown).features;
  assert.deepEqual(
    features.map((f) => [f.properties.role, f.properties.freshness]),
    [
      ["participant", "fresh"],
      ["lead", "ring"],
      ["corker", "faded"],
    ],
  );
  // The route runs east here: the chevron points east.
  assert.equal(features[1].properties.bearing, 90);
  type Layer = { id: string; type: string; filter?: unknown; layout?: Record<string, unknown>; paint?: Record<string, unknown> };
  const layers = dotsLayers() as Layer[];
  const dots = layers.find((l) => l.id === DOTS_LAYER)!;
  const lead = layers.find((l) => l.id === LEAD_LAYER)!;
  assert.deepEqual(dots.filter, ["!=", ["get", "role"], "lead"]);
  assert.deepEqual(lead.filter, ["==", ["get", "role"], "lead"]);
  assert.deepEqual(dots.layout?.["icon-image"], ["concat", "ride-dot-", ["get", "role"], "-", ["get", "freshness"]]);
  assert.equal(dots.layout?.["icon-rotation-alignment"], "viewport");
  assert.deepEqual(lead.layout?.["icon-rotate"], ["get", "bearing"]);
  assert.equal(lead.layout?.["icon-rotation-alignment"], "map");
  assert.deepEqual(RIDER_LAYERS, [DOTS_LAYER, LEAD_LAYER]);
  const pulse = layers.find((l) => l.id === PULSE_LAYER)!;
  assert.deepEqual(pulse.paint?.["circle-stroke-color"], ["match", ["get", "role"], "lead", ROLE_COLOURS.lead, "sweep", ROLE_COLOURS.sweep, "corker", ROLE_COLOURS.corker, ROLE_COLOURS.participant]);
  const added: string[] = [];
  const images = new Set<string>();
  const sources = new Map<string, unknown>();
  const map = {
    getSource: (id: string) => sources.get(id),
    addSource: (id: string, s: object) => void sources.set(id, s),
    removeSource: (id: string) => void sources.delete(id),
    getLayer: (id: string) => (added.includes(id) ? {} : undefined),
    addLayer: (l: object) => void added.push((l as { id: string }).id),
    removeLayer: (id: string) => void added.splice(added.indexOf(id), 1),
    hasImage: (id: string) => images.has(id),
    addImage: (id: string) => void images.add(id),
  };
  showRideDots(map, shown, [alert()], 0, 1);
  // The leader's route, path and ring, the pulse, the marks, the chevrons, the alert pin and its faded hole.
  assert.equal(added.length, 8);
  assert.equal(images.size, 12);
  assert.ok(images.has(dotImageId("lead", "ring")) && images.has(dotImageId("participant", "fresh")));
  showRideDots(map, shown, [alert()], 0, 1);
  assert.equal(added.length, 8);
  showRideDots(map, null);
  assert.equal(added.length, 0);
  assert.equal(sources.size, 0);
});

test("the role is asked with the answer, Participant unless chosen, kept for the ride and changeable", () => {
  assert.deepEqual(
    RIDE_ROLES.map((r) => r.label),
    ["Participant", "Lead line", "Sweep", "Corker"],
  );
  const store = new Memory();
  const now = 1_000_000_000;
  // One tap (Yes, nothing else chosen): a participant.
  assert.equal(keepConsent("r1", "yes", now, store).role, "participant");
  const first = consentFor("r1", now, store)!;
  assert.equal(first.role, "participant");
  // Changed later: the same token and start, the new role; turning sharing off keeps it.
  const sweep = keepConsent("r1", "yes", now + 1000, store, undefined, "sweep");
  assert.equal(sweep.token, first.token);
  assert.equal(keepConsent("r1", "no", now + 2000, store).role, "sweep");
  assert.equal(consentFor("r1", now + 3000, store)?.role, "sweep");
  // Chosen in the question itself.
  assert.equal(keepConsent("r2", "yes", now, store, undefined, "lead").role, "lead");
  // An answer kept before roles: a participant.
  const old = new Memory();
  old.setItem(CONSENT_KEY, JSON.stringify({ r3: { answer: "yes", token: "1".repeat(32), since: now } }));
  assert.equal(consentFor("r3", now, old)?.role, "participant");
  // A dot from a server that sends no role, or one not of the four: a participant.
  assert.equal(roleOf(undefined), "participant");
  assert.equal(roleOf("captain"), "participant");
  assert.equal(roleOf("corker"), "corker");
  assert.equal(shownDots(LINE, [{ lon: -77.03, lat: 38.9, age_s: 1 }])[0].role, "participant");
});

test("the role travels with the position, sealed in the body", async () => {
  const seal = (await rideSeal(newRideSecret()))!;
  const bodies: { token: string; sealed: string }[] = [];
  const fake = (async (_u: string, i?: RequestInit) => {
    bodies.push(JSON.parse(String(i?.body)));
    return new Response("{}", { status: 200 });
  }) as unknown as typeof fetch;
  await sendPosition("https://x.test", seal.ride, "1".repeat(32), [-77, 38.9], "corker", fake, seal);
  await sendPosition("https://x.test", seal.ride, "1".repeat(32), [-77, 38.9], undefined, fake, seal);
  assert.deepEqual(bodies.map((b) => Object.keys(b).sort()), [["sealed", "token"], ["sealed", "token"]]);
  assert.deepEqual(await openValue(seal, "dot", bodies[0].sealed), { lon: -77, lat: 38.9, role: "corker" });
  assert.deepEqual(await openValue(seal, "dot", bodies[1].sealed), { lon: -77, lat: 38.9, role: "participant" });
});

test("a dot is named by its role and where it is along the route, US units first", () => {
  const me = project(LINE, [-77.02, 38.9]).alongM;
  const back = project(LINE, [-77.0293, 38.9]).alongM;
  assert.equal(dotName("sweep", back, me), "Sweep, 0.5 mi (0.8 km) behind");
  assert.match(dotName("lead", project(LINE, [-77.004, 38.9]).alongM, me), /^Lead line, 0\.9 mi \(1\.4 km\) ahead$/);
  assert.equal(dotName("corker", me + 10, me), "Corker, beside you");
  assert.match(dotName("participant", back, null), /^Participant, 0\.6 mi \(0\.9 km\) along the route$/);
  assert.equal(dotSaid(40, dotName("sweep", back, me)), "Sweep, 0.5 mi (0.8 km) behind. Seen 40 s ago.");
  // Said on request: the nearest of each role besides the participants, by name.
  const shown = shownDots(LINE, [
    { lon: -77.019, lat: 38.9, age_s: 12 },
    { lon: -77.004, lat: 38.9, age_s: 5, role: "lead" },
    { lon: -77.0293, lat: 38.9, age_s: 5, role: "sweep" },
    { lon: -77.035, lat: 38.9, age_s: 5, role: "sweep" },
  ]);
  assert.match(ridersSaid(shown, me), /^4 riders on the route\. Nearest rider ahead, .+, seen 10 s ago\. Lead line, 0\.9 mi \(1\.4 km\) ahead\. Sweep, 0\.5 mi \(0\.8 km\) behind\.$/);
});

test("the key lists only the roles on the ride, in order, with how many", () => {
  const shown = shownDots(LINE, [
    { lon: -77.03, lat: 38.9, age_s: 1, role: "corker" },
    { lon: -77.02, lat: 38.9, age_s: 1 },
    { lon: -77.01, lat: 38.9, age_s: 1, role: "corker" },
  ]);
  assert.deepEqual(roleKey(shown), [
    { role: "participant", label: "Participant", count: 1 },
    { role: "corker", label: "Corker", count: 2 },
  ]);
  assert.deepEqual(roleKey([]), []);
});

test("the page asks the role in the one question, keeps Go clean and names the key's swatches in words", () => {
  const group = readFileSync(new URL("../RideGroup.tsx", import.meta.url), "utf8");
  // In the consent dialog, Participant already chosen; changeable in the riders panel beside the switch.
  assert.match(group, /useState<RideRole>\(DEFAULT_ROLE\)/);
  // Compact in the question: one labelled list, not four rows of radio buttons, and the leader's only (P6).
  const ask = group.slice(group.indexOf("function ConsentDialog("), group.indexOf("function RolePicker("));
  assert.match(ask, /\{leads && \(\s*<label className="ride-role-select">\s*\{ROLE_QUESTION\}\{" "\}\s*<select value=\{role\}/);
  assert.doesNotMatch(ask, /RolePicker|type="radio"/);
  // A follower answers as a Participant.
  assert.match(group, /keepConsent\(ride, yes \? "yes" : "no", Date\.now\(\), undefined, undefined, leads \? pickedRole : DEFAULT_ROLE\)/);
  // The 2026-10-28 audit (P6): asked as the ride starts, never while planning, as the platform's modal dialog (never a
  // non-modal role="dialog", v0.7.0 end review), so it never stays over the ride's buttons; the dialog's own name says it.
  assert.match(group, /const askNow = riding && !asked && !askHeld;/);
  assert.match(group, /<ConsentDialog open=\{askNow\} leads=\{leads\}/);
  assert.match(ask, /<dialog\s+ref=\{dialogRef\}\s+className="ask-dialog ride-consent"\s+data-idle-close/);
  assert.match(ask, /dialog\.showModal\?\.\(\);/);
  assert.doesNotMatch(group, /role="dialog"/);
  assert.doesNotMatch(group, /say\(CONSENT_QUESTION\)/);
  // Close, Escape, the backdrop and the idle close are all No; Yes and No look alike.
  assert.match(ask, /onClose=\{\(\) => \{\s*if \(asking\.current\) onAnswer\(false\);/);
  assert.match(ask, /if \(event\.target === dialogRef\.current && fromBackdrop\) dialogRef\.current\?\.close\(\);/);
  assert.match(ask, /<button type="button" className="secondary" onClick=\{\(\) => onAnswer\(true\)\}>[\s\S]*?<button type="button" className="secondary" onClick=\{\(\) => onAnswer\(false\)\}>/);
  // Shown short; the whole note for a screen reader.
  assert.equal(CONSENT_SHORT, "Only while the app is open. No name; gone in 2 min.");
  assert.match(ask, /<span aria-hidden="true">\{t\(CONSENT_SHORT\)\}<\/span>\s*<span id=\{`\$\{id\}-note`\} className="visually-hidden">\s*\{t\(note\)\}/);
  // The count and Send alert while riding only, by default.
  assert.match(group, /controls = riding, leads = true, askHeld = false, home = null, join = null, onDots = null, output = null \}: RideGroupProps\)/);
  // One screen, not two (Stephen 2026-10-30): the question waits while a follower's join sheet reads its connections,
  // then asks with the sheet's route and buttons; the sheet closes with the answer.
  const app = readFileSync(new URL("../App.tsx", import.meta.url), "utf8");
  assert.match(app, /askHeld=\{joinHeld && joinAsk === null\}/);
  assert.match(app, /join=\{riding && joinAsk \? \{ ask: joinAsk, onAction: joinAction, onClose: closeJoin \} : null\}/);
  assert.match(app, /setJoinHeld\(true\);\s*const ride = ridesEnded\.current;\s*void Promise\.all/);
  assert.match(app, /\.catch\(\(\) => ride === ridesEnded\.current && setJoinHeld\(false\)\)/);
  // An offer whose connections come back after its ride ended is dropped, so no later ride shows it.
  assert.match(app, /const ride = ridesEnded\.current;\s*void Promise\.all[\s\S]*?if \(ride !== ridesEnded\.current\) return;/);
  assert.match(app, /if \(ended\) \{\s*ridesEnded\.current \+= 1;\s*setJoinHeld\(false\);\s*setJoinPending\(null\);/);
  assert.match(app, /const closeJoin = \(\) => \{\s*setJoinAsk\(null\);\s*setJoinHeld\(false\);/);
  assert.match(group, /\{controls && \(\s*<div className="ride-group-bar">/);
  // A role change moves the next post up, and the post sends the consent's (new) role.
  assert.match(group, /const changeRole[\s\S]*?keepConsent\(ride, consent\.answer, Date\.now\(\), undefined, undefined, role\)[\s\S]*?share\.current\.lastPost = postSoonAfter\(share\.current\.lastPost, pace\)/);
  assert.match(group, /\}, \[ownFix, front, now, shareOn, ride, token, consent, line, origin, isBroadcast, riding, leading, seal, home, pace, followKey, applyRead\]\);/);
  // Held back (an hour in one spot, or at Home): the dot goes at once, and none is sent until the rider moves on.
  assert.match(group, /const held = dotHeldBack\(dwell\.current, fix, t, home\);/);
  assert.match(group, /if \(held\) \{\s*void leaveRide\(origin, ride, token\);\s*forgetSent\(\);/);
  // This rider counts themself only while the server has their dot (a follower whose dot never went counted 2); a
  // send still in flight when the dot is dropped does not count them again.
  assert.match(group, /const gen = sentGen\.current;\s*(?:\/\/[^\n]*\n\s*)?void sendPositionRead\(origin, ride, token, fix, consent\.role, fetch, seal, followKey\)\.then\(\(\{ ok, read: got \}\) => \{\s*postFailures\.current = ok \? 0 : postFailures\.current \+ 1;\s*if \(ok && gen === sentGen\.current\) sentDot\.current = \{ ride, at: Date\.now\(\) \};/);
  assert.match(group, /void leaveRide\(origin, ride, token\);\s*forgetSent\(\);\s*\};\s*\}, \[shareOn, front, ride, token, origin\]\);/);
  assert.match(group, /const meShown = meCounted\(sentDot\.current, ride, \(leading \|\| shareOn\) && front, now\);/);
  // The leader's path holds only what was ridden.
  assert.match(group, /if \(leading && riding && near && !held\) setOwnTrail/);
  assert.match(group, /if \(near && !held && postDue\(t, share\.current\.lastPost, backoffMs\(pace, postFailures\.current\)\)\)/);
  // A kept Yes from another tab is asked again; a ride that ends stops the dot and asks again next ride.
  assert.match(group, /const askAgain = !leading && kept\?\.answer === "yes" && !answeredHere\(id\);/);
  assert.match(group, /setShareOn\(kept\?\.answer === "yes" && !askAgain\);/);
  assert.match(group, /if \(!shareOn\) return;\s*setShareOn\(false\);/);
  assert.match(group, /markAnsweredHere\(ride, yes\);\s*\/\/[^\n]*\n\s*dwell\.current = null;/);
  // Held back, the leader's path is neither grown nor sent.
  assert.match(group, /if \(leading && riding && near && !held\) setOwnTrail/);
  assert.match(group, /!token \|\| heldBack\.current\) return;/);
  assert.match(group, /<\/button>\s*\)\}\s*\{consent && <RolePicker name="ride-role" value=\{consent\.role\} onChange=\{changeRole\} \/>\}\s*<\/div>/);
  assert.match(group, /sendPositionRead\(origin, ride, token, fix, consent\.role, fetch, seal, followKey\)/);
  // Go's bar keeps its two buttons.
  const bar = group.slice(group.indexOf('className="ride-group-bar"'), group.indexOf("id={ridersPanel}"));
  assert.equal((bar.match(/<button/g) ?? []).length, 2);
  // The key: the swatches are decoration, the words carry the role.
  assert.match(group, /<svg className="ride-role-swatch"[^>]*aria-hidden="true"/);
  assert.match(group, /\{k\.label\} \(\{k\.count\}\)/);
  // A tap on any rider's mark says its role and where.
  assert.match(group, /for \(const layer of RIDER_LAYERS\) map\.on\("click", layer, onTap\)/);
  assert.match(group, /dotSaid\(age, dotName\(roleOf\(f\?\.properties\?\.role\)/);
  const css = readFileSync(new URL("../styles.css", import.meta.url), "utf8");
  assert.match(css, /@media \(forced-colors: active\) \{\s*\/\*[^*]*\*\/\s*\.ride-role-swatch \{\s*forced-color-adjust: none;/);
});

test("review: no role mark vanishes on a route line or casing, and touching marks are split by a 3:1 edge", () => {
  const route = new Set<string>();
  for (const palette of Object.values(PALETTES) as Record<number, Record<string, string>>[]) {
    for (const n of [1, 2, 3, 4, 5]) for (const k of ["color", "casing"]) if (palette[n]?.[k] && palette[n][k] !== "#ffffff") route.add(palette[n][k].toLowerCase());
  }
  for (const [role, colour] of Object.entries(ROLE_COLOURS)) {
    assert.ok(!route.has(colour), `${role} is a route colour`);
    for (const line of route) {
      for (const v of VISIONS) {
        const d = deltaE2000(simulate(colour, v), simulate(line, v));
        assert.ok(d >= 7, `${role} ${colour} on ${line} under ${v}: ${d.toFixed(1)}`);
      }
    }
    // The rendered boundary between any two marks is a fill against the white edge.
    assert.ok(contrastRatio(colour, HOLE) >= 3, `${role} against its edge`);
  }
});

test("review: on an out-and-back the pass nearest the last place along the route wins, chevron included", () => {
  // East 1.7 km, then back west on the same street (a few metres north).
  const out: LonLat[] = Array.from({ length: 11 }, (_, i) => [-77.04 + i * 0.002, 38.9] as LonLat);
  const back: LonLat[] = out.map(([x]) => [x, 38.90003] as LonLat).reverse();
  const line = [...out, ...back];
  const p: LonLat = [-77.03, 38.90001];
  const outbound = project(line, p);
  assert.equal(Math.round(outbound.bearingDeg), 90);
  const homeward = project(line, p, 3000);
  assert.ok(homeward.alongM > 1800, `along ${homeward.alongM}`);
  assert.equal(Math.round(homeward.bearingDeg), 270);
  // A far-off hint never pulls a dot onto a stretch that is not at its spot.
  assert.ok(project(LINE, [-77.03, 38.9], 0).alongM > 800);
  // shownDots takes the hint from the same role's mark drawn last time, else the rider's own place.
  const lead = { lon: -77.03, lat: 38.90001, age_s: 1, role: "lead" as const };
  const first = shownDots(line, [lead], 0, { myAlongM: 3000 })[0];
  assert.equal(first.bearing, 270);
  const next = shownDots(line, [{ ...lead, lon: -77.0302 }], 0, { previous: [first], myAlongM: 100 })[0];
  assert.equal(next.bearing, 270);
  assert.equal(shownDots(line, [lead], 0, { myAlongM: 100 })[0].bearing, 90);
});

test("review: a role change posts as soon as the server takes a position, with the new role", async () => {
  // The next goes a second after the server's minimum (1 s at any pace), and never later than at the ride's pace.
  // Never posted: at once.
  const due = (pace: number) => {
    let t = 100_000;
    while (!postDue(t, postSoonAfter(100_000, pace), pace)) t += 50;
    return t - 100_000;
  };
  assert.equal(due(POST_EVERY_MS), MIN_POST_GAP_MS + 1_000);
  assert.equal(due(SLOWEST_PACE_MS), MIN_POST_GAP_MS + 1_000);
  assert.equal(due(FASTEST_PACE_MS), MIN_POST_GAP_MS + 1_000);
  // A steady post at the fastest pace is still a second past the server's minimum, which is the server's own.
  assert.ok(FASTEST_PACE_MS - POST_SLACK_MS - MIN_POST_GAP_MS >= 1_000);
  const server = readFileSync(new URL("../../../src/core/ride_presence.py", import.meta.url), "utf8");
  assert.match(server, new RegExp(`^MIN_POST_INTERVAL_S = ${MIN_POST_GAP_MS / 1000}$`, "m"));
  assert.match(server, new RegExp(`^PACE_S = \\(\\(20, ${FASTEST_PACE_MS / 1000}\\), \\(300, ${POST_EVERY_MS / 1000}\\)`, "m"));
  assert.match(server, new RegExp(`^SLOWEST_PACE_S = ${SLOWEST_PACE_MS / 1000}$`, "m"));
  assert.ok(postDue(103_000, postSoonAfter(0), POST_EVERY_MS));
  const store = new Memory();
  keepConsent("r9", "yes", 0, store);
  const kept = keepConsent("r9", "yes", 1, store, undefined, "corker");
  const seal = (await rideSeal(newRideSecret()))!;
  const bodies: { sealed?: string }[] = [];
  const fake = (async (_u: string, i?: RequestInit) => {
    bodies.push(JSON.parse(String(i?.body)));
    return new Response("{}", { status: 200 });
  }) as unknown as typeof fetch;
  await sendPosition("https://x.test", seal.ride, kept.token, [-77, 38.9], consentFor("r9", 2, store)!.role, fake, seal);
  assert.equal(((await openValue(seal, "dot", bodies[0].sealed)) as { role?: string }).role, "corker");
});

test("a broadcast from Roam (no route): straight-line words from you", async () => {
  const me: LonLat = [-77.04, 38.91];
  const near: LonLat = [-77.0401, 38.9101];
  const far: LonLat = [-77.04, 38.92];
  assert.equal(awayWords(me, near), "beside you");
  assert.match(awayWords(me, far) ?? "", /^0\.\d mi \(\d\.\d km\) away$/);
  assert.equal(awayWords(null, far), null);
  assert.equal(dotName("participant", 0, null, true, awayWords(me, far)), `${dotName("participant", 0, null, true, null)}, ${awayWords(me, far)}`);
  assert.equal(dotName("participant", 0, null, false, null), "Participant");
  const alert = { id: "a", kind: "lost", label: "Lost", text: "", lon: far[0], lat: far[1], age_s: 0, count: 1, mine: false, call_911: false };
  assert.match(alertText(alert, [], null, 0, me), /^Lost, 0\.\d mi \(\d\.\d km\) away, /);
  // Without your position, no place words at all.
  assert.equal(alertText(alert, [], null, 0, null), "Lost, just now.");
  const dots = [
    { lon: far[0], lat: far[1], age_s: 5, leader: true, role: "participant" as const, freshness: "live" as const, alongM: 0, bearing: 0, pulse: false },
    { lon: near[0], lat: near[1], age_s: 5, role: "participant" as const, freshness: "live" as const, alongM: 0, bearing: 0, pulse: false },
  ];
  const said = ridersSaid(dots, null, { here: me });
  assert.match(said, /^2 riders\. .*away, seen .*\. Nearest rider beside you, seen /);
});

test("App: the count and Send alert while riding (or watching a broadcast on a computer), the roles the leader's (P6)", () => {
  const app = readFileSync(new URL("../App.tsx", import.meta.url), "utf8");
  assert.match(app, /controls=\{riding \|\| \(rideBroadcast !== null && !rideBroadcast\.leading && !goMode\)\}/);
  assert.match(app, /leads=\{!\(onShared && !onShared\.own\)\}/);
  assert.match(app, /controls=\{onBike \|\| !goMode\}\s*leads=\{roamBroadcast\.leading\}/);
});

test("joining a broadcast: the route's buttons and the dot question on one screen, the sheet alone only with nothing to ask", () => {
  const group = readFileSync(new URL("../RideGroup.tsx", import.meta.url), "utf8");
  const ask = group.slice(group.indexOf("function ConsentDialog("), group.indexOf("function RolePicker("));
  // The question's dialog carries the join: its title and line, the route's buttons, then the question, named by both.
  assert.match(group, /<ConsentDialog open=\{askNow\} [^\n]*onAnswer=\{answer\} join=\{join\} \/>/);
  assert.match(ask, /aria-labelledby=\{join \? `\$\{id\}-title \$\{id\}-q` : `\$\{id\}-q`\}/);
  assert.match(ask, /aria-describedby=\{join \? `\$\{id\}-line \$\{id\}-offer \$\{id\}-note` : `\$\{id\}-note`\}/);
  // The focus starts on the route's first button, not on Close (which answers No).
  assert.match(ask, /\}, \[open\]\);\s*useEffect\(\(\) => \{\s*\/\/[^\n]*\n\s*if \(open && joined\) firstRef\.current\?\.focus\(\);\s*\}, \[open, joined\]\);/);
  assert.match(ask, /<h2 id=\{`\$\{id\}-title`\}>\{join\.ask\.title\}<\/h2>\s*<p id=\{`\$\{id\}-line`\} className="broadcast-join-line">\s*\{join\.ask\.line\}\s*<\/p>/);
  assert.match(ask, /<JoinOffer ask=\{join\.ask\} onAction=\{join\.onAction\} firstRef=\{firstRef\} \/>\s*<h3 id=\{`\$\{id\}-q`\} className="ride-consent-question ride-consent-joined">\s*\{t\(CONSENT_QUESTION\)\}/);
  // No Just ride beside Yes and No: the answer (or Close, Escape, the backdrop: No) closes the sheet with the question.
  assert.doesNotMatch(ask, /JOIN_JUST_RIDE/);
  assert.match(group, /say\(yes \? shown : t\("You are not shown\. You still see the others\."\)\);\s*join\?\.onClose\(\);/);
  // Alone only once the ride's answer is read (so never alone and then followed by the question), or with no ride.
  assert.match(group, /const joinAlone = join && settledFor === rideSecret && \(!ride \|\| !askNow\) \? join : null;/);
  assert.match(group, /\}\)\.finally\(\(\) => \{\s*if \(live\) setSettledFor\(rideSecret\);\s*\}\);/);
  assert.match(group, /if \(!keyless \|\| !controls\) return joinSheet;/);
});

test("the dots go at the pace the server sets: 2 s on a ride of 20 sharing, 5 s, slower on a very big ride", () => {
  // Stephen 2026-10-31: "15 seconds is not enough to see slowdowns", "If we limit to maybe 20 people at once, how
  // low could that get?"; the server's read says the pace (every_s).
  assert.equal(POST_EVERY_MS, 5_000);
  assert.equal(paceMs(undefined), 5_000);
  assert.equal(paceMs(2), 2_000);
  assert.equal(paceMs(10), 10_000);
  assert.equal(paceMs(1), FASTEST_PACE_MS, "never faster than 2 s");
  assert.equal(paceMs(600), SLOWEST_PACE_MS, "never slower than 15 s");
  assert.equal(paceMs("10"), 5_000);
  const group = readFileSync(new URL("../RideGroup.tsx", import.meta.url), "utf8");
  assert.match(group, /setPace\(got\.paceMs\);/);
  // Each read waits its pace (longer after failures), and the tick that sends a still rider's dot runs twice a pace.
  assert.match(group, /timer = window\.setTimeout\(async \(\) => \{[\s\S]*?\}, backoffMs\(pace, readFailures\.current\)\);[\s\S]*?\}, \[reads, poll, pace\]\);/);
  assert.match(group, /const tick = window\.setInterval\(\(\) => setNow\(Date\.now\(\)\), shareOn \? Math\.min\(TICK_MS, pace \/ 2\) : TICK_MS\);/);
  assert.match(group, /if \(near && !held && postDue\(t, share\.current\.lastPost, backoffMs\(pace, postFailures\.current\)\)\) \{/);
});

test("reads and posts that fail wait longer each time, up to 15 s, and the pace again once one goes", () => {
  // The owner, 2026-11-01: battery audit, item 2.
  assert.equal(RETRY_MAX_MS, 15_000);
  assert.deepEqual([0, 1, 2, 3, 4, 10].map((n) => backoffMs(2_000, n)), [2_000, 4_000, 8_000, 15_000, 15_000, 15_000]);
  assert.equal(backoffMs(5_000, 1), 10_000);
  assert.equal(backoffMs(15_000, 3), 15_000, "a watcher's 15 s pace stays 15 s");
  const group = readFileSync(new URL("../RideGroup.tsx", import.meta.url), "utf8");
  // A read that fails counts one more failure; one that goes (or a post answered with the read) sets it back.
  assert.match(group, /readFailures\.current = got \? 0 : readFailures\.current \+ 1;/);
  assert.match(group, /postFailures\.current = ok \? 0 : postFailures\.current \+ 1;/);
  assert.match(group, /lastPostReadAt\.current = Date\.now\(\);\s*readFailures\.current = 0;/);
});

test("a sharing rider's post comes back with the ride's read, so no separate read goes while posts are answered", async () => {
  // The owner, 2026-11-01: battery audit, item 1: one request a pace, not a post and a read apart.
  const seal = (await rideSeal(newRideSecret()))!;
  const dot = await sealValue(seal, "dot", { lon: -77, lat: 38.9, role: "sweep" });
  const bodies: Record<string, unknown>[] = [];
  const answering = (answer: unknown) =>
    (async (_u: string, i?: RequestInit) => {
      bodies.push(JSON.parse(String(i?.body)));
      return new Response(JSON.stringify(answer), { status: 200 });
    }) as unknown as typeof fetch;
  const merged = await sendPositionRead("https://x.test", seal.ride, "1".repeat(32), [-77.01, 38.9], "participant", answering({ ok: true, dots: [{ sealed: dot, age_s: 1, leader: true }], alerts: [], every_s: 2 }), seal, "a".repeat(32));
  assert.equal(merged.ok, true);
  assert.deepEqual(merged.read?.dots, [{ lon: -77, lat: 38.9, age_s: 1, role: "sweep", leader: true }]);
  assert.equal(merged.read?.paceMs, 2_000);
  assert.equal(bodies[0].read, true);
  assert.equal(bodies[0].leader, "a".repeat(32));
  assert.equal(typeof bodies[0].sealed, "string");
  assert.ok(!("lon" in bodies[0]) && !("lat" in bodies[0]), "the dot goes sealed, never in plain numbers");
  // An older server answers only {"ok": true}: taken, and the page reads apart.
  assert.deepEqual(await sendPositionRead("https://x.test", seal.ride, "1".repeat(32), [-77.01, 38.9], "participant", answering({ ok: true }), seal), { ok: true, read: null });
  assert.ok(!("leader" in bodies[1]));
  const refused = (async () => new Response("{}", { status: 429 })) as unknown as typeof fetch;
  assert.deepEqual(await sendPositionRead("https://x.test", seal.ride, "1".repeat(32), [-77.01, 38.9], "participant", refused, seal), { ok: false, read: null });
  // Covered for two paces after an answered post; then the separate reads take over.
  assert.equal(readCovered(10_000, 9_000, 2_000), true);
  assert.equal(readCovered(13_999, 10_000, 2_000), true);
  assert.equal(readCovered(14_000, 10_000, 2_000), false);
  assert.equal(readCovered(10_000, 0, 2_000), false, "never answered: read apart");
  const group = readFileSync(new URL("../RideGroup.tsx", import.meta.url), "utf8");
  assert.match(group, /if \(!readCovered\(Date\.now\(\), lastPostReadAt\.current, pace\)\) await poll\(\);/);
  assert.match(group, /if \(got && gen === sentGen\.current\) \{\s*lastPostReadAt\.current = Date\.now\(\);\s*readFailures\.current = 0;\s*applyRead\(got\);/);
  // Shown again: read at once, whatever the posts did.
  assert.match(group, /if \(visible\(\) && Date\.now\(\) - lastReadAt\.current >= 1_000\) void poll\(\);/);
});

test("a rider counts themself only while the server has their dot, on this ride (Stephen 2026-10-31)", () => {
  const t = 1_000_000;
  const sent = { ride: "r1", at: t };
  assert.equal(meCounted(NOT_SENT, "r1", true, t), false, "never sent: not counted");
  assert.equal(meCounted(sent, "r1", true, t + 5_000), true);
  assert.equal(meCounted(sent, "r1", true, t + DOT_SHOWN_S * 1000), true, "as long as the others see it");
  assert.equal(meCounted(sent, "r1", true, t + DOT_SHOWN_S * 1000 + 1), false, "gone for the others: gone here");
  assert.equal(meCounted(sent, "r2", true, t + 5_000), false, "another ride's dot");
  assert.equal(meCounted(sent, "r1", false, t + 5_000), false, "sharing off");
  assert.equal(meCounted(sent, null, true, t + 5_000), false);
});

test("the group's dots are drawn again only when they, the alerts, their age or the leader's path change, not at every GPS fix (battery audit)", () => {
  const group = readFileSync(new URL("../RideGroup.tsx", import.meta.url), "utf8");
  assert.match(group, /\}, \[dotsMap, dots, alerts, sinceS, shownTrail, shownRoute\]\);/);
  assert.match(group, /const alerts = useMemo\(\(\) => read\.alerts\.filter\(\(a\) => a\.age_s \+ sinceS <= 120\), \[read\.alerts, sinceS\]\);/);
  assert.match(group, /const shownRoute = sentPath\?\.route \?\? NO_ROUTE;/);
});

test("Go does not read the group before or after a ride, even with a kept answer; riding or following a link does", () => {
  // The owner, 2026-11-01: battery audit, item 4. A kept answer (Yes or No) carries the rider's token and End ride
  // keeps it (only the question is asked again), and App.tsx keeps this page mounted on the Go screen: the reads used
  // to run on a ride and a token alone, every pace for as long as Go stayed open.
  const store = new Memory();
  keepConsent("r-end", "no", 1_000, store);
  const token = consentFor("r-end", 2_000, store)?.token ?? null;
  assert.ok(token, "a kept No still has its token");
  assert.equal(groupReads({ ride: "r-end", token, riding: false, following: false }), false, "the Go screen, before or after a ride");
  assert.equal(groupReads({ ride: "r-end", token, riding: true, following: false }), true, "riding");
  // Opening a broadcast link shows the leader before the rider answers (a watch-only token), riding or not.
  assert.equal(groupReads({ ride: "r-end", token: newToken(), riding: false, following: true }), true);
  assert.equal(groupReads({ ride: null, token, riding: true, following: true }), false);
  assert.equal(groupReads({ ride: "r-end", token: null, riding: true, following: false }), false);
  const group = readFileSync(new URL("../RideGroup.tsx", import.meta.url), "utf8");
  assert.match(group, /const reads = groupReads\(\{ ride, token, riding, following: isBroadcast && !leading \}\);/);
  // Both the first read (and the one on being shown again) and the timed reads wait on it.
  assert.match(group, /useEffect\(\(\) => \{\s*if \(!reads\) return;\s*void poll\(\);/);
  assert.match(group, /useEffect\(\(\) => \{\s*if \(!reads\) return;\s*let timer = 0;/);
  // With neither reads nor a dot of its own to send, the last dots go and nothing ticks.
  assert.match(group, /if \(reads \|\| shareOn\) return;\s*previousAlerts\.current = \[\];/);
  assert.match(group, /if \(!ride \|\| !token \|\| !\(reads \|\| shareOn\)\) return;\s*const tick/);
});

test("a new alert is said by the ride voice too, urgent, while riding and where the rider's outputs speak", async () => {
  const { Voice, toVoice } = await import("./rideOutput.ts");
  const said: { text: string; urgent: boolean }[] = [];
  const voice: Pick<InstanceType<typeof Voice>, "speak"> = { speak: (text, urgent) => void said.push({ text, urgent }) };
  // As lib/nativeShell.ts speaksAloud in the app: "my screen reader" spoken too while hidden.
  const speaks = (output: "voice" | "screen-reader" | "both" | "neither", hidden: boolean) => toVoice(output) || (output === "screen-reader" && hidden);
  const crash = "Medical emergency or crash, 400 feet ahead, just now.";
  assert.equal(speakAlert(crash, { riding: true, output: "voice", hidden: false }, voice, speaks), true);
  assert.deepEqual(said, [{ text: crash, urgent: true }]);
  assert.equal(speakAlert(crash, { riding: true, output: "screen-reader", hidden: true }, voice, speaks), true, "the app, locked");
  assert.equal(speakAlert(crash, { riding: true, output: "screen-reader", hidden: false }, voice, speaks), false, "the screen reader reads it");
  assert.equal(speakAlert(crash, { riding: true, output: "neither", hidden: false }, voice, speaks), false);
  assert.equal(speakAlert(crash, { riding: false, output: "voice", hidden: false }, voice, speaks), false, "not riding: Go's screen");
  assert.equal(speakAlert(crash, { riding: true, output: null, hidden: false }, voice, speaks), false);
  assert.equal(said.length, 2);
});
