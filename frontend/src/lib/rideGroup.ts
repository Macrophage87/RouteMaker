/**
 * Mass Ride and Group Ride links (v0.7.0 plan): see the others on the route as anonymous dots, and tap to send
 * an issue to everyone on the link. The server side is core.ride_presence (in memory only, 2 minutes).
 *
 * - A ride is named by its link's secret (lib/rideSeal.ts; Stephen 2026-10-29: "All rides should have a key."), so
 *   everyone who opened the same link is on the same ride and the server never holds the route or a position in
 *   plain numbers. A link opened without a secret becomes a new ride of its opener. A rider is a random token made
 *   for that ride on this device; it changes each ride (a new one after 12 hours).
 * - Showing your own dot is asked once, when the link opens ("Show me as a dot to others on this ride?"), and
 *   the answer kept for that ride on this device. Seeing the others needs no answer.
 * - The same question asks the rider's role (Stephen 2026-10-16): Participant (chosen already, so one tap
 *   answers), Lead line, Sweep or Corker, kept with the answer and changeable beside "Show me as a dot". The
 *   role goes with each position and comes back on each dot; still no name. It is self-declared: a ride link
 *   has no sign-in, so a role says what the rider chose, nothing more.
 * - Your dot is sent about every 2 s on a ride of 20 or fewer, 5 s on a bigger one (slower on a very big ride: the server sets the pace) while the app is open and in front (never in the background), and only
 *   while you are within 0.25 mi (400 m) of the route line. Sharing ends when you turn it off, close
 *   the app, are off the route for 10 minutes (Group and Mass Rides; a broadcast shows you on or off it), or 12 hours after the ride's start (your answer).
 * - Dots show their age: under 30 s solid (with a brief pulse ring when a new reading lands), 30-90 s faded,
 *   90 s to 2 min a hollow ring, then gone. Only dots within a quarter mile of the route are drawn.
 * - Alerts: the plan's lists, one tap to send (Medical emergency or crash, and Crash, ask first), the sender's
 *   spot sent once with it, at most 1 a minute and 10 a ride per device. Each carries its age in words.
 */
import { QUARTER_MILE, formatDistance } from "./format.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { t, tEs } from "./i18n.ts";
import type { PresetId } from "./presets.ts";
import { mergeAlerts, newRideSecret, openValue, rideSeal, sealValue, sendable, sendableLine, type MergedAlert, type OpenedAlert, type RideSeal } from "./rideSeal.ts";
import { serverSaid } from "./serverSaid.ts";

export const RIDE_LINK_TYPES: readonly PresetId[] = ["mass-ride", "group-ride"];
export type RideLinkType = "mass-ride" | "group-ride";

/** A plan link that is a ride: a Mass Ride or Group Ride with a route. */
export function isRideLinkType(preset: PresetId): preset is RideLinkType {
  return preset === "mass-ride" || preset === "group-ride";
}

/**
 * The plan's ride secret after its ride type changes from `was` to `now` (Stephen 2026-10-29: Group and Mass Ride both
 * sealed; "All rides should have a key."). Kept: on a plan that is not a ride; a link's own (opened here); or the
 * page's own moving into a ride type from one that is not. Made new: the page's own moving between the two ride
 * types, which are different rides. `own`: the page made the secret, not a link opened here.
 */
export function presetSecret(was: PresetId, now: PresetId, secret: string, own: boolean, make: () => string = newRideSecret): { secret: string; own: boolean } {
  if (!isRideLinkType(now) || was === now || !isRideLinkType(was) || !own) return { secret, own };
  return { secret: make(), own: true };
}

/** A plan as the page's own ride secrets know it: its ride type and its points, in order. */
export function ridePlanKey(preset: PresetId, points: readonly LonLat[]): string {
  return `${preset}|${points.map((p) => `${p[0]},${p[1]}`).join(";")}`;
}

/**
 * The page's own ride secrets, one for each plan (2026-11-05): each plan is its own ride, with its own id and key, so
 * links copied for different plans in one tab are different rides. The same plan again (undo, or copied a second
 * time) has the same secret, so it gives the same link. An empty plan (Clear) starts afresh: no earlier plan's secret
 * comes back. A ride's end retires the secret it was ridden under, for every plan that had it.
 */
export interface PlanSecrets {
  /** The secret for this plan: the one it had, else a new one. */
  secretFor(plan: string, empty: boolean): string;
  /** This plan has this secret (the page's own, as it is now). */
  keep(plan: string, secret: string): void;
  /** No plan keeps this secret any more: a new one in its place. */
  renew(secret: string): string;
  /** Every plan's secret forgotten. */
  forget(): void;
}

export function planSecrets(make: () => string = newRideSecret, max = 32): PlanSecrets {
  const byPlan = new Map<string, string>();
  return {
    secretFor(plan, empty) {
      if (empty) {
        byPlan.clear();
        return make();
      }
      return byPlan.get(plan) ?? make();
    },
    keep(plan, secret) {
      byPlan.delete(plan);
      byPlan.set(plan, secret);
      while (byPlan.size > max) byPlan.delete(byPlan.keys().next().value!);
    },
    renew(secret) {
      for (const [plan, kept] of [...byPlan]) if (kept === secret) byPlan.delete(plan);
      return make();
    },
    forget() {
      byPlan.clear();
    },
  };
}

/** The page's own ride secrets on this device (localStorage, v0.22.0; was this tab's sessionStorage), as digests with
 * when each was last marked: a reload, a new tab, a closed installed app, a sign-in or a visit to another page brings
 * the plan back with its secret, which is still the page's own, not a link's. Nothing of it is sent anywhere. */
export const OWN_SECRETS_KEY = "routemaker.own-ride-secrets";
/** The page's own secrets and their send times are forgotten this long after they were last marked (v0.22.0): long
 * enough that a weekly ride's link sent again is still asked about. */
export const OWN_RIDE_KEEP_MS = 30 * 24 * 3600_000;
const OWN_RIDE_MAX = 20;

/** A short digest of a secret (53 bits, not reversible to it): enough to tell the page's own from a link's. */
function secretDigest(secret: string): string {
  let h1 = 0xdeadbeef;
  let h2 = 0x41c6ce57;
  for (let i = 0; i < secret.length; i++) {
    const c = secret.charCodeAt(i);
    h1 = Math.imul(h1 ^ c, 2654435761);
    h2 = Math.imul(h2 ^ c, 1597334677);
  }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
  h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
  return (4294967296 * (2097151 & h2) + (h1 >>> 0)).toString(36);
}

/** A digest-to-time map kept under `key`, without entries older than OWN_RIDE_KEEP_MS at `now`. */
function timedDigests(store: Store | null, key: string, now: number): Record<string, number> {
  try {
    const raw = JSON.parse(store?.getItem(key) ?? "{}") as unknown;
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
    return Object.fromEntries(Object.entries(raw).filter((e): e is [string, number] => typeof e[1] === "number" && now - e[1] <= OWN_RIDE_KEEP_MS));
  } catch {
    return {};
  }
}

/** Read, changed and written again with no lock: two tabs writing at the same moment may lose one entry, which costs at
 * most one question not asked. */
function keepDigests(store: Store | null, key: string, times: Record<string, number>): void {
  try {
    store?.setItem(key, JSON.stringify(Object.fromEntries(Object.entries(times).slice(-OWN_RIDE_MAX))));
  } catch {
    // Not kept: the secret is taken as a link's after a reload, and the next copy is not asked about.
  }
}

/** Mark a secret as the page's own on this device. */
export function markOwnSecret(secret: string, store: Store | null = local(), now: number = Date.now()): void {
  const times = timedDigests(store, OWN_SECRETS_KEY, now);
  // Never a number-like key, so the object keeps the order the digests went in.
  const digest = `d${secretDigest(secret)}`;
  delete times[digest];
  times[digest] = now;
  keepDigests(store, OWN_SECRETS_KEY, times);
}

