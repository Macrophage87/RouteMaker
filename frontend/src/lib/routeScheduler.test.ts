import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DEBOUNCE_MS, MAX_WAITS, QUEUE_PATIENCE_S, RouteScheduler, type SchedulerState, type Timers } from "./routeScheduler.ts";
import {
  LONG_QUEUED,
  LONG_RIDE_TIMED_OUT,
  RETRY_AFTER_CAP_S,
  describeError,
  waitingSaid,
  type RouteError,
  type RouteResponse,
  type RouteResult,
} from "./api.ts";

/** A clock the test moves by hand. */
class FakeTimers implements Timers {
  now = 0;
  private next = 1;
  private pending = new Map<number, { at: number; fn: () => void }>();
  longest = 0;
  set = (fn: () => void, ms: number) => {
    this.longest = Math.max(this.longest, ms);
    const id = this.next++;
    this.pending.set(id, { at: this.now + ms, fn });
    return id;
  };
  clear = (handle: unknown) => {
    this.pending.delete(handle as number);
  };
  async advance(ms: number) {
    const until = this.now + ms;
    for (;;) {
      const due = [...this.pending.entries()]
        .filter(([, t]) => t.at <= until)
        .sort((a, b) => a[1].at - b[1].at)[0];
      if (!due) break;
      this.pending.delete(due[0]);
      this.now = due[1].at;
      due[1].fn();
      await flush();
    }
    this.now = until;
    await flush();
  }
}

async function flush() {
  for (let i = 0; i < 5; i += 1) await Promise.resolve();
}

const ROUTE = { distance_m: 1 } as RouteResponse;

/** A fake API: each call waits for the test to answer it. */
function fakeApi() {
  const calls: Array<{ plan: number; queuedS?: number; answer: (r: RouteResult) => void }> = [];
  let inFlight = 0;
  let maxInFlight = 0;
  const send = (plan: number, _replaces?: string, _planId?: string, queuedS?: number) =>
    new Promise<RouteResult>((resolve) => {
      inFlight += 1;
      maxInFlight = Math.max(maxInFlight, inFlight);
      calls.push({
        plan,
        queuedS,
        answer: (r) => {
          inFlight -= 1;
          resolve(r);
        },
      });
    });
  return { calls, send, maxInFlight: () => maxInFlight };
}

function setup() {
  const timers = new FakeTimers();
  const api = fakeApi();
  const shown: Array<{ plan: number; result: RouteResult }> = [];
  const states: SchedulerState[] = [];
  const scheduler = new RouteScheduler<number>({
    send: api.send,
    onResult: (plan, result) => shown.push({ plan, result }),
    onState: (s) => states.push(s),
    timers,
  });
  return { timers, api, shown, states, scheduler };
}

const ok: RouteResult = { ok: true, route: ROUTE };

test("a burst of changes inside the debounce is one request, for the last plan", async () => {
  const { timers, api, scheduler } = setup();
  scheduler.request(1);
  await timers.advance(100);
  scheduler.request(2);
  await timers.advance(100);
  scheduler.request(3);
  await timers.advance(DEBOUNCE_MS - 1);
  assert.equal(api.calls.length, 0);
  await timers.advance(1);
  assert.deepEqual(
    api.calls.map((c) => c.plan),
    [3],
  );
});

test("four clicks half a second apart end routed on the last plan, one request at a time", async () => {
  // The correctness reviewer's probe: start, end and two vias at 0.5 s, with
  // each request taking 1.2 s. The old planner had three in flight and the
  // API's per-client slots refused the last with "Slow down".
  const timers = new FakeTimers();
  let inFlight = 0;
  let maxInFlight = 0;
  const sent: number[] = [];
  const shown: Array<{ plan: number; result: RouteResult }> = [];
  const scheduler = new RouteScheduler<number>({
    send: (plan) =>
      new Promise((resolve) => {
        sent.push(plan);
        inFlight += 1;
        maxInFlight = Math.max(maxInFlight, inFlight);
        timers.set(() => {
          inFlight -= 1;
          // Like the API: a third concurrent request would be refused.
          resolve(inFlight >= 2 ? { ok: false, error: describeError(429, null, "2") } : ok);
        }, 1200);
      }),
    onResult: (plan, result) => shown.push({ plan, result }),
    timers,
  });
  for (const plan of [1, 2, 3, 4]) {
    scheduler.request(plan);
    await timers.advance(500);
  }
  await timers.advance(20_000);
  assert.equal(maxInFlight, 1, `${maxInFlight} requests were in flight at once`);
  assert.equal(shown.length, 1);
  assert.equal(shown[0].plan, 4);
  assert.equal(shown[0].result.ok, true);
  assert.ok(sent.length <= 3, `sent ${sent.join(",")}`);
});

