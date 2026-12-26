// One Share per route (the owner's call on the 2026-12-02 review, U1 to U3), as the rider sees it: Go's route sheet has
// one Share, offering Send link or Share live, and a Save that keeps the route on this device signed out; Plan's
// sharing (Copy link, Share route, Share ride, Share live, Share as image) is one Share with those as its choices.
// Where there is no share sheet, what happened is said, and a link neither shared nor copied shows in a box.
import { test } from "node:test";
import assert from "node:assert/strict";
import { click, press, render } from "./testSupport/render.ts";
import { RouteSummary, type RouteActionsProps } from "./app/RoutePanel.tsx";
import { ShareMenu } from "./app/ShareMenu.tsx";
import type { RouteResponse } from "./lib/api.ts";
import type { AppMode } from "./lib/appMode.ts";
import { embedCode } from "./lib/embedCode.ts";
import { SHARE_KEEP_DEFAULT } from "./lib/sharedRoutes.ts";

const LINK = "https://routemakerdc.com/#q=abc";

function route(): RouteResponse {
  return {
    geometry: { type: "LineString", coordinates: [[-77.05, 38.9], [-77.04, 38.9]] },
    distance_m: 900,
    duration_s: 240,
    stress_spans: [{ from_m: 0, to_m: 900, tier: 1, facility: null }],
    stress_m: { "1": 900 },
    facility_m: { none: 900 },
    attribution: [],
    description: [],
  } as unknown as RouteResponse;
}

function sheet(mode: AppMode, over: { pressed?: string[]; actions?: Partial<RouteActionsProps>; route?: RouteResponse } = {}) {
  const pressed = over.pressed ?? [];
  const press = (what: string) => () => void pressed.push(what);
  const actions: RouteActionsProps = {
    shown: route(), routedPoints: [], routedLoop: false, federalRoute: [], linkNote: "", shareImage: press("image"), copyEmbed: press("embed"),
    keepShown: false, keepForOffline: async () => ({ said: "", kept: false }), keeping: false, keepSpoken: { text: "", count: 0 }, downloadRoute: () => {},
    save: null, savedNote: null,
    share: { route: press("link"), ride: press("ride"), said: { text: "", count: 0 }, box: "", keep: SHARE_KEEP_DEFAULT, onKeep: null },
    ...over.actions,
  };
  const noop = () => {};
  return render(
    <RouteSummary
      route={over.route ?? route()} answer={null} choice={0} around={false} onAround={noop} points={[[-77.05, 38.9], [-77.04, 38.9]]} federal={[]} narrow={false}
      ride={{ onStart: noop, onBroadcast: press("live"), onBroadcastHold: press("qr"), startRef: { current: null } }} onSelectJunction={noop} onScrub={noop} picker={null} pickerCount={0} rideSize={0}
      onEnding={noop} water={null} climbs={null} actions={actions} mode={mode} preset="default" go={{ onGroupRideNoTrails: noop, peek: false, full: false, options: null }}
    />,
  );
}

test("Go: one Share on the route sheet, offering Send link and Share live", async () => {
  const pressed: string[] = [];
  const screen = await sheet("go", { pressed });
  assert.equal(screen.all("button", /^Share/).length, 1, "one control for sharing, not a Share live beside Start");
  const share = screen.button("Share");
  assert.equal(share.getAttribute("aria-expanded"), "false");
  await click(share);
  assert.deepEqual(screen.all("button").filter((b) => b.closest(".share-menu-list")).map((b) => b.textContent), ["Send link", "Share live"]);
  await click(screen.button("Send link"));
  assert.equal(share.getAttribute("aria-expanded"), "false", "a choice closes the list");
  assert.equal(document.activeElement, share, "the focus goes back to Share, not lost with the hidden choice");
  await click(share);
  await click(screen.button("Share live"));
  assert.deepEqual(pressed, ["link", "live"]);
});

test("Plan: Share route, Share ride, Share live, Share as image and Copy embed code are the one Share's choices; no Copy link", async () => {
  const pressed: string[] = [];
  const screen = await sheet("plan", { pressed });
  assert.equal(screen.all("button", /^Share/).length, 1, "Share live is not beside Start, nor Share as image in More");
  await click(screen.button("Share"));
  assert.deepEqual(screen.all("button").filter((b) => b.closest(".share-menu-list")).map((b) => b.textContent), ["Share route", "Share ride", "Share live", "Share as image", "Copy embed code"]);
  // Share ride and Share live, which start a ride together, say so in a line shown under each.
  const hints = [...document.querySelectorAll(".share-menu-list .share-choice-hint")].map((h) => h.textContent);
  assert.deepEqual(hints, ["Others ride this exact route with you leading.", "Sends the link and starts your ride.", "A map for your website, with your stress, trail and topo layers."]);
  await click(screen.button("Share route"));
  for (const name of ["Share ride", "Share live", "Share as image", "Copy embed code"]) {
    await click(screen.button("Share"));
    await click(screen.button(name));
  }
  assert.deepEqual(pressed, ["link", "ride", "live", "image", "embed"]);
});

