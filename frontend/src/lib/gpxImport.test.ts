import { test } from "node:test";
import assert from "node:assert/strict";
import { GPX_NS_11, MAX_GPX_BYTES } from "./gpx.ts";
import { GPX_ACCEPT, OPENS_WHAT, gpxAccept, importGpx, readGpx, type ImportJob, type ImportOutcome } from "./gpxImport.ts";

const GOOD = new Blob([
  `<gpx xmlns="${GPX_NS_11}" version="1.1" creator="t"><trk><trkseg>` +
    `<trkpt lat="38.90" lon="-77.03"/><trkpt lat="38.91" lon="-77.02"/><trkpt lat="38.92" lon="-77.03"/>` +
    `</trkseg></trk></gpx>`,
]);

test("a GPX file is read into a plan; anything else is a sentence, not an exception", async () => {
  const good = await readGpx(GOOD);
  assert.ok(good.ok && good.plan.points.length >= 2);
  for (const text of ["<kml/>", "not xml at all", `<gpx xmlns="${GPX_NS_11}" version="1.1"></gpx>`]) {
    const bad = await readGpx(new Blob([text]));
    assert.equal(bad.ok, false, text);
    assert.ok(!bad.ok && bad.message.length > 0 && !/Error:|\bat /.test(bad.message), text);
  }
});

test("a file that is not GPX at all is told what RouteMaker opens (backlog 2026-11-12)", async () => {
  const kml = await readGpx(new Blob(["<kml/>"]));
  assert.ok(!kml.ok && kml.message.endsWith(OPENS_WHAT), !kml.ok ? kml.message : "");
  // Not XML at all: a PDF, a FIT file, a picture.
  for (const bytes of ["%PDF-1.7\n1 0 obj", "\u000e\u0010.FIT binary", "{\"type\": \"FeatureCollection\"}"]) {
    const other = await readGpx(new Blob([bytes]));
    assert.ok(!other.ok && other.message.endsWith(OPENS_WHAT), !other.ok ? other.message : "");
  }
});

test("a file over 20 MB is refused before it is read", async () => {
  let read = false;
  const huge = {
    size: MAX_GPX_BYTES + 1,
    text: async () => {
      read = true;
      return "";
    },
  } as unknown as Blob;
  const outcome = await readGpx(huge);
  assert.equal(outcome.ok, false);
  assert.equal(read, false);
  let made = 0;
  const viaWorker = await importGpx(huge, () => {
    made += 1;
    throw new Error("no worker should be made");
  });
  assert.equal(viaWorker.ok, false);
  assert.equal(read, false);
  assert.equal(made, 0);
});

function fakeWorker(answer: (job: ImportJob) => Promise<ImportOutcome> | "error") {
  const made = { posted: 0, terminated: 0 };
  const make = () => {
    const w = {
      onmessage: null as ((e: MessageEvent<ImportOutcome>) => void) | null,
      onerror: null as ((e: unknown) => void) | null,
      postMessage: (job: ImportJob) => {
        made.posted += 1;
        const result = answer(job);
        if (result === "error") setTimeout(() => w.onerror?.({}), 0);
        else void result.then((data) => w.onmessage?.({ data } as MessageEvent<ImportOutcome>));
      },
      terminate: () => {
        made.terminated += 1;
      },
    };
    return w;
  };
  return { make, made };
}

test("the worker's answer is the answer, and the worker is ended", async () => {
  const { make, made } = fakeWorker(async () => ({ ok: false, message: "from the worker" }));
  const outcome = await importGpx(GOOD, make);
  assert.deepEqual(outcome, { ok: false, message: "from the worker" });
  assert.deepEqual(made, { posted: 1, terminated: 1 });
});

test("a worker that fails, or cannot be made, falls back to reading on the page", async () => {
  const failing = fakeWorker(() => "error");
  const outcome = await importGpx(GOOD, failing.make);
  assert.ok(outcome.ok);
  assert.equal(failing.made.terminated, 1);
  const unmade = await importGpx(GOOD, () => {
    throw new Error("blocked");
  });
  assert.ok(unmade.ok);
  assert.ok((await importGpx(GOOD, null)).ok);
});

test("a file in any area the site serves opens: before the site has said which, and in the worker after", async () => {
  const pittsburgh = new Blob([(await GOOD.text()).replaceAll("38.9", "40.4").replaceAll("-77.0", "-79.9")]);
  assert.ok((await readGpx(pittsburgh)).ok, "kept until the areas are known");
  const { COVERAGE_BBOX, setCoverageAreas } = await import("./geo.ts");
  const { importJob } = await import("./gpxImport.ts");
  setCoverageAreas([COVERAGE_BBOX]);
  try {
    assert.equal((await readGpx(pittsburgh)).ok, false);
    setCoverageAreas([COVERAGE_BBOX, [-80.6, 39.4, -78.05, 41]]);
    // The worker has its own copy of the map's areas: the page sends them with the file.
    let sent: ImportJob | null = null;
    await importGpx(pittsburgh, fakeWorker(async (job) => {
      sent = structuredClone(job);
      return { ok: false, message: "" };
    }).make);
    setCoverageAreas([COVERAGE_BBOX]);
    assert.ok((await importJob(sent!)).ok, "the worker reads it with them");
  } finally {
    setCoverageAreas([COVERAGE_BBOX]);
  }
});

test("Android's picker gets no filter, so a GPX file labelled application/octet-stream can be picked", () => {
  const phone = "Mozilla/5.0 (Linux; Android 14; SM-S921U; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/130.0 Mobile Safari/537.36";
  assert.equal(gpxAccept(phone), undefined);
  assert.equal(gpxAccept("Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130.0 Mobile Safari/537.36"), undefined);
  assert.equal(gpxAccept("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36"), GPX_ACCEPT);
  assert.equal(gpxAccept("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148"), GPX_ACCEPT);
});