test("an in-flight request is not abandoned: the next waits for it to finish", async () => {
  const { timers, api, scheduler } = setup();
  scheduler.request(1);
  await timers.advance(DEBOUNCE_MS);
  scheduler.request(2);
  await timers.advance(DEBOUNCE_MS * 10);
  assert.equal(api.calls.length, 1, "a second request went while the first held its slot");
  api.calls[0].answer(ok);
  await flush();
  assert.equal(api.calls.length, 2);
  assert.equal(api.calls[1].plan, 2);
});

test("a 429 with Retry-After is waited out for exactly that long, then the latest plan goes", async () => {
  const { timers, api, shown, states, scheduler } = setup();
  scheduler.request(1);
  await timers.advance(DEBOUNCE_MS);
  api.calls[0].answer({ ok: false, error: describeError(429, { error: "slow" }, "7") });
  await flush();
  assert.deepEqual(states.at(-1), { kind: "waiting", seconds: 7 });
  assert.equal(shown.length, 0, "the refusal was shown instead of waited out");
  scheduler.request(2); // the rider keeps editing while we wait
  await timers.advance(6999);
  assert.equal(api.calls.length, 1, "resent before Retry-After was up");
  await timers.advance(1);
  assert.equal(api.calls.length, 2);
  assert.equal(api.calls[1].plan, 2);
  api.calls[1].answer(ok);
  await flush();
  assert.deepEqual(
    shown.map((s) => [s.plan, s.result.ok]),
    [[2, true]],
  );
});

test("a 503 with Retry-After is waited out too", async () => {
  const { timers, api, scheduler } = setup();
  scheduler.request(1);
  await timers.advance(DEBOUNCE_MS);
  api.calls[0].answer({ ok: false, error: describeError(503, null, "30") });
  await flush();
  await timers.advance(29_999);
  assert.equal(api.calls.length, 1);
  await timers.advance(1);
  assert.equal(api.calls.length, 2);
});

test("the waits are bounded, and then the refusal is shown", async () => {
  const { timers, api, shown, scheduler } = setup();
  scheduler.request(1);
  await timers.advance(DEBOUNCE_MS);
  for (let i = 0; i < 10 && shown.length === 0; i += 1) {
    api.calls.at(-1)?.answer({ ok: false, error: describeError(429, null, "2") });
    await flush();
    await timers.advance(2000);
  }
  assert.equal(shown.length, 1);
  assert.equal(shown[0].result.ok, false);
  assert.ok(api.calls.length <= 4, `${api.calls.length} requests for one refused plan`);
});

test("a refusal without Retry-After is shown at once, not retried on a timer", async () => {
  const { timers, api, shown, scheduler } = setup();
  scheduler.request(1);
  await timers.advance(DEBOUNCE_MS);
  api.calls[0].answer({ ok: false, error: describeError(429, null, null) });
  await flush();
  await timers.advance(60_000);
  assert.equal(api.calls.length, 1);
  assert.equal(shown.length, 1);
});

test("clearing drops the pending plan and hides a late answer", async () => {
  const { timers, api, shown, scheduler } = setup();
  scheduler.request(1);
  await timers.advance(DEBOUNCE_MS);
  scheduler.clear();
  api.calls[0].answer(ok);
  await flush();
  await timers.advance(10_000);
  assert.equal(shown.length, 0);
  assert.equal(api.calls.length, 1);
});