test("Go shows no hints under its choices", async () => {
  const screen = await sheet("go");
  await click(screen.button("Share"));
  assert.equal(document.querySelectorAll(".share-choice-hint").length, 0);
});

test("Go: Send link is there on a route no browser ride starts on; Share live, which starts one, is not", async () => {
  // A Walk + transit plan whose line is no walk or ride (lib/rideTrip.ts rideable, ridesLine): no Start, no Start hint.
  const transitOnly = { ...route(), transit: { mode: "walk-transit", key: "w", direct: false, minutes: 20, total_s: 1200, summary: "", bike_only_s: null, comparison: null, riding_quicker: false, steps: [], options: [], notes: [], credits: [], day_type: "weekday", band: null, holiday: false, bike_blackout: false, scheduled: true } } as unknown as RouteResponse;
  const screen = await sheet("go", { route: transitOnly });
  assert.equal(screen.all("button", /^Start/).length, 0);
  // Its one choice runs straight from Share: no list to pick from.
  assert.equal(screen.button("Share").getAttribute("aria-expanded"), null);
  assert.deepEqual([...document.querySelectorAll(".share-menu-list button")].map((b) => b.textContent), ["Send link"]);
});

test("a Share with one choice runs it at once, opening no list", async () => {
  let sent = 0;
  const screen = await render(<ShareMenu choices={[{ key: "send", label: "Send link", onPress: () => sent++ }]} />);
  await click(screen.button("Share"));
  assert.equal(sent, 1);
  assert.equal(screen.button("Share").getAttribute("aria-expanded"), null);
});

test("Escape closes Share's list, back on Share, and goes no further (Go's sheet stays open)", async () => {
  const screen = await sheet("go");
  let outside = 0;
  document.addEventListener("keydown", () => outside++);
  const share = screen.button("Share");
  await click(share);
  await press(screen.button("Send link"), "Escape");
  assert.equal(share.getAttribute("aria-expanded"), "false");
  assert.equal(document.activeElement, share);
  assert.equal(outside, 0);
});

test("Plan, signed in: how long the link is kept is a detail under Share's choices", async () => {
  await sheet("plan", { actions: { share: { route: () => {}, ride: () => {}, said: { text: "", count: 0 }, box: "", keep: SHARE_KEEP_DEFAULT, onKeep: () => {} } } });
  const keep = document.querySelector(".share-keep select");
  assert.ok(keep?.closest(".share-menu-list"), "inside the list");
});

test("Go, signed out: Save keeps the route on this device, with Sign in to sync", async () => {
  let kept = 0;
  const screen = await sheet("go", {
    actions: {
      save: {
        defaultName: () => "",
        onSave: null,
        signIn: () => {},
        keepHere: async () => {
          kept++;
          return { said: "Kept for offline: A to B.", kept: true };
        },
      },
    },
  });
  await click(screen.button("Save route"));
  await new Promise((done) => setTimeout(done, 0));
  assert.equal(kept, 1);
  assert.match(screen.text(), /Kept for offline: A to B/);
  assert.ok(screen.get("link", "Sign in to sync"));
});

test("a link copied in the sheet's place is said, with no box", async () => {
  const screen = await render(<ShareMenu choices={[]} said={{ text: "Link copied.", count: 1 }} />);
  assert.match(screen.text(), /Link copied\./);
  assert.equal(screen.all("textbox").length, 0);
});

test("a link neither shared nor copied is shown in a box to select and copy", async () => {
  const screen = await render(<ShareMenu choices={[]} said={{ text: "Could not copy the link. Select it below and copy it.", count: 1 }} box={LINK} />);
  assert.match(screen.text(), /Select it below and copy it\./);
  const box = screen.get("textbox", "Link") as HTMLInputElement;
  assert.equal(box.value, LINK);
  assert.equal(box.readOnly, true);
});

test("an embed code not copied is shown in a box named for it", async () => {
  const screen = await render(<ShareMenu choices={[]} said={{ text: "", count: 1 }} box={embedCode("https://example.org", "a".repeat(32), 900)} />);
  assert.match((screen.get("textbox", "Embed code") as HTMLInputElement).value, /^<iframe /);
});

test("Share live, held or right-clicked, shows its QR code (lib/broadcastQr.ts), and says how", async () => {
  const pressed: string[] = [];
  const screen = await sheet("go", { pressed });
  await click(screen.button("Share"));
  const live = screen.button("Share live");
  const { act } = await import("react");
  await act(async () => {
    live.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true }));
  });
  assert.deepEqual(pressed, ["qr"]);
  assert.match(document.getElementById(live.getAttribute("aria-describedby") ?? "")?.textContent ?? "", /^Share live: /);
});

test("Go: the location line describes Share, so it is heard before the link is sent", async () => {
  const note = "This link includes your location.";
  const screen = await sheet("go", { actions: { linkNote: note } });
  const share = screen.button("Share");
  const ids = (share.getAttribute("aria-describedby") ?? "").split(" ");
  assert.ok(ids.some((id) => document.getElementById(id)?.textContent === note));
});