/** Whether a secret the page opened with is one it made itself on this device. One whose link went out from here is
 * (only the page's own are marked sent), so twenty plan edits since, which push it out of the own list, do not lose it. */
export function isOwnSecret(secret: string, store: Store | null = local(), now: number = Date.now()): boolean {
  return timedDigests(store, OWN_SECRETS_KEY, now)[`d${secretDigest(secret)}`] !== undefined || wasRideSent(secret, store, now);
}

/** When each of the page's own secrets first went out in a link (Copy link or Share), by digest, on this device
 * (localStorage, v0.22.0: every tab and a closed installed app see it; forgotten after OWN_RIDE_KEEP_MS): nothing of it
 * is sent anywhere. Kept again when the organiser says a later copy is the same ride. */
export const RIDE_SENT_KEY = "routemaker.own-ride-sent";
/** A plan's link that went out longer ago than this is asked about before it goes out again or is ridden: the same ride,
 * or a new one (2026-11-05). */
export const SAME_RIDE_ASK_MS = 12 * 3600_000;
export const SAME_RIDE_QUESTION = t("Same ride or a new one?");
export const SAME_RIDE_LEAD = t("This link went out over 12 hours ago.");
/** The lead when the plan changed after its link went out (the owner, 2026-11-06: an edit keeps the ride only if asked). */
export const SAME_RIDE_EDITED_LEAD = t("You changed the route after its link went out.");
/** What each answer does to the link, a line each. */
export const SAME_RIDE_CHOICES: readonly string[] = [t("Same ride: the old link still works"), t("New ride: the old link won't show it")];
export const SAME_RIDE = t("Same ride");
export const NEW_RIDE = t("New ride");

/** A link with this secret went out now: kept unless one went out before (`again`: the organiser said it is the same ride). */
export function markRideSent(secret: string, now: number, again = false, store: Store | null = local()): void {
  const times = timedDigests(store, RIDE_SENT_KEY, now);
  const digest = `d${secretDigest(secret)}`;
  if (times[digest] !== undefined && !again) return;
  delete times[digest];
  times[digest] = now;
  keepDigests(store, RIDE_SENT_KEY, times);
}

/**
 * The leader a ride link (Share ride, Broadcast) goes out with: the one last sent for this route (`sent`), else the one
 * this line was shared with (`leads`, by the line's id), else the prepared one, which has not gone out.
 */
export function rideLeadFor<L>(sent: { lead: L | null } | null, line: string | null, leads: ReadonlyMap<string, L>, prepared: L | null): L | null {
  if (sent) return sent.lead;
  return (line ? leads.get(line) : undefined) ?? prepared;
}

/**
 * New ride ("Same ride or a new one?"): no line keeps the leader its ride links went out with (Roam's go with Roam), so
 * the next ride link goes with the prepared leader, and the plan gets a new secret in place of `secret`; the new one.
 */
export function newRide<L>(leads: Map<string, L>, secrets: PlanSecrets, secret: string): string {
  for (const id of [...leads.keys()]) if (!id.startsWith("roam|")) leads.delete(id);
  return secrets.renew(secret);
}

/**
 * The secret a ride started now rides under, as RideGroup reads it: the led line's (a Share ride or Broadcast this page
 * sent or opened), else the plan's.
 */
export function rideSecretOf(open: { ride?: boolean; id?: string; lead?: string | null; secret?: string | null } | null, plan: string): string | null {
  return open?.ride && open.id && open.lead ? (open.secret ?? null) : plan;
}

/** Whether a link with this secret went out from this device at all. */
export function wasRideSent(secret: string, store: Store | null = local(), now: number = Date.now()): boolean {
  return timedDigests(store, RIDE_SENT_KEY, now)[`d${secretDigest(secret)}`] !== undefined;
}

/**
 * The secret a changed plan is asked about (the owner, 2026-11-06): the sent one of the plan it was changed from, kept
 * through further changes until asked; none once cleared, or back on a plan whose own link went out.
 */
export function editedFromNext(edited: string | null, before: string, next: string, empty: boolean, sent: (secret: string) => boolean): string | null {
  if (empty || sent(next)) return null;
  if (next !== before && sent(before)) return edited ?? before;
  return edited;
}

/** Whether a link with this secret went out longer ago than SAME_RIDE_ASK_MS: ask "Same ride or a new one?" first. */
export function asksSameRide(secret: string, now: number, store: Store | null = local()): boolean {
  const at = timedDigests(store, RIDE_SENT_KEY, now)[`d${secretDigest(secret)}`];
  return at !== undefined && now - at > SAME_RIDE_ASK_MS;
}

export function isRideLink(preset: PresetId, points: readonly LonLat[]): preset is RideLinkType {
  return isRideLinkType(preset) && points.length >= 2;
}

function hex(bytes: ArrayBuffer | Uint8Array): string {
  return Array.from(bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes), (b) => b.toString(16).padStart(2, "0")).join("");
}

/**
 * The ride a page is on, and its seal: every ride is named by its secret (lib/rideSeal.ts) and sealed end to end.
 * Null for no secret or a bad one: nothing is read or sent for it. App.tsx keeps the leader's answer under the same id.
 */
export async function rideOf(secret: string | null | undefined): Promise<{ id: string; seal: RideSeal } | null> {
  const sealed = secret ? await rideSeal(secret) : null;
  return sealed ? { id: sealed.ride, seal: sealed } : null;
}

/**
 * The leader key a broadcast link carries (core.ride_presence.leader_key): the first 32 hex digits of the SHA-256 of
 * the sharer's token. It names the sharer's dot to the server; only the sharer, who holds the token, posts as it.
 */
export async function leaderKey(token: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(token));
  return hex(digest).slice(0, 32);
}

/** A rider's random token for one ride: 32 hex digits. */
export function newToken(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return hex(bytes);
}

// ---- the answer, kept for the ride on this device ---------------------------------------------------

export const CONSENT_KEY = "routemaker.ride-share";
/** Sharing ends 12 hours after the ride's start; the next opening is a new ride, asked again with a new token. */
export const RIDE_LIFE_MS = 12 * 3600_000;

// ---- the rider's role -------------------------------------------------------------------------------

/** The server's core.ride_presence.ROLES, the same ids. */
export type RideRole = "participant" | "lead" | "sweep" | "corker";
export const DEFAULT_ROLE: RideRole = "participant";

/** In the order the question and the key list them. */
export const RIDE_ROLES: readonly { id: RideRole; label: string }[] = [
  { id: "participant", label: t("Participant") },
  { id: "lead", label: t("Lead line") },
  { id: "sweep", label: t("Sweep") },
  { id: "corker", label: t("Corker") },
];

export const ROLE_QUESTION = t("Riding as");

export function isRole(value: unknown): value is RideRole {
  return RIDE_ROLES.some((r) => r.id === value);
}

/** A dot's role as the server sent it; anything else (an older server) is a participant. */
export function roleOf(value: unknown): RideRole {
  return isRole(value) ? value : DEFAULT_ROLE;
}

export function roleLabel(role: RideRole): string {
  return RIDE_ROLES.find((r) => r.id === role)?.label ?? "Participant";
}

export interface RideConsent {
  answer: "yes" | "no";
  token: string;
  /** When the rider answered: the ride's start, for this device. */
  since: number;
  /** The rider's role on this ride (Participant unless they chose another). */
  role: RideRole;
}

