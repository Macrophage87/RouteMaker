// Plan's card for a trip over 124 mi (the owner, 2027-01-02): each state as the rider sees it, over a made-up server that
// answers as core/long_trips.py does.
import { afterEach, beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import { act, useState } from "react";
import { click, render, type Screen } from "../testSupport/render.ts";
import { LongTripCard, type LongTripCardProps } from "./LongTripCard.tsx";
import { LONG_POLL_MS, keepTrip, tripOf, wayLine, type LongPlan, type LongTrip, type LongWay } from "../lib/longTrips.ts";
import type { LonLat } from "../lib/geo.ts";
import { encodePolyline6 } from "../lib/polyline.ts";

process.env.TZ = "America/New_York";
const HOME: LonLat = [-77.04, 38.9];
const BOSTON: LonLat = [-71.06, 42.36];
const LINE: LonLat[] = [HOME, [-75.1, 39.9], BOSTON];
const way = (n: number, extra: Partial<LongWay> = {}): LongWay => ({ n, named_for: "own", name: "", distance_m: 989_747, climb_m: 7010, busy_m: 19_312, ferries: 0, ferry_m: 0, ...extra });
const trip = (extra: Partial<LongTrip> = {}): LongTrip => ({ id: "9f", state: "finding", names: ["Home", "Boston"], preset: "default", done: 0, of: 6, paused: false, waiting: false, minutes_left: null, expires_at: null, error: null, picked: null, totals: {}, ways: [], ...extra });
const PLANNING: Partial<LongTrip> = { state: "planning", done: 2, of: 14, minutes_left: 9, picked: 0, ways: [way(0)] };

const realFetch = globalThis.fetch;
const realInterval = globalThis.setInterval;
let polls: (() => void)[] = [];
beforeEach(() => {
  sessionStorage.clear();
  polls = [];
  globalThis.setInterval = ((run: () => void, ms: number) => {
    if (ms !== LONG_POLL_MS) return realInterval(run, ms);
    polls.push(run);
    return polls.length as never;
  }) as typeof setInterval;
});
afterEach(() => {
  globalThis.fetch = realFetch;
  globalThis.setInterval = realInterval;
});
const settle = () => act(async () => new Promise<void>((done) => setTimeout(done, 10)));
/** Five seconds on. */
const later = async () => {
  await act(async () => polls.at(-1)?.());
  await settle();
};

type Sent = { method: string; path: string; body: any };
const plan = (extra: Partial<LongPlan> = {}): LongPlan => ({ points: [HOME, BOSTON], body: JSON.stringify({ points: [HOME, BOSTON], preset: "default", stress: 70 }), pressed: true, names: ["Home", "Boston"], located: [], isPicked: () => true, places: [], ...extra });

/** The card as App holds it. `server.now` is the trip on the server, null once gone. */
async function card(now: LongTrip | null, props: Partial<LongTripCardProps> = {}, refuse: (sent: Sent) => [number, string] | null = () => null, there = now) {
  const server = { now: there };
  const sent: Sent[] = [];
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const one: Sent = { method: init?.method ?? "GET", path: new URL(String(input)).pathname, body: init?.body ? JSON.parse(String(init.body)) : null };
    sent.push(one);
    const no = refuse(one);
    if (no) return new Response(JSON.stringify({ code: no[1] }), { status: no[0] });
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
    if (one.method === "DELETE") return ((server.now = null), new Response(null, { status: 204 }));
    if (one.path.endsWith("/pick")) return json((server.now = trip({ ...PLANNING, done: 0, minutes_left: null, picked: one.body.way, ways: server.now!.ways })));
    if (one.path.endsWith("/retry")) return json((server.now = trip(PLANNING)));
    if (one.path.endsWith("/route")) return json({ name: "Home to Boston", fixed: true, inputs: { points: [HOME, BOSTON] } });
    if (one.method === "POST") return json({ id: (server.now = trip()).id, state: "finding" }, 201);
    if (one.path.endsWith("/long-trips")) return json(server.now ? [server.now] : []);
    return json({ ...server.now, ways: server.now!.ways.map((w) => ({ ...w, line: encodePolyline6(LINE) })) });
  }) as typeof fetch;
  const seen = { lines: [] as (LonLat[] | null)[], opened: [] as string[] };
  function Page() {
    const [id, setId] = useState(now?.id ?? null);
    const [asked, setAsked] = useState(props.plan ?? null);
    return (
      <LongTripCard
        signedIn
        signIn={() => {}}
        onWay={(line) => seen.lines.push(line)}
        onOpen={(route) => seen.opened.push(route.name)}
        {...props}
        id={id}
        plan={asked}
        onTrip={setId}
        onStarted={() => setAsked((was) => was && { ...was, pressed: false })}
      />
    );
  }
  const screen = await render(<Page />);
  await settle();
  return { screen, sent, seen, server, posts: () => sent.filter((s) => s.method !== "GET") };
}
const lines = (screen: Screen) => [...screen.container.querySelectorAll(".long-trip > p")].map((p) => p.textContent).filter(Boolean);
const buttons = (screen: Screen) => screen.all("button").map((b) => b.textContent);
const stepNow = (screen: Screen) => screen.container.querySelector("[aria-current=step]")?.textContent;