test("an answer for the current plan is shown once", async () => {
  const { timers, api, shown, scheduler } = setup();
  scheduler.request(1);
  await timers.advance(DEBOUNCE_MS);
  api.calls[0].answer(ok);
  await flush();
  assert.equal(shown.length, 1);
  await timers.advance(10_000);
  assert.equal(api.calls.length, 1);
});

test("a change made while a request is out still waits its debounce after the answer", async () => {
  const { timers, api, scheduler } = setup();
  scheduler.request(1);
  await timers.advance(DEBOUNCE_MS);
  scheduler.request(2);
  await timers.advance(50);
  api.calls[0].answer(ok); // the slot frees before plan 2's debounce is up
  await flush();
  assert.equal(api.calls.length, 1, "plan 2 went before its debounce");
  await timers.advance(DEBOUNCE_MS);
  assert.equal(api.calls.length, 2);
  assert.equal(api.calls[1].plan, 2);
});

const refusal = (retryAfter: string | null, status = 429): RouteResult => ({
  ok: false,
  error: describeError(status, null, retryAfter),
});

/** Answer each request with a refusal until the plan's refusal is shown. */
async function exhaust(ctx: ReturnType<typeof setup>, retryAfter = "2") {
  for (let i = 0; i < 20 && ctx.shown.length === 0; i += 1) {
    ctx.api.calls.at(-1)?.answer(refusal(retryAfter));
    await flush();
    await ctx.timers.advance(Number(retryAfter) * 1000);
  }
}

test("a plan is resent after exactly MAX_WAITS Retry-After waits, and a second wait in a row is still waited", async () => {
  const ctx = setup();
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  ctx.api.calls[0].answer(refusal("2"));
  await flush();
  await ctx.timers.advance(2000);
  assert.equal(ctx.api.calls.length, 2);
  ctx.api.calls[1].answer(refusal("2"));
  await flush();
  assert.equal(ctx.shown.length, 0, "the second Retry-After in a row was shown, not waited");
  await exhaust(ctx);
  assert.equal(MAX_WAITS, 3);
  assert.equal(ctx.api.calls.length, 1 + MAX_WAITS);
  assert.equal(ctx.shown.length, 1);
});

test("the waits are per plan: a new plan gets its own after an earlier one used them up", async () => {
  const ctx = setup();
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  await exhaust(ctx);
  assert.equal(ctx.shown.length, 1);
  const before = ctx.api.calls.length;
  ctx.scheduler.request(2);
  await ctx.timers.advance(DEBOUNCE_MS + 2000);
  assert.equal(ctx.api.calls.length, before + 1);
  ctx.api.calls.at(-1)!.answer(refusal("2"));
  await flush();
  assert.equal(ctx.shown.length, 1, "plan 2's first Retry-After was shown instead of waited out");
  await ctx.timers.advance(2000);
  assert.equal(ctx.api.calls.length, before + 2);
});

test("a Retry-After of 0 still waits a second", async () => {
  const ctx = setup();
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  ctx.api.calls[0].answer(refusal("0"));
  await flush();
  await ctx.timers.advance(999);
  assert.equal(ctx.api.calls.length, 1, "resent at once on Retry-After 0");
  await ctx.timers.advance(1);
  assert.equal(ctx.api.calls.length, 2);
});

test("a Retry-After on a status that is not 429 or 503 is shown, not waited", async () => {
  for (const status of [502, 504, 500]) {
    const ctx = setup();
    ctx.scheduler.request(1);
    await ctx.timers.advance(DEBOUNCE_MS);
    ctx.api.calls[0].answer(refusal("5", status));
    await flush();
    assert.equal(ctx.shown.length, 1, `a ${status} with Retry-After was waited out`);
    // Nor does it hold the next plan back.
    ctx.scheduler.request(2);
    await ctx.timers.advance(DEBOUNCE_MS);
    assert.equal(ctx.api.calls.length, 2, `a ${status}'s Retry-After held the next plan`);
  }
});

