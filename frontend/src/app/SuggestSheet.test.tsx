// Reports' steps for suggesting a change, as a numbered list a rider follows in order.
import assert from "node:assert/strict";
import { test } from "node:test";
import { render } from "../testSupport/render.ts";
import { SuggestSheet } from "./Sheets.tsx";

test("Reports lists the steps in order, then who reviews a change", async () => {
  const nav = { view: "suggest" as const, back: () => undefined, backLabel: () => "Back" };
  const screen = await render(<SuggestSheet nav={nav} roadInfoAtCentre={() => undefined} onReview={null} />);
  const steps = [...screen.container.querySelectorAll("ol li")].map((step) => step.textContent);
  assert.equal(steps.length, 2);
  assert.match(steps[0]!, /a road\.$/);
  assert.match(steps[1]!, /^Choose Suggest a change/);
  assert.match(screen.text(), /An admin reviews each one before the map changes\./);
});
