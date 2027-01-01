/** Layers, Settings and Suggest are loaded once the app shows (app/PopupSheets.tsx): opened before then. */
import assert from "node:assert/strict";
import { test } from "node:test";
import { openApp } from "../testSupport/openApp.ts";
import { click } from "../testSupport/render.ts";

test("Layers opened before its code is in: its title at once, then the sheet, the focus on its title", async () => {
  const page = await openApp({ mode: "go", mapLate: true, answer: () => null });
  assert.equal(page.container.querySelector("#sheet-layers .map-view"), null, "its code is not in yet");
  await click(page.button("Layers"));
  const sheet = () => page.container.querySelector<HTMLElement>("#sheet-layers");
  assert.equal(sheet()?.hidden, false);
  assert.equal(page.container.querySelector("#sheet-layers-title")?.textContent, "Layers");
  await page.until(() => sheet()?.querySelector(".map-view"));
  await page.wait();
  assert.equal(document.activeElement?.id, "sheet-layers-title");
  assert.equal(page.container.querySelectorAll("#sheet-layers").length, 1);
  await click(page.button("Close"));
  assert.equal(sheet()?.hidden, true);
  await page.unmount();
});