test("Route starts the trip, and the card says what it is doing and that the page may be closed", async () => {
  const { screen, posts } = await card(null, { plan: plan() });
  assert.deepEqual(posts(), [{ method: "POST", path: "/api/me/long-trips", body: { plan: { points: [HOME, BOSTON], preset: "default", stress: 70 }, names: ["Home", "Boston"], places: "picked" } }]);
  assert.ok(screen.get("heading", "Home to Boston"));
  assert.deepEqual(lines(screen), ["Finding ways: 1 of 6", "You can close this page. Find it in Load route."]);
  assert.equal(stepNow(screen), "1Find ways");
  assert.deepEqual(buttons(screen), ["Cancel"]);
});

test("a link opened starts nothing until Plan this trip", async () => {
  const { screen, posts } = await card(null, { plan: plan({ pressed: false }) });
  assert.deepEqual(posts(), []);
  await click(screen.button("Plan this trip"));
  await settle();
  assert.equal(posts().length, 1);
  assert.equal(lines(screen)[0], "Finding ways: 1 of 6");
});

test("a trip this tab already started for the same plan is shown, not started twice", async () => {
  keepTrip(plan().body, "9f");
  const { screen, posts } = await card(null, { plan: plan() }, () => null, trip(PLANNING));
  assert.deepEqual(posts(), []);
  assert.equal(lines(screen)[0], "Stretch 3 of 14");
});

test("waiting, paused, and stretch by stretch, asked for every five seconds only with the page in view", async () => {
  const { screen, server, sent } = await card(trip({ waiting: true }));
  assert.equal(lines(screen)[0], "Waiting for another long trip.");
  server.now = trip(PLANNING);
  await later();
  assert.deepEqual(lines(screen), ["Stretch 3 of 14", "About 9 min left", "You can close this page. Find it in Load route."]);
  assert.equal(stepNow(screen), "3Plan it");
  assert.equal(screen.get("progressbar").getAttribute("value"), "2");
  server.now = trip({ ...PLANNING, paused: true });
  await later();
  assert.deepEqual(lines(screen).slice(0, 2), ["Paused: shorter trips go first.", "Stretch 3 of 14"]);
  const before = sent.length;
  Object.defineProperty(document, "visibilityState", { configurable: true, value: "hidden" });
  await later();
  Reflect.deleteProperty(document, "visibilityState");
  assert.equal(sent.length, before);
});

test("the rider picks a way: each by its name and figures, then it is planned and drawn", async () => {
  const ways = [way(0, { named_for: "trail", name: "Northern Central Trail", ferries: 1, ferry_m: 25_750 }), way(1, { named_for: "town", name: "Harrisburg" }), way(2), way(3, { named_for: "number" })];
  const { screen, posts, seen } = await card(trip({ state: "pick", ways }));
  assert.equal(stepNow(screen), "2Pick a way");
  assert.deepEqual(screen.all("heading").slice(1).map((h) => h.textContent), ["By the Northern Central Trail", "Through Harrisburg", "Your settings", "Way 4"]);
  const figures = [...screen.container.querySelectorAll("dl")].map((dl) => [...dl.querySelectorAll("div")].map((row) => row.textContent));
  assert.deepEqual(figures[0], ["Distance615 mi (990 km)", "Climb23,000 ft (7,010 m)", "Busy roads12 mi (19 km)", "Ferries1, 16 mi (26 km)"]);
  assert.equal(figures[1].length, 3, "no Ferries line where there is none");
  assert.deepEqual(seen.lines, []);
  await click(screen.all("button", "Use this way")[1]);
  await settle();
  assert.deepEqual(posts(), [{ method: "POST", path: "/api/me/long-trips/9f/pick", body: { way: 1 } }]);
  assert.equal(lines(screen)[0], "Stretch 1 of 14");
  assert.equal(document.activeElement?.textContent, "Home to Boston", "the focus is not lost with the button");
  assert.deepEqual(seen.lines, [LINE]);
});

test("done: its length, how long it is kept, what is not checked, and Open route", async () => {
  const done = trip({ state: "done", done: 14, of: 14, picked: 0, ways: [way(0)], expires_at: "2027-01-09T17:00:00Z", totals: { distance_m: 1_001_012, plain: 2 } });
  const { screen, seen } = await card(done);
  assert.deepEqual(lines(screen), ["Ready: 622 mi (1001 km)", "Kept until Jan 9. Save it to keep it.", "Not checked: weekend streets, seasons, ferry times.", "2 stretches not searched for calmer streets."]);
  assert.equal(stepNow(screen), undefined);
  assert.deepEqual(buttons(screen), ["Open route"]);
  await click(screen.button("Open route"));
  await settle();
  assert.deepEqual(seen.opened, ["Home to Boston"]);
});