test("the states go pending, in flight, waiting, in flight, idle; an edit while waiting stays waiting", async () => {
  const ctx = setup();
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  ctx.api.calls[0].answer(refusal("2"));
  await flush();
  ctx.scheduler.request(2);
  await ctx.timers.advance(2000);
  ctx.api.calls[1].answer(ok);
  await flush();
  assert.deepEqual(ctx.states, [
    { kind: "pending" },
    { kind: "in-flight" },
    { kind: "waiting", seconds: 2 },
    { kind: "waiting", seconds: 1 },
    { kind: "in-flight" },
    { kind: "idle" },
  ]);
});

test("once the refusal is shown, Try again waits out what is left of its Retry-After", async () => {
  // The correctness reviewer's probe: after the automatic waits the panel
  // says "Try again in 2 seconds", and the button sent at once and was
  // refused again.
  const ctx = setup();
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  let answered = 0;
  for (; answered < 20 && ctx.shown.length === 0; answered += 1) {
    ctx.api.calls.at(-1)!.answer(refusal("2"));
    await flush();
    if (ctx.shown.length === 0) await ctx.timers.advance(2000);
  }
  const sent = ctx.api.calls.length;
  ctx.states.length = 0;
  await ctx.timers.advance(400); // the rider reads it and clicks
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  assert.equal(ctx.api.calls.length, sent, "Try again went before Retry-After had passed");
  assert.deepEqual(ctx.states.at(-1), { kind: "waiting", seconds: 2 });
  await ctx.timers.advance(2000 - 400 - DEBOUNCE_MS - 1);
  assert.equal(ctx.api.calls.length, sent);
  await ctx.timers.advance(1);
  assert.equal(ctx.api.calls.length, sent + 1);
});

test("a Retry-After on an answer nobody is shown still holds the next plan", async () => {
  const ctx = setup();
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  ctx.scheduler.request(2);
  ctx.api.calls[0].answer(refusal("3"));
  await flush();
  await ctx.timers.advance(2999);
  assert.equal(ctx.api.calls.length, 1, "the newer plan went inside the older answer's Retry-After");
  await ctx.timers.advance(1);
  assert.equal(ctx.api.calls.length, 2);
  assert.equal(ctx.api.calls[1].plan, 2);
});

test("a refusal that has been shown is not resent by itself when its Retry-After ends", async () => {
  const ctx = setup();
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  await exhaust(ctx);
  const sent = ctx.api.calls.length;
  await ctx.timers.advance(60_000);
  assert.equal(ctx.api.calls.length, sent, "the shown plan went again with nobody asking");
});

test("clearing during a Retry-After sends nothing when it ends, and the next plan still waits it out", async () => {
  const ctx = setup();
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  ctx.api.calls[0].answer(refusal("5"));
  await flush();
  ctx.scheduler.clear();
  await ctx.timers.advance(1000);
  ctx.scheduler.request(2);
  await ctx.timers.advance(DEBOUNCE_MS);
  assert.equal(ctx.api.calls.length, 1, "the next plan went inside the Retry-After");
  await ctx.timers.advance(5000);
  assert.deepEqual(
    ctx.api.calls.map((c) => c.plan),
    [1, 2],
  );
});

test("a wait that has been announced counts down what is left of it, a second at a time", async () => {
  const ctx = setup();
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  ctx.api.calls[0].answer(refusal("4"));
  await flush();
  const seen: number[] = [];
  for (let t = 0; t < 4; t += 1) {
    const last = ctx.states.at(-1);
    if (last?.kind === "waiting") seen.push(last.seconds);
    await ctx.timers.advance(1000);
  }
  assert.deepEqual(seen, [4, 3, 2, 1]);
  assert.deepEqual(ctx.states.at(-1), { kind: "in-flight" });
});

test("a wait nobody has been told about is not counted down", async () => {
  // Shown: the refusal is on screen, with its own words; ticks would replace
  // it with "trying again" when nothing is going to be tried.
  const ctx = setup();
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  for (let i = 0; i < 20 && ctx.shown.length === 0; i += 1) {
    ctx.api.calls.at(-1)!.answer(refusal("3"));
    await flush();
    if (ctx.shown.length === 0) await ctx.timers.advance(3000);
  }
  assert.equal(ctx.shown.length, 1);
  const count = ctx.states.length;
  await ctx.timers.advance(5000);
  assert.deepEqual(
    ctx.states.slice(count).filter((s) => s.kind === "waiting"),
    [],
  );
});

