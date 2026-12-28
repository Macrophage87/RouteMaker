/**
 * When the phone stands in for the planner (Stephen, 2026-12-28: "Ensure the No Signal map is also acting as a failsafe
 * in the case of routers being out, a weak or conjested signal, port access issues (can happen on public wifi) and the
 * like"; and "in urban areas ... there's so many people on phones that nothing goes through"): not only when a request fails at once, but when the planner answers that it is down, when a network in
 * between answers for it, and when nothing answers at all. The fallback map then plans (lib/offlinePlan.ts), finds
 * the way back in a ride (lib/offlineWayBack.ts) and searches (lib/offlineSearch.ts), as with no signal.
 */
import type { ErrorKind, RouteError } from "./api.ts";

const OUT_KINDS: readonly ErrorKind[] = ["network", "router-down", "timed-out", "server"];

/** Whether an error of this kind says nothing of the plan: the planner was not reached, or is not working. */
export const outKind = (kind: ErrorKind | null): boolean => kind !== null && OUT_KINDS.includes(kind);

/** Whether the planner is out, for `error`: not where it looked and refused, asked to slow down, or ran out of time on a long ride. */
export const plannerOut = (error: Pick<RouteError, "kind" | "status" | "noAutoResend" | "queued">): boolean => outKind(error.kind) && (error.status === 0 || error.status >= 500) && !error.noAutoResend && !error.queued;

/**
 * The longest a rider waits for the planner with something to stand in: one that says it is busy (or MAX_WAITS resends),
 * or one whose server answers small checks but never the plan (our defaults, unmeasured).
 */
export const PATIENCE_MS = 20_000;

/**
 * How long a request goes unanswered before each check of the server, and how long that check waits: short, so a crowded
 * network, where a small check gets through only now and then, is soon noticed (our defaults, unmeasured).
 */
export const SLOW_MS = 5_000;
export const REACH_TIMEOUT_MS = 3_000;

/**
 * Whether our server answers now (GET /healthz, never cached by the app's worker, one `SELECT 1` on the server). Its own
 * word, "ok": a Wi-Fi sign-in page answers 200 to anything. It does not say that routing works. Never throws.
 */
export async function plannerReachable(fetcher: typeof fetch = fetch, timeoutMs: number = REACH_TIMEOUT_MS): Promise<boolean> {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), timeoutMs);
  try {
    const answer = await fetcher("/healthz", { cache: "no-store", signal: stop.signal });
    return answer.ok && (await answer.text()).trim() === "ok";
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}

/** What `answerOrOut` gives for a request still unanswered with the server out of reach. */
export const OUT = Symbol("out");

/**
 * `ask`'s answer, or OUT once it is slow and the server does not answer a small check either (a stalled connection fails
 * only after minutes). A slow answer from a server that is there, such as a long calm plan, is waited for, checked
 * again after each gap, for PATIENCE_MS in all. `ask` itself goes on: a late answer is still good, and all there is with nothing to stand in.
 */
export async function answerOrOut<T>(ask: Promise<T>, reachable: () => Promise<boolean> = plannerReachable, slowMs: number = SLOW_MS, mostMs: number = PATIENCE_MS): Promise<T | typeof OUT> {
  const answered = ask.then((value) => ({ value }));
  // Left unread where OUT is given.
  answered.catch(() => undefined);
  // Not the page's date: a simulated ride moves it on (sim/simClock.ts).
  const until = performance.now() + mostMs;
  while (performance.now() < until) {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const slow = new Promise<null>((resolve) => (timer = setTimeout(() => resolve(null), slowMs)));
    const first = await Promise.race([answered, slow]).finally(() => clearTimeout(timer));
    if (first) return first.value;
    const checked = await Promise.race([answered, reachable()]);
    if (typeof checked === "object") return checked.value;
    if (!checked) return OUT;
  }
  return OUT;
}
