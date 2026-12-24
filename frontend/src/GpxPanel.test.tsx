// The route's files other than GPX (courseFiles.ts), loaded on first use: what the panel offers, says and saves, in a
// browser and in the phone app, and what it says where the code did not arrive.
import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { act } from "react";
import { choose, click, render } from "./testSupport/render.ts";
import { GpxPanel, downloadCourse, sendCourseToGarmin, sendCourseToWahoo, withCourseFiles, type GpxPanelProps, type Made } from "./GpxPanel.tsx";
import { sampleRoute } from "./lib/courseRoute.test.fixture.ts";
import type { RouteResponse } from "./lib/api.ts";
import type { LonLat } from "./lib/geo.ts";
import { VIA_MARKS } from "./lib/pointKinds.ts";
import { AS_FILE, SENDING, UNREACHED } from "./lib/wahooLink.ts";

const ROUTE = sampleRoute() as unknown as RouteResponse;
const LINE = ROUTE.geometry.coordinates;
const POINTS: LonLat[] = [LINE[0], LINE[100], LINE[LINE.length - 1]];
const NOT_ARRIVED = "The request did not get through. Check your connection and try again.";

const realFetch = globalThis.fetch;
const shell = globalThis as { Capacitor?: unknown };
afterEach(() => {
  globalThis.fetch = realFetch;
  delete shell.Capacitor;
  localStorage.clear();
});

/** The browser's downloads while `run` goes: each file's name and bytes. */
async function saved(run: () => Promise<unknown>): Promise<{ name: string; body: Blob }[]> {
  const files: { name: string; body: Blob }[] = [];
  const [make, press, wait] = [URL.createObjectURL, HTMLAnchorElement.prototype.click, globalThis.setTimeout];
  let last: Blob;
  URL.createObjectURL = (blob) => ((last = blob as Blob), "blob:test");
  // The address is let go ten seconds on: not waited for here.
  globalThis.setTimeout = ((step: () => void, ms?: number) => (ms === 10_000 ? 0 : wait(step, ms))) as typeof setTimeout;
  HTMLAnchorElement.prototype.click = function (this: HTMLAnchorElement) {
    files.push({ name: this.download, body: last });
  };
  try {
    await run();
  } finally {
    [URL.createObjectURL, HTMLAnchorElement.prototype.click, globalThis.setTimeout] = [make, press, wait];
  }
  return files;
}

/** The phone app's bridge, its "Open with" plugin answering `answer`; `calls` holds what was handed to it. */
function phoneApp(answer: () => Promise<unknown> = async () => ({ app: "chooser" })) {
  const calls: { name: string; anyApp?: boolean }[] = [];
  shell.Capacitor = {
    isNativePlatform: () => true,
    isPluginAvailable: () => true,
    nativePromise: (_plugin: string, _method: string, options: { name: string; anyApp?: boolean }) => (calls.push(options), answer()),
    nativeCallback: () => "",
  };
  return calls;
}

const panel = (props: Partial<GpxPanelProps> = {}) => (
  <GpxPanel route={ROUTE} routedPoints={POINTS} points={POINTS} planStatus="ok" imported={null} onImport={() => undefined} onRefine={() => undefined} getMap={() => null} {...props} />
);
const settle = () => act(async () => new Promise((resolve) => setTimeout(resolve, 0)));

test("Plan offers the file types and, for a course, the device; the button names the file and the result is said", async () => {
  const asked: [string, string][] = [];
  const screen = await render(
    panel({
      onDownloadCourse: (format, profile, said) => {
        asked.push([format, profile]);
        said("FIT course made.");
      },
    }),
  );
  const type = screen.get("combobox", /^File type/);
  assert.equal(screen.all("combobox", /^Device/).length, 0, "GPX has no device");
  await choose(type, "pdf-sheet");
  assert.ok(screen.button("Download PDF"));
  assert.equal(screen.all("combobox", /^Device/).length, 0);
  await choose(type, "fit");
  await choose(screen.get("combobox", /^Device/), "wahoo");
  await click(screen.button("Download FIT"));
  assert.deepEqual(asked, [["fit", "wahoo"]]);
  assert.match(screen.container.querySelector('[role="status"]')!.textContent!, /FIT course made\./);
  // The line named the last file type: another clears it.
  await choose(type, "png-lock-dark");
  assert.doesNotMatch(screen.text(), /FIT course made/);
  assert.ok(screen.button("Download image"));
});

