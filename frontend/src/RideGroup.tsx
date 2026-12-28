/**
 * A Mass Ride or Group Ride link in Go (v0.7.0 plan; lib/rideGroup.ts has the rules and their tests): the other
 * riders as anonymous dots with a count, the one question about showing your own dot, and the Alert button.
 *
 * Go stays clean: nothing over the map before the ride, and two controls once it is under way (the 2026-10-28 audit,
 * P6). "23 riders on the route" is a button that says the count and the nearest rider ahead on request (not
 * continuously) and holds the key of the roles on the ride, the "Show me as a dot" switch and the rider's role (the
 * leader is offered it in the one question, asked as Start ride or Broadcast is pressed; Participant chosen); Alert
 * opens the ride type's list. Alerts come as banners with their age in words, kept live, a pin at the sender's
 * spot, a vibration, and an assertive announcement at once (alerts are essentials, said even at Brief); riding, Ride
 * mode or Roam says them through the rider's outputs (onAlert), and in the app they are read with the screen locked too.
 *
 * Privacy: the watch runs only while the rider shares and the page is in front, and stops when it is hidden;
 * a position is sent only within a quarter mile of the route (on a broadcast, anywhere), in a POST body, and kept nowhere
 * on the device.
 *
 * A broadcast (Share ride or Broadcast, Stephen 2026-10-22: "the ride leader is the person who shared. Opening the
 * link will follow the leader and share the path"): the ride is the shared line's id. The sharer leads: shown from
 * the share on, on or off the route (they may re-route), while the page is in front. Those who open the link see
 * the leader at once, without answering the question, and the map follows the leader (until they move the map, or
 * while they ride themselves, when the ride follows them); the leader's path since the link opened is drawn from
 * the dots this page saw, kept in memory here only.
 *
 * Joining one (Stephen 2026-10-30: "2 screens are too much"): the join sheet's route and buttons (BroadcastJoinDialog.tsx)
 * come on the dot question's screen, Yes or No closing both; with nothing to ask, the sheet is shown alone.
 */
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import type { Map as MapLibreMap, MapLayerMouseEvent } from "maplibre-gl";
import { BroadcastJoinDialog, JoinOffer, type JoinAsk } from "./BroadcastJoinDialog.tsx";
import type { Said } from "./GpxPanel.tsx";
import { Icon } from "./Icon.tsx";
import { JOIN_OFFER, type JoinAction } from "./lib/broadcastJoin.ts";
import { t } from "./lib/i18n.ts";
import type { LonLat } from "./lib/geo.ts";
import { LEADER_RING, RIDER_LAYERS, ROLE_COLOURS, roleSwatchPoints, showRideDots } from "./lib/rideDotsLayer.ts";
import {
  ALERT_KINDS,
  ROAM_ALERT_KINDS,
  ALERT_LABEL,
  ALERT_SPOT_NOTE,
  BROADCAST_CONSENT_NOTE,
  followsWithoutKey,
  CALL_911,
  CALL_911_HREF,
  CONFIRM_QUESTION,
  CONSENT_NO,
  CONSENT_NOTE,
  CONSENT_QUESTION,
  CONSENT_YES,
  DEFAULT_ROLE,
  FOLLOW_LEADER,
  FOLLOWING_SAID,
  LEADER_LABEL,
  LEADING_SAID,
  NOT_FOLLOWING_SAID,
  OTHER_MAX,
  POLL_EVERY_MS,
  postDue,
  RIDE_ROLES,
  ROLE_QUESTION,
  SHARE_STOPPED_SAID,
  alertRefusal,
  alertText,
  awayWords,
  clearAlert,
  answeredHere,
  consentFor,
  dotHeldBack,
  markAnsweredHere,
  nextDwell,
  type Dwell,
  countText,
  dotName,
  dotSaid,
  extendTrail,
  keepConsent,
  leaveRide,
  nearRoute,
  newToken,
  PATH_EVERY_MS,
  PATH_MIN_GAP_MS,
  pathDue,
  leavesLine,
  routeKeyOf,
  sendPath,
  newAlerts,
  project,
  readRide,
  meCounted,
  NOT_SENT,
  type SentDot,
  rideOf,
  ridersSaid,
  riderTotal,
  roleKey,
  roleLabel,
  roleOf,
  sendAlert,
  sendPositionRead,
  backoffMs,
  groupReads,
  readCovered,
  shareStop,
  postSoonAfter,
  sharedFix,
  shownDots,
  type AlertKind,
  type RideAlert,
  type RideConsent,
  type RideLinkType,
  type RideRead,
  type RideRole,
  type ShownDot,
} from "./lib/rideGroup.ts";
import { newRideSecret, type RideSeal } from "./lib/rideSeal.ts";
import { browserRideEnv, watchRide } from "./lib/rideWatch.ts";
import { ridesHidden } from "./lib/nativeShell.ts";
import { dotsKey } from "./lib/seeEveryone.ts";
import { LISTENING_SAID, SPEAK_LABEL, speechSupported } from "./lib/speechInput.ts";
import { alertDictation } from "./lib/alertDictation.ts";
import { noteFix } from "./lib/seenFixes.ts";

