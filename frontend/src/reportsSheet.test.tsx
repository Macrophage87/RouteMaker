/** Reports opens on its lists and buttons: the how-to is behind each heading's (i) (Stephen, 2026-12-27: "Simplicity should be the default"). */
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { click, render } from "./testSupport/render.ts";
import { SuggestSheet } from "./app/Sheets.tsx";

test("Reports: no how-to until its (i) is pressed, one for the 311 checklist and one for suggesting a change", async () => {
  const nav = { view: "suggest", back: () => {}, backLabel: () => "Back" };
  const screen = await render(<SuggestSheet nav={nav as never} roadInfoAtCentre={() => {}} onReview={null} />);
  // The checklist loads on first use.
  for (let i = 0; i < 200 && !document.getElementById("log311-info"); i++) await act(() => new Promise<void>((done) => setTimeout(done, 10)));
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
