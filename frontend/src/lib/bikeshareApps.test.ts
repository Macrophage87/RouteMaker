import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { APPS_PLUGIN, appLinkFor, BIKESHARE_APPS } from "./bikeshareApps.ts";
import { KNOWN_OPERATORS } from "./bikeshareDocks.ts";

const ANDROID = { userAgent: "Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/131.0 Mobile" };
const IPHONE = { userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X)" };
const PC = { userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", platform: "Win32", maxTouchPoints: 0 };

test("every bikeshare has its app at the dock", () => {
  // A new system fails here until it has one (docs/OPERATIONS.md, "Bikeshare feeds").
  assert.deepEqual(Object.keys(BIKESHARE_APPS).sort(), KNOWN_OPERATORS.map((o) => o.id).sort());
});

test("each phone gets its own shop's page or the app's own link, a computer the web's", () => {
  for (const [id, app] of Object.entries(BIKESHARE_APPS)) {
    assert.equal(appLinkFor(app, PC), app.web, id);
    assert.equal(appLinkFor(app, IPHONE), app.ios ?? app.web, id);
    assert.equal(appLinkFor(app, ANDROID), app.android && !app.ownLink ? `https://play.google.com/store/apps/details?id=${app.android}` : app.web, id);
    assert.equal(new URL(app.web).protocol, "https:", id);
  }
});

test("an iPad that says it is a Mac gets the App Store", () => {
  assert.equal(appLinkFor(BIKESHARE_APPS.pogoh, { userAgent: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", platform: "MacIntel", maxTouchPoints: 5 }), "https://apps.apple.com/us/app/id557237724");
});

test("our Android app may open each one: its manifest names every package", () => {
  // Android 11+ hides an app the manifest doesn't name, and the button would open the store though it is installed.
  const manifest = readFileSync(new URL("../../../mobile/android/app/src/main/AndroidManifest.xml", import.meta.url), "utf8");
  const named = [...manifest.matchAll(/<package android:name="([\w.]+)" \/>/g)].map((m) => m[1]).filter((p) => p !== "com.garmin.android.apps.connectmobile");
  const ours = new Set(Object.values(BIKESHARE_APPS).flatMap((app) => app.android ?? []));
  assert.deepEqual(named.sort(), [...ours].sort());
  // Without these the button would quietly keep its link.
  const java = (name: string) => readFileSync(new URL(`../../../mobile/android/app/src/main/java/org/routemaker/phone/${name}.java`, import.meta.url), "utf8");
  assert.ok(java("AppsPlugin").includes(`@CapacitorPlugin(name = "${APPS_PLUGIN}")`));
  assert.match(java("AppsPlugin"), /public void open\(PluginCall call\)/);
  assert.match(java("MainActivity"), /registerPlugin\(AppsPlugin\.class\);/);
});