test("Go offers no file type or device: GPX alone", async () => {
  const screen = await render(panel());
  assert.equal(screen.all("combobox", /./).length, 0);
  assert.ok(screen.button("Download GPX"));
});

test("a course's code that does not arrive is said in the status region with the focus left on the button, and the next press asks again", async () => {
  let online = false;
  const load = () => (online ? import("./courseFiles.ts") : Promise.reject(new TypeError("Failed to fetch dynamically imported module")));
  const screen = await render(
    panel({
      onDownloadCourse: (format, profile, said) => void withCourseFiles<Made>((files) => files.downloadCourse(ROUTE, POINTS, format, profile), load).then(said),
    }),
  );
  await choose(screen.get("combobox", /^File type/), "fit");
  const button = screen.button("Download FIT");
  await act(async () => (button as HTMLElement).focus());
  let files = await saved(async () => {
    await click(button);
    await settle();
  });
  assert.equal(files.length, 0);
  assert.match(screen.container.querySelector('[role="status"]')!.textContent!, new RegExp(NOT_ARRIVED));
  assert.equal(document.activeElement, button);
  online = true;
  files = await saved(async () => {
    await click(button);
    await act(async () => void (await load()));
    await settle();
  });
  assert.deepEqual(files.map((f) => f.name), ["routemaker-default-1_9mi.fit"]);
  assert.doesNotMatch(screen.text(), /did not get through/);
});

test("in a browser each file is a download, its stops by their own names", async () => {
  VIA_MARKS.named(POINTS[1], "Corner Bakery");
  const files = await saved(async () => {
    assert.match((await downloadCourse(ROUTE, POINTS, "fit", "generic")) as string, /^FIT course/);
    assert.match((await downloadCourse(ROUTE, POINTS, "tcx", "generic")) as string, /^TCX course/);
    assert.match((await downloadCourse(ROUTE, POINTS, "pdf-sheet", "generic")) as string, /^PDF cue sheet/);
    assert.match((await downloadCourse(ROUTE, POINTS, "pdf-strip", "generic")) as string, /strip/i);
  });
  assert.deepEqual(files.map((f) => f.name), ["routemaker-default-1_9mi.fit", "routemaker-default-1_9mi.tcx", "routemaker-default-1_9mi-cues.pdf", "routemaker-default-1_9mi-strip.pdf"]);
  assert.match(await files[0].body.text(), /Corner/);
  assert.match(await files[1].body.text(), /Corner/);
});

test("in the phone app each file goes to the Open with list, none is a bare download (a WebView saves nothing)", async () => {
  const calls = phoneApp();
  const files = await saved(async () => {
    for (const format of ["fit", "tcx", "pdf-sheet"] as const) {
      assert.match((await downloadCourse(ROUTE, POINTS, format, "generic")) as string, /^Choose an app to open the file\. /);
    }
  });
  assert.equal(files.length, 0);
  assert.deepEqual(calls.map((c) => [c.name, c.anyApp]), [["routemaker-default-1_9mi.fit", true], ["routemaker-default-1_9mi.tcx", true], ["routemaker-default-1_9mi-cues.pdf", true]]);
  phoneApp(() => Promise.reject(new Error("refused")));
  assert.equal(await downloadCourse(ROUTE, POINTS, "fit", "generic"), "Could not hand the file on. Is an app that opens it installed?");
});

