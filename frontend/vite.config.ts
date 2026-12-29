import { defineConfig } from "vite";
import pkg from "./package.json" with { type: "json" };
import react from "@vitejs/plugin-react";
import { licenceNotices } from "./src/licences/notices.mjs";
import { railFixtures } from "./src/lib/railFixturesPlugin.mjs";
import { appWorker } from "./src/sw/swPlugin.mjs";
import { appPreload } from "./src/lib/appPreloadPlugin.mjs";
import { placeKinds } from "./src/lib/placeKindsPlugin.mjs";
import { sizeBudget } from "./src/lib/sizeBudgetPlugin.mjs";
import { mapCells } from "./src/lib/mapCellsPlugin.mjs";

// `npm run build` writes dist/, which the deploy step copies to
// <DATA_ROOT>/frontend for Caddy to serve at / (docs/DEPLOYMENT.md, "The
// public front end"). No sourcemaps: PLAN.md keeps the admin path out of the
// bundle and its sourcemaps, and the simplest way to keep that true is to ship
// none.
//
// `npm run dev` is for working on the UI only. The base map is refused to any
// origin but the site's own (Caddyfile, /basemap/*), so the dev server proxies
// /basemap, /api and /tiles to a stack and rewrites Origin and Referer to that
// stack's own. DEV_STACK names it; the default is the local stack on :80.
const env = (globalThis as { process?: { env?: Record<string, string | undefined> } }).process?.env;
const stack = (env?.DEV_STACK ?? "http://localhost").replace(/\/$/, "");

const toStack = {
  target: stack,
  changeOrigin: true,
  headers: { Origin: stack, Referer: `${stack}/` },
};

const frontendRoot = new URL(".", import.meta.url).pathname;

// The app's version, shown by Plan's heading, in the tab's title and in Help (src/lib/appVersion.ts).
const appVersion: string = pkg.version;

export default defineConfig({
  // licenceNotices completes what build.license writes (src/licences/notices.mjs);
  // railFixtures refuses rail fixtures that no longer fit (src/lib/railFixturesPlugin.mjs); appWorker
  // writes the installable app's service worker, sw.js and its kill switch sw-kill.js (src/sw/swPlugin.mjs); appPreload
  // has index.html preload App's chunks while the language loads (src/lib/appPreloadPlugin.mjs); sizeBudget fails the
  // build when the first load grows past its limit (src/lib/sizeBudgetPlugin.mjs); placeKinds leaves
  // the server's search words out (src/lib/placeKindsPlugin.mjs); mapCells writes the whole-map
  // data files cut into squares beside the bundle (src/lib/mapCellsPlugin.mjs).
  plugins: [
    react(),
    licenceNotices(frontendRoot),
    railFixtures(`${frontendRoot}src/rail-data`),
    appWorker(),
    appPreload(),
    placeKinds(),
    sizeBudget(),
    mapCells(`${frontendRoot}src`),
    { name: "app-version-title", transformIndexHtml: (html) => html.replace("<title>RouteMaker</title>", `<title>RouteMaker ${appVersion}</title>`) },
  ],
  define: { "import.meta.env.VITE_APP_VERSION": JSON.stringify(appVersion) },
  // MapLibre's worker imports a chunk it shares with the main bundle.
  worker: { format: "es" },
  build: {
    outDir: "dist",
    assetsDir: "assets",
    sourcemap: false,
    // App's chunk, the largest, is about 1.23 MB minified and MapLibre's about 1.12 MB (measured 2026-11-12 on
    // release/v0.26.0; docs/DEPLOYMENT.md): a chunk past this has grown.
    chunkSizeWarningLimit: 1300,
    // The Noto icons for stops and notes stay their own cached files, never inlined into App's chunk: there are
    // eighteen, a route shows few, and inlining the small ones put the first load over its budget (v0.27.3).
    assetsInlineLimit: (file) => (file.includes("/src/icons/") ? false : undefined),
    // The bundled packages' licences, which MIT, ISC and BSD-3-Clause all ask
    // to travel with redistributed copies; served at /licenses.txt and linked
    // from the map's credits. Completed by licenceNotices above: the text for
    // packages that ship none, and the packages inside maplibre-gl's bundle.
    license: { fileName: "licenses.txt" },
    rollupOptions: {
      // The app, and a Featured routes post's script (src/post/; core/route_posts.py), which the server's page names
      // as /post.js: a fixed name, revalidated on every load (Caddyfile @frontend), since the page cannot know a hash.
      input: { index: `${frontendRoot}index.html`, post: `${frontendRoot}src/post/main.ts` },
      // A language's catalog (src/i18n/<code>.ts, and the route's sentences in src/i18n/server/<code>.ts, loaded by
      // lib/i18n.ts on choosing it) is named lang-*, which the service worker leaves out of the precache (swCore.mjs
      // LAZY_ASSET): an install does not download all 19.
      output: {
        entryFileNames: (chunk) => (chunk.name === "post" ? "post.js" : "assets/[name]-[hash].js"),
        chunkFileNames: (chunk) => (/\/src\/i18n\/(?:server\/)?[a-z]+\.ts$/.test(chunk.facadeModuleId ?? "") ? "assets/lang-[name]-[hash].js" : "assets/[name]-[hash].js"),
        // The map library and React in chunks of their own, with no app code, so their names (hashes) stay the same
        // across app releases and a returning rider's browser and the installed app keep them. MapLibre's stylesheet
        // stays with the loader's (main.tsx imports it), so the loader does not run the map library before the app.
        codeSplitting: {
          groups: [
            { name: "maplibre", test: /[\\/]node_modules[\\/](maplibre-gl|pmtiles|@protomaps[\\/]basemaps)[\\/](?!.*\.css$)/ },
            { name: "react", test: /[\\/]node_modules[\\/](react|react-dom|scheduler)[\\/]/ },
            // The app modules the loader, App and the post page all import. Left in the automatic chunks, they would
            // share one with the bundler's own helpers, which both vendor chunks import, and tie those to app releases;
            // the build warns if that happens again (src/lib/appPreloadPlugin.mjs vendorLeaks).
            { name: "boot", test: /[\\/]src[\\/]lib[\\/](accessMode|i18n|installOffer)\.ts$/ },
            // The app's stylesheet apart from them: with it in "boot", any page using lib/i18n.ts took the whole app's look,
            // and the rating examples help page (src/post/spotMaps.ts) has its own.
            { name: "styles", test: /[\\/]src[\\/](styles\.css|fonts[\\/]fonts\.css)$/ },
          ],
        },
      },
    },
  },
  server: { proxy: { "/api": toStack, "/tiles": toStack, "/basemap": toStack } },
});