test("after Clear during an announced wait, the next plan is told it is waiting", async () => {
  // The correctness reviewer's probe: clearing reset the panel to idle, and
  // the new points showed nothing at all until the hold ended.
  const ctx = setup();
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  ctx.api.calls[0].answer(refusal("5"));
  await flush();
  assert.equal(ctx.states.at(-1)?.kind, "waiting");
  ctx.scheduler.clear();
  assert.deepEqual(ctx.states.at(-1), { kind: "idle" });
  ctx.scheduler.request(2);
  await ctx.timers.advance(DEBOUNCE_MS);
  const last = ctx.states.at(-1);
  assert.equal(last?.kind, "waiting", JSON.stringify(ctx.states));
  if (last?.kind === "waiting") assert.ok(last.seconds >= 1 && last.seconds <= 5, `${last.seconds}`);
});

test("a Retry-After larger than the API's ceiling holds for the ceiling, on a timer that cannot overflow", async () => {
  // describeError caps it too; this is the scheduler's own guard for an
  // error that reaches it some other way.
  for (const seconds of [86_400, 3_000_000, Number.MAX_SAFE_INTEGER, Infinity]) {
    const ctx = setup();
    ctx.scheduler.request(1);
    await ctx.timers.advance(DEBOUNCE_MS);
    const error: RouteError = { kind: "rate-limited", status: 429, title: "t", message: "m", retryAfterS: seconds };
    ctx.api.calls[0].answer({ ok: false, error });
    await flush();
    const waiting = ctx.states.at(-1);
    assert.deepEqual(waiting, { kind: "waiting", seconds: RETRY_AFTER_CAP_S }, `${seconds}`);
    await ctx.timers.advance(RETRY_AFTER_CAP_S * 1000 - 1);
    assert.equal(ctx.api.calls.length, 1, `${seconds}: resent early`);
    await ctx.timers.advance(1);
    assert.equal(ctx.api.calls.length, 2, `${seconds}: not resent at the ceiling`);
    assert.ok(ctx.timers.longest <= 2 ** 31 - 1, `a ${ctx.timers.longest} ms timer`);
  }
});

test("a new plan during a wait the panel is not showing says it is waiting at once, not after the debounce", async () => {
  // After Clear, or after the refusal is shown, the panel would otherwise be
  // blank, or still show the old refusal, for the debounce.
  const ctx = setup();
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  ctx.api.calls[0].answer(refusal("5"));
  await flush();
  ctx.scheduler.clear();
  ctx.scheduler.request(2);
  assert.deepEqual(ctx.states.at(-1), { kind: "waiting", seconds: 5 });
  const count = ctx.states.length;
  ctx.scheduler.request(3);
  await ctx.timers.advance(DEBOUNCE_MS);
  assert.equal(ctx.states.length, count, "announced twice");
});

test("a change while a request is out leaves the state in flight", async () => {
  const ctx = setup();
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  const count = ctx.states.length;
  ctx.scheduler.request(2);
  assert.equal(ctx.states.length, count, JSON.stringify(ctx.states.slice(count)));
  assert.deepEqual(ctx.states.at(-1), { kind: "in-flight" });
});

function timedOutLongRide(): RouteResult {
  return {
    ok: false,
    error: describeError(503, { error: "Planning this long ride ran out of time.", code: LONG_RIDE_TIMED_OUT }, "30"),
  };
}

test("a long ride that ran out of its time budget is shown at once and never resent by itself", async () => {
  const ctx = setup();
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  ctx.api.calls[0].answer(timedOutLongRide());
  await flush();
  assert.equal(ctx.shown.length, 1, "not held back to be resent");
  assert.equal(ctx.shown[0].result.ok, false);
  assert.deepEqual(ctx.states.at(-1), { kind: "idle" });
  await ctx.timers.advance(10 * 60_000);
  assert.equal(ctx.api.calls.length, 1, "resent with nobody asking");
});

