import { test } from "node:test";
import assert from "node:assert/strict";
import { appLinkFor, BIKESHARE_APPS } from "./bikeshareApps.ts";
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
    for (const [phone, link, shop] of [[ANDROID, app.android, "https://play.google.com/"], [IPHONE, app.ios, "https://apps.apple.com/"]] as const) {
      assert.equal(appLinkFor(app, phone), link ?? app.web, id);
      if (link) assert.ok(link.startsWith(shop), link);
    }
    assert.equal(new URL(app.web).protocol, "https:", id);
  }
});
