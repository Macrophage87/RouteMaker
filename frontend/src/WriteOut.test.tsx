// Save and Download GPX refuse a plan edited since its route (the 2026-12-02 review, PL-04), as the rider sees it: the
// Save form and the GPX sheet's button go through the page's gate (lib/planFirst.ts writeOut), and say Update route first.
import { test } from "node:test";
import assert from "node:assert/strict";
import { click, render } from "./testSupport/render.ts";
import { SaveRoute } from "./SaveRoute.tsx";
import { UPDATE_FIRST, writeOut, type RouteOnScreen } from "./lib/planFirst.ts";

const EDITED: RouteOnScreen = { stale: false, samePoints: true, edited: true, ridden: false };

test("Save on an edited plan saves nothing and says Update route first", async () => {
  let saved = 0;
  // As App's saveCurrent: the gate first, the save only past it.
  const onSave = async () => {
    let why = "";
    if (!writeOut(EDITED, (line) => (why = line))) return why;
    saved++;
    return "Saved.";
  };
  const screen = await render(<SaveRoute label="Save route" defaultName={() => "A to B"} onSave={onSave} />);
  await click(screen.button("Save route"));
  await click(screen.button("Save"));
  for (let i = 0; i < 20 && !screen.text().includes("Update route"); i++) await new Promise((r) => setTimeout(r, 5));
  assert.equal(saved, 0);
  assert.match(screen.text(), new RegExp(UPDATE_FIRST.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
});

test("Download GPX on an edited plan writes no file and says Update route first", async () => {
  let files = 0;
  // As App's downloadRoute, handed the GPX sheet's said line.
  const download = (said: (line: string) => void) => {
    if (!writeOut(EDITED, said)) return;
    files++;
  };
  const screen = await render(<SaveRoute label="Save route" defaultName={() => "A to B"} onSave={null} onGpx={download} />);
  await click(screen.button("Save route"));
  await click(screen.button("Download GPX"));
  assert.equal(files, 0);
  assert.match(screen.text(), /Press Update route first/);
});

test("Save signed out, on an edited plan, keeps nothing on the device and says Update route first", async () => {
  let kept = 0;
  // As App's keepForOffline: the same gate before anything is kept.
  const keepHere = async () => {
    let why = "";
    if (!writeOut(EDITED, (line) => (why = line))) return { said: why, kept: false };
    kept++;
    return { said: "Kept for offline.", kept: true };
  };
  const screen = await render(<SaveRoute label="Save route" bar defaultName={() => "A to B"} onSave={null} signIn={() => {}} keepHere={keepHere} />);
  await click(screen.button("Save route"));
  for (let i = 0; i < 20 && !screen.text().includes("Update route"); i++) await new Promise((r) => setTimeout(r, 5));
  assert.equal(kept, 0);
  assert.match(screen.text(), /Press Update route first/);
  assert.equal(screen.all("link", "Sign in to sync").length, 0);
});
