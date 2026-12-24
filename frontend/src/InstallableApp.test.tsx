// When the background downloads start (lib/mapDrawn.ts): the service worker's registration (InstallableApp.tsx) and
// the parts loaded on first use (app/later.tsx), as App starts them.
import { test, type TestContext } from "node:test";
import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import { act, StrictMode } from "react";
import { render } from "./testSupport/render.ts";
import { MAP_WAIT_MS, mapDrawn } from "./lib/mapDrawn.ts";

// The worker is registered only in a production build: this one is.
registerHooks({
  load(url, context, next) {
    const loaded = next(url, context);
    if (!url.endsWith("/lib/appWorker.ts")) return loaded;
    return { ...loaded, source: new TextDecoder().decode(loaded.source as Uint8Array).replace(/import\.meta\.env\.PROD/, "true") };
  },
});

let opened = 0;
/** The app opened afresh, the browser idle; what has started so far. */
async function openApp(t: TestContext, controller: object | null, readyState = "complete", refused = 0) {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const started = { worker: 0, parts: 0 };
  const registration = { waiting: controller && { postMessage() {} }, installing: null, addEventListener() {}, update: async () => undefined };
  const register = async () => {
    started.worker += 1;
    if (started.worker <= refused) throw new TypeError("Failed to fetch");
    return registration;
  };
  Object.defineProperty(navigator, "serviceWorker", { configurable: true, value: { controller, register, addEventListener() {} } });
  Object.assign(window, { isSecureContext: true, requestIdleCallback: (run: () => void) => (run(), 1), cancelIdleCallback() {} });
  Object.assign(globalThis, { requestIdleCallback: (run: () => void) => run() });
  Object.defineProperty(document, "readyState", { configurable: true, value: readyState });
  // A new page's modules: each registers its worker and loads its parts once.
  opened += 1;
  const { useAppStatus, AppStatusBar } = (await import(`./InstallableApp.tsx?${opened}`)) as typeof import("./InstallableApp.tsx");
  const { later, usePreloadLater } = (await import(`./app/later.tsx?${opened}`)) as typeof import("./app/later.tsx");
  later(async () => ((started.parts += 1), () => null));
  const say = () => undefined;
  function App() {
    usePreloadLater();
    return <AppStatusBar status={useAppStatus(false, say)} />;
  }
  const screen = await render(<StrictMode><App /></StrictMode>);
  return { screen, started };
}
const pass = (t: TestContext, ms: number) => act(async () => t.mock.timers.tick(ms));

test("with no map ever drawn, the background downloads start at the time limit", async (t) => {
  const { screen, started } = await openApp(t, null);
  await pass(t, MAP_WAIT_MS - 1);
  // A map that could not be made has taken the app down (no WebGL): still at the limit.
  await screen.rerender(null);
  assert.deepEqual(started, { worker: 0, parts: 0 });
  await pass(t, 1);
  assert.deepEqual(started, { worker: 1, parts: 1 });
});

test("a page an installed worker already has waits for nothing, and offers the update waiting", async (t) => {
  const { screen, started } = await openApp(t, {});
  assert.deepEqual(started, { worker: 1, parts: 1 });
  assert.ok(screen.button(/new version/i));
});

test("once the map has drawn they start, and only once; the worker waits for the page's load too", async (t) => {
  const { started } = await openApp(t, null, "loading");
  assert.deepEqual(started, { worker: 0, parts: 0 });
  await act(async () => mapDrawn());
  assert.deepEqual(started, { worker: 0, parts: 1 });
  await act(async () => window.dispatchEvent(new Event("load")));
  assert.deepEqual(started, { worker: 1, parts: 1 });
  await pass(t, MAP_WAIT_MS);
  assert.deepEqual(started, { worker: 1, parts: 1 });
});

test("a worker that could not be registered is tried once more when the signal is back", async (t) => {
  const { started } = await openApp(t, null, "complete", 2);
  await act(async () => mapDrawn());
  assert.equal(started.worker, 1);
  await act(async () => window.dispatchEvent(new Event("online")));
  assert.equal(started.worker, 2);
  await act(async () => window.dispatchEvent(new Event("online")));
  assert.equal(started.worker, 2, "once");
});
