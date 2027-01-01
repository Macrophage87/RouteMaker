// Plan's short Directions in the rider's language: a road with no name is worded, not left in the API's English.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { LANGUAGES, loadLanguage, setLanguageForTest } from "./lib/i18n.ts";
import type { RouteResponse } from "./lib/api.ts";
import { RouteDescription } from "./RouteDescription.tsx";

const stretch = (from: number, to: number, street: string, turn: object | null) => ({ kind: "stretch", from_m: from, to_m: to, from_mi: 0, to_mi: 0, street, tier: 1, facility: null, turn, text: "A stretch." });
const ROUTE = {
  preset: "default",
  distance_m: 2150,
  geometry: { type: "LineString", coordinates: [[-77.05, 38.9], [-77.02, 38.9]] },
  description: [
    stretch(0, 500, "unnamed road", null),
    stretch(500, 510, "path", { movement: "left", onto: "path", cross: "the road" }),
    stretch(510, 1000, "path", { movement: "left", onto: "path", cross: "service road beside Lee Highway" }),
  ],
} as unknown as RouteResponse;

test("a crossing and a road with no name are in the rider's language", async () => {
  try {
    for (const lang of LANGUAGES.filter((l) => l !== "en")) {
      await loadLanguage(lang);
      setLanguageForTest(lang);
      const screen = await render(<RouteDescription route={ROUTE} fold />);
      const list = screen.container.querySelector(".description-list")?.textContent ?? "";
      assert.match(list, /Lee Highway/, lang);
      // Tagalog says "service road" as English does.
      assert.doesNotMatch(list, lang === "tl" ? /the road|unnamed/i : /the road|service road|unnamed/i, `${lang}: ${list}`);
      await screen.unmount();
    }
  } finally {
    setLanguageForTest("en");
  }
});
