import { test } from "node:test";
import assert from "node:assert/strict";
import { BIKESHARE_APPS } from "./bikeshareApps.ts";
import { KNOWN_OPERATORS } from "./bikeshareDocks.ts";
import { appLinkFor, appLinks } from "./dockApp.ts";

const PHONES = [{ userAgent: "Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/131.0 Mobile" }, { userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X)" }];

test("every bikeshare has its app at the dock: here, or in its feed (Capital Bikeshare's alone)", () => {
  // A new system fails here until it has one (docs/OPERATIONS.md, "Bikeshare feeds").
  assert.deepEqual(KNOWN_OPERATORS.map((o) => o.id).filter((id) => !BIKESHARE_APPS[id]), ["cabi"]);
  for (const [id, { name, links }] of Object.entries(BIKESHARE_APPS)) {
    assert.ok(name, id);
    for (const phone of PHONES) {
      const link = appLinkFor(links, phone);
      assert.ok(link, id);
      assert.equal(appLinkFor(appLinks(links), phone), link, `${id}: plain https`);
    }
  }
});
