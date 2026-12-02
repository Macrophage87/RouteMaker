// A cue with no voice plays its tone alone (the 2026-12-02 review, A8): the tone wakes the page's audio as speech does,
// so a rider whose phone has no voice for the language hears it. Its own file: the page's audio is made once.
import { test } from "node:test";
import assert from "node:assert/strict";
import { chimed } from "./cueTone.ts";
import type { SpeechApi } from "./rideOutput.ts";

test("a tone on its own wakes the page's audio, as the first speech does", () => {
  let made = 0;
  let resumed = 0;
  class FakeAudio {
    state = "suspended";
    currentTime = 0;
    constructor() {
      made++;
    }
    resume() {
      resumed++;
      return Promise.resolve();
    }
  }
  (globalThis as unknown as { window: Record<string, unknown> }).window ??= {};
  (globalThis as unknown as { window: Record<string, unknown> }).window.AudioContext = FakeAudio;
  const real = { speaking: false, pending: false, paused: false, speak() {}, cancel() {} } as unknown as SpeechApi;
  const tones: string[] = [];
  const synth = chimed(real, async (kind) => void tones.push(kind));
  synth.tone?.("turn");
  assert.deepEqual(tones, ["turn"]);
  assert.equal(made, 1, "the page's audio is made");
  assert.equal(resumed, 1, "and resumed from suspended");
});
