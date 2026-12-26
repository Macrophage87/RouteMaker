// The way between the live site and the test site (SiteSwitch.tsx), in Settings, Account, as each person sees it.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { act, createRef } from "react";
import { click, render } from "./testSupport/render.ts";
import { SiteSwitch } from "./SiteSwitch.tsx";
import { SettingsSheet, type SettingsSheetProps } from "./app/Sheets.tsx";
import { DEFAULT_PREFS } from "./lib/rideOutput.ts";
import { fetchMe, forgetMe } from "./lib/stressEditor.ts";
import { findTestSite } from "./lib/testSite.ts";

const TEST = "https://box.example.net";
const LIVE = "https://live.example.org";

afterEach(() => {
  forgetMe();
  document.head.querySelectorAll("meta").forEach((m) => m.remove());
  window.location.hash = "";
});

/** The link's code loads when the Account tab opens. */
const loaded = () => act(async () => void (await import("./SiteSwitch.tsx")));

/** Who /api/me says this is (fetchMe asks once a page). */
const iAm = (admin: boolean) => fetchMe("x", (async () => new Response(JSON.stringify({ signed_in: true, can_change_lts: admin }))) as typeof fetch);
const meta = (name: string, content: string) => {
  const el = document.createElement("meta");
  el.setAttribute("name", name);
  el.setAttribute("content", content);
  document.head.append(el);
};
const links = (screen: Awaited<ReturnType<typeof render>>) => screen.all("link").map((a) => a.textContent);
/** Presses the link without leaving the page, and says where it would have gone. */
const pressed = async (link: Element) => {
  link.addEventListener("click", (event) => event.preventDefault());
  await click(link);
  return link.getAttribute("href");
};

test("an instance admin gets the link while the test site answers, with the route on the map", async () => {
  await iAm(true);
  let stopped = 0;
  const find: typeof findTestSite = (found) => {
    found(TEST);
    return () => void stopped++;
  };
  const screen = await render(<SiteSwitch find={find} />);
  window.location.hash = "#v=2&q=abc";
  assert.equal(await pressed(screen.get("link", "Open test site")), `${TEST}/#v=2&q=abc`);
  await screen.rerender(<></>);
  assert.equal(stopped, 1);
  assert.deepEqual(links(screen), []);
});

test("an instance admin sees nothing when no test site answers", async () => {
  await iAm(true);
  const screen = await render(<SiteSwitch find={() => () => {}} />);
  assert.equal(screen.container.innerHTML, "");
});

test("for anyone else the test site is not even asked about", async () => {
  await iAm(false);
  const screen = await render(<SiteSwitch find={() => assert.fail("asked")} />);
  assert.equal(screen.container.innerHTML, "");
});

test("the test site's Settings, Account leads back to the live site its page names, and to nothing else", async () => {
  await iAm(false);
  const props = {
    nav: { view: "settings", back: () => {}, backLabel: () => "Back" },
    settingsHeadingRef: createRef<HTMLHeadingElement>(),
    ridePrefs: DEFAULT_PREFS,
    rideText: { size: "normal", onChange: () => {} },
    weight: { saved: null, split: "rider", onSave: () => {}, onClear: () => {} },
    linkNote: "",
    myGo: { myGo: {}, signedIn: false, said: "", geoGate: {}, searchBias: () => undefined },
    announcements: { level: "brief", choose: () => {} },
    mode: "plan",
    menu: { onReview: null },
  } as unknown as SettingsSheetProps;
  // The live address alone, on a page that is not the test site's: nothing.
  meta("routemaker-live-site", LIVE);
  const live = await render(<SettingsSheet {...props} />);
  await click(live.get("tab", "Account"));
  await loaded();
  assert.ok(!links(live).includes("Back to live site"));
  await live.unmount();

  meta("routemaker-test-map", "20261226T010203Z;1798300000");
  const screen = await render(<SettingsSheet {...props} />);
  await click(screen.get("tab", "Account"));
  await loaded();
  assert.equal(await pressed(screen.get("link", "Back to live site")), `${LIVE}/`);
});

test("an address that is not a site's alone gives no way back", async () => {
  for (const bad of ["javascript:alert(1)", "http://live.example.org", `${LIVE}/x`, `${LIVE}@evil.example`, ""]) {
    document.head.querySelectorAll("meta").forEach((m) => m.remove());
    meta("routemaker-test-map", "20261226T010203Z;1798300000");
    meta("routemaker-live-site", bad);
    const screen = await render(<SiteSwitch />);
    assert.equal(screen.container.innerHTML, "", bad);
  }
});

/** A page whose frame loads `words` and whose requests go to `ask`. */
function pageWith(words: string, ask: (url: string) => Promise<unknown>) {
  let load = () => {};
  const frame = { hidden: false, src: "", removed: false, remove: () => void (frame.removed = true), addEventListener: (_: string, on: () => void) => (load = on), contentDocument: { querySelector: () => ({ textContent: words }) }, contentWindow: { fetch: ask } };
  return { frame, load: () => load(), page: { createElement: () => frame, body: { append: () => {} } } as unknown as Document };
}
const settle = () => new Promise((done) => setTimeout(done, 0));

test("the test site is found only when it answers, and never after the asking stopped", async () => {
  const run = async (words: string, ask: (url: string) => Promise<unknown>, stopFirst = false) => {
    const found: string[] = [];
    const asked: string[] = [];
    const at = pageWith(words, (url) => (asked.push(url), ask(url)));
    const stop = findTestSite((address) => found.push(address), at.page);
    assert.equal(at.frame.src, "/api/test-site");
    assert.equal(at.frame.hidden, true);
    at.load();
    if (stopFirst) stop();
    await settle();
    stop();
    assert.ok(at.frame.removed);
    return { found, asked };
  };
  assert.deepEqual(await run(TEST, async () => ({})), { found: [TEST], asked: [`${TEST}/healthz`] });
  assert.deepEqual((await run(TEST, () => Promise.reject(new TypeError("off")))).found, []);
  assert.deepEqual((await run(TEST, async () => ({}), true)).found, []);
  // Not set on the server, or a refusal: nothing is asked.
  assert.deepEqual(await run("", async () => ({})), { found: [], asked: [] });
});
