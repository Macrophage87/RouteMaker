// Reports' steps for suggesting a change, as a numbered list a rider follows in order.
import assert from "node:assert/strict";
import { test } from "node:test";
import { render } from "../testSupport/render.ts";
import { SuggestSheet } from "./Sheets.tsx";
import { report311Log } from "../lib/report311Log.ts";

test("the 311 checklist arrives on first use, with the website that takes each problem", async () => {
  report311Log().add("pothole", { words: "on Georgia Avenue Northwest", point: [-77.0275, 38.9566] });
  const nav = { view: "suggest" as const, back: () => undefined, backLabel: () => "Back" };
  await import("../Report311Log.tsx");
  const screen = await render(<SuggestSheet nav={nav} roadInfoAtCentre={() => undefined} onReview={null} />);
  const link = screen.container.querySelector<HTMLAnchorElement>(".log311-group a")!;
  assert.equal(link.href, "https://311.dc.gov/citizen/s/");
  assert.match(screen.text(), /Washington, DC/);
});
