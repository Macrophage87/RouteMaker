/** Start ride on a computer simulates the ride (lib/startOnComputer.ts), on a phone it rides: the button, and its window. */
import "./testSupport/browserStorage.ts";
import { test } from "node:test";
import assert from "node:assert/strict";
import { click } from "./testSupport/render.ts";
import { openApp } from "./testSupport/openApp.ts";
import { RIDES_UNFINISHED_KEEP_MS } from "./lib/regionPack.ts";
import { turning, dom, device, press, kept, planned } from "./testSupport/simulatedRide.ts";

for (const mode of ["go", "plan"] as const) {
  test(`${mode}: the button says Simulate ride on a computer and Start ride on a phone`, async () => {
    device(true);
    const computer = await planned(mode);
    assert.ok(computer.all("button", "Simulate ride").length);
    assert.equal(computer.all("button", "Start ride").length, 0);
    await computer.unmount();
    device(false);
    const phone = await planned(mode);
    assert.ok(phone.all("button", "Start ride").length);
    assert.equal(phone.all("button", "Simulate ride").length, 0);
    await phone.unmount();
  });
}

test("on a computer the press opens a phone-size window and hands it the route, once; this page stays as it was", async () => {
  device(true);
  const opened: unknown[][] = [];
  dom.open = ((...how: unknown[]) => (opened.push(how), {})) as typeof open;
  const page = await planned("plan");
  const before = kept();
  await press(page, "Simulate ride");
  assert.equal(opened.length, 1);
  assert.equal(opened[0][0], "/", "no route in the address");
  assert.match(String(opened[0][2]), /popup,width=\d+,height=\d+/);
  assert.equal(page.all("button", "Start anyway").length, 0);
  assert.ok(page.all("button", "Simulate ride").length, "still planning");
  assert.equal(kept(), before);

  const { takeSimRide } = await import("./lib/simWindow.ts");
  assert.equal(takeSimRide(), null, "not in the planner's own window");
  const held = Object.getOwnPropertyDescriptor(window, "opener");
  Object.defineProperty(window, "opener", { configurable: true, value: window });
  window.name = String(opened[0][1]);
  assert.match(takeSimRide() ?? "", /Second Street/);
  assert.equal(takeSimRide(), null, "a reload finds none");
  assert.equal(window.name, "", "the ordinary app again: Simulate ride there opens a window, not over itself");
  if (held) Object.defineProperty(window, "opener", held);
  await page.unmount();
});

test("a walk, a run, a trip by train and a trip with a stop are simulated too", async () => {
  device(true);
  const step = { mode: "walk", text: "Walk.", seconds: 300, wait_s: 0, to: null, lines: [], with_bike: false, route_line: true, coordinates: [], turns: [] };
  const walk = { mode: "walk", key: "w", options: [], steps: [step], total_s: 300, minutes: 5, summary: "Walk.", bike_only_s: null, departure: null, credits: [], notes: [], direct: true };
  const train = { ...walk, mode: "bike-transit", steps: [{ ...step, mode: "ride" }], direct: false };
  const stopped = { ...walk, key: "w+w", steps: [step, { ...step, route_line: false }], stop_steps: [1] };
  for (const mode of ["go", "plan"] as const) {
    for (const route of [{ transit: walk, preset: "walk" }, { preset: "run" }, { transit: train, preset: "bike-transit" }, { transit: stopped, preset: "walk" }]) {
      let opened = 0;
      dom.open = (() => ({ n: ++opened })) as unknown as typeof open;
      const page = await planned(mode, {}, (path) => (path === "/api/route" ? { ...turning(), ...route } : null));
      const about = `${mode} ${route.preset}`;
      const button = await page.until(() => page.all("button", "Simulate ride")[0]);
      assert.equal(button.getAttribute("aria-disabled"), null, about);
      await click(button);
      assert.equal(opened, 1, about);
      assert.doesNotMatch(page.container.textContent ?? "", /Bike routes only/);
      await page.unmount();
    }
  }
});

test("Own bike + transit's Ride the whole way is a bike route: it is simulated", async () => {
  device(true);
  let opened = 0;
  dom.open = (() => ({ n: ++opened })) as unknown as typeof open;
  const whole = { mode: "bike-transit", key: "ride", direct: true, options: [], steps: [{ mode: "ride", text: "Ride 20 min to your destination.", seconds: 1200, wait_s: 0, to: null, lines: [], with_bike: true, route_line: false, coordinates: [], turns: [] }], total_s: 1200, minutes: 20, summary: "About 20 min.", bike_only_s: 1200, departure: null, credits: [], notes: [] };
  const page = await planned("plan", {}, (path) => (path === "/api/route" ? { ...turning(), preset: "bike-transit", transit: whole } : null));
  const button = await page.until(() => page.all("button", "Simulate ride")[0]);
  assert.equal(button.getAttribute("aria-disabled"), null);
  await click(button);
  assert.equal(opened, 1);
  await page.unmount();
});

test("a simulated ride's window leaves the phone's map downloads alone; the planner's page lets go of one cut short long ago", async () => {
  device(true);
  dom.open = (() => ({})) as unknown as typeof open;
  const cutShort = "routemaker.regionPacksUnfinished";
  const stored = { [cutShort]: JSON.stringify({ rides: { at: Date.now() - RIDES_UNFINISHED_KEEP_MS - 1000, got: ["a"] } }) };
  const planner = await planned("plan", stored);
  await press(planner, "Simulate ride");
  const handed = (window as unknown as { routemakerSimulatedRide: string }).routemakerSimulatedRide;
  window.dispatchEvent(new Event("online"));
  await planner.until(() => !localStorage.getItem(cutShort));
  await planner.unmount();

  const ride = await openApp({ stored, handed, answer: () => null });
  await ride.until(() => ride.all("button", "Next step")[0]);
  await ride.wait(500);
  window.dispatchEvent(new Event("online"));
  await ride.wait(500);
  assert.equal(localStorage.getItem(cutShort), stored[cutShort]);
  ride.endSim?.();
  await ride.unmount();
});