test("failed: what is kept and Try again; no way at all offers Cancel alone", async () => {
  const { screen, posts } = await card(trip({ ...PLANNING, state: "failed", error: "router" }));
  assert.deepEqual(lines(screen), ["Planning stopped.", "What's finished is kept."]);
  assert.deepEqual(buttons(screen), ["Try again", "Cancel"]);
  await click(screen.button("Try again"));
  await settle();
  assert.equal(posts()[0].path, "/api/me/long-trips/9f/retry");
  assert.equal(lines(screen)[0], "Stretch 3 of 14");
  await screen.unmount();
  const early = await card(trip({ state: "failed", error: "stopped" }));
  assert.deepEqual(lines(early.screen), ["Planning stopped."], "a search that stopped kept nothing");
  await early.screen.unmount();
  const none = await card(trip({ state: "failed", error: "no_way" }));
  assert.deepEqual(lines(none.screen), ["No way found between these places."]);
  assert.deepEqual(buttons(none.screen), ["Cancel"]);
});

test("Cancel deletes the trip, and the plan may be started again", async () => {
  const { screen, posts } = await card(null, { plan: plan() });
  await click(screen.button("Cancel"));
  await settle();
  assert.equal(posts().at(-1)!.method, "DELETE");
  assert.equal(tripOf(plan().body), null);
  assert.deepEqual(buttons(screen), ["Plan this trip"]);
});

test("a trip gone from the server says so, with Close", async () => {
  const { screen, server } = await card(trip(PLANNING));
  server.now = null;
  await later();
  assert.deepEqual(lines(screen), ["This trip is gone. Trips are kept 7 days."]);
  assert.deepEqual(buttons(screen), ["Close"]);
});

test("never from or to the live location; from Home or a favorite, yes", async () => {
  const here = await card(null, { plan: plan({ located: [HOME], places: [HOME] }) });
  assert.deepEqual(here.posts(), []);
  assert.deepEqual(lines(here.screen), ["Pick a start from search or the map. Very long trips can't start from your location."]);
  assert.deepEqual(buttons(here.screen), []);
  await here.screen.unmount();
  const unknown = await card(null, { plan: plan({ isPicked: () => false }) });
  assert.deepEqual(unknown.posts(), [], "a link's start may be anyone's location");
  await unknown.screen.unmount();
  const home = await card(null, { plan: plan({ isPicked: () => false, places: [[-77.0401, 38.9], BOSTON] }) });
  assert.equal(home.posts().length, 1);
  await home.screen.unmount();
  sessionStorage.clear();
  for (const end of [{ located: [BOSTON] }, { isPicked: (point: LonLat) => point === HOME }]) {
    const there = await card(null, { plan: plan(end) });
    assert.deepEqual(there.posts(), []);
    assert.deepEqual(lines(there.screen), ["Pick an end from search or the map. Very long trips can't end at your location."]);
    assert.deepEqual(buttons(there.screen), []);
    await there.screen.unmount();
  }
});

test("signed out: Sign in, a link; the start and end picked are remembered for the way back", async () => {
  const out = await card(null, { plan: plan(), signedIn: false });
  assert.deepEqual(out.posts(), []);
  assert.deepEqual(lines(out.screen), ["Sign in to plan over 124 mi."]);
  assert.equal(out.screen.all("link").length, 1);
  await out.screen.unmount();
  const back = await card(null, { plan: plan({ isPicked: () => false, pressed: false }) });
  assert.deepEqual(buttons(back.screen), ["Plan this trip"]);
});

test("each refusal in a line, before the server is asked where the page knows", async () => {
  const body = (extra: object) => JSON.stringify({ points: [HOME, BOSTON], preset: "default", ...extra });
  const known = async (extra: Partial<LongPlan>) => {
    const { screen, posts } = await card(null, { plan: plan(extra) });
    assert.deepEqual(posts(), []);
    const [line] = lines(screen);
    await screen.unmount();
    return line;
  };
  assert.equal(await known({ points: [HOME, [-75, 40], BOSTON] }), "Over 124 mi, use just a start and an end.");
  assert.equal(await known({ body: body({ loop: true }) }), "Over 124 mi, choose One way.");
  const said = async (status: number, code: string, preset = "default") => {
    const { screen } = await card(null, { plan: plan({ body: body({ preset }) }) }, (sent) => (sent.method === "POST" ? [status, code] : null));
    const all = [lines(screen).at(-1), ...buttons(screen)];
    await screen.unmount();
    return all;
  };
  assert.deepEqual(await said(400, "ride_type", "gravel"), ["Gravel can't plan over 124 mi yet. Everyday can."]);
  assert.deepEqual(await said(400, "ride_type"), ["These ride settings can't plan over 124 mi yet."]);
  assert.deepEqual(await said(429, "two_open"), ["You have two long trips open. Cancel one first.", "Try again"]);
  assert.deepEqual(await said(503, "queue_full"), ["Too many long trips are waiting. Try later.", "Try again"]);
});

test("a way's line is read as it was written", () => {
  assert.deepEqual(wayLine(encodePolyline6(LINE)), LINE);
});
