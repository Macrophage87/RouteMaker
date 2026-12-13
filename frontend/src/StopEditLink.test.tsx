// Plan's Edit stop (the 2026-12-13 review): renaming a stop, changing its icon, or editing its details in the dialog
// writes the page's link again (no new route: the same pair), and details too long for the link keep the dialog open,
// a new stop's too. The dialog rendered as App holds it (lib/stopEdit.ts editStop, then the link written from the
// plan's points and its namesVersion, as App's effect does), and the link read back as the rider's address bar has it.
import { test } from "node:test";
import assert from "node:assert/strict";
import { useEffect, useState } from "react";
import { click, render, type } from "./testSupport/render.ts";
import { StopNameDialog, type StopNameAsk } from "./StopNameDialog.tsx";
import type { LonLat } from "./lib/geo.ts";
import { STOP_DETAILS_MAX, STOP_DETAILS_TOO_LONG, VIA_MARKS, viaIndices } from "./lib/pointKinds.ts";
import { decodePlan, encodePlan } from "./lib/planHash.ts";
import { NOTE_ICON_WORDS } from "./lib/routeNotesPlan.ts";
import { editStop, type StopEditAsk } from "./lib/stopEdit.ts";

const p = (lon: number): LonLat => [lon, 38.9];

/** Plan with `points` and the dialog open on `ask`: what App does with each answer, and its link. */
async function plan(points: LonLat[], ask: StopNameAsk & StopEditAsk) {
  const said: string[] = [];
  function Host() {
    const [open, setOpen] = useState<(StopNameAsk & StopEditAsk) | null>(ask);
    const [list, setList] = useState(points);
    const [namesVersion, setNamesVersion] = useState(0);
    useEffect(() => {
      window.history.replaceState(null, "", encodePlan(list, "default", undefined, viaIndices(list, VIA_MARKS.isVia)));
    }, [list, namesVersion]);
    return (
      <>
        <button type="button" onClick={() => setOpen({ mode: "rename", name: VIA_MARKS.nameOf(list[1]) ?? "", icon: VIA_MARKS.iconOf(list[1]), details: VIA_MARKS.detailsOf(list[1]), index: 1 })}>
          Edit stop
        </button>
        <StopNameDialog
          ask={open}
          onCancel={() => setOpen(null)}
          onDone={(name, icon, details) => {
            if (!open) return null;
            const edit = editStop(open, list, false, name, icon, details);
            if (edit.kind === "too-long") return edit.why;
            setOpen(null);
            if (edit.kind === "add") {
              const stop = VIA_MARKS.named([edit.point[0], edit.point[1]], name);
              VIA_MARKS.setDetails(stop, edit.details);
              setList([...list.slice(0, -1), stop, list[list.length - 1]]);
            }
            if (edit.kind === "changed") {
              setNamesVersion((v) => v + 1);
              said.push(edit.said);
            }
            return null;
          }}
        />
      </>
    );
  }
  const screen = await render(<Host />);
  return { screen, said, link: () => decodePlan(window.location.hash) };
}

test("Edit stop: a new name, icon or details each write the page's link again", async () => {
  const points = [p(-77.03), VIA_MARKS.named(p(-77.02), "Grocery"), p(-77.01)];
  const { screen, said, link } = await plan(points, { mode: "rename", name: "Grocery", index: 1 });
  assert.equal(screen.dialog("Edit stop").querySelector("h2")?.textContent, "Edit stop");
  assert.equal(link().names.get(1), "Grocery");

  await type(screen.get("textbox", "Name (optional)"), "Market");
  await click(screen.button("Save"));
  assert.equal(screen.all("dialog").length, 0, "closed");
  assert.equal(link().names.get(1), "Market", "the name in the link");

  await click(screen.button("Edit stop"));
  await click(screen.get("radio", NOTE_ICON_WORDS.coffee));
  await click(screen.button("Save"));
  assert.equal(link().icons.get(1), "coffee", "the icon in the link");
  assert.equal(link().names.get(1), "Market");

  await click(screen.button("Edit stop"));
  await click(screen.button("+ Details"));
  await type(screen.get("textbox", "Details (optional)"), "Milk\nEggs");
  await click(screen.button("Save"));
  assert.equal(link().details.get(1), "Milk\nEggs", "the details in the link");
  assert.equal(link().points.length, 3, "the same stop, changed in place");
  assert.equal(said.length, 3, "each change said");
});

test("details too long for the link keep the dialog open for a newly added stop too", async () => {
  const full = "x".repeat(STOP_DETAILS_MAX);
  const points = [p(-77.06), ...[1, 2, 3, 4].map((i) => VIA_MARKS.named(p(-77.06 + i / 100), `Stop ${i}`)), p(-77.0)];
  for (const stop of points.slice(1, -1)) VIA_MARKS.setDetails(stop, full);
  const { screen, link } = await plan(points, { mode: "add", name: "", point: p(-76.99) });
  await click(screen.button("+ Details"));
  await type(screen.get("textbox", "Details (optional)"), full);
  await click(screen.button("Add stop"));
  assert.ok(screen.dialog("Name this stop"), "still open");
  assert.equal(screen.get("alert").textContent, STOP_DETAILS_TOO_LONG);
  assert.equal(link().points.length, 6, "not added");
  await type(screen.get("textbox", "Details (optional)"), "Water");
  await click(screen.button("Add stop"));
  assert.equal(screen.all("dialog").length, 0);
  assert.equal(link().points.length, 7, "added once short enough");
  assert.equal(link().details.get(5), "Water");
});
