// What a phrase asks for, read as the server reads it (tests/test_place_kinds.py reads the same phrases).
import { test } from "node:test";
import assert from "node:assert/strict";
import { kindOf, kindPhrase, namesSpot } from "./placeKinds.ts";
import { pageKinds } from "./placeKindsPlugin.mjs";
import cases from "./placeKindsCases.json" with { type: "json" };
import list from "./place-kinds.json" with { type: "json" };

const kinds = list.kinds as Record<string, { en: string[]; es?: string[]; page?: boolean }>;

test("the page and the server read every phrase the same, for the kinds the page answers", () => {
  for (const [typed, kind, spot] of cases as [string, string | null, string?][]) {
    assert.equal(kindOf(typed), !spot && kind && kinds[kind].page ? kind : null, typed);
    if (kind) assert.equal(namesSpot(typed), spot !== undefined, typed);
  }
});

test("words that only say near me are dropped, accents and case too", () => {
  assert.equal(kindPhrase("  Grocery   Store near me "), "grocery store");
  assert.equal(kindPhrase("La farmacia más cercana"), "farmacia");
  assert.equal(kindPhrase("near me"), "near me");
});

test("the download has the page's words, and none of the server's", () => {
  const sent = JSON.parse(pageKinds(JSON.stringify(list)));
  assert.deepEqual(Object.keys(sent.kinds), Object.keys(kinds).filter((kind) => kinds[kind].page));
  for (const [kind, { en }] of Object.entries(sent.kinds as typeof kinds)) assert.deepEqual(en, [...kinds[kind].en, ...(kinds[kind].es ?? [])]);
  assert.deepEqual([sent.asks, sent.place], [list.asks, list.place]);
});
