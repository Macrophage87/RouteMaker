// Reports: its lists and buttons, the how-to behind each heading's (i) (Stephen, 2026-12-27: "Simplicity should be the default").
import assert from "node:assert/strict";
import { test } from "node:test";
import { act } from "react";
import { click, render } from "../testSupport/render.ts";
import { SuggestSheet } from "./Sheets.tsx";
import { report311Log } from "../lib/report311Log.ts";

/** The checklist loads on first use. */
async function checklist(): Promise<void> {
  for (let i = 0; i < 200 && !document.getElementById("log311-info"); i++) await act(() => new Promise<void>((done) => setTimeout(done, 10)));
}

test("the 311 checklist arrives on first use, with the website that takes each problem", async () => {
  report311Log().add("pothole", { words: "on Georgia Avenue Northwest", point: [-77.0275, 38.9566] });
  const nav = { view: "suggest" as const, back: () => undefined, backLabel: () => "Back" };
  const screen = await render(<SuggestSheet nav={nav} roadInfoAtCentre={() => undefined} onReview={null} />);
  await checklist();
  const link = screen.container.querySelector<HTMLAnchorElement>(".log311-group a")!;
  assert.equal(link.href, "https://311.dc.gov/citizen/s/");
  assert.match(screen.text(), /Washington, DC/);
  await screen.unmount();
});

test("Reports: no how-to until its (i) is pressed, one for the 311 checklist and one for suggesting a change", async () => {
  const nav = { view: "suggest", back: () => {}, backLabel: () => "Back" };
  const screen = await render(<SuggestSheet nav={nav as never} roadInfoAtCentre={() => {}} onReview={null} />);
  await checklist();
  for (const [about, words] of [["Your 311 checklist", /check it off/], ["A road or a junction", /An admin reviews each one/]] as const) {
    const button = [...document.querySelectorAll<HTMLButtonElement>("button.info-tip")].find((b) => b.textContent === `About ${about}`)!;
    const info = document.getElementById(button.getAttribute("aria-controls")!)!;
    assert.equal(info.hidden, true);
    await click(button);
    assert.equal(info.hidden, false);
    assert.equal(button.getAttribute("aria-expanded"), "true");
    assert.match(info.textContent ?? "", words);
  }
  await screen.unmount();
});