interface Store {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

function local(): Store | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

function readAll(store: Store | null): Record<string, RideConsent> {
  try {
    const raw = JSON.parse(store?.getItem(CONSENT_KEY) ?? "{}") as Record<string, RideConsent>;
    return raw && typeof raw === "object" ? raw : {};
  } catch {
    return {};
  }
}

/** This ride's answer, or null: never asked, or asked more than 12 hours ago (a new ride). */
export function consentFor(ride: string, now = Date.now(), store: Store | null = local()): RideConsent | null {
  const found = readAll(store)[ride];
  if (!found || (found.answer !== "yes" && found.answer !== "no") || typeof found.token !== "string" || typeof found.since !== "number") return null;
  return now - found.since < RIDE_LIFE_MS ? { ...found, role: roleOf(found.role) } : null;
}

/**
 * Keep the rider's answer (and role, when given) for this ride; older rides' answers are dropped. Without a
 * role the one kept stays (Participant at first). Answers the record kept.
 */
export function keepConsent(
  ride: string,
  answer: "yes" | "no",
  now = Date.now(),
  store: Store | null = local(),
  token = newToken(),
  role?: RideRole,
): RideConsent {
  const all = readAll(store);
  const kept: Record<string, RideConsent> = {};
  for (const [id, c] of Object.entries(all)) if (c && typeof c.since === "number" && now - c.since < RIDE_LIFE_MS) kept[id] = c;
  const previous = kept[ride];
  const record: RideConsent = { answer, token: previous?.token ?? token, since: previous?.since ?? now, role: role ?? roleOf(previous?.role) };
  kept[ride] = record;
  try {
    store?.setItem(CONSENT_KEY, JSON.stringify(kept));
  } catch {
    // Not kept: asked again next time.
  }
  return record;
}

/**
 * The sharer's answer for the ride they broadcast: shown, as Lead line, under the token whose leader key the link
 * carries (a token kept from an earlier share of the same line is replaced, so the link's key names this dot).
 */
export function leadConsent(ride: string, token: string, now = Date.now(), store: Store | null = local()): RideConsent {
  const all = readAll(store);
  const kept: Record<string, RideConsent> = {};
  for (const [id, c] of Object.entries(all)) if (c && typeof c.since === "number" && now - c.since < RIDE_LIFE_MS) kept[id] = c;
  const record: RideConsent = { answer: "yes", token, since: kept[ride]?.since ?? now, role: "lead" };
  kept[ride] = record;
  try {
    store?.setItem(CONSENT_KEY, JSON.stringify(kept));
  } catch {
    // Not kept: the ride's page asks again.
  }
  return record;
}

export const CONSENT_QUESTION = "Show me as a dot to others on this ride?";
const SHOWN_WHEN = "Only while the app is open";
const SHOWN_HOW = ["No name", "Position encrypted, gone after 2 minutes"];
/** What a Yes shows and for how long, a line each, seen and heard alike. */
export const CONSENT_NOTE: readonly string[] = [SHOWN_WHEN, `Only within ${QUARTER_MILE} of the route`, ...SHOWN_HOW];
/**
 * Whether a broadcast link one follows, once ready (its route shown, or a Roam broadcast's leader named), goes straight
 * into Ride mode (Stephen 2026-10-26: "Opening the broadcast mode should enter ride mode with the leader's dot shown"):
 * on a phone only (a computer opening it watches the leader, as before), and not over a ride already going or a left
 * ride's Resume question. Judged once per page (App.tsx).
 */
export function opensIntoRide(at: { phone: boolean; onBike: boolean; resumeAsked: boolean }): boolean {
  return at.phone && !at.onBike && !at.resumeAsked;
}

/** Said once a followed broadcast has started the ride or Roam on its own (opensIntoRide): no press started it, so a
 * phone may keep the voice quiet until the first tap. */
export const BROADCAST_FOLLOWING = t("Following the leader live. If you hear no directions, tap the screen once.");

/**
 * A broadcast link one follows that came without its ride key (`k=`: an old v0.14 link, or one a chat app cut short):
 * every read and send is sealed with that key (lib/rideSeal.ts), so the leader is never seen. Said in place of
 * BROADCAST_FOLLOWING and the join sheet's title, and no dot question is asked (2026-10-29 end review).
 */
export const BROADCAST_NO_KEY = t("This link is missing its ride key. Ask the leader to send it again.");

/** Following someone else's broadcast from a link without its ride key (BROADCAST_NO_KEY). The leader's own page has the key it made. */
export function followsWithoutKey(broadcast: { leading: boolean; secret?: string | null } | null | undefined): boolean {
  return !!broadcast && !broadcast.leading && !broadcast.secret;
}

/**
 * The shared line once a ride ends. The sharer's own ride link ends with the ride: the next ride on the same line
 * shares nothing until Share ride or Broadcast is pressed again, under a new token and secret. A link opened from
 * someone else's share is theirs, and stays as it is.
 */
export function sharedAfterRide<T extends { own?: boolean }>(open: T | null): T | null {
  return open?.own ? null : open;
}

/** On a broadcast: shown on or off the route, so the leader and the riders can find each other. */
export const BROADCAST_CONSENT_NOTE: readonly string[] = [SHOWN_WHEN, "On or off the route", ...SHOWN_HOW];
export const CONSENT_YES = "Yes";
export const CONSENT_NO = "No";

// ---- where the dots are along the route ------------------------------------------------------------

export const NEAR_ROUTE_M = 400;
export const OFF_ROUTE_STOP_MS = 10 * 60_000;
// Every 2 s while 20 or fewer share (Stephen 2026-10-31: "If we limit to maybe 20 people at once, how low could that
// get?"), every 5 s up to 300 ("15 seconds is not enough to see slowdowns", "try to get it down"), and slower on a very
// big ride: the server's read says the pace (core.ride_presence.pace_s), and the dot and the reads follow it, 2 to
// 15 s. Until the first read, the ordinary 5 s.
export const POST_EVERY_MS = 5_000;
export const POLL_EVERY_MS = 5_000;
export const FASTEST_PACE_MS = 2_000;
export const SLOWEST_PACE_MS = 15_000;
/** A post due within this of its pace still goes (the page's tick does not land on the pace exactly). */
export const POST_SLACK_MS = 250;
/** The soonest the server takes another position from the same rider, at any pace (core.ride_presence.MIN_POST_INTERVAL_S). */
export const MIN_POST_GAP_MS = 500;
/** A role change's post goes this long after the server's soonest, for the network's own delays. */
export const ROLE_POST_MARGIN_MS = 1_000;

/** The read's pace (`every_s`) in ms, within 2 to 15 s; an answer without one is the ordinary 5 s. */
export function paceMs(everyS: unknown): number {
  const ms = typeof everyS === "number" && Number.isFinite(everyS) ? everyS * 1000 : POST_EVERY_MS;
  return Math.min(SLOWEST_PACE_MS, Math.max(FASTEST_PACE_MS, ms));
}

/** Whether a post is due at `t` at the ride's pace. */
export function postDue(t: number, lastPost: number, pace: number): boolean {
  return t - lastPost >= pace - POST_SLACK_MS;
}

/**
 * The wait before the next read or post after `failures` in a row: the pace while they go, then doubling up to
 * RETRY_MAX_MS, back to the pace with the first that goes. Each request keeps a phone's radio awake for some 5 to 10
 * s, so a ride out of signal does not keep trying at 2 s (the owner, 2026-11-01: battery audit).
 */
export const RETRY_MAX_MS = 15_000;
export function backoffMs(pace: number, failures: number): number {
  if (failures <= 0) return pace;
  return Math.max(pace, Math.min(RETRY_MAX_MS, pace * 2 ** failures));
}

/**
 * Whether a separate read is not needed now: a post answered with the ride's read (sendPositionRead) came within two
 * paces, so posts are going and being answered (the owner, 2026-11-01: battery audit: one request a pace, not two).
 * Two paces, as the posts go on the page's tick and land a little after their pace; once they stop (the dot held back,
 * away from the route, refused), the reads take over within that.
 */
export function readCovered(now: number, lastPostReadAt: number, pace: number): boolean {
  return now - lastPostReadAt < 2 * pace;
}

/**
 * Whether this page reads the ride on its own timer: while riding, or while following a broadcast link (whose leader is
 * shown before the rider answers). Not on the Go screen before or after a ride, where a kept answer's token used to
 * keep the reads going every pace for as long as Go stayed open (the owner, 2026-11-01: battery audit, item 4). A
 * sharer not riding (a leader sharing from Plan) is still answered by its posts.
 */
export function groupReads(o: { ride: string | null; token: string | null; riding: boolean; following: boolean }): boolean {
  return !!o.ride && !!o.token && (o.riding || o.following);
}

/** After a role change: the last post moved back so the next goes at least a second after the server will take one, and never later than at the pace. */
export function postSoonAfter(lastPost: number, pace: number = POST_EVERY_MS): number {
  return Math.min(lastPost, lastPost + MIN_POST_GAP_MS + ROLE_POST_MARGIN_MS - (pace - POST_SLACK_MS));
}

const M_PER_DEG = 111_195;

/** Stretches of the line this much further off than the nearest still count as where `p` is (GPS's own error). */
export const SAME_SPOT_M = 30;

/**
 * Where `p` is against the line: metres along it to the nearest point, metres off it, and the way the route
 * goes there (degrees clockwise from north, for the lead line's chevron). Where the line passes the spot more
 * than once (an out-and-back, a loop's overlap), `hintAlongM` picks the pass: of the stretches within
 * SAME_SPOT_M of the nearest, the one whose distance along is closest to the hint (the rider's last reading).
 */
export function project(line: readonly LonLat[], p: LonLat, hintAlongM: number | null = null): { alongM: number; offM: number; bearingDeg: number } {
  if (line.length === 0) return { alongM: 0, offM: Infinity, bearingDeg: 0 };
  const kx = M_PER_DEG * Math.cos((p[1] * Math.PI) / 180);
  const x = (q: LonLat) => q[0] * kx;
  const y = (q: LonLat) => q[1] * M_PER_DEG;
  if (line.length === 1) return { alongM: 0, offM: Math.hypot(x(line[0]) - x(p), y(line[0]) - y(p)), bearingDeg: 0 };
  const passes: { d: number; along: number; bearing: number | null }[] = [];
  let walked = 0;
  for (let i = 0; i < line.length - 1; i += 1) {
    const ax = x(line[i]);
    const ay = y(line[i]);
    const bx = x(line[i + 1]);
    const by = y(line[i + 1]);
    const dx = bx - ax;
    const dy = by - ay;
    const len2 = dx * dx + dy * dy;
    const t = len2 > 0 ? Math.max(0, Math.min(1, ((x(p) - ax) * dx + (y(p) - ay) * dy) / len2)) : 0;
    const d = Math.hypot(ax + t * dx - x(p), ay + t * dy - y(p));
    const seg = Math.sqrt(len2);
    passes.push({ d, along: walked + t * seg, bearing: len2 > 0 ? ((Math.atan2(dx, dy) * 180) / Math.PI + 360) % 360 : null });
    walked += seg;
  }
  const best = Math.min(...passes.map((q) => q.d));
  let chosen = passes.find((q) => q.d === best)!;
  if (hintAlongM !== null) {
    for (const q of passes) if (q.d <= best + SAME_SPOT_M && Math.abs(q.along - hintAlongM) < Math.abs(chosen.along - hintAlongM)) chosen = q;
  }
  const bearing = chosen.bearing ?? passes.find((q) => q.bearing !== null)?.bearing ?? 0;
  return { alongM: chosen.along, offM: chosen.d, bearingDeg: bearing };
}

/** Within a quarter mile of the route: where a dot is sent from, and which dots are drawn. */
export function nearRoute(line: readonly LonLat[], p: LonLat): boolean {
  return project(line, p).offM <= NEAR_ROUTE_M;
}

/**
 * A broadcast from Roam (no route to be along): how far a spot is from you in a straight line, "0.3 mi (0.5 km) away",
 * "beside you"; null without your position.
 */
export function awayWords(here: LonLat | null, p: LonLat): string | null {
  if (!here) return null;
  const m = haversineM(here, p);
  if (m < 30) return tEs("beside you");
  // Read inside a sentence, so with a small first letter ("a 0.3 mi").
  const away = tEs("{distance} away", { distance: formatDistance(m) });
  return away.charAt(0).toLowerCase() + away.slice(1);
}

/** "0.3 mi (0.5 km) behind you", "ahead of you", "beside you"; without your position, "4.2 mi (6.8 km) along the route". */
export function relativeWords(otherAlongM: number, myAlongM: number | null): string {
  if (myAlongM === null) return tEs("{distance} along the route", { distance: formatDistance(otherAlongM) });
  const diff = otherAlongM - myAlongM;
  if (Math.abs(diff) < 30) return tEs("beside you");
  const distance = formatDistance(Math.abs(diff));
  return diff > 0 ? tEs("{distance} ahead of you", { distance }) : tEs("{distance} behind you", { distance });
}

// ---- freshness -------------------------------------------------------------------------------------

export type Freshness = "fresh" | "faded" | "ring" | "gone";

/** How long the others see a dot after its last send: freshness's "gone", the server's 2 minutes. */
export const DOT_SHOWN_S = 120;

/** The ride the server last took this rider's dot on, and when (0: dropped since, or never). */
export interface SentDot {
  ride: string | null;
  at: number;
}
export const NOT_SENT: SentDot = { ride: null, at: 0 };

/**
 * Whether this rider counts themself among the riders (Stephen 2026-10-31: a follower whose dot never went counted 2
 * on their own screen while the leader saw 1): only while sharing, on this ride, and as long as the others see the
 * dot the server last took.
 */
export function meCounted(sent: SentDot, ride: string | null, sharing: boolean, now: number): boolean {
  return sharing && ride !== null && sent.ride === ride && sent.at > 0 && now - sent.at <= DOT_SHOWN_S * 1000;
}

/** Under 30 s solid, 30-90 s faded, 90 s to 2 min a hollow ring, then gone. */
export function freshness(ageS: number): Freshness {
  if (ageS < 30) return "fresh";
  if (ageS < 90) return "faded";
  if (ageS <= DOT_SHOWN_S) return "ring";
  return "gone";
}

/** An age in words: "just now", "40 s ago", "1 min ago". */
export function ageWords(ageS: number): string {
  if (ageS < 10) return tEs("just now");
  if (ageS < 60) return tEs("{n} s ago", { n: Math.floor(ageS / 10) * 10 });
  return tEs("{n} min ago", { n: Math.floor(ageS / 60) });
}

/**
 * A dot's name for a screen reader: its role and where it is along the route from you, "Sweep, 0.5 mi
 * (0.8 km) behind", "Lead line, 1.2 mi (1.9 km) ahead", "Corker, beside you"; without your position,
 * "Participant, 4.2 mi (6.8 km) along the route".
 */
export function dotName(role: RideRole, alongM: number, myAlongM: number | null, leader = false, away: string | null | undefined = undefined): string {
  // A broadcast from Roam has no route: where the dot is from you in a straight line, or nothing without your position.
  if (away !== undefined) return away ? `${leader ? LEADER_LABEL : roleLabel(role)}, ${away}` : leader ? LEADER_LABEL : roleLabel(role);
  const diff = myAlongM === null ? null : alongM - myAlongM;
  const distance = formatDistance(Math.abs(diff ?? 0));
  const where = diff === null || Math.abs(diff) < 30 ? relativeWords(alongM, myAlongM) : diff > 0 ? tEs("{distance} ahead", { distance }) : tEs("{distance} behind", { distance });
  return `${leader ? LEADER_LABEL : roleLabel(role)}, ${where}`;
}

/** The sharer of a broadcast ride, as the key and the dots name them. */
export const LEADER_LABEL = t("Ride leader");

/** What tapping a dot says: "Sweep, 0.5 mi (0.8 km) behind. Seen 40 s ago." */
export function dotSaid(ageS: number, name: string | null = null): string {
  const seen = tEs("Seen {ago}", { ago: ageWords(ageS) });
  return name ? `${name}. ${seen}.` : `${seen}.`;
}

// ---- the dots --------------------------------------------------------------------------------------

export interface Dot {
  lon: number;
  lat: number;
  age_s: number;
  /** Absent from an older server: a participant. */
  role?: RideRole;
  /** The broadcast's sharer (core.ride_presence.read with the link's leader key). */
  leader?: boolean;
}

export interface ShownDot extends Dot {
  role: RideRole;
  freshness: Exclude<Freshness, "gone">;
  alongM: number;
  /** The way the route goes at the dot, degrees clockwise from north: the lead line's chevron points so. */
  bearing: number;
  /** A new reading since the last poll: drawn with the brief pulse ring. */
  pulse: boolean;
}

/** How long the pulse ring shows after a poll brings a new reading. */
export const PULSE_S = 2;

/** What says which pass of the route a dot is on: the dots drawn last time, and the rider's own place along it. */
export interface DotHints {
  previous?: readonly ShownDot[];
  myAlongM?: number | null;
  /** A broadcast: every dot is drawn, on or off the route, so riders who get separated can find each other. */
  anywhere?: boolean;
}

/** A dot's last reading is not named (dots are anonymous): the nearest one drawn last time of the same role, within 200 m. */
const HINT_WITHIN_M = 200;

function hintFor(d: Dot, hints: DotHints): number | null {
  const role = roleOf(d.role);
  const kx = M_PER_DEG * Math.cos((d.lat * Math.PI) / 180);
  let nearest: ShownDot | null = null;
  let nearestM = HINT_WITHIN_M;
  for (const p of hints.previous ?? []) {
    if (p.role !== role) continue;
    const m = Math.hypot((p.lon - d.lon) * kx, (p.lat - d.lat) * M_PER_DEG);
    if (m <= nearestM) {
      nearest = p;
      nearestM = m;
    }
  }
  return nearest ? nearest.alongM : (hints.myAlongM ?? null);
}

/**
 * The dots to draw: within a quarter mile of the route and under 2 minutes old, aged by the seconds since the
 * poll; a reading newer than the last poll pulses for the first PULSE_S seconds. The ride leader is drawn off the
 * route too: the sharer may re-route, and those following go where the leader goes. On a broadcast every dot is
 * (`anywhere`; Stephen 2026-10-22: "Both the leader dot and any followers show up on the map, so if they get
 * separated they can find each other").
 */
export function shownDots(line: readonly LonLat[], dots: readonly Dot[], sinceS = 0, hints: DotHints = {}): ShownDot[] {
  const out: ShownDot[] = [];
  for (const d of dots) {
    const age = d.age_s + sinceS;
    const f = freshness(age);
    if (f === "gone") continue;
    const at = project(line, [d.lon, d.lat], hintFor(d, hints));
    if (at.offM > NEAR_ROUTE_M && !d.leader && !hints.anywhere) continue;
    out.push({
      ...d,
      leader: d.leader === true,
      role: roleOf(d.role),
      age_s: age,
      freshness: f,
      alongM: at.alongM,
      bearing: Math.round(at.bearingDeg),
      pulse: d.age_s < POLL_EVERY_MS / 1000 && sinceS < PULSE_S,
    });
  }
  return out;
}

/**
 * The map's key: the roles on this ride now, in RIDE_ROLES order, each with how many. None shown, none listed.
 * The ride leader is counted under "Ride leader" only (its own row in RideGroup), never under its role too.
 */
export function roleKey(dots: readonly ShownDot[]): { role: RideRole; label: string; count: number }[] {
  const others = dots.filter((d) => !d.leader);
  return RIDE_ROLES.map((r) => ({ role: r.id, label: r.label, count: others.filter((d) => d.role === r.id).length })).filter((r) => r.count > 0);
}

/**
 * "23 riders on the route", "1 rider on the route", "No riders on the route yet": everyone on the ride, the leader
 * and this rider included where shown (Stephen 2026-10-27: "the number of riders ... include the leader").
 */
export function countText(n: number, onRoute = true): string {
  // A broadcast from Roam has no route: "No riders yet", "2 riders".
  if (n === 0) return onRoute ? t("No riders on the route yet") : t("No riders yet");
  if (onRoute) return n === 1 ? t("{n} rider on the route", { n }) : t("{n} riders on the route", { n });
  return n === 1 ? t("{n} rider", { n }) : t("{n} riders", { n });
}

/** Everyone on the ride: the dots shown, and this rider where the others see them too (the leader always). */
export function riderTotal(dots: readonly ShownDot[], meShown: boolean): number {
  return dots.length + (meShown ? 1 : 0);
}

const seenSaid = (name: string, dot: ShownDot): string => tEs("{name}, seen {ago}.", { name, ago: ageWords(dot.age_s) });

/**
 * Said on request, a line each: the count, the nearest rider ahead (else behind) with its age, then the nearest of each
 * other role on the ride by name: "Lead line, 1.2 mi (1.9 km) ahead. Sweep, 0.5 mi (0.8 km) behind."
 * The ride leader is said once, first, and left out of the nearest rider and the roles (review S4: a screen reader
 * said the one leader dot three times).
 */
export function ridersSaid(dots: readonly ShownDot[], myAlongM: number | null, around: { here: LonLat | null } | null = null, meShown = false): string[] {
  const count = `${countText(riderTotal(dots, meShown), around === null)}.`;
  if (!dots.length) return [count];
  // No route (a broadcast from Roam): the leader and the nearest rider, each from you in a straight line.
  if (around) {
    const from = (d: ShownDot) => awayWords(around.here, [d.lon, d.lat]);
    const leader = dots.find((d) => d.leader);
    const lead = leader ? seenSaid(dotName(leader.role, 0, null, true, from(leader)), leader) : "";
    const here = around.here;
    const others = dots.filter((d) => !d.leader);
    const nearest = here ? others.sort((a, b) => haversineM(here, [a.lon, a.lat]) - haversineM(here, [b.lon, b.lat]))[0] : undefined;
    const near = nearest ? tEs("Nearest rider {away}, seen {ago}.", { away: from(nearest) ?? "", ago: ageWords(nearest.age_s) }) : "";
    return [count, lead, near].filter(Boolean);
  }
  if (myAlongM === null) {
    const leader = dots.find((d) => d.leader);
    return leader ? [count, seenSaid(dotName(leader.role, leader.alongM, null, true), leader)] : [count];
  }
  const leader = dots.find((d) => d.leader);
  const lead = leader ? seenSaid(dotName(leader.role, leader.alongM, myAlongM, true), leader) : "";
  const others = dots.filter((d) => !d.leader);
  const ahead = others.filter((d) => d.alongM >= myAlongM).sort((a, b) => a.alongM - b.alongM)[0];
  const behind = others.filter((d) => d.alongM < myAlongM).sort((a, b) => b.alongM - a.alongM)[0];
  const nearest = ahead ?? behind;
  const nearVars = nearest && { distance: formatDistance(Math.abs(nearest.alongM - myAlongM)), ago: ageWords(nearest.age_s) };
  const near = !nearVars ? "" : ahead ? tEs("Nearest rider ahead, {distance}, seen {ago}.", nearVars) : tEs("Nearest rider behind, {distance}, seen {ago}.", nearVars);
  const roles = RIDE_ROLES.filter((r) => r.id !== DEFAULT_ROLE)
    .map((r) => others.filter((d) => d.role === r.id).sort((a, b) => Math.abs(a.alongM - myAlongM) - Math.abs(b.alongM - myAlongM))[0])
    .filter((d): d is ShownDot => d !== undefined)
    .map((d) => `${dotName(d.role, d.alongM, myAlongM)}.`);
  return [count, lead, near, ...roles].filter(Boolean);
}

// ---- following the leader -------------------------------------------------------------------------

/** The leader's path as this page saw it: kept in memory on this device only, never sent or stored. */
export const TRAIL_MAX_POINTS = 2000;
/** A reading within this of the last one adds nothing (the leader stood still: GPS wanders a few metres). */
export const TRAIL_STEP_M = 5;

/** The trail with the leader's new reading added, or the same trail where it has not moved. */
export function extendTrail(trail: readonly LonLat[], p: LonLat): readonly LonLat[] {
  const last = trail[trail.length - 1];
  if (last) {
    const kx = M_PER_DEG * Math.cos((p[1] * Math.PI) / 180);
    if (Math.hypot((p[0] - last[0]) * kx, (p[1] - last[1]) * M_PER_DEG) < TRAIL_STEP_M) return trail;
  }
  const next = [...trail, p];
  return next.length > TRAIL_MAX_POINTS ? next.slice(next.length - TRAIL_MAX_POINTS) : next;
}

export const FOLLOW_LEADER = t("Follow the leader");
export const FOLLOWING_SAID = t("Following the ride leader on the map.");
export const NOT_FOLLOWING_SAID = t("Stopped following the ride leader. Turn on Follow the leader to follow again.");
export const LEADING_SAID = t("You lead this ride. People who open your link can follow your dot while the app is open.");

// ---- sharing your own dot --------------------------------------------------------------------------

export interface ShareState {
  /** The rider's answer is yes and they have not turned it off. */
  on: boolean;
  since: number;
  /** When the rider was last within a quarter mile of the route (null: not yet). */
  lastNearAt: number | null;
  /** When sharing started this visit, for the 10-minute off-route stop before a first near fix. */
  startedAt: number;
}

export type ShareStop = "off" | "left-route" | "ride-over" | null;

/**
 * The position a shared dot is sent from: while riding, the ride's own (Ride mode's one watch, the phone app's GPS in
 * the app), else this page's own watch. A second watch beside the ride's went silent or was refused inside the Android
 * app, so no dot went out (2026-10-31).
 */
export function sharedFix(riding: boolean, ridePosition: LonLat | null, ownWatch: LonLat | null): LonLat | null {
  return riding ? ridePosition : ownWatch;
}

/** Why sharing has stopped, or null while it goes on (the app being closed or hidden stops it outright). */
export function shareStop(state: ShareState, now: number): ShareStop {
  if (!state.on) return "off";
  if (now - state.since >= RIDE_LIFE_MS) return "ride-over";
  if (now - (state.lastNearAt ?? state.startedAt) >= OFF_ROUTE_STOP_MS) return "left-route";
  return null;
}

/**
 * A dot stays shown at a meetup and through regroup stops (Stephen 2026-10-29: groups meet at shared spots such as
 * Dupont Circle, "you'd want to see all the dots to make sure sharing is working", and "an hour of dwell time is
 * fine"), so nothing is held back at a ride's start or end. It is held back only once it has stayed within DWELL_M of
 * one spot for over DWELL_PAUSE_MS, or while it is within HOME_PAUSE_M of the rider's saved Home; it is sent again as
 * soon as it moves on.
 */
export const DWELL_PAUSE_MS = 3600_000;
export const DWELL_M = 100;
export const HOME_PAUSE_M = 150;

/** Where a rider has stayed, and since when. */
export interface Dwell {
  at: LonLat;
  since: number;
}

function metresApart(a: LonLat, b: LonLat): number {
  const kx = M_PER_DEG * Math.cos((((a[1] + b[1]) / 2) * Math.PI) / 180);
  return Math.hypot((a[0] - b[0]) * kx, (a[1] - b[1]) * M_PER_DEG);
}

/** The stay after this fix: the same one while within DWELL_M of where it began, else a new one from here. */
export function nextDwell(before: Dwell | null, fix: LonLat, now: number): Dwell {
  return before && metresApart(before.at, fix) <= DWELL_M ? before : { at: fix, since: now };
}

/** Whether the dot is held back: stayed in one spot for over an hour, or at the saved Home. */
export function dotHeldBack(dwell: Dwell | null, fix: LonLat, now: number, home: LonLat | null): boolean {
  if (home && metresApart(home, fix) <= HOME_PAUSE_M) return true;
  return dwell !== null && now - dwell.since > DWELL_PAUSE_MS;
}

// ---- answers given in this tab ------------------------------------------------------------------------

/**
 * The rides answered Yes in this tab (sessionStorage). A Yes kept from another tab, or from before the browser was
 * closed, is only a starting point for the question: opening the link again asks again before any dot is sent, so a
 * link opened later never turns sharing back on by itself.
 */
export const ANSWERED_HERE_KEY = "routemaker.ride-share-here";

function session(): Store | null {
  try {
    return typeof sessionStorage === "undefined" ? null : sessionStorage;
  } catch {
    return null;
  }
}

function answeredList(store: Store | null): string[] {
  try {
    const raw = JSON.parse(store?.getItem(ANSWERED_HERE_KEY) ?? "[]") as unknown;
    return Array.isArray(raw) ? raw.filter((r): r is string => typeof r === "string") : [];
  } catch {
    return [];
  }
}

export function answeredHere(ride: string, store: Store | null = session()): boolean {
  return answeredList(store).includes(ride);
}

/** Forget every ride answered in this tab: a ride ended, so the next one asks again. */
export function forgetAnsweredHere(store: Store | null = session()): void {
  try {
    store?.setItem(ANSWERED_HERE_KEY, "[]");
  } catch {
    // Nothing kept to forget.
  }
}

/** Mark (or, with false, unmark) a ride as answered Yes in this tab. */
export function markAnsweredHere(ride: string, yes: boolean, store: Store | null = session()): void {
  const list = answeredList(store).filter((r) => r !== ride);
  if (yes) list.push(ride);
  try {
    store?.setItem(ANSWERED_HERE_KEY, JSON.stringify(list.slice(-20)));
  } catch {
    // Not kept: asked again on the next opening.
  }
}

export const SHARE_STOPPED_SAID: Record<Exclude<ShareStop, null>, string> = {
  off: t("You are no longer shown as a dot."),
  "left-route": t("You have been off the route for 10 minutes, so you are no longer shown as a dot."),
  "ride-over": t("This ride started 12 hours ago, so you are no longer shown as a dot."),
};

// ---- alerts ----------------------------------------------------------------------------------------

export interface AlertKind {
  id: string;
  label: string;
  confirm?: boolean;
  call911?: boolean;
}

/** The plan's lists (the server's core.ride_presence.ALERT_KINDS, the same ids). */
export const ALERT_KINDS: Record<RideLinkType, readonly AlertKind[]> = {
  "mass-ride": [
    { id: "spread", label: t("Extensive rider spread") },
    { id: "emergency_vehicle", label: t("Emergency vehicle coming through") },
    { id: "aggressive", label: t("Aggressive person") },
    { id: "medical", label: t("Medical emergency or crash"), confirm: true, call911: true },
    { id: "reroute", label: t("Rerouting, road closed") },
    // Stephen 2026-10-22: "Followers and leaders can text between each other as well with common issues, lost, mechanical, etc".
    { id: "lost", label: t("Lost, separated from the ride") },
    { id: "other", label: t("Other") },
  ],
  "group-ride": [
    { id: "off_back", label: t("Rider off the back") },
    { id: "crash", label: t("Crash"), confirm: true, call911: true },
    { id: "mechanical", label: t("Mechanical or flat, stopping") },
    { id: "wrong_turn", label: t("Wrong turn") },
    { id: "lost", label: t("Lost, separated from the group") },
    { id: "wait", label: t("Wait up, regroup") },
    { id: "other", label: t("Other") },
  ],
};

/**
 * Roam's broadcast (a Group Ride on the server, review N3): no route, so no Wrong turn or Rider off the back; the
 * Group Ride's own ids, so the server takes them.
 */
export const ROAM_ALERT_KINDS: readonly AlertKind[] = ["lost", "wait", "mechanical", "crash", "other"].map(
  (id) => ALERT_KINDS["group-ride"].find((k) => k.id === id) as AlertKind,
);

/** Stephen 2026-10-27: "make the alert (call it send alert) a larger button". */
export const ALERT_LABEL = t("Send alert");
/**
 * The alert panel's line, seen and heard alike (the Alert button's description too): an alert needs its spot, so it
 * always carries it, sealed, to everyone on the ride, even from a rider not shown as a dot (2026-10-29).
 */
export const ALERT_SPOT_NOTE = t("Sends your spot to everyone on this ride.");
export const CONFIRM_QUESTION = t("Send to everyone on this ride?");
export const OTHER_MAX = 80;
export const ALERT_EVERY_MS = 60_000;
export const ALERTS_PER_RIDE = 10;
export const CALL_911 = t("Call 911");
export const CALL_911_HREF = "tel:911";

/** Whether this device may send another alert now; else the sentence why not. */
export function alertRefusal(sentAt: readonly number[], now: number): string | null {
  if (sentAt.length >= ALERTS_PER_RIDE) return t("Not sent. The limit is {count} alerts a ride.", { count: ALERTS_PER_RIDE });
  const last = sentAt[sentAt.length - 1];
  if (last !== undefined && now - last < ALERT_EVERY_MS) {
    const wait = Math.ceil((ALERT_EVERY_MS - (now - last)) / 1000);
    return t("Not sent. Try again in {wait} s.", { wait });
  }
  return null;
}

export interface RideAlert {
  id: string;
  kind: string;
  label: string;
  text: string;
  lon: number;
  lat: number;
  age_s: number;
  count: number;
  /** Every report merged into it (lib/rideSeal.ts mergeAlerts). */
  ids: string[];
  mine: boolean;
  call_911: boolean;
}

/** The banner's words: "Rider off the back, 0.3 mi (0.5 km) behind you, just now. 2 riders reported." */
export function alertText(alert: RideAlert, line: readonly LonLat[], myAlongM: number | null, sinceS = 0, here: LonLat | null = null): string {
  const what = alert.kind === "other" && alert.text ? `${alert.label}: ${alert.text}` : alert.label;
  // No route (a broadcast from Roam): from you in a straight line, or no place words without your position.
  const where = line.length === 0 ? awayWords(here, [alert.lon, alert.lat]) : relativeWords(project(line, [alert.lon, alert.lat]).alongM, myAlongM);
  const reported = alert.count > 1 ? ` ${tEs("{n} riders reported.", { n: alert.count })}` : "";
  return `${what}${where ? `, ${where}` : ""}, ${ageWords(alert.age_s + sinceS)}.${reported}`;
}

/** Alerts with a report not seen before (the first of a merged two running out leaves nothing new): announced at once (assertive; they are essentials, said even at Brief) and vibrated. */
export function newAlerts(previous: readonly RideAlert[], next: readonly RideAlert[]): RideAlert[] {
  const seen = new Set(previous.flatMap((p) => p.ids));
  return next.filter((a) => !a.mine && a.ids.some((id) => !seen.has(id)));
}

// ---- the API ---------------------------------------------------------------------------------------

type Fetch = typeof fetch;

/** A broadcast leader's route and ridden path, as its phone last sent them (core.ride_presence.post_path). */
export interface LeaderPath {
  route: LonLat[];
  trail: LonLat[];
  age_s: number;
}

export interface RideRead {
  dots: Dot[];
  alerts: RideAlert[];
  /** With the link's leader key, while the leader's phone is sending it. */
  leaderPath?: LeaderPath;
  /** How often to read and to send the dot on this ride, as the server paced it (ms). */
  paceMs: number;
}

const isLine = (v: unknown): v is LonLat[] =>
  Array.isArray(v) && v.every((p) => Array.isArray(p) && p.length === 2 && p.every((n) => typeof n === "number" && Number.isFinite(n)));

/** The ride's dots, alerts and leader's path, opened with its key; null without a key (nothing is asked for). */
export async function readRide(origin: string, ride: string, token: string, get: Fetch = fetch, leader: string | null = null, seal: RideSeal | null = null): Promise<RideRead | null> {
  if (!seal) return null;
  try {
    const headers: Record<string, string> = { Accept: "application/json", "X-Ride-Token": token };
    if (leader) headers["X-Ride-Leader"] = leader;
    const response = await get(`${origin}/api/rides/${ride}`, { headers });
    if (!response.ok) return null;
    return await openRead(seal, (await response.json()) as Record<string, unknown>);
  } catch {
    return null;
  }
}

const isSpot = (v: Record<string, unknown> | null): v is { lon: number; lat: number } & Record<string, unknown> =>
  v !== null && typeof v.lon === "number" && typeof v.lat === "number" && Number.isFinite(v.lon) && Number.isFinite(v.lat);
const asRecord = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : null);

