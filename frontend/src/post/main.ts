/**
 * A Featured routes post's script (core/route_posts.py), and a Network and advocacy post's headline map
 * (core/network_posts.py, networkPage.ts): served at /post.js under that fixed name, so the server's
 * page can name it, and revalidated on every load (Caddyfile @frontend, the beta's nginx). Everything it does is in
 * postPage.tsx, loaded from here so its styles come with it (Vite adds a dynamic import's CSS itself) and the page's
 * words show at once. The page is in English or Spanish: Spanish's catalog comes first where it is the language
 * (lib/i18n.ts loadLanguage), as in the app's main.tsx, since the page's modules word some labels as they load.
 */
import { language, loadLanguage } from "../lib/i18n.ts";
import { followTheme } from "../lib/themeClock.ts";

// The app's theme and the rider's Colors choice here too: the app's stylesheet, which comes with the charts, takes its
// colours from the class, and so does the page's own CSS once it is set (core/route_posts.py STYLE).
const embed = document.getElementById("embed-data");
// The rating examples help page (public/about/rating-examples.html) has only maps, and like the other help pages its own
// look, which follows the phone's setting: no theme class and no app stylesheet.
const spots = document.querySelector(".spot-map");
// An embedded map's page is always light, like its map.
if (!embed && !spots) followTheme();

// A Network and advocacy post (core/network_posts.py) names this script too, for its headline map: its page is in
// English, server-drawn, and has none of a route's charts, so only networkPage.ts loads.
// Its figures drawn live from their data files (figureView.ts) load on their own, so a post with charts and no headline
// map does not load the map library for them.
const network = document.getElementById("network-data");
const liveFigures = document.querySelector("figure.live[data-view]");
if (network) void import("./networkPage.ts").then((page) => page.start());
if (liveFigures) void import("./figureView.ts").then((figures) => figures.start());
// A shared route's map in another site's frame (core/route_embed.py) loads only its map.
// The server words its part of the page in Spanish by the browser's languages; the map's words follow it.
if (embed) {
  void (document.documentElement.lang === "es" && language() === "es" ? loadLanguage("es") : Promise.resolve())
    .then(() => import("./embedMap.ts"))
    .then((page) => page.start());
}
if (spots) void import("./spotMaps.ts").then((page) => page.start());
if (!network && !liveFigures && !embed && !spots) {
  void (language() === "es" ? loadLanguage("es") : Promise.resolve())
    .then(() => import("./postPage.tsx"))
    .then((page) => page.start());
}
