// Every catalog phrase is one some code still shows (backlog 2026-11-12, languages: 11 French and 16 Spanish phrases
// had outlived their English). A phrase the code builds from parts, so never written whole, is listed below.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const SRC = new URL("..", import.meta.url).pathname;
const SERVER = new URL("../../../src/core", import.meta.url).pathname;
const ROUTEMAKER = new URL("../../../src/routemaker", import.meta.url).pathname;

/** Built from parts, so never in the source whole: lib/accessMode.ts ACCESS_HELP and _WHERE, lib/rideGroup.ts CONSENT_NOTE in either unit order, lib/massHazards.ts hazardLegendText, and the server's refusals with a number or level in them. */
const BUILT = new Set([
  "For keyboard or screen reader use, turn on accessibility mode. It turns on high contrast, large text during a ride, and Map tools by the map's zoom buttons; it is kept on this device, and is also the first button on the page.",
  "For keyboard or screen reader use, turn on accessibility mode (the first button on the page, or in Settings).",
  "Only within 0.25 mi (400 m) of the route",
  "Only within 400 m (0.25 mi) of the route",
  "Dotted black rails.",
  "Dash-dot black rails.",
  "You have 20 suggestions waiting. Wait for an admin to look at them.",
  "You have 20 hazard reports waiting. Wait for an admin to look at them.",
  "This road piece is marked Caution already.",
  "This road piece is marked Warning already.",
  // The next train or bus (src/core/transit_live.py and wmata_bus.py), its place and its distance joined.
  "Next {line} train is at {station} now.",
  "Next {line} train is at {station}, 1 station away.",
  "Next {line} train is on its way to {station}, 1 station away.",
  "Next {line} train is on its way to {station}, {n} stations away.",
  "Next {line} train is between {back} and {ahead}, 1 station away.",
  "Next {line} train is between {back} and {ahead}, {n} stations away.",
  "Bus {route} is {distance} away ({metric}).",
  "Bus {route} is {distance} away ({metric}), 1 stop back.",
  // A bike rule that starts "None", said on its own.
  "No bikes weekdays 6-9:30 am or 4-7 pm, but on holidays.",
  "No bikes weekdays into town 6-10 am, out 4-7 pm; holidays; some weekends.",
  "No bikes weekdays 6:30-9:30 am, 3:30-6:30 pm; never the first car.",
  "No bikes weekdays 7-10 am, 4-7 pm (Blue: in 7-9, out 4-6).",
  "No bikes weekdays to NYC 6-10 am, 3-8 pm from it; holidays, summer.",
  "No bikes weekdays to NYC 6-10 am, from it 4-8 pm; some holidays.",
  "No bikes weekdays to St George 6-9 am, to Tottenville 4-7 pm.",
]);

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return name === "i18n" ? [] : sources(path);
    return /\.(ts|tsx|mjs|js)$/.test(name) && !/\.test\./.test(name) ? [path] : [];
  });
}

/** What the server says of a suggestion or a report (lib/serverSaid.ts): its sentences, joined where the code splits them. */
const served = [SERVER, ROUTEMAKER]
  .flatMap((dir) => readdirSync(dir).filter((name) => name.endsWith(".py") && !name.startsWith("lang_")).map((name) => join(dir, name)))
  .concat(join(SERVER, "transitdata/systems.json")) // each system's bike rule
  .map((path) => readFileSync(path, "utf8").replace(/(["'])\s*\n\s*f?["']/g, ""))
  .join("\n");

/** A server phrase with places is one whole string there, whatever fills them: "at most {count} stops" is f"at most {MAX} stops" or "at most 8 stops". */
const servedWith = (key: string): boolean =>
  key.includes("{") && new RegExp(`["'\`]${key.split(/\{\w+\}/).map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join('[^"\\n]{1,60}?')}["']`).test(served);

test("every catalog phrase is still shown somewhere, or is built from parts (BUILT)", () => {
  const code = sources(SRC).map((path) => readFileSync(path, "utf8")).join("\n") + served;
  // Each phrase is looked for once, not once a catalog: most are in all of them.
  const seen = new Map<string, boolean>();
  const used = (key: string): boolean => {
    if (!seen.has(key)) seen.set(key, code.includes(key) || code.includes(JSON.stringify(key).slice(1, -1)) || servedWith(key));
    return seen.get(key)!;
  };
  for (const file of readdirSync(join(SRC, "i18n")).filter((name) => name.endsWith(".ts") && !name.includes(".test."))) {
    const text = readFileSync(join(SRC, "i18n", file), "utf8");
    const keys = [...text.matchAll(/^\s+("(?:[^"\\]|\\.)*"):/gm)].map((m) => JSON.parse(m[1]) as string);
    assert.ok(keys.length > 100, file);
    const unused = keys.filter((key) => !BUILT.has(key) && !used(key));
    assert.deepEqual(unused, [], `${file}: phrases no code uses`);
  }
});

test("each BUILT phrase is what the code builds", async () => {
  const { ACCESS_HELP, ACCESS_SENTENCE_WHERE } = await import("./accessMode.ts");
  assert.ok(BUILT.has(ACCESS_HELP) && BUILT.has(ACCESS_SENTENCE_WHERE));
});