test("cue sheet images in parts: the button names the next part and saves one a press; one not handed on is offered again", async () => {
  const blobs = [1, 2, 3].map((n) => new Blob([`part ${n}`], { type: "image/png" }));
  const names = [1, 2, 3].map((n) => `lock-${n}.png`);
  const screen = await render(
    panel({ onDownloadCourse: (_format, _profile, said) => said({ line: "Part 1 saved.", queue: { blobs, names, next: 1, cues: 40, button: "Download part 2 of 3" } }) }),
  );
  await choose(screen.get("combobox", /^File type/), "png-lock");
  await click(screen.button("Download image"));
  const next = async (label: string) => {
    await click(screen.button(label));
    await act(async () => void (await import("./courseFiles.ts")));
    await settle();
  };
  phoneApp(() => Promise.reject(new Error("refused")));
  assert.equal((await saved(() => next("Download part 2 of 3"))).length, 0);
  assert.match(screen.text(), /Could not hand the file on/);
  delete shell.Capacitor;
  assert.deepEqual((await saved(() => next("Download part 2 of 3"))).map((f) => f.name), ["lock-2.png"]);
  assert.match(screen.text(), /part 2 of 3 saved/);
  assert.deepEqual((await saved(() => next("Download part 3 of 3"))).map((f) => f.name), ["lock-3.png"]);
  assert.match(screen.text(), /Cue sheet: all 3 parts saved/);
  assert.ok(screen.button("Download image"), "every part saved: the button makes them anew");
});

test("a canvas that cannot draw says so", async () => {
  assert.equal(await downloadCourse(ROUTE, POINTS, "png-lock", "generic"), "Could not make the cue sheet image. Try again, or use the PDF handlebar strip.");
});

test("Send to Wahoo and Garmin: where neither account takes it, the FIT course is saved; a second press while one runs is not sent twice", async () => {
  // Wahoo's first answer is held until a press has come back, so the other always comes while one runs: how long each
  // press waits for its code (withCourseFiles) varies on a busy computer. A second request would be answered at once.
  let answer = () => {};
  const held = new Promise<void>((done) => (answer = done));
  let asked = 0;
  globalThis.fetch = (async () => {
    if (++asked === 1) await held;
    return new Response("{}", { status: 503 });
  }) as typeof fetch;
  const files = await saved(async () => {
    const presses = [sendCourseToWahoo(ROUTE, POINTS, null, "http://localhost"), sendCourseToWahoo(ROUTE, POINTS, null, "http://localhost")];
    const refused = await Promise.race(presses);
    answer();
    assert.deepEqual((await Promise.all(presses)).filter((line) => line !== SENDING), [`${UNREACHED} ${AS_FILE}`]);
    assert.equal(refused, SENDING);
  });
  assert.equal(asked, 1);
  assert.deepEqual(files.map((f) => f.name), ["routemaker-default-1_9mi.fit"]);
  const calls = phoneApp(async () => ({ app: "garmin-connect" }));
  assert.ok(await sendCourseToGarmin(ROUTE, POINTS, null, "http://localhost"));
  assert.deepEqual(calls.map((c) => c.name), ["routemaker-default-1_9mi.fit"]);
});

test("an opened file: what needs a look first, then what became of it, one fact a line", async () => {
  const far = LINE.map(([lon, lat]) => [lon, lat + 0.05] as LonLat);
  const imported = { points: POINTS, preset: null, source: "track", reference: far, referenceM: 42_400, name: "Sunday loop", notes: [{ kind: "joined", parts: 3 }] } as GpxPanelProps["imported"];
  const screen = await render(panel({ imported }));
  const lines = (list: Element) => [...list.querySelectorAll("li")].map((line) => line.textContent);
  const [warned, facts] = [...screen.container.querySelectorAll('[role="status"] ul')];
  assert.ok(lines(warned).includes("The faint line is the file's track."));
  assert.equal(lines(warned).at(-1), "To match it, move or add points, or try another ride type.");
  assert.deepEqual(lines(facts), ['"Sunday loop": a 26.3 mi (42.4 km) track.', "3 parts joined into one route."]);
});
