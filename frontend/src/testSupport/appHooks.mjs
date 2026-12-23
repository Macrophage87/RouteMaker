/**
 * Module hooks for a test that opens the whole App (openApp.ts), over tsxHooks.mjs:
 *
 * - `maplibre-gl` is fakeMap.mjs: Node has no WebGL.
 * - Vite's `import.meta.glob` (the bundled label glyphs) finds nothing.
 * - Each opening is a fresh page: the `open=N` on App.tsx goes on to every module of ours it imports, so what a module
 *   reads or holds as it loads (the address, the map's areas) is read again.
 */
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { transformWithOxc } from "vite";

const OPEN = /[?&]open=\d+/;

export async function resolve(specifier, context, nextResolve) {
  if (specifier === "maplibre-gl") return { url: new URL("./fakeMap.mjs", import.meta.url).href, shortCircuit: true };
  const found = await nextResolve(specifier, context);
  const open = context.parentURL?.match(OPEN)?.[0].slice(1);
  if (!open || !found.url.startsWith("file:") || found.url.includes("/node_modules/") || OPEN.test(found.url)) return found;
  return { ...found, url: `${found.url}${found.url.includes("?") ? "&" : "?"}${open}` };
}

export async function load(url, context, nextLoad) {
  if (url.startsWith("file:") && url.includes("/mapGlyphAssets.ts")) {
    const text = (await readFile(fileURLToPath(url), "utf8")).replace("import.meta.glob", "(() => ({}))");
    return { format: "module", source: (await transformWithOxc(text, fileURLToPath(url), { lang: "ts" })).code, shortCircuit: true };
  }
  return nextLoad(url, context);
}
