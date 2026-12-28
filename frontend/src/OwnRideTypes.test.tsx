// The rider's own ride types (the owner, 2026-11-21: "Let people save and name their own configuration dials"; "save as
// my own ride type is a good option") and Go's default from the ride type list ("make a button in the ride type list
// that will make it the default for go"; since 2026-12-12 one "Go starts on" select at the top). Rendered and looked at as the rider sees it (testSupport/render.ts).
import { before, beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import { choose, click, render, type } from "./testSupport/render.ts";
import { RideSection } from "./app/Planner.tsx";
import { RideTypePicker, RideTypeTiles } from "./RideTypePicker.tsx";
import { startDials, type Dials } from "./lib/dials.ts";
import { freeName, matchingOwn, ownNow, ownPlan, ownSetup, parseOwn, readShareJson, reloadOwn, setGoOwn, setOwn, shareJson, withSaved } from "./lib/ownRideTypes.ts";
const ownPlanOf = (s: { preset: PresetId; dials: Dials }) => ownPlan(s.preset, s.dials);
import { applyToDevice, deviceSettings, parseSettings, signInLate } from "./lib/accountSettings.ts";
import type { PresetId } from "./lib/presets.ts";

before(() => RideTypeTiles.load());

beforeEach(() => {
  localStorage.clear();
  reloadOwn();
});

const coffee: Dials = { ...startDials("fast"), waitWeight: 3, sharpTurnWeight: 0 };

test("the popup offers Save as my own ride type once a slider is moved, and the name it is saved under names the popup", async () => {
  const screen = await render(<RideSection preset="fast" dials={startDials("fast")} choosePreset={() => {}} commitDials={() => {}} route={null} typeCard popout />);
  await click(screen.button(/Adjust$/));
  assert.equal(screen.all("button", "Save as my own ride type").length, 0, "nothing to save at the ride type's own start");
  await screen.rerender(<RideSection preset="fast" dials={coffee} choosePreset={() => {}} commitDials={() => {}} route={null} typeCard popout />);
  await click(screen.button("Save as my own ride type"));
  const box = document.querySelector<HTMLInputElement>(".own-ride-save input")!;
  assert.equal(document.querySelector(`label[for="${box.id}"]`)?.textContent, "Name");
  assert.equal(box.value, "My Direct", "a name to start from");
  await type(box, "Saturday coffee ride");
  await click(screen.button("Save"));
  assert.ok(screen.dialog("Ride settings: Saturday coffee ride"), "the popup is named for it");
  assert.equal(screen.all("button", "Save as my own ride type").length, 0, "already one of the rider's own");
  assert.match(screen.text(), /Saved as Saturday coffee ride\./);
  // The ride type's button names it too.
  assert.ok(screen.button(/^Saturday coffee ride/));
  const kept = ownNow().list;
  assert.equal(kept.length, 1);
  assert.deepEqual(ownSetup(kept[0]).preset, "fast");
  assert.equal(ownSetup(kept[0]).dials.waitWeight, 3);
});

test("one saved before 0.54 with an e-bike's ending outside a dock is the one in use once picked, and no longer brings that ending", () => {
  const now = startDials("bikeshare", null, null, false, "ebike");
  const kept = withSaved([], "Share e-bike", "bikeshare", now)[0];
  const [old] = parseOwn([{ ...kept, plan: `${kept.plan}&ending=outside` }]);
  const picked = ownSetup(old, now);
  assert.equal(picked.dials.ending, undefined);
  assert.equal(matchingOwn([old], picked.preset, picked.dials)?.name, "Share e-bike");
});

test("More rides shows the rider's own; picking one sets its ride type and every slider; Remove takes it off", async () => {
  setOwn(withSaved([], "Saturday coffee ride", "fast", coffee));
  const chosen: { preset: PresetId; dials: Dials }[] = [];
  const screen = await render(<RideTypePicker preset="default" dials={startDials("default")} onChoose={(preset, dials) => chosen.push({ preset, dials })} />);
  await click(screen.button(/Change$/));
  await click(screen.button("More rides"));
  assert.ok(screen.get("heading", "Mine"));
  const card = screen.button("Saturday coffee ride");
  assert.match(document.getElementById(card.getAttribute("aria-describedby")!)?.textContent ?? "", /Direct · .*waits count 3x/);
  await click(card);
  assert.equal(chosen.at(-1)?.preset, "fast");
  assert.equal(chosen.at(-1)?.dials.waitWeight, 3);
  assert.equal(chosen.at(-1)?.dials.sharpTurnWeight, 0);
  await click(screen.button(/Change$/));
  await click(screen.button("More rides"));
  await click(screen.button("Remove Saturday coffee ride"));
  assert.equal(screen.all("button", "Saturday coffee ride").length, 0);
  assert.equal(ownNow().list.length, 0);
});

test("saving under a name already used replaces that one; names are folded and capped", () => {
  const one = withSaved([], "Coffee", "fast", coffee, "a1");
  const two = withSaved(one, "  coffee ", "gravel", startDials("gravel"), "b2");
  assert.equal(two.length, 1);
  assert.equal(two[0].id, "a1");
  assert.equal(ownSetup(two[0]).preset, "gravel");
  assert.equal(withSaved([], "x".repeat(60), "fast", coffee)[0].name.length, 40);
  assert.equal(matchingOwn(two, "gravel", startDials("gravel"))?.id, "a1");
  // A trip's own target is not part of the setup.
  assert.equal(matchingOwn(two, "gravel", { ...startDials("gravel"), targetDistanceM: 30000 })?.id, "a1");
  assert.deepEqual(parseOwn([{ id: "a1", name: "x", plan: "#preset=fast&q=1,2" }]), [], "never a route's points");
});

test("picking an own ride type keeps the trip: its loop, Out and back and Leave at", async () => {
  setOwn(withSaved([], "Coffee", "fast", { ...coffee, loop: true, outAndBack: true }, "a1"));
  const trip = { loop: true, outAndBack: true, startAt: "2026-12-26T09:00" };
  const picked: Dials[] = [];
  const picker = (dials: Dials) => <RideTypePicker preset="default" dials={dials} onChoose={(_id, next) => picked.push(next)} />;
  const screen = await render(picker(startDials("default")));
  const pick = async (dials: Dials) => {
    await screen.rerender(picker(dials));
    await click(screen.button(/Change$/));
    await click(screen.button("More rides"));
    await click(screen.button(/^Coffee/));
  };
  await pick({ ...startDials("default"), ...trip });
  assert.deepEqual(picked[0], { ...coffee, ...trip });
  await pick(startDials("default"));
  assert.deepEqual(picked[1], coffee, "and brings no trip of its own");
});

// The owner, 2026-12-12: "The extra spot for make go's default is making things more spread out." One "Go starts on"
// select at the top of the list, not a button under every card.
test("the ride type list has one Go starts on select, not a button under each card; it sets a built-in or own ride type", async () => {
  setOwn(withSaved([], "Coffee", "fast", coffee, "a1"));
  const set: string[] = [];
  const screen = await render(<RideTypePicker preset="default" dials={startDials("default")} onChoose={() => {}} go={{ current: "own:a1", onSet: (k) => set.push(k) }} />);
  await click(screen.button(/Change$/));
  await click(screen.button("More rides"));
  assert.equal(screen.all("combobox", "Go starts on").length, 1, "one, under the tiles");
  assert.equal(screen.all("button", /Go's default/).length, 0, "no button under the cards");
  const go = screen.get("combobox", "Go starts on") as HTMLSelectElement;
  assert.equal(go.value, "own:a1", "says what Go starts on now");
  const options = [...go.options];
  assert.equal(options[0].value, "default");
  assert.equal(options[0].textContent, "Everyday");
  assert.ok(options.some((o) => o.value === "gravel" && o.textContent === "Gravel"));
  assert.ok(!options.some((o) => o.value === "mass-ride"), "Mass Ride is never Go's");
  assert.equal(options.filter((o) => o.value === "default").length, 1);
  const mine = go.querySelector("optgroup");
  assert.equal(mine?.getAttribute("label"), "My ride types");
  assert.deepEqual([...mine!.querySelectorAll("option")].map((o) => [o.value, o.textContent]), [["own:a1", "Coffee"]]);
  await choose(go, "gravel");
  await choose(go, "own:a1");
  await choose(go, "default");
  assert.deepEqual(set, ["gravel", "own:a1", "default"]);
});

test("without Go's default the list has no Go starts on select", async () => {
  const screen = await render(<RideTypePicker preset="default" dials={startDials("default")} onChoose={() => {}} />);
  await click(screen.button(/Change$/));
  await click(screen.button("More rides"));
  assert.equal(screen.all("combobox", "Go starts on").length, 0);
});

test("Go's ride settings have the same Go starts on select", async () => {
  setOwn(withSaved([], "Coffee", "fast", coffee, "a1"));
  const set: string[] = [];
  const section = (n: number) => (
    <RideSection preset="default" dials={startDials("default")} choosePreset={() => {}} commitDials={() => {}} route={null} typeCard={false} popout ask={{ n }} go={{ current: "cargo", onSet: (k) => set.push(k) }} />
  );
  const screen = await render(section(0));
  assert.equal(screen.all("dialog").length, 0);
  await screen.rerender(section(1));
  screen.dialog("Ride settings: Everyday");
  const go = screen.get("combobox", "Go starts on") as HTMLSelectElement;
  assert.equal(go.value, "cargo");
  assert.equal(screen.all("button", /Go's default/).length, 0);
  await choose(go, "own:a1");
  assert.deepEqual(set, ["own:a1"]);
});

test("own ride types and Go's choice of one follow the rider in the account's settings", () => {
  setOwn(withSaved([], "Coffee", "fast", coffee, "a1"));
  setGoOwn("a1");
  const doc = deviceSettings(null);
  assert.equal(doc.own?.[0].name, "Coffee");
  assert.equal(doc.goOwn, "a1");
  const back = parseSettings(JSON.parse(JSON.stringify(doc)))!;
  localStorage.clear();
  reloadOwn();
  applyToDevice(back);
  reloadOwn();
  assert.equal(ownNow().list[0]?.name, "Coffee");
  assert.equal(ownNow().goOwn, "a1");
});

// The owner, 2026-11-21: "In an advanced settings dropdown, have a share and load mechanism to send between people,
// like via JSON."
test("settings go out as plain JSON and come back the same; anything else is refused", () => {
  const text = shareJson("Coffee", "fast", { ...coffee, targetDistanceM: 30000 });
  const body = JSON.parse(text);
  assert.equal(body.kind, "routemaker-ride-settings");
  assert.equal(body.rideType, "fast");
  assert.equal(body.settings.waitWeight, 3);
  assert.equal(body.settings.targetDistanceM, undefined, "a trip's own target stays behind");
  const back = readShareJson(text)!;
  assert.equal(back.name, "Coffee");
  assert.equal(back.preset, "fast");
  assert.equal(ownPlanOf(back), ownPlanOf({ preset: "fast", dials: coffee }));
  assert.equal(readShareJson("not json"), null);
  assert.equal(readShareJson('{"kind":"other"}'), null);
  assert.equal(readShareJson('{"kind":"routemaker-ride-settings","rideType":"nope"}'), null);
  // Values out of range are brought in as a link's would be.
  const wild = readShareJson('{"kind":"routemaker-ride-settings","rideType":"default","settings":{"waitWeight":99,"stress":"x"}}')!;
  assert.equal(wild.dials.waitWeight, 5);
  assert.equal(wild.dials.stress, startDials("default").stress);
});

test("Advanced: settings pasted in and loaded are used at once and kept in My ride types", async () => {
  const chosen: { preset: PresetId; dials: Dials }[] = [];
  const screen = await render(
    <RideSection preset="default" dials={startDials("default")} choosePreset={(preset, dials) => chosen.push({ preset, dials })} commitDials={() => {}} route={null} typeCard popout />,
  );
  await click(screen.button(/Adjust$/));
  // Sharing is at the foot of the one Advanced fold (intuitiveness review, 2026-11-21).
  const fold = document.querySelector<HTMLDetailsElement>(".dials-advanced")!;
  assert.equal(fold.querySelector("summary")?.textContent, "Advanced");
  assert.ok(fold.querySelector(".own-ride-share"), "sharing is in it");
  fold.open = true;
  await type(fold.querySelector("textarea")!, shareJson("Coffee", "fast", coffee));
  await click(screen.button("Load"));
  assert.equal(chosen.at(-1)?.preset, "fast");
  assert.equal(chosen.at(-1)?.dials.waitWeight, 3);
  assert.equal(ownNow().list[0]?.name, "Coffee");
  assert.match(screen.text(), /Loaded Coffee\. It is in My ride types\./);
  await type(fold.querySelector("textarea")!, "hello");
  await click(screen.button("Load"));
  assert.match(screen.text(), /These are not RouteMaker ride settings\./);
});

// Review of #1385: a late sign-in keeps the account's own ride types from another device; a pasted "Commute" does not
// replace the rider's own "Commute"; a pasted target or loop does not reach the ride.
test("a late sign-in merges own ride types one by one, and Go's stays one still in the list", () => {
  const hilly = withSaved([], "Hilly", "mountain-goat", startDials("mountain-goat"), "h1")[0];
  const commute = withSaved([], "Commute", "default", { ...startDials("default"), stress: 90 }, "c1")[0];
  const account = { v: 1, own: [hilly], goOwn: "h1" };
  const atLoad = { v: 1 };
  const device = { v: 1, own: [commute], goOwn: null };
  const step = signInLate(account, device, atLoad);
  assert.deepEqual(step.doc.own?.map((o) => o.name), ["Commute", "Hilly"]);
  assert.equal(step.doc.goOwn, null, "the device's choice, made later");
  const removed = signInLate({ v: 1, own: [hilly, commute], goOwn: "h1" }, { v: 1, own: [commute], goOwn: "h1" }, { v: 1, own: [hilly, commute], goOwn: "h1" });
  assert.deepEqual(removed.doc.own?.map((o) => o.name), ["Commute"]);
  assert.equal(removed.doc.goOwn, null, "Hilly went, so Go's choice of it goes too");
});

test("settings loaded under a name already used keep both; a pasted target or loop stays behind", () => {
  const mine = withSaved([], "Commute", "default", startDials("default"), "c1");
  assert.equal(freeName(mine, "Commute", "fast", coffee), "Commute (2)");
  assert.equal(freeName(mine, "Commute", "default", startDials("default")), "Commute", "the same setup is the same one");
  const read = readShareJson('{"kind":"routemaker-ride-settings","rideType":"default","settings":{"targetDistanceM":99999,"loop":true}}')!;
  assert.equal(read.dials.targetDistanceM, undefined);
  assert.equal(read.dials.loop, undefined);
});

// Release review of #1385: a full list refuses a 21st with a reason, never a silent loss of the oldest; Remove has Undo;
// Create custom then Cancel leaves the focus on the popup's title.
test("a full list of own ride types says so and keeps all twenty; Remove can be undone", async () => {
  let list = withSaved([], "Ride 0", "fast", coffee, "r0");
  for (let i = 1; i < 20; i++) list = withSaved(list, `Ride ${i}`, "fast", { ...coffee, waitWeight: (i % 5) + 1, sharpTurnWeight: i % 6 }, `r${i}`);
  setOwn(list);
  assert.equal(ownNow().list.length, 20);
  const screen = await render(<RideSection preset="gravel" dials={{ ...startDials("gravel"), waitWeight: 4 }} choosePreset={() => {}} commitDials={() => {}} route={null} typeCard popout />);
  await click(screen.button(/Adjust$/));
  await click(screen.button("Save as my own ride type"));
  await type(document.querySelector<HTMLInputElement>(".own-ride-save input")!, "One more");
  await click(screen.button("Save"));
  assert.match(screen.text(), /My ride types is full \(20\)\. Remove one to save another\./);
  assert.equal(ownNow().list.length, 20);
  assert.ok(ownNow().list.some((o) => o.name === "Ride 0"), "the oldest is still there");

  await screen.unmount();
  const picker = await render(<RideTypePicker preset="default" dials={startDials("default")} onChoose={() => {}} />);
  await click(picker.button(/Change$/));
  await click(picker.button("More rides"));
  const at = ownNow().list.findIndex((o) => o.name === "Ride 3");
  await click(picker.button("Remove Ride 3"));
  assert.equal(ownNow().list.length, 19);
  assert.match(picker.text(), /Removed Ride 3\./);
  await click(picker.button("Undo"));
  assert.equal(ownNow().list[at]?.name, "Ride 3", "back where it was");
});

// Surface (#1388): a harder trail level is kept with the rest, and put back through the link's checks.
test("an own ride type keeps its surface and trail level", () => {
  const rough = ownSetup(withSaved([], "Rough", "default", { ...startDials("default"), easyMtb: true, mtbLevel: 3 }, "g1")[0]);
  assert.equal(rough.dials.easyMtb, true);
  assert.equal(rough.dials.mtbLevel, 3);
  const noTrails = ownSetup(withSaved([], "No trails", "mountain-bike", { ...startDials("mountain-bike"), mtbLevel: 0 }, "m1")[0]);
  assert.equal(noTrails.dials.mtbLevel, 0);
  assert.equal(readShareJson(shareJson("Rough", "default", rough.dials))?.dials.mtbLevel, 3);
});
