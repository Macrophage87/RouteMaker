// Settings, Display (app/Sheets.tsx SettingsSheet), as the rider sees it: the settings most riders change first,
// Language, Units and Colors, then the accessibility group (review 2026-12-02, U6).
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRef } from "react";
import { click, render, spokenText } from "../testSupport/render.ts";
import { SettingsSheet, type SettingsSheetProps } from "./Sheets.tsx";
import { DEFAULT_PREFS } from "../lib/rideOutput.ts";

const props = {
  nav: { view: "settings", back: () => {}, backLabel: () => "Back" },
  settingsHeadingRef: createRef<HTMLHeadingElement>(),
  ridePrefs: DEFAULT_PREFS,
  changeRidePrefs: () => {},
  rideText: { size: "normal", onChange: () => {} },
  weight: { saved: null, split: "rider", onSave: () => {}, onClear: () => {} },
  announce: () => {},
  linkNote: "",
  accessMode: false,
  toggleAccessMode: () => {},
  myGo: { myGo: {}, signedIn: false, save: () => {}, setHome: () => {}, said: "", geoGate: {}, searchBias: () => undefined },
  announcements: { level: "brief", choose: () => {} },
  mode: "plan",
  signInAvailable: false,
  menu: { onSuggest: () => {}, onGpx: () => {}, onReview: null },
} as unknown as SettingsSheetProps;

test("Display lists Language, Units and Colors before Accessibility mode and the switches under it", async () => {
  const screen = await render(<SettingsSheet {...props} />);
  await click(screen.get("tab", "Display"));
  const panel = screen.container.querySelector("#settings-panel-display");
  assert.ok(panel && !panel.hasAttribute("hidden"));
  const said = spokenText(panel).replace(/\s+/g, " ");
  const at = (words: string) => {
    const i = said.indexOf(words);
    assert.ok(i >= 0, `${words} is not in Display`);
    return i;
  };
  assert.ok(at("Language") < at("Units"));
  assert.ok(at("Units") < at("Colors"));
  assert.ok(at("Colors") < at("Accessibility mode"));
  assert.ok(at("Accessibility mode") < at("Screen-reader detail"));
});
