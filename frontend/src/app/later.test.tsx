// The parts loaded on first use (app/later.tsx): nothing shows until their code is in, a failed load shows nothing
// and is asked for again, a dialog once opened stays mounted, and the idle preload fetches each part once.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { click, render } from "../testSupport/render.ts";
import { Once, later, preloadLater } from "./later.tsx";

function Words({ word }: { word: string }) {
  return <p>{word}</p>;
}

/** A part whose loads the test answers by hand. */
function part() {
  const asked: Array<{ ok: () => Promise<void>; fail: () => Promise<void> }> = [];
  const Part = later(
    () =>
      new Promise<typeof Words>((resolve, reject) => {
        asked.push({
          ok: () => act(async () => resolve(Words)),
          fail: () => act(async () => reject(new Error("offline"))),
        });
      }),
  );
  return { Part, asked };
}

test("a later part shows nothing until its code is in, then shows; the idle preload fetches it once", async () => {
  const { Part, asked } = part();
  let idle: (() => void) | null = null;
  preloadLater((run) => (idle = run));
  const screen = await render(<Part word="Roam" />);
  assert.equal(screen.text(), "", "nothing while the part's code arrives");
  idle!();
  preloadLater(() => assert.fail("the preload runs once"));
  assert.equal(asked.length, 1, "rendering and the preload share one load");
  await asked[0].ok();
  assert.equal(screen.text(), "Roam");
});

test("a part whose code does not arrive shows nothing, never an error, and is asked for again once back online", async () => {
  const { Part, asked } = part();
  const screen = await render(<Part word="Riders" />);
  await asked[0].fail();
  assert.equal(screen.text(), "");
  await act(async () => {
    window.dispatchEvent(new window.Event("online"));
  });
  assert.equal(asked.length, 2, "asked again");
  await asked[1].ok();
  assert.equal(screen.text(), "Riders");
});

test("Once renders a part from the first time it is wanted, and keeps it mounted after", async () => {
  const shown = (when: boolean) => (
    <Once when={when}>
      <Words word="Share card" />
    </Once>
  );
  const screen = await render(shown(false));
  assert.equal(screen.text(), "", "never wanted: not rendered, so its code is not fetched for it");
  await screen.rerender(shown(true));
  assert.equal(screen.text(), "Share card");
  await screen.rerender(shown(false));
  assert.equal(screen.text(), "Share card", "closed: still mounted, as the dialog was before it was split out");
});

test("a press can wait for a part's code: loaded() says whether it is in, load() asks once and can be asked again", async () => {
  const { Part, asked } = part();
  assert.equal(Part.loaded(), false);
  let failed = false;
  const first = Part.load().catch(() => (failed = true));
  Part.load().catch(() => undefined);
  assert.equal(asked.length, 1, "one load for both asks");
  await asked[0].fail();
  await first;
  assert.equal(failed, true, "a load that does not arrive is the press's to answer (App says the ride needs a connection)");
  assert.equal(Part.loaded(), false);
  const second = Part.load();
  assert.equal(asked.length, 2, "asked again after a failure");
  await asked[1].ok();
  await second;
  assert.equal(Part.loaded(), true);
});

test("a part that shows something in its place says when its code did not arrive, with a way to ask again", async () => {
  const asked: Array<{ ok: () => Promise<void>; fail: () => Promise<void> }> = [];
  const shown: string[] = [];
  const Part = later(
    () => new Promise<typeof Words>((resolve, reject) => asked.push({ ok: () => act(async () => resolve(Words)), fail: () => act(async () => reject(new Error("offline"))) })),
    ({ word }, failed, again) => (failed ? <button type="button" onClick={() => again(() => shown.push(word))}>{word}: try again</button> : <p>Loading {word}</p>),
  );
  const screen = await render(<Part word="Directions" />);
  assert.equal(screen.text(), "Loading Directions");
  await asked[0].fail();
  assert.deepEqual(shown, []);
  assert.equal(asked.length, 1, "asked once, not over and over");
  await click(screen.button("Directions: try again"));
  assert.equal(screen.text(), "Loading Directions");
  assert.equal(asked.length, 2);
  await asked[1].fail();
  await click(screen.button("Directions: try again"));
  await asked[2].ok();
  assert.equal(screen.text(), "Directions");
  assert.deepEqual(shown, ["Directions"], "told once it shows, so the focus can go to it");
});
