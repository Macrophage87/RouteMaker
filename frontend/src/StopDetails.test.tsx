// A stop's details (Stephen 2026-12-13: "if you go to the grocery store give the shopping list", "Or for intervals, the
// prescription"), as the rider meets them: Plan's stop dialog takes them, the link carries them, and the dialog opened
// again from that link shows them; Ride's stop card shows them as text.
import { test } from "node:test";
import assert from "node:assert/strict";
import { useState } from "react";
import { click, render, type } from "./testSupport/render.ts";
import { StopNameDialog, type StopNameAsk } from "./StopNameDialog.tsx";
import { RideStopCard } from "./RideStopCard.tsx";
import type { LonLat } from "./lib/geo.ts";
import { STOP_DETAILS_MAX, STOP_DETAILS_TOO_LONG, ViaMarks, stopDetails, stopDetailsFit } from "./lib/pointKinds.ts";
import { decodePlan, encodePlan } from "./lib/planHash.ts";
import type { NoteIcon } from "./lib/routeNotes.ts";

const LIST = "Milk\nEggs & bread\n<b>Coffee</b>";

/** The dialog as Plan holds it: open on `ask`, and what its main button gave back. */
async function dialogOn(ask: StopNameAsk, answer: (details: string) => string | null = () => null) {
  const done: { name: string; icon: NoteIcon | undefined; details: string }[] = [];
  function Host() {
    const [open, setOpen] = useState<StopNameAsk | null>(ask);
    return (
      <StopNameDialog
        ask={open}
        onDone={(name, icon, details) => {
          done.push({ name, icon, details });
          const why = answer(details);
          if (!why) setOpen(null);
          return why;
        }}
        onCancel={() => setOpen(null)}
      />
    );
  }
  const screen = await render(<Host />);
  return { screen, done };
}

test("Plan's stop dialog takes details; the link carries them, and the dialog opened again from it shows them", async () => {
  const { screen, done } = await dialogOn({ mode: "rename", name: "Grocery" });
  // A stop with no details has "+ Details" in place of the box (the 2026-12-13 review); pressed, the box shows, focused.
  assert.deepEqual(screen.all("textbox", "Details (optional)"), []);
  await click(screen.button("+ Details"));
  const box = screen.get("textbox", "Details (optional)") as HTMLTextAreaElement;
  assert.equal(document.activeElement, box);
  assert.equal(box.tagName, "TEXTAREA", "several lines");
  assert.equal(box.maxLength, STOP_DETAILS_MAX);
  await type(box, LIST);
  await click(screen.button("Save"));
  assert.deepEqual(done, [{ name: "Grocery", icon: undefined, details: LIST }]);
  assert.equal(screen.all("dialog").length, 0, "closed");

  // As App keeps it: on the stop's pair, then into the link and back from it.
  const marks = new ViaMarks();
  const points: LonLat[] = [[-77.0, 38.9], marks.named([-77.01, 38.9], "Grocery"), [-77.02, 38.9]];
  marks.setDetails(points[1], done[0].details);
  const hash = encodePlan(points, "default", undefined, [], [], undefined, "q", [], undefined, stopDetails(points, marks.detailsOf, marks.isVia));
  const opened = decodePlan(hash);
  const reopened = new ViaMarks();
  reopened.detailsAt(reopened.nameAt(opened.points, opened.names), opened.details);
  const again = await dialogOn({ mode: "rename", name: reopened.nameOf(opened.points[1]) ?? "", details: reopened.detailsOf(opened.points[1]) });
  const shown = again.screen.get("textbox", "Details (optional)") as HTMLTextAreaElement;
  assert.equal(shown.value, LIST, "the list as typed, its line breaks too");
  assert.deepEqual(again.screen.all("button", "+ Details"), [], "a stop with details opens with its box shown");
});

test("details too long for the route's link keep the dialog open, said, until shortened", async () => {
  const { screen, done } = await dialogOn({ mode: "rename", name: "Track" }, (details) => (details.length > 20 ? STOP_DETAILS_TOO_LONG : null));
  await click(screen.button("+ Details"));
  const box = screen.get("textbox", "Details (optional)");
  await type(box, "4 x 4 min at threshold, 3 min easy between");
  await click(screen.button("Save"));
  assert.ok(screen.dialog("Edit stop"), "still open");
  assert.equal(screen.get("alert").textContent, STOP_DETAILS_TOO_LONG);
  assert.equal(box.getAttribute("aria-invalid"), "true");
  await type(box, "4 x 4 min");
  assert.equal(screen.get("alert").textContent, "", "the warning goes once the words change");
  await click(screen.button("Save"));
  assert.equal(screen.all("dialog").length, 0);
  assert.equal(done.length, 2);
  // The page's own check: five full lists are more than one link holds.
  const many = new Map([1, 2, 3, 4, 5].map((i) => [i, "x".repeat(STOP_DETAILS_MAX)]));
  assert.equal(stopDetailsFit(many), false);
  assert.equal(stopDetailsFit(new Map([[1, LIST]])), true);
});

test("Ride's stop card shows the details under the name, as text; a stop without any shows no box", async () => {
  const stop = { point: [-77.01, 38.9] as LonLat, number: 2, name: "Grocery", details: LIST };
  const noop = () => {};
  const screen = await render(<RideStopCard stop={stop} next rider={null} line={[]} onClose={noop} onSkip={noop} onDone={noop} />);
  const card = screen.dialog("Grocery");
  const details = screen.get("region", "Stop details");
  assert.ok(card.contains(details));
  assert.equal(details.textContent, LIST);
  assert.equal(details.querySelector("b"), null, "never HTML");
  // Under the name, before the map and the buttons.
  const order = [...card.querySelectorAll("h2, [role=region], [role=img], button")].map((el) => el.tagName + (el.getAttribute("role") ?? ""));
  assert.deepEqual(order.slice(0, 3), ["H2", "DIVregion", "DIVimg"]);
  await screen.rerender(<RideStopCard stop={{ ...stop, details: undefined }} next rider={null} line={[]} onClose={noop} onSkip={noop} onDone={noop} />);
  assert.deepEqual(screen.all("region", "Stop details"), []);
});
