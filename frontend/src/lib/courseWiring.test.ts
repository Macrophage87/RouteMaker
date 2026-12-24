// The course export's place on the page: Plan's GPX section offers the file type and the device, labelled; the
// line saying what was fitted is said in the section's existing polite region; Go adds no control.
// What the panel shows, says and saves for each type is rendered in src/GpxPanel.test.tsx.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");

test("the GPX section offers the course formats and devices, labelled, and says the result in its polite region", () => {
  const panel = read("../GpxPanel.tsx");
  assert.match(panel, /<label className="select-setting">\s*\{t\("File type"\)\}\s*<select/);
  assert.match(panel, /<label className="select-setting">\s*\{t\("Device"\)\}\s*<select/);
  assert.match(panel, /DEVICE_PROFILES\.map/);
  // The line is said in the section's existing status region, as a new node each time so a repeat is heard.
  const region = panel.slice(panel.indexOf('<div role="status" aria-live="polite">'));
  assert.match(region.slice(0, region.indexOf("</div>")), /<p key=\{courseSaid\.count\} className="hint gpx-course">/);
  // The line goes with a new route, file type or device: it named the last one.
  // So do the lock-screen parts still to save.
  assert.match(panel, /useEffect\(\(\) => \{\s*setCourseSaid\(null\);\s*setParts\(null\);\s*\}, \[route, choice\.format, choice\.profile\]\);/);
  // A GPX download says its line too, once saved.
  assert.match(panel, /if \(onDownload\) onDownload\(sayCourse\);/);
  assert.match(read("../App.tsx"), /const made = routeGpxFile\(route, at, routedLoop, federalRoute\);\s*save\(made\.text, made\.fileName, GPX_SAID_ROUTE\);/);
  // The section's hidden heading names what it holds now, not GPX alone.
  assert.match(panel, /<h3 id="gpx-heading" className="visually-hidden">\s*\{t\("Route file"\)\}\s*<\/h3>/);
});

test("Go adds no control: the choices appear only where the page passes the course download, which Go does not", () => {
  const panel = read("../GpxPanel.tsx");
  assert.match(panel, /const courses = onDownloadCourse !== undefined;/);
  assert.match(panel, /\{courses && \(\s*<div className="gpx-format">/);
  const app = read("../App.tsx");
  assert.match(app, /\.\.\.\(mode === "go" \? \{\} : \{ downloadCourse: downloadCourseRoute \}\)/);
  // Checked against the closures in force, as Download GPX is.
  assert.match(app, /const downloadCourseRoute = [\s\S]{0,300}?checkThen\("download", route\.geometry\.coordinates, false, \(\) => void Promise\.resolve\(downloadCourse\(route, at, format, profile\)\)\.then\(said\), undefined, undefined, walksLine\(route\)\);/);
  // Go's own route row keeps its GPX button alone.
  assert.ok(!/FIT|TCX/.test(read("../app/RoutePanel.tsx")));
});
