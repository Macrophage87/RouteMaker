import { test } from "node:test";
import assert from "node:assert/strict";
import { GPX_NS_11, MAX_GPX_BYTES } from "./gpx.ts";
import { GPX_ACCEPT, OPENS_WHAT, gpxAccept, importGpx, readGpx, type ImportOutcome } from "./gpxImport.ts";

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

function fakeWorker(answer: (file: Blob) => Promise<ImportOutcome> | "error") {
  const made = { posted: 0, terminated: 0 };
  const make = () => {
    const w = {
      onmessage: null as ((e: MessageEvent<ImportOutcome>) => void) | null,
      onerror: null as ((e: unknown) => void) | null,
      postMessage: (file: Blob) => {
        made.posted += 1;
        const result = answer(file);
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

test("Android's picker gets no filter, so a GPX file labelled application/octet-stream can be picked", () => {
  const phone = "Mozilla/5.0 (Linux; Android 14; SM-S921U; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/130.0 Mobile Safari/537.36";
  assert.equal(gpxAccept(phone), undefined);
  assert.equal(gpxAccept("Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130.0 Mobile Safari/537.36"), undefined);
  assert.equal(gpxAccept("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36"), GPX_ACCEPT);
  assert.equal(gpxAccept("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148"), GPX_ACCEPT);
});

// A ride recorded on a bike computer and exported: a time, heart rate and cadence on every point, the device and the
// rider in its metadata, and a link to the ride's page.
const RECORDED = `<?xml version="1.0" encoding="UTF-8"?>
<gpx xmlns="${GPX_NS_11}" xmlns:gpxtpx="http://www.garmin.com/xmlschemas/TrackPointExtension/v1" version="1.1" creator="Edge 530">
  <metadata>
    <name>Morning loop</name>
    <author><name>A Rider</name><email id="rider" domain="example.com"/></author>
    <link href="https://example.com/activities/123"><text>Ride</text></link>
    <time>2026-12-20T13:05:00Z</time>
  </metadata>
  <wpt lat="38.905" lon="-77.025"><name>Coffee</name><time>2026-12-20T13:30:00Z</time></wpt>
  <trk>
    <name>Morning loop</name>
    <extensions><gpxtpx:Device>Edge</gpxtpx:Device></extensions>
    <trkseg>
      <trkpt lat="38.90" lon="-77.03"><ele>12.5</ele><time>2026-12-20T13:05:00Z</time><sat>9</sat><extensions><gpxtpx:TrackPointExtension><gpxtpx:hr>142</gpxtpx:hr><gpxtpx:cad>88</gpxtpx:cad></gpxtpx:TrackPointExtension></extensions></trkpt>
      <trkpt lat="38.91" lon="-77.02"><ele>14</ele><time>2026-12-20T13:06:00Z</time><speed>6.1</speed></trkpt>
      <trkpt lat="38.92" lon="-77.03"><!-- a note --><ele>15</ele><time>2026-12-20T13:07:00Z</time></trkpt>
    </trkseg>
  </trk>
</gpx>
`;

test("an opened file keeps its line, heights, names and waypoints, and not its times, heart rate or author", async () => {
  const got = await readGpx(new Blob([RECORDED]));
  assert.ok(got.ok);
  const kept = got.plan.verbatim?.text ?? "";
  for (const gone of ["<time>", "2026-12-20", "hr>", "cad>", "142", "A Rider", "<email", "activities/123", "<sat>", "<speed>", "Device"]) {
    assert.ok(!kept.includes(gone), gone);
  }
  for (const stays of ['<trkpt lat="38.90" lon="-77.03"><ele>12.5</ele></trkpt>', "<name>Coffee</name>", "<name>Morning loop</name>", "<ele>15</ele>"]) {
    assert.ok(kept.includes(stays), stays);
  }
  // Opened again, the kept text is the same route.
  const again = await readGpx(new Blob([kept]));
  assert.ok(again.ok);
  assert.deepEqual(again.plan.verbatim?.track, got.plan.verbatim?.track);
  assert.deepEqual(again.plan.points, got.plan.points);
  // A file with nothing to take out is kept byte for byte.
  const plain = await readGpx(GOOD);
  assert.ok(plain.ok && plain.plan.verbatim?.text === (await GOOD.text()));
});