test("Try again after a long ride ran out of time waits its Retry-After out, then sends", async () => {
  const ctx = setup();
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  ctx.api.calls[0].answer(timedOutLongRide());
  await flush();
  await ctx.timers.advance(5000);
  ctx.scheduler.request(1); // Try again
  await ctx.timers.advance(DEBOUNCE_MS);
  assert.equal(ctx.api.calls.length, 1);
  assert.equal(ctx.states.at(-1)?.kind, "waiting");
  await ctx.timers.advance(25_000 - DEBOUNCE_MS);
  assert.equal(ctx.api.calls.length, 2);
  // Asked again after the hold has passed, it goes after the debounce alone.
  ctx.api.calls[1].answer(timedOutLongRide());
  await flush();
  await ctx.timers.advance(31_000);
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  assert.equal(ctx.api.calls.length, 3);
});

test("a press sent with now goes at once and takes over a slider edit still waiting out its debounce (S26)", async () => {
  const ctx = setup();
  ctx.scheduler.request(1); // a slider drag
  await ctx.timers.advance(DEBOUNCE_MS / 2);
  assert.equal(ctx.api.calls.length, 0, "the drag waits its debounce");
  ctx.scheduler.request(2, { now: true }); // Route pressed
  await flush();
  assert.equal(ctx.api.calls.length, 1, "the press did not wait");
  await ctx.timers.advance(DEBOUNCE_MS);
  assert.equal(ctx.api.calls.length, 1, "the drag's debounce did not send a second request");
  ctx.api.calls[0].answer(ok);
  await flush();
  ctx.scheduler.request(3); // the next drag keeps the debounce
  await ctx.timers.advance(DEBOUNCE_MS - 1);
  assert.equal(ctx.api.calls.length, 1, "now did not carry over to the next request");
  await ctx.timers.advance(1);
  assert.equal(ctx.api.calls.length, 2);
});

