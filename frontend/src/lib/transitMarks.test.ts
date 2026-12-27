import { test } from "node:test";
import assert from "node:assert/strict";
import { legName, lineMark, linesMark } from "./transitMarks.ts";

test("Metro's lines are colour dots, said by name (colour is never the only cue)", () => {
  assert.deepEqual(lineMark("Metro", "Red Line"), { mark: "🔴", spoken: "Red Line" });
  assert.deepEqual(lineMark("wmata-rail", "Orange"), { mark: "🟠", spoken: "Orange Line" });
  for (const [line, dot] of [["Blue", "🔵"], ["Green", "🟢"], ["Yellow", "🟡"], ["Silver", "⚪"]]) {
    assert.equal(lineMark("Metro", `${line} Line`).mark, dot);
  }
  assert.deepEqual(linesMark("Metro", ["Orange Line", "Silver Line"]), { mark: "🟠⚪", spoken: "Orange Line or Silver Line" });
});

test("a bus by its route, MARC and VRE by their line, Baltimore's light rail and subway by their mark", () => {
  assert.deepEqual(lineMark("Metrobus", "C53", "bus"), { mark: "🚌C53", spoken: "bus C53" });
  assert.deepEqual(linesMark("Metrobus", ["C51", "C53"], "bus"), { mark: "🚌C51/C53", spoken: "bus C51 or C53" });
  assert.deepEqual(lineMark("MARC", "Penn Line", "rail"), { mark: "🚆Penn", spoken: "MARC Penn Line" });
  assert.equal(lineMark("MARC", "Camden Line").mark, "🚆Camden");
  assert.equal(lineMark("MARC", "Brunswick Line").mark, "🚆Brunswick");
  assert.deepEqual(lineMark("VRE", "Fredericksburg Line", "rail"), { mark: "🚆Fredericksburg", spoken: "VRE Fredericksburg Line" });
  assert.equal(lineMark("VRE", "Manassas Line").mark, "🚆Manassas");
  assert.deepEqual(lineMark("Light RailLink", "Light RailLink", "light-rail"), { mark: "🚈", spoken: "Light RailLink" });
  assert.deepEqual(lineMark("River LINE", "River LINE", "light-rail"), { mark: "🚈", spoken: "River LINE" });
  assert.deepEqual(lineMark("Atlantic City Rail Line", "Atlantic City Rail Line", "rail"), { mark: "🚆Atlantic City Rail", spoken: "Atlantic City Rail Line" });
  assert.deepEqual(lineMark("Metro SubwayLink", "Metro SubwayLink", "subway"), { mark: "🚇", spoken: "Metro SubwayLink" });
});

test("a leg in a trip's row: its mark and its name to see, its name to hear", () => {
  assert.deepEqual(legName({ mode: "metro", system: "Metro", lines: ["Red Line"] }), { shown: "🔴 Red Line", said: "Red Line" });
  assert.deepEqual(legName({ mode: "metro", system: "Metro", lines: ["Orange Line", "Silver Line"] }), { shown: "🟠⚪ Orange Line or Silver Line", said: "Orange Line or Silver Line" });
  assert.deepEqual(legName({ mode: "bus", system: "Metrobus", lines: ["C51", "C53"] }), { shown: "🚌 C51/C53", said: "bus C51 or C53" });
  assert.deepEqual(legName({ mode: "rail", system: "MARC", lines: ["Penn Line"] }), { shown: "🚆 MARC Penn Line", said: "MARC Penn Line" });
});
