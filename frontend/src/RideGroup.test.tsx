// RideGroup rendered (testSupport/render.ts): a broadcast followed while riding, its ride read from a fake server.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { render } from "./testSupport/render.ts";
import { RideGroup } from "./RideGroup.tsx";
import { SameRideDialog } from "./SameRideDialog.tsx";
import type { LonLat } from "./lib/geo.ts";
import { rideOf } from "./lib/rideGroup.ts";
import { newRideSecret, sealValue } from "./lib/rideSeal.ts";

const LINE: LonLat[] = [
  [-77.05, 38.9],
  [-77.04, 38.9],
];

/** A ride followed by its link, whose server answers each read with `alerts` (sealed with the link's key). */
async function followed(riding: boolean, onAlert: ((text: string) => void) | null, leader?: { route: LonLat[] }) {
  const secret = newRideSecret();
  const on = (await rideOf(secret))!;
  const sealed = await sealValue(on.seal, "alert", { kind: "medical", text: "", lon: -77.045, lat: 38.9 });
  const realFetch = globalThis.fetch;
  globalThis.fetch = (async (url: string) => {
    if (String(url).endsWith(`/api/rides/${on.id}`)) {
      const path = leader && { sealed: await sealValue(on.seal, "path", { route: leader.route, trail: LINE }), age_s: 1 };
      const body = { dots: [], alerts: leader ? [] : [{ id: "a1", sealed, age_s: 5 }], leader_path: path, every_s: 2 };
      return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    return new Response("{}", { status: 404 });
  }) as typeof fetch;
  const screen = await render(
    <RideGroup
      type="mass-ride"
      line={LINE}
      getMap={() => null}
      here={LINE[0]}
      broadcast={{ id: "line1", lead: "0".repeat(32), leading: false, secret }}
      riding={riding}
      onAlert={onAlert}
    />,
  );
  return { screen, done: () => void (globalThis.fetch = realFetch) };
}

/** Waits (up to 5 s, the first reads' pace) until `ready` says so. */
async function until(ready: () => boolean): Promise<void> {
  for (let i = 0; i < 100 && !ready(); i += 1) await act(async () => void (await new Promise((resolve) => setTimeout(resolve, 50))));
}

test("riding, a new alert goes to Ride mode's outputs (onAlert), once; its own alert region stays quiet", async () => {
  const told: string[] = [];
  const r = await followed(true, (text) => told.push(text));
  try {
    await until(() => told.length > 0);
    assert.equal(told.length, 1);
    assert.match(told[0], /^Medical emergency or crash/);
    const region = r.screen.container.querySelector('[role="alert"]');
    assert.equal(region?.textContent?.trim(), "", "not read twice");
  } finally {
    r.done();
  }
});

test("riding behind a leader who re-routes: said once, and not for the route both ride", async () => {
  const told: string[] = [];
  const leader = { route: LINE };
  const r = await followed(true, (text) => told.push(text), leader);
  try {
    await act(async () => void (await new Promise((resolve) => setTimeout(resolve, 2500))));
    assert.deepEqual(told, []);
    leader.route = [LINE[0], [-77.045, 38.905], LINE[1]];
    await until(() => told.length > 0);
    await act(async () => void (await new Promise((resolve) => setTimeout(resolve, 2500))));
    assert.deepEqual(told, ["The leader changed route. It is on the map."]);
  } finally {
    r.done();
  }
});

test("not riding, a new alert is read from this page's own alert region", async () => {
  const told: string[] = [];
  const r = await followed(false, (text) => told.push(text));
  try {
    await until(() => /Medical/.test(r.screen.container.querySelector('[role="alert"]')?.textContent ?? ""));
    assert.deepEqual(told, []);
    assert.match(r.screen.container.querySelector('[role="alert"]')?.textContent ?? "", /Medical emergency or crash/);
  } finally {
    r.done();
  }
});

test("the dot question says who sees it, when and for how long, a line each, and describes the dialog with them", async () => {
  const lines = async (broadcast: { id: string; lead: string | null; leading: boolean; secret: string } | null) => {
    const screen = await render(<RideGroup type="group-ride" line={LINE} getMap={() => null} here={null} secret={newRideSecret()} broadcast={broadcast} riding />);
    await until(() => screen.all("dialog").length > 0);
    const dialog = screen.dialog(/^Show me as a dot to others on this ride\?$/);
    const note = document.getElementById(dialog.getAttribute("aria-describedby")!)!;
    const said = [...note.querySelectorAll("li")].map((li) => li.textContent);
    await screen.unmount();
    return said;
  };
  assert.deepEqual(await lines(null), ["Only while the app is open", "Only within 0.25 mi (400 m) of the route", "No name", "Position encrypted, gone after 2 minutes"]);
  assert.deepEqual(await lines({ id: "line1", lead: "0".repeat(32), leading: false, secret: newRideSecret() }), ["Only while the app is open", "On or off the route", "No name", "Position encrypted, gone after 2 minutes"]);
});

test("Same ride or a new one? says why it asks, then what each answer does to the link", async () => {
  const screen = await render(<SameRideDialog open onSame={() => {}} onNew={() => {}} onCancel={() => {}} />);
  const dialog = screen.dialog("Same ride or a new one?");
  assert.equal(dialog.querySelector("p")?.textContent, "This link went out over 12 hours ago.");
  assert.deepEqual([...dialog.querySelectorAll("li")].map((li) => li.textContent), ["Same ride: the old link still works", "New ride: the old link won't show it"]);
});
