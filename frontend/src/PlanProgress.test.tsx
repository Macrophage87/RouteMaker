// Which step a plan is on, as the server says it (Stephen, 2026-12-29), and what Go says when its full plan fails.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { click, render } from "./testSupport/render.ts";
import { PlanPanel, type PlanPanelProps } from "./app/PlanPanel.tsx";
import { PlanSteps, STEPS_AFTER_MS, StepsDialog } from "./app/PlanSteps.tsx";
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

test("Plan's popup lists every step, the one under way marked, with the seconds and Cancel", async () => {
  let cancelled = 0;
  const panel = (routing: PlanPanelProps["routing"]) => {
    const noop = () => {};
    return <PlanPanel sentences={[]} button={{ label: "Route", unavailable: null }} onRoute={noop} routing={routing} onCancel={() => (cancelled += 1)} change={null} details={[]} onCloseChange={noop} resetUnavailable={null} onReset={noop} />;
  };
  const popup = () => document.querySelector<HTMLDialogElement>("dialog.plan-steps-dialog");
  const steps = () => [...document.querySelectorAll(".plan-steps li")].map((li) => `${li.getAttribute("aria-current") ?? ""}${li.textContent}`);
  await StepsDialog.load();
  const from = document.body.appendChild(document.createElement("button"));
  from.focus();

  const screen = await render(panel({ step: null, elapsed: "0 s" }));
  assert.equal(popup(), null, "a route that comes at once opens no popup");
  await act(() => new Promise((done) => setTimeout(done, STEPS_AFTER_MS + 50)));
  assert.ok(popup()?.open);
  assert.deepEqual(steps().filter((s) => /^step|Done/.test(s)), [], "not known: no step marked");
  assert.equal(document.activeElement?.textContent, "Planning the route", "not on Cancel, where a second Enter would cancel");

  await screen.rerender(panel({ step: "calm", elapsed: "14 s" }));
  assert.deepEqual(steps(), ["✓Finding a route (Done)", "✓Comparing other ways (Done)", "step●Looking for calmer streets", "○Looking for easier crossings", "○Checking traffic stress"]);
  assert.match(popup()?.textContent ?? "", /14 s/);
  assert.equal(popup()?.querySelector("progress")?.getAttribute("value"), "0.4");
  assert.equal(popup()?.querySelector("[role=status]")?.textContent, "Step 3 of 5: Looking for calmer streets");

  await screen.rerender(panel({ step: null, elapsed: "20 s", note: "Busy; long trips wait their turn." }));
  assert.match(popup()?.textContent ?? "", /Busy; long trips wait their turn\./);

  await click([...popup()!.querySelectorAll("button")].find((b) => b.textContent === "Cancel")!);
  await act(async () => void popup()?.dispatchEvent(new Event("cancel", { cancelable: true })));
  assert.equal(cancelled, 2, "Cancel, and Escape");

  await screen.rerender(panel(null));
  assert.equal(popup(), null);
  assert.equal(document.activeElement, from, "the focus goes back where it was");
  from.remove();
});

test("the popup waits for another question or typing to end, and gives a folded box's focus to the route's heading", async () => {
  const noop = () => {};
  const steps = (seconds: number | null) => <PlanSteps routing={seconds === null ? null : { step: null, elapsed: `${seconds} s` }} onCancel={noop} />;
  const popup = () => document.querySelector("dialog.plan-steps-dialog");
  await StepsDialog.load();
  const other = document.body.appendChild(document.createElement("dialog"));
  const box = document.body.appendChild(document.createElement("input"));
  const heading = document.body.appendChild(document.createElement("h2"));
  heading.id = "route-heading";
  heading.tabIndex = -1;
  other.showModal();
  // happy-dom knows no :modal.
  const find = document.querySelector.bind(document);
  document.querySelector = ((selector: string) => (selector === "dialog:modal" ? (other.open ? other : null) : find(selector))) as typeof document.querySelector;
  box.focus();
  const screen = await render(steps(0));
  await act(() => new Promise((done) => setTimeout(done, STEPS_AFTER_MS + 50)));
  assert.ok(!popup(), "not over another question");
  assert.ok(document.activeElement === box);
  other.close();
  box.focus();
  box.value = "Union St";
  await screen.rerender(steps(1));
  assert.ok(!popup(), "not over a box being typed in");
  box.value = "";
  await screen.rerender(steps(2));
  assert.ok(popup());
  box.focus = noop; // As a browser does with a box that is hidden.
  await screen.rerender(steps(null));
  assert.ok(document.activeElement === heading);
  document.querySelector = find;
  for (const el of [other, box, heading]) el.remove();
});

test("the popup does not take the focus from an empty box the rider went to, or cleared, while it planned", async () => {
  const steps = <PlanSteps routing={{ step: null, elapsed: "1 s" }} onCancel={() => {}} />;
  const popup = () => document.querySelector("dialog.plan-steps-dialog");
  const wait = () => act(() => new Promise((done) => setTimeout(done, STEPS_AFTER_MS + 50)));
  await StepsDialog.load();
  const box = document.body.appendChild(document.createElement("input"));

  const went = await render(steps);
  box.focus(); // Add a stop, nothing typed yet.
  await wait();
  assert.ok(!popup() && document.activeElement === box, "gone to");
  await went.unmount();

  box.focus();
  const cleared = await render(steps);
  box.dispatchEvent(new Event("input", { bubbles: true }));
  await wait();
  assert.ok(!popup() && document.activeElement === box, "cleared");
  await cleared.unmount();

  box.focus();
  const left = await render(steps);
  await wait();
  assert.ok(popup(), "a box left empty before planning began does not hide the steps");
  await left.unmount();
  box.remove();
});

test("the popup whose code comes late does not take the focus from a box the rider went to meanwhile", async (context) => {
  await StepsDialog.load();
  let arrive = () => {};
  context.mock.method(StepsDialog, "loaded", () => false);
  const load = context.mock.method(StepsDialog, "load", () => new Promise<void>((done) => (arrive = done)));
  const steps = (s: number) => <PlanSteps routing={{ step: null, elapsed: `${s} s` }} onCancel={() => {}} />;
  const popup = () => document.querySelector("dialog.plan-steps-dialog");
  const box = document.body.appendChild(document.createElement("input"));
  const screen = await render(steps(0));
  await act(() => new Promise((done) => setTimeout(done, STEPS_AFTER_MS + 50)));
  assert.equal(load.mock.callCount(), 1, "asked for once the popup is due");
  assert.ok(!popup(), "not opened before its code is here");
  box.focus();
  await act(async () => arrive());
  await screen.rerender(steps(1));
  assert.ok(!popup() && document.activeElement === box);
  box.blur();
  await screen.rerender(steps(2));
  assert.ok(popup(), "the box left, it opens");
  await screen.unmount();
  box.remove();
});