test("one deliberate press goes at once: Plan's Route, Try again, a transit pick and Mass Ride's switch to Group Ride skip the debounce (routing audit S26)", () => {
  const app = readFileSync(new URL("../App.tsx", import.meta.url), "utf8");
  // The flag is read and cleared at the top of the route effect, before any early return, so it never carries
  // over to a later edit.
  const effect = app.slice(app.indexOf("// Route when the plan changes (Go) or the Route button is pressed (Plan)."));
  assert.match(effect, /^[^\n]*\n\s*useEffect\(\(\) => \{\s*const now = sendNow\.current;\s*sendNow\.current = false;(?:\s*\/\/[^\n]*\n)+\s*if \(points\.length < 2 && !plansFromStart\(preset, points, planDials\)\) \{/);
  assert.match(effect, /request\(\{ \.\.\.planOf\(dials, asMode\), kept \}, \{ now: now \|\| \(goPickedNow\.current && mode === "go"\)/);
  const press = app.slice(app.indexOf("const pressRoute = () => {"), app.indexOf("const cancelRouting"));
  assert.match(press, /sendNow\.current = true;\s*setRouteAsk\(\(n\) => n \+ 1\);/);
  const pick = app.slice(app.indexOf("onPick: (key: string) => {"), app.indexOf("onMissed: retry"));
  assert.match(pick, /sendNow\.current = true;\s*setTransitPick\(\{ trip, key \}\);/);
  // Try again is planNow with the plan's own dials (#1668); planNow is the one press that skips the debounce.
  const retry = app.slice(app.indexOf("const planNow ="), app.indexOf("const routableLevel"));
  assert.match(retry, /transitPick, iceMode: ice \}, \{ now: true \}\);/);
  assert.match(retry, /const retry = \(\) => planNow\(planDials\);/);
  // Sliders and pin drags keep the debounce; the long-ride question keeps it too, to fold its two sends into one,
  // and Go's Add a stop keeps it (a few stops added quickly fold into fewer requests on the beta's two slots).
  const confirm = app.slice(app.indexOf("const confirmLong = () => {"), app.indexOf("const cancelLong"));
  assert.doesNotMatch(confirm, /now: true|sendNow/);
  const addStop = app.slice(app.indexOf("const goAddStopAt = "), app.indexOf("const goAddStop = "));
  assert.doesNotMatch(addStop, /now: true|sendNow/);
  const groupRide = app.slice(app.indexOf("onGroupRideNoTrails: () => {"), app.indexOf("routeCard:"));
  assert.match(groupRide, /sendNow\.current = true;\s*if \(planFirst\) setRouteAsk/);
  // Do another trip on a Rebalance Ride's summary (2026-11-07): one press, the next trip planned at once.
  const another = app.slice(app.indexOf("const anotherRebalance = () => {"), app.indexOf("const goHereKind"));
  assert.match(another, /sendNow\.current = true;\s*setRouteAsk\(\(n\) => n \+ 1\);/);
  // Plan's Use kept route (2026-11-13): one press, answered by the kept route itself.
  const useKept = app.slice(app.indexOf("const useKeptRoute = () => {"), app.indexOf("const stopComparing"));
  assert.match(useKept, /sendNow\.current = true;\s*setRouteAsk\(\(n\) => n \+ 1\);/);
  assert.equal((app.match(/sendNow\.current = true;/g) ?? []).length, 7, "only Route, the transit pick, the plan kept offline once back online (P11), a Fallback route once the planner answers (lib/offlinePlan.ts), Mass Ride's switch to Group Ride, Do another trip and Use kept route set it");
});

// The 2026-12-02 review, PL-03: Plan's Update route, Cancel, an edit, Update route again. The cancelled request is
// stopped by its id and its slot counted free, so the new plan goes at once and shows as planning.
test("Cancel stops the request in flight by its id, and the next plan goes at once", async () => {
  const timers = new FakeTimers();
  const sent: Array<{ plan: number; id?: string; replaces?: string; answer: (r: RouteResult) => void }> = [];
  const cancelled: string[] = [];
  const shown: number[] = [];
  const states: SchedulerState[] = [];
  const scheduler = new RouteScheduler<number>({
    send: (plan, replaces, id) => new Promise<RouteResult>((resolve) => sent.push({ plan, id, replaces, answer: resolve })),
    onResult: (plan) => shown.push(plan),
    onState: (s) => states.push(s),
    cancel: (id) => cancelled.push(id),
    timers,
  });
  scheduler.request(1, { now: true });
  assert.equal(sent.length, 1);
  assert.ok(sent[0].id);
  scheduler.clear();
  assert.deepEqual(cancelled, [sent[0].id]);
  assert.deepEqual(states.at(-1), { kind: "idle" });
  scheduler.request(2, { now: true });
  assert.equal(sent.length, 2, "sent at once, not after the cancelled one's answer");
  assert.equal(sent[1].replaces, sent[0].id, "naming the stopped request, so the API lets it wait for its slot");
  assert.deepEqual(states.at(-1), { kind: "in-flight" });
  // The cancelled plan's late answer is never read, and does not free the new plan's slot.
  sent[0].answer(ok);
  await flush();
  assert.equal(scheduler.busy(), true);
  sent[1].answer(ok);
  await flush();
  assert.deepEqual(shown, [2]);
});

// Go's early start (lib/progressive.ts): the request already running for the plan is the one Cancel stops.
test("a plan answered by Go's early request is cancelled by that request's id", async () => {
  const cancelled: string[] = [];
  let sentAs = "";
  let scheduler: RouteScheduler<number> | null = null;
  scheduler = new RouteScheduler<number>({
    send: (_plan, _replaces, id) => {
      sentAs = id ?? "";
      scheduler?.adopt(id ?? "", "early0000000001");
      return new Promise<RouteResult>(() => {});
    },
    onResult: () => {},
    cancel: (id) => cancelled.push(id),
    timers: new FakeTimers(),
  });
  scheduler.request(1, { now: true });
  assert.ok(sentAs);
  scheduler.clear();
  assert.deepEqual(cancelled, ["early0000000001"]);
});

// --- A long trip waits its turn under load (Stephen, 2026-12-22) ---------------------------------

const queuedRefusal = (): RouteResult => ({
  ok: false,
  error: describeError(503, { error: "busy", code: LONG_QUEUED }, "5"),
});

test("a long trip told to wait its turn is resent past MAX_WAITS, said as a wait, and routed when its turn comes", async () => {
  const ctx = setup();
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  const turns = MAX_WAITS + 3;
  for (let i = 0; i < turns; i += 1) {
    ctx.api.calls.at(-1)!.answer(queuedRefusal());
    await flush();
    await ctx.timers.advance(5000);
  }
  assert.equal(ctx.api.calls.length, turns + 1);
  assert.equal(ctx.shown.length, 0, "no error shown while it waits its turn");
  const waits = ctx.states.filter((s) => s.kind === "waiting");
  assert.ok(waits.length > 0 && waits.every((s) => s.kind === "waiting" && s.queued === true));
  ctx.api.calls.at(-1)!.answer(ok);
  await flush();
  assert.equal(ctx.shown.length, 1);
  assert.equal(ctx.shown[0].result.ok, true);
});

test("a long trip's wait has a ceiling: after QUEUE_PATIENCE_S the busy answer is shown", async () => {
  const ctx = setup();
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  for (let i = 0; i < 100 && ctx.shown.length === 0; i += 1) {
    ctx.api.calls.at(-1)!.answer(queuedRefusal());
    await flush();
    await ctx.timers.advance(5000);
  }
  assert.equal(ctx.shown.length, 1);
  assert.ok(ctx.api.calls.length <= 1 + QUEUE_PATIENCE_S / 5 + MAX_WAITS);
  const shown = ctx.shown[0].result;
  assert.ok(!shown.ok && shown.error.title === "Planner busy");
});

test("the rider reads a long trip's wait as busy, not an error", () => {
  assert.equal(waitingSaid(5, true), "Busy; long trips wait their turn.");
  assert.equal(waitingSaid(5, false), "The planner is busy; trying again in 5 seconds.");
});

const fullPool = (): RouteResult => ({ ok: false, error: describeError(503, { error: "The planner is busy; try again in a few seconds." }, "2") });

test("a long trip waiting its turn says how long it has waited, and a full pool's 503 meanwhile is part of the wait", async () => {
  const ctx = setup();
  ctx.scheduler.request(1);
  await ctx.timers.advance(DEBOUNCE_MS);
  assert.equal(ctx.api.calls[0].queuedS, undefined, "the first send has not waited");
  ctx.api.calls[0].answer(queuedRefusal());
  await flush();
  await ctx.timers.advance(5000);
  assert.equal(ctx.api.calls[1].queuedS, 5);
  // Refused before the plan is read (the API's in-flight slots), more times than MAX_WAITS: still waiting its turn.
  for (let i = 0; i < MAX_WAITS + 2; i += 1) {
    ctx.api.calls.at(-1)!.answer(fullPool());
    await flush();
    await ctx.timers.advance(2000);
  }
  assert.equal(ctx.shown.length, 0, "not given up after MAX_WAITS");
  assert.equal(ctx.api.calls.at(-1)!.queuedS, 5 + 2 * (MAX_WAITS + 2));
  const last = ctx.states.at(-2);
  assert.ok(last?.kind === "waiting" && last.queued === true, JSON.stringify(ctx.states.slice(-3)));
  // A new plan starts its own count.
  ctx.api.calls.at(-1)!.answer(ok);
  await flush();
  ctx.scheduler.request(2, { now: true });
  await flush();
  assert.equal(ctx.api.calls.at(-1)!.queuedS, undefined);
});

test("a plan answered from the page itself goes at once, past a Retry-After; the wait still holds for the next", async () => {
  const { timers, api, shown, scheduler } = setup();
  scheduler.request(1, { now: true });
  api.calls[0].answer({ ok: false, error: { kind: "rate-limited", status: 429, title: "", message: "", retryAfterS: 20 } });
  await flush();
  scheduler.request(2, { kept: true });
  api.calls[1].answer(ok);
  await flush();
  assert.deepEqual(shown, [{ plan: 2, result: ok }]);
  scheduler.request(3, { now: true });
  await timers.advance(19_000);
  assert.equal(api.calls.length, 2);
  await timers.advance(1_000);
  assert.equal(api.calls[2].plan, 3);
});
