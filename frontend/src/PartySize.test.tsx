// Go's party size on the share-bike ride types, as the rider sees and hears it (Stephen, 2026-12-12).
import { test } from "node:test";
import assert from "node:assert/strict";
import { useState } from "react";
import { click, render } from "./testSupport/render.ts";
import { PartySize } from "./PartySize.tsx";
import { PARTY_MAX, dialFields, fitDials, offersParty, startDials } from "./lib/dials.ts";
import { decodePlan, encodePlan } from "./lib/planHash.ts";
import { legDials } from "./lib/rideTrip.ts";
import { choose } from "./lib/rideTypeDialog.ts";

function Stepper({ start = 1, seen }: { start?: number; seen: number[] }) {
  const [party, setParty] = useState(start);
  return (
    <PartySize
      party={party}
      onChange={(n) => {
        seen.push(n);
        setParty(n);
      }}
    />
  );
}

test("one group, 1 person at first; three taps on + make a party of 4", async () => {
  const seen: number[] = [];
  const screen = await render(<Stepper seen={seen} />);
  const group = screen.get("group", "People in your party");
  assert.match(group.textContent ?? "", /1 person/);
  const more = screen.button("One more person");
  for (let i = 0; i < 3; i++) await click(more);
  assert.deepEqual(seen, [2, 3, 4]);
  assert.match(group.textContent ?? "", /4 people/);
  assert.equal(group.querySelector("[aria-live]")?.textContent?.includes("4 people"), true, "the count is said as it changes");
  // Tabbing in, each button is described by the count.
  const described = more.getAttribute("aria-describedby");
  assert.equal(described ? group.ownerDocument.getElementById(described)?.textContent : null, "4 people");
});

test("it stays between 1 and the most, the buttons still there to focus at either end", async () => {
  const seen: number[] = [];
  const screen = await render(<Stepper seen={seen} />);
  const fewer = screen.button("One fewer person");
  assert.equal(fewer.getAttribute("aria-disabled"), "true");
  await click(fewer);
  assert.deepEqual(seen, []);
  const top = await render(<Stepper start={PARTY_MAX} seen={seen} />);
  await click(top.all("button", "One more person").at(-1)!);
  assert.deepEqual(seen, []);
});

test("the party is the share-bike ride types' only, sent and linked from 2 up", () => {
  assert.deepEqual(["bikeshare", "bikeshare-transit", "rebalance"].filter((p) => offersParty(p as never)).length, 3);
  assert.equal(offersParty("default"), false);
  assert.equal(fitDials("bikeshare", { ...startDials("bikeshare"), party: 4 }).party, 4);
  assert.equal(fitDials("bikeshare", { ...startDials("bikeshare"), party: 1 }).party, undefined);
  assert.equal(fitDials("bikeshare", { ...startDials("bikeshare"), party: 40 }).party, PARTY_MAX);
  assert.equal(fitDials("default", { ...startDials("default"), party: 4 }).party, undefined);
  assert.equal(dialFields(fitDials("bikeshare", { party: 4 })).party, 4);
  assert.equal(dialFields(startDials("bikeshare")).party, undefined);
  // Kept from Bikeshare to Bikeshare + transit, dropped on Default.
  const four = fitDials("bikeshare", { party: 4 });
  assert.equal(choose("bikeshare-transit", null, four, null).party, 4);
  assert.equal(choose("default", null, four, null).party, undefined);
  // A ride's own walk is no share bike.
  assert.equal(legDials(four, "walk").party, undefined);
  assert.equal(legDials(four, "bikeshare").party, 4);
  // In the link.
  const hash = encodePlan([[-77.0063, 38.8973], [-77.0436, 38.9096]], "bikeshare", four);
  assert.match(hash, /party=4/);
  assert.equal(decodePlan(hash).dials.party, 4);
});
