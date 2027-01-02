/**
 * Plan's card for a trip over 124 mi (lib/longTrips.ts; the owner, 2027-01-02): where the route or its error shows. Three
 * steps, the one under way marked: ways are found, the rider picks one, and it is planned on the server, stretch by
 * stretch, while the page may be closed. Route starts the trip; a link opened never does (Plan this trip does).
 *
 * While the card shows a trip at work it asks every five seconds, only with the page in view, by the list, which has no
 * lines in it.
 */
import { useCallback, useEffect, useId, useRef, useState, type MouseEvent } from "react";
import "./longTrip.css";
import { DiscordLogo } from "../DiscordLogo.tsx";
import type { LonLat } from "../lib/geo.ts";
import { tEs } from "../lib/i18n.ts";
import {
  LONG_POLL_MS,
  cancelTrip,
  keepTrip,
  listTrips,
  mayRetry,
  pickWay,
  readTrip,
  readTripRoute,
  refusedSaid,
  rememberPicked,
  retryTrip,
  startRefusal,
  startTrip,
  stepOf,
  tripLead,
  tripLines,
  tripOf,
  tripSteps,
  tripTitle,
  wayFacts,
  wayLine,
  wayName,
  type Asked,
  type LongPlan,
  type LongTrip,
} from "../lib/longTrips.ts";
import { planScoped } from "../lib/planScope.ts";
import type { SavedRoute } from "../lib/savedRoutes.ts";
import { signInHref, signInLabel } from "../lib/signIn.ts";
import { signInHasChoice } from "../lib/stressEditor.ts";

export interface LongTripCardProps {
  /** The trip shown, or null: one to start from `plan`. */
  id: string | null;
  plan: LongPlan | null;
  /** The ends of a trip opened from Load route, until it is read. */
  names?: readonly string[];
  signedIn: boolean;
  /** Keeps the plan across the sign-in; null where the server signs no one in. */
  signIn: ((event: MouseEvent<HTMLAnchorElement>) => void) | null;
  /** The card's trip now; null: none (cancelled, or gone). */
  onTrip: (id: string | null) => void;
  /** The press on Route is used: the card shown again does not start a second trip. */
  onStarted: () => void;
  /** The picked way's line for the map, or null. */
  onWay: (line: LonLat[] | null) => void;
  onOpen: (route: SavedRoute, names: readonly string[]) => void;
  /** Opened from Load route: the focus goes to the card. */
  focus?: boolean;
}

