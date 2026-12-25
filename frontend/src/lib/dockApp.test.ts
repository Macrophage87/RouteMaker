import { test } from "node:test";
import assert from "node:assert/strict";
import { appLinkFor, appLinks } from "./dockApp.ts";

const ANDROID = { userAgent: "Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/131.0 Mobile" };
const IPHONE = { userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X)" };
const PC = { userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", platform: "Win32", maxTouchPoints: 0 };

test("each device gets its own link, else the web's, else none", () => {
  const links = { android: "https://a.example/x", ios: "https://i.example/x" };
  assert.equal(appLinkFor(links, ANDROID), links.android);
  assert.equal(appLinkFor(links, IPHONE), links.ios);
  assert.equal(appLinkFor(links, PC), links.android);
  assert.equal(appLinkFor({ web: "https://w.example/" }, ANDROID), "https://w.example/");
  assert.equal(appLinkFor({ ios: links.ios }, ANDROID), null);
  assert.equal(appLinkFor(undefined, ANDROID), null);
});

test("only plain https links are kept", () => {
  for (const bad of ["http://a.example", "javascript:alert(1)", "intent://x", "bcycle://", "https://u:p@a.example", "https://a.example:8443/x", "not a link", 5, null]) {
    assert.equal(appLinks({ android: bad }), undefined, String(bad));
  }
  assert.deepEqual(appLinks({ android: "https://a.example/x?y=1", ios: "bcycle://" }), { android: "https://a.example/x?y=1", ios: undefined, web: undefined });
});