/**
 * A sealed ride's answer (lib/rideSeal.ts): each dot, alert and the leader's path opened with the link's key; any that
 * does not open is left out, a plain one too (an older page's).
 */
async function openRead(seal: RideSeal, body: Record<string, unknown>): Promise<RideRead> {
  const dots: Dot[] = [];
  for (const raw of Array.isArray(body.dots) ? body.dots : []) {
    const d = asRecord(raw);
    const v = asRecord(await openValue(seal, "dot", d?.sealed));
    if (!d || !isSpot(v)) continue;
    const dot: Dot = { lon: v.lon, lat: v.lat, age_s: Number(d.age_s) || 0, role: roleOf(v.role) };
    if (d.leader === true) dot.leader = true;
    dots.push(dot);
  }
  const opened: OpenedAlert[] = [];
  for (const raw of Array.isArray(body.alerts) ? body.alerts : []) {
    const a = asRecord(raw);
    const v = asRecord(await openValue(seal, "alert", a?.sealed));
    // Only the kinds the ride types send (the server checked plain ones; a sealed one it cannot).
    if (!a || typeof a.id !== "string" || !isSpot(v) || !ALERT_KIND_IDS.has(v.kind as string)) continue;
    opened.push({ id: a.id, kind: String(v.kind), text: typeof v.text === "string" ? v.text.slice(0, OTHER_MAX) : "", lon: v.lon, lat: v.lat, age_s: Number(a.age_s) || 0, mine: a.mine === true });
  }
  const out: RideRead = { dots, alerts: mergeAlerts(opened).map(asRideAlert), paceMs: paceMs(body.every_s) };
  const path = asRecord(body.leader_path);
  const p = asRecord(await openValue(seal, "path", path?.sealed));
  if (path && p && isLine(p.route) && isLine(p.trail)) out.leaderPath = { route: p.route, trail: p.trail, age_s: Number(path.age_s) || 0 };
  return out;
}