export interface RideGroupProps {
  type: RideLinkType;
  /** The route's line, for "near the route" and "behind you". */
  line: readonly LonLat[];
  getMap: () => MapLibreMap | null;
  /** The rider's position the page already has (Ride mode's, or Use my location), when it has one. */
  here: LonLat | null;
  /**
   * A broadcast ride: the shared line's id, the link's leader key, and whether this page is the sharer's (who leads).
   * Null: a Mass Ride or Group Ride.
   */
  broadcast?: { id: string; lead: string | null; leading: boolean; roam?: boolean; secret?: string | null } | null;
  /**
   * A Group or Mass Ride link's secret (lib/rideSeal.ts): the ride is sealed end to end and named by it. A broadcast's
   * is its own (`broadcast.secret`). With none (an older link), the page rides under a new secret of its own.
   */
  secret?: string | null;
  /** This page is riding (Ride mode follows the rider, so the map does not follow the leader). */
  riding?: boolean;
  /** The route this page is riding now, re-routes included (the leader sends it to those following). */
  leaderRoute?: readonly LonLat[] | null;
  /** Told how many are on the ride (lib/rideGroup.ts riderTotal), null once it is not shown: Ride mode's Broadcast shows it. */
  onRiders?: ((count: number | null) => void) | null;
  /** The count is on Ride mode's Broadcast button (Stephen 2026-10-27: "Make it part of the broadcast button"): no chip here. */
  ridersElsewhere?: boolean;
  /** Raised to open the riders panel from elsewhere (Ride mode's More > Riders). */
  ridersAsk?: number;
  /**
   * The rider count and Send alert shown (the 2026-10-28 audit, P6: during the ride only, so before it they do not
   * float over the map and its junction cards); App.tsx also shows them to a computer watching a broadcast. Riding, by default.
   */
  controls?: boolean;
  /** This rider leads the ride (planned it, or shares it): the question offers the roles. One who opened another's link is a Participant, changed in Riders. */
  leads?: boolean;
  /** Another popup is on its way (App.tsx: a follower's join sheet, its connections still being read): the question waits. */
  askHeld?: boolean;
  /**
   * A follower's join sheet (BroadcastJoinDialog.tsx), once it is up: one screen with the dot question (Stephen
   * 2026-10-30: "2 screens are too much"), its route and buttons above the question, Yes or No closing both. With
   * nothing to ask (answered already, or no ride), the sheet is shown alone. Null: none.
   */
  join?: { ask: JoinAsk; onAction: (action: JoinAction, said: Said) => void; onClose: () => void } | null;
  /** The ride's or Roam's live position only (never a one-off located spot): the shared dot goes from it while riding. */
  livePoint?: LonLat | null;
  /** The rider's saved Home: no dot is sent from near it (lib/rideGroup.ts dotHeldBack). */
  home?: LonLat | null;
  /** Told where the other riders' dots are as they change, none once gone: App's See everyone (lib/seeEveryone.ts). */
  onDots?: ((dots: readonly LonLat[]) => void) | null;
  /**
   * Riding: a new alert's words go to Ride mode (or Roam), which says them through the rider's outputs, urgent but after
   * the sentence being said, so no turn cue is cut off (the owner, 2026-12-02: a "Medical emergency or crash" must reach
   * a rider on voice cues). Not riding, or with none, this page's own alert region says it.
   */
  onAlert?: ((text: string) => void) | null;
}

const TICK_MS = 5000;
/** No leader's route: one array, so the dots' drawing sees no change between renders. */
const NO_ROUTE: LonLat[] = [];

function visible(): boolean {
  return typeof document === "undefined" || document.visibilityState !== "hidden";
}

