// A page reloaded on a share bike, or Keep riding: the whole page opened again with what the ride left on the device.
import { after, test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { openApp, type Page } from "./testSupport/openApp.ts";
import { click, onComputer } from "./testSupport/render.ts";
import { at, bikeshareRoute, DROPOFF, LINE_M, lineRoute } from "./testSupport/shareRide.ts";
import { startDials } from "./lib/dials.ts";
import { keepLeftRide, keepLeftRideBike, leftRideBike, RIDE_RESUME_KEY } from "./lib/rideResume.ts";
import { VIA_MARKS } from "./lib/pointKinds.ts";
import { rideLegOf } from "./lib/rideTrip.ts";

let send: ((position: unknown) => void) | null = null;
const real = Object.getOwnPropertyDescriptor(navigator, "geolocation");
after(() => real && Object.defineProperty(navigator, "geolocation", real));

/** The page opened with a Bikeshare trip left going 14 minutes after the bike was undocked, and Resume pressed; `offTrain`: its dock was by a train's last stop, where a ride carries on with no press. */
async function resumed(dock = false, offTrain = false): Promise<{ page: Page; fix: (p: [number, number], speed?: number) => Promise<void> }> {
  onComputer(false);
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: { watchPosition: (ok: typeof send) => ((send = ok), 1), clearWatch() {}, getCurrentPosition() {} } });
  Object.assign(window, { isSecureContext: true });
  const route = bikeshareRoute();
  const points = [at(-40, 260), at(LINE_M, -300)];
  const kept = new Map<string, string>();
  const store = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v), removeItem: (k: string) => void kept.delete(k) };
  keepLeftRide({ route, points, loop: false, preset: "bikeshare", dials: startDials("bikeshare"), fixed: false, wholeTrip: true, ...(offTrain ? { station: { point: at(0, 100), at: Date.now() - 16 * 60_000 } } : {}) }, VIA_MARKS, Date.now(), store);
  const to = { at: at(1500, 200), name: "3rd & H St NE" };
  const walk = rideLegOf(route, points, false).trip!.onward![0];
  keepLeftRideBike({ undockAt: Date.now() - 14 * 60_000 - 5_000, ...(dock ? { dock: { to, route: lineRoute(at(700), to.at, "default"), points: [at(700), to.at], walk: { part: walk, metres: 500 } } } : {}) }, store);
  const page = await openApp({ stored: { [RIDE_RESUME_KEY]: kept.get(RIDE_RESUME_KEY)! }, answer: () => null });
  if (!offTrain) await click(await page.until(() => page.all("button", "Resume ride")[0]));
  await page.until(() => page.container.querySelector(".cue-card") && send);
  const fix = async (p: [number, number], speed = 5) => {
    await act(async () => {
      send!({ coords: { longitude: p[0], latitude: p[1], accuracy: 6, heading: 90, speed }, timestamp: Date.now() });
      await new Promise((resolve) => setTimeout(resolve, 5));
    });
  };
  return { page, fix };
}

const dockButton = (page: Page) => page.container.querySelector(".ride-dock-button")?.getAttribute("aria-label") ?? "";
const card = (page: Page) => page.container.querySelector(".cue-card")?.textContent ?? "";

test("Resume mid-ride starts on the bike: no walk to the dock, the time since it was undocked, and so does Keep riding", async () => {
  const { page, fix } = await resumed();
  await fix(at(800) as [number, number]);
  await fix(at(805) as [number, number]);
  assert.doesNotMatch(page.container.textContent ?? "", /Walk to 4th|Take a classic bike/);
  assert.match(dockButton(page), /Undocked about 14 minutes/);
  assert.match(card(page), /To Union Station/);
  assert.equal(leftRideBike()?.undockAt! < Date.now() - 14 * 60_000, true, "still kept, for the next reload");
  // End ride pressed by mistake.
  const slide = page.container.querySelector<HTMLInputElement>(".ride-slide-range")!;
  const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
  for (const to of [25, 50, 75, 100]) {
    await act(async () => {
      set.call(slide, String(to));
      slide.dispatchEvent(new Event("input", { bubbles: true }));
    });
  }
  await click(await page.until(() => page.all("button", /Keep riding/)[0]));
  await page.until(() => /Undocked/.test(dockButton(page)));
  assert.match(dockButton(page), /Undocked about 14 minutes/);
  await fix(at(810) as [number, number]);
  assert.doesNotMatch(card(page), /Walk to 4th/);
  await page.unmount();
});

test("Resume keeps a drop-off changed on the way: the ride goes on to it", async () => {
  const { page, fix } = await resumed(true);
  for (let i = 0; i <= 4; i += 1) await fix([at(700 + 200 * i)[0], at(0, 50 * i)[1]]);
  await page.until(() => /Dock at 3rd & H St NE\./.test(page.container.textContent ?? ""));
  assert.doesNotMatch(card(page), new RegExp(DROPOFF));
  await page.unmount();
});

test("reloaded on a share bike taken after a train: the ride carries on by itself, on the bike", async () => {
  const { page, fix } = await resumed(false, true);
  assert.equal(page.all("button", "Resume ride").length, 0);
  await fix(at(800) as [number, number]);
  await fix(at(805) as [number, number]);
  assert.match(dockButton(page), /Undocked about 14 minutes/);
  assert.match(card(page), /To Union Station/);
  assert.doesNotMatch(page.container.textContent ?? "", /Walk to 4th|Take a classic bike/);
  await page.unmount();
});

test("reloaded after docking and walking off: the walk goes on, with no Dock button; a changed drop-off keeps its own walk", async () => {
  for (const dock of [false, true]) {
    const { page, fix } = await resumed(dock);
    const end = dock ? at(1500, 200) : at(LINE_M);
    const from = dock ? at(700) : at(800);
    for (let i = 0; i <= 30; i += 1) await fix([from[0] + ((end[0] - from[0]) * i) / 30, from[1] + ((end[1] - from[1]) * i) / 30]);
    await page.until(() => /Dock at /.test(card(page)));
    assert.ok(dockButton(page), "a full dock may still send the rider on");
    for (const m of [-20, -60, -100, -120]) await fix([end[0], end[1] + m / 111_195], 1.4);
    await page.until(() => !dockButton(page));
    const left = localStorage.getItem(RIDE_RESUME_KEY)!;
    await page.unmount();
    const again = await openApp({ stored: { [RIDE_RESUME_KEY]: left }, answer: () => null });
    await click(await again.until(() => again.all("button", "Resume ride")[0]));
    await again.until(() => again.container.querySelector(".cue-card") && send);
    assert.equal(dockButton(again), "");
    assert.doesNotMatch(again.container.textContent ?? "", /Undocked about|Walk to 4th/);
    assert.equal(JSON.parse(localStorage.getItem(RIDE_RESUME_KEY)!).bike?.dock?.to.name, dock ? "3rd & H St NE" : undefined);
    await again.unmount();
  }
});