/** An opened alert as the banner takes it: its label and Call 911 from the ride types' lists, as the server answered them. */
function asRideAlert(a: MergedAlert): RideAlert {
  const kind = Object.values(ALERT_KINDS).flat().find((k) => k.id === a.kind);
  return { ...a, label: kind?.label ?? "", call_911: kind?.call911 === true };
}
const ALERT_KIND_IDS = new Set(Object.values(ALERT_KINDS).flat().map((k) => k.id));

async function post(origin: string, path: string, body: unknown, send: Fetch): Promise<{ ok: boolean; body: Record<string, unknown> }> {
  try {
    const response = await send(`${origin}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(body),
    });
    const answer = (await response.json().catch(() => ({}))) as Record<string, unknown>;
    return { ok: response.ok, body: answer };
  } catch {
    return { ok: false, body: {} };
  }
}

/** The rider's dot, sealed with the ride's key; nothing is sent without one, or for a spot outside the map's area. */
export async function sendPosition(origin: string, ride: string, token: string, p: LonLat, role: RideRole = DEFAULT_ROLE, send: Fetch = fetch, seal: RideSeal | null = null): Promise<boolean> {
  const spot = sendable(p);
  if (!seal || !spot) return false;
  const sealed = await sealValue(seal, "dot", { lon: spot[0], lat: spot[1], role });
  return (await post(origin, `/api/rides/${ride}/here`, { token, sealed }, send)).ok;
}

/** A post answered with the ride's read, or not taken (`ok` false; `read` null then, or when its answer had none). */
export interface PostedRead {
  ok: boolean;
  read: RideRead | null;
}

/**
 * The rider's dot, as sendPosition sends it, answered with the ride's read (core.ride_presence.post_position's
 * `answer_read`): one request a pace for a sharing phone rather than a post and a read apart (the owner, 2026-11-01:
 * battery audit). `leader` is the broadcast link's key, as readRide sends it. A server that answers only {"ok": true}
 * gives no read, and the page reads apart.
 */
export async function sendPositionRead(origin: string, ride: string, token: string, p: LonLat, role: RideRole = DEFAULT_ROLE, send: Fetch = fetch, seal: RideSeal | null = null, leader: string | null = null): Promise<PostedRead> {
  const spot = sendable(p);
  if (!seal || !spot) return { ok: false, read: null };
  const sealed = await sealValue(seal, "dot", { lon: spot[0], lat: spot[1], role });
  const body: Record<string, unknown> = { token, sealed, read: true };
  if (leader) body.leader = leader;
  const answer = await post(origin, `/api/rides/${ride}/here`, body, send);
  if (!answer.ok) return { ok: false, read: null };
  if (!("every_s" in answer.body) || !Array.isArray(answer.body.dots)) return { ok: true, read: null };
  try {
    return { ok: true, read: await openRead(seal, answer.body) };
  } catch {
    return { ok: true, read: null };
  }
}

/**
 * The leader's route and ridden path (Stephen 2026-10-22: "Rebroadcast the route every 2 min or when it changes, not
 * keeping it on the server"): sent about every PATH_EVERY_MS and whenever the route changes; the server keeps each 2
 * minutes in memory, so the next must come before then.
 */
export const PATH_EVERY_MS = 100_000;
/** The soonest the server takes another (core.ride_presence.MIN_PATH_INTERVAL_S). */
export const PATH_MIN_GAP_MS = 25_000;
/** The most points the server takes in each line (core.ride_presence.PATH_MAX_POINTS). */
export const PATH_MAX_POINTS = 600;

/** A line of at most `max` points, its ends kept, the rest evenly picked; rounded to 5 decimals (about 1 m). */
export function thinLine(line: readonly LonLat[], max = PATH_MAX_POINTS): LonLat[] {
  const r = (p: LonLat): LonLat => [Math.round(p[0] * 1e5) / 1e5, Math.round(p[1] * 1e5) / 1e5];
  if (line.length <= max) return line.map(r);
  const out: LonLat[] = [];
  const step = (line.length - 1) / (max - 1);
  for (let i = 0; i < max; i += 1) out.push(r(line[Math.round(i * step)]));
  return out;
}

/** When the leader sends its path: the route changed, or the last went PATH_EVERY_MS ago (never sooner than the server takes). */
export function pathDue(lastAt: number, lastRouteKey: string, routeKey: string, now: number): boolean {
  if (now - lastAt < PATH_MIN_GAP_MS) return false;
  return routeKey !== lastRouteKey || now - lastAt >= PATH_EVERY_MS;
}

/** A route's identity for "it changed": its length and ends. */
export function routeKeyOf(line: readonly LonLat[]): string {
  if (!line.length) return "";
  const end = line[line.length - 1];
  return `${line.length}|${line[0].join(",")}|${end.join(",")}`;
}

/** The leader's route this far off the follower's own line anywhere: another route. Our default, unmeasured. */
const LEADER_OFF_M = 50;

/** Whether the leader's route, as sent, leaves the line a follower rides. */
export function leavesLine(route: readonly LonLat[], line: readonly LonLat[]): boolean {
  return line.length > 1 && route.some((p) => project(line, p).offM > LEADER_OFF_M);
}

/** The ridden path's first stretch left out (the ride often starts at home): this far from its first point. */
export const PRIVATE_START_M = 200;

/** The ridden path from where it first goes PRIVATE_START_M from its start; nothing while it has not. */
export function withoutStart(trail: readonly LonLat[]): readonly LonLat[] {
  const first = trail[0];
  if (!first) return trail;
  const kx = M_PER_DEG * Math.cos((first[1] * Math.PI) / 180);
  const away = trail.findIndex((p) => Math.hypot((p[0] - first[0]) * kx, (p[1] - first[1]) * M_PER_DEG) >= PRIVATE_START_M);
  return away < 0 ? [] : trail.slice(away);
}

/** The leader's route and ridden path, sealed with the ride's key; nothing is sent without one. */
export async function sendPath(origin: string, ride: string, token: string, route: readonly LonLat[], trail: readonly LonLat[], send: Fetch = fetch, seal: RideSeal | null = null): Promise<boolean> {
  if (!seal) return false;
  const sealed = await sealValue(seal, "path", { route: sendableLine(thinLine(route)), trail: sendableLine(thinLine(withoutStart(trail))) });
  return (await post(origin, `/api/rides/${ride}/path`, { token, sealed }, send)).ok;
}

export async function leaveRide(origin: string, ride: string, token: string, send: Fetch = fetch): Promise<boolean> {
  return (await post(origin, `/api/rides/${ride}/leave`, { token }, send)).ok;
}

export type SendOutcome = { ok: true; alert: RideAlert } | { ok: false; message: string };

/**
 * Other's words as sealed: at most OTHER_MAX characters, a control character as a space and half an emoji (cut at the
 * limit) as a replacement character, so no character takes JSON more than 3 bytes and the alert stays in its padding.
 */
export function otherWords(text: string): string {
  return text
    .trim()
    .slice(0, OTHER_MAX)
    .replace(/[\u0000-\u001f\u007f]/g, " ")
    .replace(/[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/g, "�");
}

/** An alert, sealed with the ride's key; nothing is sent without one. */
export async function sendAlert(origin: string, ride: string, token: string, type: RideLinkType, kind: string, text: string, p: LonLat, send: Fetch = fetch, seal: RideSeal | null = null): Promise<SendOutcome> {
  const words = kind === "other" ? otherWords(text) : "";
  // The checks the server made on a plain alert, made here (it sees none of it). Nothing is sent without the key.
  const spot = sendable(p);
  const known = ALERT_KINDS[type].some((k) => k.id === kind) && (kind !== "other" || words !== "");
  if (!seal || !spot || !known) return { ok: false, message: t("Alert not sent. Try again.") };
  const sealed = await sealValue(seal, "alert", { kind, text: words, lon: spot[0], lat: spot[1] });
  const answer = await post(origin, `/api/rides/${ride}/alerts`, { token, sealed }, send);
  if (answer.ok && typeof answer.body.id === "string") {
    const alert = asRideAlert({ id: answer.body.id, kind, text: words, lon: spot[0], lat: spot[1], age_s: 0, mine: true, count: 1, ids: [answer.body.id] });
    return { ok: true, alert };
  }
  return { ok: false, message: typeof answer.body.error === "string" ? serverSaid(answer.body.error) : t("Alert not sent. Try again.") };
}

export async function clearAlert(origin: string, ride: string, token: string, id: string, send: Fetch = fetch): Promise<boolean> {
  return (await post(origin, `/api/rides/${ride}/alerts/${encodeURIComponent(id)}/clear`, { token }, send)).ok;
}
