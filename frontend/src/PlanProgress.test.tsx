// Which step a plan is on, as the server says it (Stephen, 2026-12-29), and what Go says when its full plan fails.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { render } from "./testSupport/render.ts";
import { planStepSaid, STEP_POLL_MS, stepsDone, usePlanStep } from "./lib/planProgress.ts";
import { requestPlanStep, type PlanStep } from "./lib/api.ts";

function Step({ planId, ask }: { planId: string | null; ask: (id: string) => Promise<PlanStep | null> }) {
  const step = usePlanStep(planId, ask);
  return <p>{planStepSaid(step)} {stepsDone(step)}</p>;
}

test("the step follows the server's word, and starts again with a new plan", async (context) => {
  context.mock.timers.enable({ apis: ["setTimeout"] });
  const asked: string[] = [];
  let now: PlanStep | null = null;
  const ask = async (id: string) => (asked.push(id), now);
  const tick = () => act(async () => { context.mock.timers.tick(STEP_POLL_MS); await Promise.resolve(); });
  const screen = await render(<Step planId="one" ask={ask} />);
  assert.match(screen.text(), /^Planning/);
  await tick();
  assert.match(screen.text(), /^Planning/, "not known: no guess");
  now = "calm";
  await tick();
  assert.match(screen.text(), /Step 3 of 5: Looking for calmer streets 0.4/);
  await screen.rerender(<Step planId="two" ask={ask} />);
  assert.match(screen.text(), /^Planning/);
  await screen.rerender(<Step planId={null} ask={ask} />);
  const before = asked.length;
  await tick();
  assert.equal(asked.length, before, "nothing planned: nothing asked");
});

test("a server that fails or knows nothing is no step", async () => {
  const from = (response: () => Promise<Response>) => requestPlanStep("plan-id-1", { fetchImpl: response as never });
  assert.equal(await from(async () => Response.json({ step: "crossings" })), "crossings");
  assert.equal(await from(async () => Response.json({ step: null })), null);
  assert.equal(await from(async () => Response.json({ error: "x" }, { status: 429 })), null);
  assert.equal(await from(async () => { throw new TypeError("offline"); }), null);
});