export const LongTripCard = planScoped(function LongTripCard({ id, plan, names, signedIn, signIn, onTrip, onStarted, onWay, onOpen, focus = false }: LongTripCardProps) {
  const headingId = useId();
  const headingRef = useRef<HTMLHeadingElement>(null);
  const [trip, setTrip] = useState<LongTrip | null>(null);
  const [gone, setGone] = useState(false);
  // What the last press came to, where it failed; and the press under way.
  const [failed, setFailed] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const live = useRef(true);
  useEffect(() => {
    live.current = true;
    return () => void (live.current = false);
  }, []);
  const shown = trip && trip.id === id ? trip : null;
  // The latest press: an answer to the list asked before it is older than what it did.
  const turn = useRef(0);

  // A press on a button that then goes: the focus to the card's name.
  const toHeading = () => headingRef.current?.focus({ preventScroll: true });
  useEffect(() => {
    if (!focus) return;
    headingRef.current?.scrollIntoView?.({ block: "nearest" });
    toHeading();
  }, [focus, id]);

  /** One press on a button: one at a time, its failure said under the buttons. */
  const press = async <T,>(name: string, call: () => Promise<Asked<T>>, done: (got: T) => void) => {
    if (busy) return;
    turn.current += 1;
    setBusy(name);
    setFailed(null);
    const answered = await call();
    turn.current += 1;
    if (live.current) setBusy(null);
    if (answered.ok) done(answered.got);
    else if (!live.current) return;
    else if (answered.code === "gone" && id) setGone(true);
    else if (answered.code === "not_ready") ask();
    else setFailed(answered.code);
  };

  const ask = useCallback(async () => {
    if (!id) return false;
    const mine = turn.current;
    const answered = await listTrips();
    if (!live.current || mine !== turn.current) return false;
    if (!answered.ok) {
      if (answered.code === "gone" || answered.code === "signed_out") setGone(true);
      return false;
    }
    const found = answered.got.find((one) => one.id === id);
    if (found) setTrip(found);
    else setGone(true);
    return true;
  }, [id]);
  useEffect(() => {
    setGone(false);
    setFailed(null);
    void ask();
  }, [ask]);
  const working = id !== null && !gone && (shown === null || shown.state === "finding" || shown.state === "planning");
  useEffect(() => {
    if (!working) return;
    const look = () => {
      if (document.visibilityState !== "hidden") void ask();
    };
    const timer = setInterval(look, LONG_POLL_MS);
    document.addEventListener("visibilitychange", look);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", look);
    };
  }, [working, ask]);

  // The picked way on the map: read once, whole.
  const way = gone ? null : (shown?.picked ?? null);
  useEffect(() => {
    if (!id || way === null) return;
    let on = true;
    void readTrip(id).then((answered) => {
      const line = answered.ok ? answered.got.ways[way]?.line : undefined;
      if (on && line) onWay(wayLine(line));
    });
    return () => {
      on = false;
      onWay(null);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per trip and way
  }, [id, way]);

  const refusal = id || !plan ? null : startRefusal(plan, signedIn);
  const start = () => {
    if (!plan || refusal) return;
    onStarted();
    void press("start", () => startTrip(plan.body, plan.names), ({ id: started }) => {
      keepTrip(plan.body, started);
      onTrip(started);
    });
  };
  // Once per plan: a trip this tab already started for it is shown, and Route starts one.
  useEffect(() => {
    if (id || !plan || refusal) return;
    const had = tripOf(plan.body);
    if (had) onTrip(had);
    else if (plan.pressed) start();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per plan
  }, [id, plan?.body, plan?.pressed, refusal]);

  const forget = () => {
    if (plan) keepTrip(plan.body, null);
    onTrip(null);
  };
  const cancel = () => void press("cancel", () => cancelTrip(id!).then((a) => (!a.ok && a.code === "gone" ? { ok: true as const, got: null } : a)), forget);
  const open = () =>
    void press("open", () => readTripRoute(id!), (route) => {
      // Accepted once: the opened route's own start and end may be the next one's.
      const points = route.inputs.points;
      if (points.length > 1) rememberPicked([points[0], points[points.length - 1]]);
      onOpen(route, shown?.names ?? []);
    });

  const title = tripTitle(shown?.names ?? plan?.names ?? names ?? []);
  const lead = gone ? tEs("This trip is gone. Trips are kept 7 days.") : shown ? tripLead(shown) : id ? tEs("Reading your trip…") : busy ? tEs("Starting…") : "";
  const at = shown && !gone ? stepOf(shown) : busy === "start" ? 0 : -1;
  // A step begun makes the card longer (the ways to pick): brought whole into the panel where the rider is looking at it.
  const cardRef = useRef<HTMLElement>(null);
  const step = shown?.state;
  useEffect(() => {
    const top = step === undefined ? undefined : cardRef.current?.getBoundingClientRect().top;
    if (top !== undefined && top >= 0 && top < window.innerHeight) cardRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [step]);
  const waits = (name: string) => ({ "aria-busy": busy === name || undefined, "aria-disabled": busy !== null || undefined });
  const moving = !gone && shown && (shown.state === "finding" || shown.state === "planning") ? shown : null;
  return (
    <section className="long-trip" ref={cardRef} aria-labelledby={headingId}>
      <h3 id={headingId} ref={headingRef} tabIndex={-1}>
        {title}
      </h3>
      {at >= 0 && (
        <ol className="long-trip-steps">
          {tripSteps().map((step, i) => (
            <li key={i} className={i < at ? "done" : undefined} aria-current={i === at ? "step" : undefined}>
              <span className="long-trip-mark" aria-hidden="true">
                {i < at ? "✓" : i + 1}
              </span>
              {step}
              {i < at && <span className="visually-hidden">{`: ${tEs("done")}`}</span>}
            </li>
          ))}
        </ol>
      )}
      <p className="long-trip-lead" role="status">
        {lead}
      </p>
      {moving && <progress className="planning" aria-label={lead} {...(moving.waiting || moving.of === 0 ? {} : { max: moving.of, value: moving.done })} />}
      {!id && refusal && <p>{refusedSaid(refusal)}</p>}
      {!id && refusal === "signed_out" && signIn && (
        <a className="button long-trip-sign-in" href={signInHref("/auth/login")} onClick={signIn}>
          {!signInHasChoice() && <DiscordLogo />}
          {signInLabel()}
        </a>
      )}
      {!gone && shown && tripLines(shown).map((line) => <p key={line}>{line}</p>)}
      {!gone && shown?.state === "pick" && (
        <ul role="list" className="long-trip-ways">
          {shown.ways.map((one) => (
            <li key={one.n}>
              <h4 id={`${headingId}-${one.n}`}>{wayName(one)}</h4>
              <dl>
                {wayFacts(one).map(({ label, value }) => (
                  <div key={label}>
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
              <button
                type="button"
                aria-describedby={`${headingId}-${one.n}`}
                {...waits(`way ${one.n}`)}
                onClick={() =>
                  void press(`way ${one.n}`, () => pickWay(shown.id, one.n), (now) => {
                    setTrip(now);
                    toHeading();
                  })
                }
              >
                {tEs("Use this way")}
              </button>
            </li>
          ))}
        </ul>
      )}
      {failed && (
        <p role="alert" className="long-trip-failed">
          {refusedSaid(failed, plan?.body)}
        </p>
      )}
      <div className="actions">
        {!id && !refusal && !busy && (failed === null || mayRetry(failed)) && (
          <button type="button" onClick={start}>
            {failed ? tEs("Try again") : tEs("Plan this trip")}
          </button>
        )}
        {gone && (
          <button type="button" className="secondary" onClick={forget}>
            {tEs("Close")}
          </button>
        )}
        {!gone && shown?.state === "done" && (
          <button type="button" {...waits("open")} onClick={open}>
            {tEs("Open route")}
          </button>
        )}
        {!gone && shown?.state === "failed" && shown.error !== "no_way" && (
          <button
            type="button"
            {...waits("retry")}
            onClick={() =>
              void press("retry", () => retryTrip(shown.id), (now) => {
                setTrip(now);
                toHeading();
              })
            }
          >
            {tEs("Try again")}
          </button>
        )}
        {!gone && shown && shown.state !== "done" && (
          <button type="button" className="secondary" {...waits("cancel")} onClick={cancel}>
            {tEs("Cancel")}
          </button>
        )}
      </div>
    </section>
  );
});