export function RideGroup({ type, line, getMap, here, livePoint = null, broadcast = null, secret = null, riding = false, leaderRoute = null, onRiders = null, ridersElsewhere = false, ridersAsk = 0, controls = riding, leads = true, askHeld = false, home = null, join = null, onDots = null, onAlert = null }: RideGroupProps) {
  const leading = broadcast?.leading === true;
  const isBroadcast = broadcast !== null;
  // The leader key a follower reads with (the leader needs none: it does not see its own dot).
  const followKey = broadcast && !leading ? broadcast.lead : null;
  const origin = window.location.origin;
  const [ride, setRide] = useState<string | null>(null);
  // Sealed end to end (lib/rideSeal.ts): the key every read and send goes through; null only until it is made, and
  // nothing is read or sent until then (Stephen 2026-10-29: "All rides should have a key.").
  const [seal, setSeal] = useState<RideSeal | null>(null);
  // A link without a secret (an older one) is a new ride of this page's own, under a secret made here.
  const [ownSecret] = useState(newRideSecret);
  const rideSecret = (broadcast ? broadcast.secret : secret) ?? ownSecret;
  // Following a broadcast whose link lost its key: a ride of this page's own would show no leader, so none is made,
  // nothing is asked or sent, and App.tsx says the link is missing its key (lib/rideGroup.ts BROADCAST_NO_KEY).
  const keyless = followsWithoutKey(broadcast);
  const [consent, setConsent] = useState<RideConsent | null>(null);
  const [asked, setAsked] = useState(false);
  // The ride's own answer has been read (or there is no ride to read it for): until then a join sheet waits, so it is
  // not shown alone and then followed by the question.
  const [settledFor, setSettledFor] = useState<string | null>(null);
  // The role picked in the question, before it is answered: Participant, so one tap answers.
  const [pickedRole, setPickedRole] = useState<RideRole>(DEFAULT_ROLE);
  const [read, setRead] = useState<RideRead>({ dots: [], alerts: [], paceMs: POLL_EVERY_MS });
  const [polledAt, setPolledAt] = useState(Date.now());
  const [now, setNow] = useState(Date.now());
  const [fix, setFix] = useState<LonLat | null>(null);
  const [shareOn, setShareOn] = useState(false);
  const [ridersOpen, setRidersOpen] = useState(false);
  const [ridersSaidText, setRidersSaidText] = useState<string[]>([]);
  const [alertOpen, setAlertOpen] = useState(false);
  const [confirming, setConfirming] = useState<AlertKind | null>(null);
  const [otherText, setOtherText] = useState("");
  const [otherOpen, setOtherOpen] = useState(false);
  // Why the last alert did not go, shown in the panel as well as said: a sighted rider saw nothing before (2026-10-31).
  const [sendError, setSendError] = useState("");
  // Closed by any way (Close, idle close, a send), the last refusal goes with it.
  useEffect(() => {
    if (!alertOpen) setSendError("");
  }, [alertOpen]);
  // Speak (lib/speechInput.ts): only where the browser turns speech into text. It heads the alert panel (Stephen
  // 2026-10-30: "autotranscribe what you are saying. then you could either send that or a quick response"): one press
  // opens the box and listens, the words fill it, Send sends them, or a quick alert below is sent instead.
  const [canSpeak] = useState(() => speechSupported());
  const [listening, setListening] = useState(false);
  const speakButton = useRef<HTMLButtonElement>(null);
  // lib/alertDictation.ts: Send while listening finishes the words and sends them once; an abort un-presses Speak at
  // once and drops anything heard after it. The send is this render's (a ref), so it sees the ride as it is now.
  const sendHeard = useRef<(words: string) => void>(() => {});
  const [dictation] = useState(() =>
    alertDictation(
      { text: setOtherText, listening: setListening, send: (words) => sendHeard.current(words), failed: (sentence) => say(sentence) },
      OTHER_MAX,
    ),
  );
  const speak = () => {
    if (listening) {
      dictation.stop();
      return;
    }
    setOtherOpen(true);
    // Said words go after any typed already. The cue is said first, so less of it reaches the microphone.
    say(LISTENING_SAID);
    dictation.start(otherText);
  };
  // Gone, or the panel closed: the speech is dropped and the box emptied, so no stale words greet the next alert.
  useEffect(() => () => dictation.abort(), [dictation]);
  useEffect(() => {
    if (alertOpen) return;
    dictation.abort();
    setOtherOpen(false);
    setOtherText("");
  }, [alertOpen, dictation]);
  // The box closed (Cancel, a quick alert, a send): the speech is dropped; the words stay for a failed send.
  useEffect(() => {
    if (!otherOpen) dictation.abort();
  }, [otherOpen, dictation]);
  const [sent, setSent] = useState<number[]>([]);
  const [said, setSaid] = useState({ text: "", count: 0 });
  const [urgent, setUrgent] = useState({ text: "", count: 0 });
  const [dotInfo, setDotInfo] = useState("");
  const share = useRef({ lastNearAt: null as number | null, startedAt: Date.now(), lastPost: 0 });
  // Posts in a row that failed: the next waits longer, up to 15 s (lib/rideGroup.ts backoffMs).
  const postFailures = useRef(0);
  // Where this rider has stayed, and whether their dot is held back for it (lib/rideGroup.ts dotHeldBack).
  const dwell = useRef<Dwell | null>(null);
  const heldBack = useRef(false);
  // The leader's own ridden path, in memory on this phone (sent with the route while riding).
  const [ownTrail, setOwnTrail] = useState<readonly LonLat[]>([]);
  const previousAlerts = useRef<RideAlert[]>([]);
  const ridersPanel = useId();
  const alertPanel = useId();
  const say = (text: string) => setSaid((s) => ({ text, count: s.count + 1 }));

  // The ride, and the rider's answer for it (asked as the ride starts: Start ride or Broadcast, the 2026-10-28 audit P6).
  useEffect(() => {
    if (keyless) {
      // A keyed follow turned keyless (a link pasted over it): nothing of the ride it was is kept, or shown.
      setRide(null);
      setSeal(null);
      setConsent(null);
      setAsked(false);
      setShareOn(false);
      setRead({ dots: [], alerts: [], paceMs: POLL_EVERY_MS });
      return;
    }
    let live = true;
    void rideOf(rideSecret).then((on) => {
      if (!live || !on) return;
      const { id, seal: sealed } = on;
      setRide(id);
      setSeal(sealed);
      // The sharer leads: sharing is what they pressed (App.tsx keeps the answer as it shares; kept here too).
      let kept = consentFor(id);
      // A "No" the leader gave later, with Show me as a dot, stands (review: never switched back on by a remount).
      if (leading && kept === null) kept = keepConsent(id, "yes", Date.now(), undefined, undefined, "lead");
      if (leading) window.setTimeout(() => live && say(LEADING_SAID), 150);
      // A Yes kept from another tab or an earlier visit is asked again, with its role picked, before any dot goes out:
      // a link opened again later never turns sharing on by itself (2026-10-29).
      const askAgain = !leading && kept?.answer === "yes" && !answeredHere(id);
      if (askAgain && kept) setPickedRole(kept.role);
      setConsent(askAgain ? null : kept);
      setAsked(kept !== null && !askAgain);
      setShareOn(kept?.answer === "yes" && !askAgain);
    }).finally(() => {
      if (live) setSettledFor(rideSecret);
    });
    return () => {
      live = false;
    };
    // The secret is the ride's identity; the type and the broadcast object (made anew upstream) are not.
  }, [type, rideSecret, leading, keyless]);

  const answer = (yes: boolean) => {
    if (!ride) return;
    // One who follows another's link rides as a Participant (the roles are the leader's to offer; Riders changes it).
    const kept = keepConsent(ride, yes ? "yes" : "no", Date.now(), undefined, undefined, leads ? pickedRole : DEFAULT_ROLE);
    markAnsweredHere(ride, yes);
    // A stay before this answer is not this ride's: the meetup is shown from the first fix.
    dwell.current = null;
    heldBack.current = false;
    setConsent(kept);
    setAsked(true);
    setShareOn(yes);
    share.current = { lastNearAt: null, startedAt: Date.now(), lastPost: 0 };
    const role = roleLabel(kept.role);
    const shown = isBroadcast
      ? t("You are shown as a dot, {role}, while the app is open.", { role })
      : t("You are shown as a dot, {role}, while you are near the route and the app is open.", { role });
    say(yes ? shown : t("You are not shown. You still see the others."));
    join?.onClose();
  };
  // How often to read and send the dot: the server's pace for this ride (lib/rideGroup.ts paceMs).
  const [pace, setPace] = useState(POLL_EVERY_MS);
  const lastReadAt = useRef(0);
  // When the server last took this rider's dot, and on which ride (lib/rideGroup.ts meCounted). `sentGen` moves on
  // whenever the dot is dropped, so a send still in flight then does not count the rider again.
  const sentDot = useRef<SentDot>(NOT_SENT);
  const sentGen = useRef(0);
  const forgetSent = () => {
    sentGen.current += 1;
    sentDot.current = NOT_SENT;
  };
  const changeRole = (role: RideRole) => {
    if (!ride || !consent) return;
    setConsent(keepConsent(ride, consent.answer, Date.now(), undefined, undefined, role));
    // The new role goes with the next position as soon as the server takes one (the consent change re-runs the post).
    share.current.lastPost = postSoonAfter(share.current.lastPost, pace);
    say(
      shareOn
        ? t("You are shown as {role}; others see it within 15 seconds.", { role: roleLabel(role) })
        : t("Your role is {role}, shown when you turn on Show me as a dot.", { role: roleLabel(role) }),
    );
  };
  // A broadcast's follower sees the leader before answering: a token for reading only, which the server keeps
  // nothing of until it posts (core.ride_presence.read).
  const [watchToken] = useState(newToken);
  const token = consent?.token ?? (broadcast ? watchToken : null);

  // Read on this page's own timer only while riding or following a broadcast link (lib/rideGroup.ts groupReads): not
  // on the Go screen before or after a ride (the owner, 2026-11-01: battery audit).
  const reads = groupReads({ ride, token, riding, following: isBroadcast && !leading });
  // Reads in a row that failed (the wait doubles, lib/rideGroup.ts backoffMs), and when a post last came answered with
  // the ride's read (a separate read is then skipped, readCovered).
  const readFailures = useRef(0);
  const lastPostReadAt = useRef(0);
  // The ride's read, from a read or a post's answer: the dots, the pace and any new alert said at once.
  const ridingRef = useRef(riding);
  ridingRef.current = riding;
  const leaderRouteSeen = useRef("");
  const onAlertRef = useRef(onAlert);
  onAlertRef.current = onAlert;
  const applyRead = useCallback((got: RideRead) => {
    setRead(got);
    setPace(got.paceMs);
    setPolledAt(Date.now());
    const fresh = newAlerts(previousAlerts.current, got.alerts).map((a) => alertText(a, line, myAlongRef.current, 0, meRef.current));
    previousAlerts.current = got.alerts;
    // The leader re-routed: said once for each new route that leaves the line this rider is on, which stays as it is.
    const leaderKey = followKey && got.leaderPath ? routeKeyOf(got.leaderPath.route) : "";
    if (leaderKey && leaderKey !== leaderRouteSeen.current) {
      leaderRouteSeen.current = leaderKey;
      if (ridingRef.current && leavesLine(got.leaderPath!.route, line)) fresh.push(t("The leader changed route. It is on the map."));
    }
    if (fresh.length) {
      // Essentials: said at once, whatever the announcement level, and felt. Riding, through the ride's own outputs.
      const text = fresh.join(" ");
      const ridingTo = ridingRef.current ? onAlertRef.current : null;
      if (ridingTo) ridingTo(text);
      else setUrgent((u) => ({ text, count: u.count + 1 }));
      try {
        navigator.vibrate?.([200, 100, 200]);
      } catch {
        // No vibration here.
      }
    }
  }, [line, followKey]);
  // Seeing the others while the page is in front: at the pace the server sets (2 s on a ride of 20 or fewer, 5 s, slower on a very big ride).
  const poll = useCallback(async () => {
    // In the phone app a ride goes on with the screen locked (lib/nativeShell.ts ridesHidden): its alerts are still read
    // then, so they are said; nothing is posted while hidden. A browser reads only in front, as before.
    if (!ride || !token || !(visible() || (ridingRef.current && ridesHidden()))) return;
    lastReadAt.current = Date.now();
    const got = await readRide(origin, ride, token, fetch, followKey, seal);
    // Not read (no signal, refused): the next waits longer, up to 15 s; the first that goes sets it back to the pace.
    readFailures.current = got ? 0 : readFailures.current + 1;
    if (got) applyRead(got);
  }, [ride, token, origin, followKey, seal, applyRead]);
  useEffect(() => {
    if (!reads) return;
    void poll();
    const onShow = () => {
      // Not again within a second of the last read (the server would refuse it).
      if (visible() && Date.now() - lastReadAt.current >= 1_000) void poll();
    };
    document.addEventListener("visibilitychange", onShow);
    return () => document.removeEventListener("visibilitychange", onShow);
  }, [reads, poll]);
  // Apart from the first read: a new pace sets the next reads, without reading again at once; each waits its pace, or
  // longer after failures. Skipped while this rider's posts come answered with the read (one request a pace, not two).
  useEffect(() => {
    if (!reads) return;
    let timer = 0;
    let live = true;
    const next = () => {
      timer = window.setTimeout(async () => {
        if (!readCovered(Date.now(), lastPostReadAt.current, pace)) await poll();
        if (live) next();
      }, backoffMs(pace, readFailures.current));
    };
    next();
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [reads, poll, pace]);
  // Neither reading nor sharing (the Go screen before or after a ride): the last dots go rather than stand still.
  useEffect(() => {
    if (reads || shareOn) return;
    previousAlerts.current = [];
    setRead((r) => (r.dots.length || r.alerts.length || r.leaderPath ? { dots: [], alerts: [], paceMs: POLL_EVERY_MS } : r));
  }, [reads, shareOn]);
  // While sharing, the tick that sends a still rider's dot runs at least twice a pace; only watching, every 5 s; with
  // neither, none (nothing to send or age).
  useEffect(() => {
    if (!ride || !token || !(reads || shareOn)) return;
    const tick = window.setInterval(() => setNow(Date.now()), shareOn ? Math.min(TICK_MS, pace / 2) : TICK_MS);
    return () => window.clearInterval(tick);
  }, [ride, token, reads, pace, shareOn]);

  // Sharing your own dot: only while sharing and in front.
  const [front, setFront] = useState(visible());
  useEffect(() => {
    const onVis = () => setFront(visible());
    document.addEventListener("visibilitychange", onVis);
    return () => document.removeEventListener("visibilitychange", onVis);
  }, []);
  // No setup: its cleanup is the point. Hidden, turned off or gone, the dot is dropped at once (never left 2 minutes).
  useEffect(() => {
    if (!shareOn || !front || !ride || !token) return;
    return () => {
      // In the background, or turned off: the dot goes at once rather than in 2 minutes.
      void leaveRide(origin, ride, token);
      forgetSent();
    };
  }, [shareOn, front, ride, token, origin]);
  // While riding, the dot is the ride's own live position (`livePoint`, Ride mode's or Roam's one watch: the phone app's GPS in the app). A
  // second watch of the page's own went silent or was refused inside the Android app, and in a browser a second watch
  // can wait on a fix the first already took, so no dot went out at all (2026-10-31: "she can't see mine"). Not riding
  // (watching from Plan or a computer), this page watches for itself, while sharing and in front only; a refusal turns
  // sharing off.
  useEffect(() => {
    if (!shareOn || !front || !ride || !token || riding) return;
    return watchRide(browserRideEnv(), (f) => setFix(f.point), (why) => {
      if (why === "denied" || why === "unsupported" || why === "insecure") setShareOn(false);
    });
  }, [shareOn, front, ride, token, riding]);
  const ownFix = sharedFix(riding, livePoint, fix);
  useEffect(() => {
    // Only in front: the app's ride goes on with the screen locked, and the dot does not (the promise made at Yes).
    if (!shareOn || !front || !ownFix || !ride || !token || !consent) return;
    const fix = ownFix;
    const t = Date.now();
    // On a broadcast everyone who said Yes is shown on or off the route while the page is in front, riding or not, as
    // the question and the switch say (Stephen 2026-10-31: "Shown while their page is open"; a follower watching from a
    // computer was counted on their own screen but never sent). Other rides keep the quarter-mile rule and its stop.
    const near = isBroadcast || nearRoute(line, fix);
    if (near) share.current.lastNearAt = t;
    const stop = shareStop({ on: true, since: consent.since, lastNearAt: share.current.lastNearAt, startedAt: share.current.startedAt }, t);
    if (stop) {
      setShareOn(false);
      if (stop === "ride-over") keepConsent(ride, "no");
      say(SHARE_STOPPED_SAID[stop]);
      return;
    }
    dwell.current = nextDwell(dwell.current, fix, t);
    const held = dotHeldBack(dwell.current, fix, t, home);
    if (held !== heldBack.current) {
      heldBack.current = held;
      // Held back: the dot goes now rather than in 2 minutes; sent again as soon as the rider moves on.
      if (held) {
        void leaveRide(origin, ride, token);
        forgetSent();
      }
      else share.current.lastPost = 0;
    }
    // At the pace, or longer after posts that failed (lib/rideGroup.ts backoffMs; the owner, 2026-11-01: battery audit).
    if (near && !held && postDue(t, share.current.lastPost, backoffMs(pace, postFailures.current))) {
      share.current.lastPost = t;
      const gen = sentGen.current;
      // Answered with the ride's read: one request a pace, and the separate read is skipped while these come (readCovered).
      void sendPositionRead(origin, ride, token, fix, consent.role, fetch, seal, followKey).then(({ ok, read: got }) => {
        postFailures.current = ok ? 0 : postFailures.current + 1;
        if (ok && gen === sentGen.current) sentDot.current = { ride, at: Date.now() };
        if (got && gen === sentGen.current) {
          lastPostReadAt.current = Date.now();
          readFailures.current = 0;
          applyRead(got);
        }
      });
    }
    // Nor the leader's ridden path while the dot is held back: its last point would say where they are.
    // Only while riding: where the leader was before the ride is never part of the path sent with it.
    if (leading && riding && near && !held) setOwnTrail((t) => extendTrail(t, fix));
  }, [ownFix, front, now, shareOn, ride, token, consent, line, origin, isBroadcast, riding, leading, seal, home, pace, followKey, applyRead]);

  // The ride ended: the dot goes, and the next ride on this page asks again (2026-10-29: a Yes is
  // for the ride it was given for, never the page left open after it).
  const rodeBefore = useRef(riding);
  useEffect(() => {
    const ended = rodeBefore.current && !riding;
    const resumed = !rodeBefore.current && riding;
    rodeBefore.current = riding;
    // The leader riding again (resumed, or started again on the same link) is shown again: sharing is what they pressed.
    if (resumed && leading && ride && consent?.answer === "yes") {
      dwell.current = null;
      heldBack.current = false;
      setShareOn(true);
    }
    if (!ended || !ride) return;
    // A follower's answer, Yes or No, was for this ride: the next one asks again.
    if (!leading) {
      markAnsweredHere(ride, false);
      setAsked(false);
    }
    if (!shareOn) return;
    setShareOn(false);
    say(SHARE_STOPPED_SAID.off);
    // Only riding's changes: the answer read here is the one at that moment.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [riding]);

  // The leader's route and ridden path, sent again about every 2 minutes and whenever the route changes (Stephen
  // 2026-10-22: "Rebroadcast the route every 2 min or when it changes, not keeping it on the server"), while riding.
  const pathSent = useRef({ at: 0, routeKey: "" });
  const routeNow = leaderRoute ?? line;
  const routeNowKey = routeKeyOf(routeNow);
  useEffect(() => {
    // Not while the leader's dot is held back (an hour in one spot, or at Home): the server's copy runs out in 2 minutes.
    if (!leading || !riding || !shareOn || !front || !ride || !token || heldBack.current) return;
    const t = Date.now();
    if (!pathDue(pathSent.current.at, pathSent.current.routeKey, routeNowKey, t)) return;
    pathSent.current = { at: t, routeKey: routeNowKey };
    // Not taken: tried again in about PATH_MIN_GAP_MS, before the server's 2 minutes run out.
    void sendPath(origin, ride, token, routeNow, ownTrail, fetch, seal).then((ok) => {
      if (!ok && pathSent.current.at === t) pathSent.current = { at: t - PATH_EVERY_MS + PATH_MIN_GAP_MS, routeKey: "" };
    });
    // routeNow is named by its key; ownTrail goes with the next send as it is then.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [leading, riding, shareOn, front, ride, token, origin, routeNowKey, now, seal]);

  const me = ownFix ?? here;
  const meRef = useRef<LonLat | null>(null);
  meRef.current = me;
  // A broadcast from Roam has no route: places are said from you in a straight line (lib/rideGroup.ts awayWords).
  const noLine = line.length === 0;
  // On an out-and-back the last place along the route says which pass a position is on (yours, and each dot's).
  const myAlongRef = useRef<number | null>(null);
  const myAlong = me ? project(line, me, myAlongRef.current).alongM : null;
  myAlongRef.current = myAlong;
  const sinceS = Math.max(0, Math.floor((now - polledAt) / 1000));
  const previousDots = useRef<ShownDot[]>([]);
  const dots = useMemo(
    () => shownDots(line, read.dots, sinceS, { previous: previousDots.current, myAlongM: myAlongRef.current, anywhere: isBroadcast }),
    [line, read.dots, sinceS, isBroadcast],
  );
  previousDots.current = dots;
  // An alert lasts 2 minutes (core.ride_presence.ALERT_TTL_S: nothing stays on the server longer).
  // Kept while its inputs are, so the map's dots are not drawn again at every render.
  const alerts = useMemo(() => read.alerts.filter((a) => a.age_s + sinceS <= 120), [read.alerts, sinceS]);
  // The key: the ride leader under "Ride leader" only, the others by role (lib/rideGroup.ts roleKey).
  const roleRows = roleKey(dots);
  // Everyone on the ride, the leader and this rider (where the others see them) included.
  // Counted only once the server took this rider's dot, as long as the others see it (Stephen 2026-10-31: a follower
  // whose dot never went counted 2 on their own screen while the leader saw 1).
  const meShown = meCounted(sentDot.current, ride, (leading || shareOn) && front, now);
  const riders = riderTotal(dots, meShown);
  const leaderInKey = dots.some((d) => d.leader);

  // Where the dots are, for See everyone (lib/seeEveryone.ts): told as they change, and none once this ride goes.
  const dotsAt = dots.map((d): LonLat => [d.lon, d.lat]);
  const dotsAtKey = dotsKey(dotsAt);
  const onDotsRef = useRef(onDots);
  onDotsRef.current = onDots;
  useEffect(() => {
    onDotsRef.current?.(dotsAt);
    // The places are named by their key; the array is new each render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dotsAtKey]);
  useEffect(() => () => onDotsRef.current?.([]), []);

  // Following the leader: the leader's dot, the path it has taken since this page opened, and the map kept on it.
  const leaderDot = followKey ? (dots.find((d) => d.leader) ?? null) : null;
  const leaderAt: LonLat | null = leaderDot ? [leaderDot.lon, leaderDot.lat] : null;
  const [trail, setTrail] = useState<readonly LonLat[]>([]);
  const [following, setFollowing] = useState(true);
  const leaderSpot = leaderAt ? `${leaderAt[0]},${leaderAt[1]}` : "";
  // The leader's phone's own route and path (sent every 2 minutes), else the path this page saw.
  const sentPath = followKey ? (read.leaderPath ?? null) : null;
  const shownTrail = sentPath && sentPath.trail.length >= trail.length ? sentPath.trail : trail;
  const shownRoute = sentPath?.route ?? NO_ROUTE;
  useEffect(() => {
    if (!leaderAt) return;
    setTrail((t) => extendTrail(t, leaderAt));
    const map = getMap();
    if (following && !riding && map) map.easeTo({ center: leaderAt, duration: 800 });
    // The spot's text is the leader's reading; the array is new each render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [leaderSpot, following, riding, getMap]);
  const followingRef = useRef(following);
  followingRef.current = following;
  useEffect(() => {
    const map = getMap();
    if (!map || !followKey) return;
    // Moving, zooming or turning the map by hand stops following (a move the page makes has no originalEvent).
    const onMove = (event: { originalEvent?: unknown }) => {
      if (!event.originalEvent || !followingRef.current) return;
      setFollowing(false);
      say(NOT_FOLLOWING_SAID);
    };
    const kinds = ["dragstart", "zoomstart", "rotatestart"] as const;
    for (const kind of kinds) map.on(kind, onMove);
    return () => {
      for (const kind of kinds) map.off(kind, onMove);
    };
    // Tried again once the leader shows, where the map was not there at first.
  }, [getMap, followKey, leaderSpot !== ""]);

  // The map: dots and pins, drawn again as they age (sinceS) or change; a tap on a dot says its age. Not at every
  // render: this page renders at each GPS fix, and each draw is four GeoJSON updates (the owner, 2026-11-01: battery audit).
  const dotsMap = getMap();
  useEffect(() => {
    if (dotsMap) showRideDots(dotsMap, dots, alerts, sinceS, Math.min(3, Math.max(1, Math.ceil(window.devicePixelRatio || 1))), shownTrail, shownRoute);
  }, [dotsMap, dots, alerts, sinceS, shownTrail, shownRoute]);
  useEffect(() => {
    const map = getMap();
    if (!map) return;
    const onTap = (event: MapLayerMouseEvent) => {
      const f = event.features?.[0];
      const coords = (f?.geometry as { coordinates?: LonLat } | undefined)?.coordinates;
      const age = Number(f?.properties?.age ?? 0);
      if (!coords) return;
      const along = Number(f?.properties?.along);
      const isLeader = f?.properties?.leader === true || f?.properties?.leader === "true";
      const away = line.length === 0 ? awayWords(meRef.current, coords) : undefined;
      const text = dotSaid(age, dotName(roleOf(f?.properties?.role), Number.isFinite(along) ? along : project(line, coords).alongM, myAlongRef.current, isLeader, away));
      setDotInfo(text);
      say(text);
    };
    for (const layer of RIDER_LAYERS) map.on("click", layer, onTap);
    return () => {
      for (const layer of RIDER_LAYERS) map.off("click", layer, onTap);
      showRideDots(map, null);
    };
  }, [getMap, line]);

  const send = async (kind: AlertKind, words: string = otherText) => {
    if (!ride || !token) return;
    const refusal = alertRefusal(sent, Date.now());
    if (refusal) {
      setSendError(refusal);
      say(refusal);
      return;
    }
    const at = me ?? (await currentPosition());
    if (!at) {
      const why = t("Not sent. Allow your location to send alerts.");
      setSendError(why);
      say(why);
      return;
    }
    const outcome = await sendAlert(origin, ride, token, type, kind.id, words, at, fetch, seal);
    setConfirming(null);
    setOtherOpen(false);
    if (!outcome.ok) {
      setSendError(outcome.message);
      say(outcome.message);
      return;
    }
    setSendError("");
    setSent((s) => [...s, Date.now()]);
    // The words themselves, not "Other": a rider who cannot see the box hears what went (spoken words included).
    const shown = kind.id === "other" ? words.trim() : kind.label;
    setAlertOpen(false);
    setOtherText("");
    say(
      outcome.alert.count > 1
        ? t("Sent: {alert}. {count} riders reported.", { alert: shown, count: outcome.alert.count })
        : t("Sent to everyone on this ride: {alert}.", { alert: shown }),
    );
    void poll();
  };
  sendHeard.current = (words) => void send(OTHER_KIND, words);
  const pick = (kind: AlertKind) => {
    // A quick alert picked instead of the words: the speech is dropped and the box closes, the quick alert goes.
    if (kind.id !== "other") {
      dictation.abort();
      setOtherText("");
    }
    setOtherOpen(kind.id === "other");
    if (kind.id === "other") return;
    if (kind.confirm) setConfirming(kind);
    else void send(kind);
  };

  const ridersReport = useRef(onRiders);
  ridersReport.current = onRiders;
  const ridersShown = ride ? riders : null;
  useEffect(() => {
    ridersReport.current?.(ridersShown);
  }, [ridersShown]);
  useEffect(() => () => ridersReport.current?.(null), []);
  const openRiders = () => {
    setRidersOpen(true);
    setRidersSaidText(ridersSaid(dots, myAlong, noLine ? { here: me } : null, meShown));
  };
  const ridersAsked = useRef(ridersAsk);
  useEffect(() => {
    if (ridersAsk === ridersAsked.current) return;
    ridersAsked.current = ridersAsk;
    openRiders();
  });

  // The question, asked once the ride is under way (Start ride or Broadcast pressed), never while planning (P6).
  const askNow = riding && !asked && !askHeld;
  // The join sheet with nothing to ask: alone, as before. Asking, it is part of the question.
  // No ride (none could be made here) asks nothing either: the sheet stands alone then too.
  const joinAlone = join && settledFor === rideSecret && (!ride || !askNow) ? join : null;
  const joinSheet = <BroadcastJoinDialog ask={joinAlone?.ask ?? null} onAction={(action, said) => joinAlone?.onAction(action, said)} onClose={() => joinAlone?.onClose()} />;
  if (!ride) {
    // A followed link without its key has no ride, so no Send alert; Call 911 stays where Send alert sits (it is
    // otherwise only on a Crash or Medical alert's banner), a ride-sized press.
    // No ride read (no key, or none could be made here): a join sheet, which a keyless link never offers, stands alone.
    if (!keyless || !controls) return joinSheet;
    return (
      <div className="ride-group">
        <div className="ride-group-bar">
          <a className="chip ride-alert-button" href={CALL_911_HREF}>
            <Icon name="warn" size={18} />
            {CALL_911}
          </a>
        </div>
      </div>
    );
  }
  return (
    <div className="ride-group">
      <ConsentDialog open={askNow} leads={leads} note={broadcast ? BROADCAST_CONSENT_NOTE : CONSENT_NOTE} role={pickedRole} onRole={setPickedRole} onAnswer={answer} join={join} />
      {joinSheet}
      {controls && (
      <div className="ride-group-bar">
        {!ridersElsewhere && (
          // The person icon and a number (Stephen 2026-10-27: "just have the person icon and a number"); the words in its name.
          <button type="button" className="chip ride-riders" aria-label={countText(riders, !noLine)} aria-expanded={ridersOpen} data-idle-close aria-controls={ridersPanel} onClick={() => (ridersOpen ? setRidersOpen(false) : openRiders())}>
            <Icon name="user" size={20} />
            <span aria-hidden="true">{riders}</span>
          </button>
        )}
        <button type="button" className="chip ride-alert-button" aria-expanded={alertOpen} data-idle-close aria-controls={alertPanel} aria-describedby={`${alertPanel}-note`} onClick={() => {
            setSendError("");
            setAlertOpen(!alertOpen);
          }}>
          <Icon name="warn" size={18} />
          {ALERT_LABEL}
        </button>
      </div>
      )}
      <div id={ridersPanel} className="ride-riders-panel" hidden={!ridersOpen}>
        {/* Opened from More > Riders, with no chip to close it: its own Close (the idle timer presses it too). */}
        {ridersElsewhere && (
          <button type="button" className="secondary ride-riders-close" data-idle-close aria-expanded={ridersOpen} aria-controls={ridersPanel} onClick={() => setRidersOpen(false)}>
            {t("Close")}
          </button>
        )}
        <div role="status">
          <ul role="list" className="ride-riders-said">
            {ridersSaidText.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
        {dotInfo && <p className="hint">{dotInfo}</p>}
        {followKey && (
          <button
            type="button"
            role="switch"
            className="switch"
            aria-checked={following}
            onClick={() => {
              const next = !following;
              setFollowing(next);
              say(next ? FOLLOWING_SAID : NOT_FOLLOWING_SAID);
            }}
          >
            <span className="switch-label">{FOLLOW_LEADER}</span>
            <span className="switch-state" aria-hidden="true">
              {following ? t("On") : t("Off")}
            </span>
          </button>
        )}
        {(leaderInKey || roleRows.length > 0) && (
          <ul role="list" className="ride-role-key" aria-label={t("Roles on this ride")}>
            {leaderInKey && (
              <li>
                <LeaderSwatch />
                {LEADER_LABEL}
              </li>
            )}
            {roleRows.map((k) => (
              <li key={k.role}>
                <RoleSwatch role={k.role} />
                {k.label} ({k.count})
              </li>
            ))}
          </ul>
        )}
        {consent && (
          <button
            type="button"
            role="switch"
            className="switch"
            aria-checked={shareOn}
            onClick={() => {
              const next = !shareOn;
              if (!ride) return;
              setConsent(keepConsent(ride, next ? "yes" : "no"));
              setShareOn(next);
              share.current = { lastNearAt: null, startedAt: Date.now(), lastPost: 0 };
              say(next ? (isBroadcast ? t("You are shown as a dot while the app is open.") : t("You are shown as a dot while you are near the route.")) : SHARE_STOPPED_SAID.off);
            }}
          >
            <span className="switch-label">{t("Show me as a dot")}</span>
            <span className="switch-state" aria-hidden="true">
              {shareOn ? t("On") : t("Off")}
            </span>
          </button>
        )}
        {consent && <RolePicker name="ride-role" value={consent.role} onChange={changeRole} />}
      </div>
      <div id={alertPanel} className="ride-alert-panel" hidden={!alertOpen}>
        {/* One line, seen and heard (the Alert button's description too): the spot goes with every alert. */}
        <p id={`${alertPanel}-note`} className="hint">
          {ALERT_SPOT_NOTE}
        </p>
        {/* Said already (the status line); shown here so a rider who sees the screen knows it did not go. */}
        {sendError && <p className="ride-alert-error">{sendError}</p>}
        {confirming ? (
          <div role="group" aria-label={CONFIRM_QUESTION} data-idle-hold>
            <p>
              <strong>{CONFIRM_QUESTION}</strong> {confirming.label}
            </p>
            <button type="button" onClick={() => void send(confirming)}>
              {t("Send")}
            </button>
            <button type="button" className="secondary" onClick={() => setConfirming(null)}>
              {t("Cancel")}
            </button>
          </div>
        ) : (
          <>
            {canSpeak && (
              <button type="button" ref={speakButton} className="ride-speak" aria-pressed={listening} onClick={speak} data-idle-hold={listening || undefined}>
                <Icon name="mic" size={24} />
                {SPEAK_LABEL}
              </button>
            )}
            {otherOpen && (
              <form
                className="ride-alert-other"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (listening) dictation.finishAndSend();
                  else if (otherText.trim()) void send(OTHER_KIND);
                }}
              >
                <label>
                  {t("What is the issue? (up to {count} characters)", { count: OTHER_MAX })}
                  {/* Focused when typing (Other), not while listening, so no keyboard covers the words as they come. */}
                  <input type="text" maxLength={OTHER_MAX} value={otherText} onChange={(e) => setOtherText(e.target.value)} autoFocus={!listening} />
                </label>
                <button type="submit">{t("Send")}</button>
                <button
                  type="button"
                  className="secondary"
                  onClick={() => {
                    dictation.abort();
                    setOtherOpen(false);
                    setOtherText("");
                    // Cancel goes with the box; the rider's place stays at Speak, not the top of the page.
                    speakButton.current?.focus();
                  }}
                >
                  {t("Cancel")}
                </button>
              </form>
            )}
            {/* The quick alerts stay under the words, so one of them can go instead; Other is the box already open. */}
            <ul role="list" className="ride-alert-kinds">
              {(broadcast?.roam ? ROAM_ALERT_KINDS : ALERT_KINDS[type])
                .filter((kind) => !(otherOpen && kind.id === "other"))
                .map((kind) => (
                  <li key={kind.id}>
                    <button type="button" className="secondary" onClick={() => pick(kind)}>
                      {kind.label}
                    </button>
                  </li>
                ))}
            </ul>
          </>
        )}
      </div>
      {alerts.length > 0 && (
        <ul role="list" className="ride-alert-banners" aria-label={t("Ride alerts")}>
          {alerts.map((a) => (
            <li key={a.id} className="ride-alert-banner">
              <Icon name="warn" size={18} />
              <span>{alertText(a, line, myAlong, sinceS, me)}</span>
              {a.call_911 && (
                <a className="link call-911" href={CALL_911_HREF}>
                  {CALL_911}
                </a>
              )}
              {a.mine && ride && token && (
                <button type="button" className="secondary" onClick={() => void clearAlert(origin, ride, token, a.id).then(() => poll())}>
                  {t("Clear")}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      <p className="visually-hidden" role="status" aria-live="polite">
        {said.text}
        {said.count % 2 ? " " : ""}
      </p>
      <p className="visually-hidden" role="alert" aria-live="assertive">
        {urgent.text}
        {urgent.count % 2 ? " " : ""}
      </p>
    </div>
  );
}

/**
 * The one question, as the ride starts (the 2026-10-28 audit, P6): the platform's modal <dialog>, so it never stays
 * open over the ride's buttons. Yes and No look alike (neither is pressed for the rider); Close, Escape, a tap
 * outside it and the ride's 30 s untouched (lib/idleRecentre.ts) are all No. The leader is offered the roles; one who
 * follows another's link is a Participant, changed in Riders. What a Yes shows is a line each.
 */
function ConsentDialog({
  open,
  leads,
  note,
  role,
  onRole,
  onAnswer,
  join = null,
}: {
  open: boolean;
  leads: boolean;
  note: readonly string[];
  role: RideRole;
  onRole: (role: RideRole) => void;
  onAnswer: (yes: boolean) => void;
  join?: RideGroupProps["join"];
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const opener = useRef<Element | null>(null);
  const id = useId();
  // Closed by anything but an answer while it is asking (Escape, the backdrop, the idle close): No.
  const asking = useRef(open);
  asking.current = open;
  const pressedBackdrop = useRef(false);
  // Joining: the focus starts on the route's first button, as the join sheet's does, not on Close (which answers No).
  const firstRef = useRef<HTMLButtonElement>(null);
  const joined = join !== null;
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      opener.current = document.activeElement;
      dialog.showModal?.();
    } else if (!open && dialog.open) {
      dialog.close();
    }
    if (!open && opener.current instanceof HTMLElement && opener.current.isConnected) {
      opener.current.focus({ preventScroll: true });
      opener.current = null;
    }
  }, [open]);
  useEffect(() => {
    // Also when the route comes into a question already open (declared after the effect that opens it, so it runs after).
    if (open && joined) firstRef.current?.focus();
  }, [open, joined]);
  return (
    <dialog
      ref={dialogRef}
      className="ask-dialog ride-consent"
      data-idle-close="always"
      aria-labelledby={join ? `${id}-title ${id}-q` : `${id}-q`}
      aria-describedby={join ? `${id}-line ${id}-offer ${id}-note` : `${id}-note`}
      onClose={() => {
        if (asking.current) onAnswer(false);
      }}
      onPointerDown={(event) => {
        pressedBackdrop.current = event.target === dialogRef.current;
      }}
      onClick={(event) => {
        // A tap on the backdrop (the dialog element itself), pressed there too: No.
        const fromBackdrop = pressedBackdrop.current;
        pressedBackdrop.current = false;
        if (event.target === dialogRef.current && fromBackdrop) dialogRef.current?.close();
      }}
    >
      {open && (
        <>
          <div className="ride-consent-head">
            {join ? (
              // Joining a broadcast: its route and buttons first, then the question, on the one screen.
              <div className="ride-consent-title">
                <h2 id={`${id}-title`}>{join.ask.title}</h2>
                <p id={`${id}-line`} className="broadcast-join-line">
                  {join.ask.line}
                </p>
                <p id={`${id}-offer`} className="visually-hidden">
                  {JOIN_OFFER}
                </p>
              </div>
            ) : (
              <h2 id={`${id}-q`} className="ride-consent-question">
                {t(CONSENT_QUESTION)}
              </h2>
            )}
            <button type="button" className="link icon-button ride-consent-close" aria-label={t("Close: not shown")} onClick={() => dialogRef.current?.close()}>
              <Icon name="x" size={20} />
            </button>
          </div>
          {join && (
            <>
              <JoinOffer ask={join.ask} onAction={join.onAction} firstRef={firstRef} />
              <h3 id={`${id}-q`} className="ride-consent-question ride-consent-joined">
                {t(CONSENT_QUESTION)}
              </h3>
            </>
          )}
          <ul id={`${id}-note`} className="hint setting-info-list">
            {note.map((line) => (
              <li key={line}>{t(line)}</li>
            ))}
          </ul>
          {/* The leader's only (one labelled list, Participant chosen); the riders panel has the radio buttons. */}
          {leads && (
            <label className="ride-role-select">
              {ROLE_QUESTION}{" "}
              <select value={role} onChange={(e) => onRole(roleOf(e.target.value))}>
                {RIDE_ROLES.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.label}
                  </option>
                ))}
              </select>
            </label>
          )}
          <div className="ride-consent-choices">
            <button type="button" className="secondary" onClick={() => onAnswer(true)}>
              {t(CONSENT_YES)}
            </button>
            <button type="button" className="secondary" onClick={() => onAnswer(false)}>
              {t(CONSENT_NO)}
            </button>
          </div>
        </>
      )}
    </dialog>
  );
}

/** The rider's role: four real radio buttons, named in words (the colour and shape are the map's). */
function RolePicker({ name, value, onChange }: { name: string; value: RideRole; onChange: (role: RideRole) => void }) {
  const id = useId();
  return (
    <fieldset className="ride-role">
      <legend>{ROLE_QUESTION}</legend>
      {RIDE_ROLES.map((r) => (
        <label key={r.id} className="toggle">
          <input type="radio" name={`${name}-${id}`} value={r.id} checked={value === r.id} onChange={() => onChange(r.id)} />
          <RoleSwatch role={r.id} />
          <span>{r.label}</span>
        </label>
      ))}
    </fieldset>
  );
}

/** A role's mark as the map draws it (lib/rideDotsLayer.ts), for the key and the choice; decoration only. */
function RoleSwatch({ role }: { role: RideRole }) {
  const points = roleSwatchPoints(role);
  const colour = ROLE_COLOURS[role];
  return (
    <svg className="ride-role-swatch" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      {points ? (
        <polygon points={points} fill={colour} stroke="#ffffff" strokeWidth="2" strokeLinejoin="round" />
      ) : (
        <circle cx="12" cy="12" r="6.7" fill={colour} stroke="#ffffff" strokeWidth="2" />
      )}
    </svg>
  );
}

/** The leader's ring as the map draws it; decoration only. */
function LeaderSwatch() {
  return (
    <svg className="ride-role-swatch" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <circle cx="12" cy="12" r="9.5" fill="#ffffff" stroke={LEADER_RING} strokeWidth="3" />
    </svg>
  );
}

/** The typed or spoken alert: its words go with it (lib/rideGroup.ts sendAlert). */
const OTHER_KIND: AlertKind = { id: "other", label: "Other" };

/** One position for an alert when the page has none: asked once, never watched. */
function currentPosition(): Promise<LonLat | null> {
  return new Promise((resolve) => {
    if (typeof navigator === "undefined" || !navigator.geolocation) {
      resolve(null);
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (p) => {
        noteFix([p.coords.longitude, p.coords.latitude]);
        resolve([p.coords.longitude, p.coords.latitude]);
      },
      () => resolve(null),
      { enableHighAccuracy: true, timeout: 15_000, maximumAge: 15_000 },
    );
  });
}
