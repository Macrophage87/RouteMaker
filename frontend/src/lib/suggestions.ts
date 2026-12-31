/**
 * Rider suggestions (OWNER-DECISIONS 441h, 460.4, 460.5; core/suggestions.py) and the admin's review.
 *
 * A rider the settings allow (`Me.can_suggest`) suggests a level for the road piece in the road panel;
 * nothing changes on the map until an instance admin reviews it. The admin's three actions (the owner,
 * 2026-10-10): approve now (live at once, as the editor's change), delete, or send to Discord: a
 * ready-to-paste plain-English poll with a Copy button that says "Copied" (the copy is the action that
 * is always there; "I like the fallback because I can also poll one of several bike groups I'm a part
 * of"), and the suggestion is marked as sent so it can be approved or deleted later.
 */
import { stepLabel } from "./stressEditor.ts";

export { STEP_WORDS } from "./stepWords.ts";
import { STEP_WORDS, ratingWords } from "./stepWords.ts";
import { tEs } from "./i18n.ts";

export const SUGGEST_TEXT = tEs("Suggest a change");
export const SUGGEST_HEADING = tEs("Suggest a traffic stress level");
export const SUGGEST_LEVEL_LABEL = tEs("The level you suggest");
export const SUGGEST_REASON_LABEL = tEs("Why (required)");
export const SUGGEST_REASON_MAX = 500;
export const SUGGEST_PRIVACY: readonly string[] = [
  tEs("An admin reviews it before anything changes."),
  tEs("A public poll may show the road's location and your reason."),
  tEs("Never shared: your name or the spot you clicked."),
];
export const SUGGEST_SEND = tEs("Send suggestion");
export const REVIEW_HEADING = "Rider suggestions";
export const COPY_POST = "Copy post";
export const COPIED = "Copied";
export const COPY_FAILED = "Could not copy. Select the post and copy it.";

/** A step and its words, as the slider reads it: "2.5, Fine for most confident adults". */
export function suggestValueText(step: number): string {
  const words = STEP_WORDS[stepLabel(step)];
  return words ? `${stepLabel(step)}, ${ratingWords(words)}` : stepLabel(step);
}

export interface SuggestRequest {
  osm_way_id: number;
  lat: number;
  lon: number;
  step: number;
  reason: string;
}

export type SuggestOutcome =
  | { kind: "sent"; message: string }
  | { kind: "refused"; status: number; message: string; field: string | null };

export interface SuggestionItem {
  id: number;
  osm_way_id: number;
  road: string;
  lat: number;
  lon: number;
  current_step: number;
  current_words: string;
  step: number;
  words: string;
  reason: string;
  /** Sent from the short form by someone not signed in (v0.7.0); absent from an older server. */
  signed_out?: boolean;
  /** The one-tap reasons' keys. */
  reasons?: string[];
  /** Open sends for the road that agree with it, itself included. */
  agree?: number;
  /** Second reviewers' marks (v0.7.0); absent from an older server. */
  reviews?: ReviewTallies;
  status: "pending" | "sent_to_discord";
  created_at: string;
  sent_at: string | null;
}

/** Second reviewers' agree and disagree on a waiting suggestion (v0.7.0; core/suggestions.py review). */
export type Verdict = "agree" | "disagree";

export interface ReviewTallies {
  agree: number;
  disagree: number;
  /** The viewing reviewer's own mark, if any. */
  mine: Verdict | null;
  /** The one-line reasons given, oldest first, unnamed. */
  notes: { agree: boolean; reason: string }[];
}

export const VERDICT_REASON_LABEL = "Your reason (optional, one line)";
export const VERDICT_REASON_MAX = 200;

/** The tallies in words for the item's further line: "Reviewers: 2 agree, 1 disagrees (disagree: The lane ends at Elm.)"; "" with none. */
export function talliesLine(reviews: ReviewTallies | undefined): string {
  if (!reviews || reviews.agree + reviews.disagree === 0) return "";
  const agree = `${reviews.agree} ${reviews.agree === 1 ? "agrees" : "agree"}`;
  const disagree = `${reviews.disagree} ${reviews.disagree === 1 ? "disagrees" : "disagree"}`;
  const notes = reviews.notes.map((n) => `${n.agree ? "agree" : "disagree"}: ${n.reason}`);
  return `Reviewers: ${agree}, ${disagree}` + (notes.length ? ` (${notes.join("; ")})` : "");
}

/** POST /api/stress-suggestions/{id}/review (reviewer): advice only; Approve now still decides. */
export async function sendVerdict(
  origin: string,
  id: number,
  verdict: Verdict,
  reason: string,
  csrf: string | null,
  run: Fetch = fetch,
): Promise<{ ok: true; body: { message: string; reviews: ReviewTallies } } | { ok: false; message: string }> {
  const r = await call<{ message: string; reviews: ReviewTallies }>(
    `${origin}/api/stress-suggestions/${id}/review`,
    { method: "POST", body: JSON.stringify({ verdict, reason: reason.trim() }) },
    csrf,
    run,
  );
  return r.ok ? r : { ok: false, message: r.message };
}

/** A rider's own latest suggestion for a road (GET /api/stress-suggestions/mine). */
export interface MySuggestion {
  id: number;
  osm_way_id: number;
  step: number;
  words: string;
  status: "pending" | "sent_to_discord" | "approved" | "deleted";
  status_words: string;
  created_at: string;
  decided_at: string | null;
}

/** The rider's latest suggestion for the road, or null (none, signed out, or not answered). */
export async function fetchMySuggestion(origin: string, wayId: number, signal?: AbortSignal, run: Fetch = fetch): Promise<MySuggestion | null> {
  const r = await call<{ suggestion: MySuggestion | null }>(`${origin}/api/stress-suggestions/mine?way=${wayId}`, { method: "GET", signal }, null, run);
  return r.ok && r.body.suggestion && typeof r.body.suggestion.status_words === "string" ? r.body.suggestion : null;
}

/** The road panel's line after "Your suggestion:": "LTS 2 (Fine for adults). Waiting for review." */
export function mySuggestionText(mine: MySuggestion): string {
  const level = mine.step >= 5 ? "Avoid" : `LTS ${stepLabel(mine.step)} (${ratingWords(mine.words)})`;
  return `${level}. ${tEs(mine.status_words)}`;
}

export interface DiscordPost {
  id: number;
  status: string;
  post: string;
  characters: number;
  options: { letter: string; label: string; tier: number | null }[];
}

type Fetch = typeof fetch;

/** The form's own check before sending: the field and its sentence, or null. */
export function suggestProblem(reason: string): { field: "reason"; message: string } | null {
  const text = reason.trim();
  if (!text) return { field: "reason", message: tEs("Say why, in a sentence or two.") };
  if (text.length > SUGGEST_REASON_MAX) {
    return { field: "reason", message: tEs("The reason is at most {max} characters.", { max: SUGGEST_REASON_MAX }) };
  }
  return null;
}

/** The server's fixed sentences, which it words in English (core/suggestions.py and its two sisters); any other as it came. */
export function serverSaid(message: string): string {
  const named = /^Thanks\. Your suggestion for (.+) was sent to the map's admins\. Nothing changes on the map until one of them reviews it\.$/.exec(message);
  return named
    ? tEs("Thanks. Your suggestion for {junction} was sent to the map's admins. Nothing changes on the map until one of them reviews it.", { junction: named[1] })
    : tEs(message);
}

function refused(status: number, message: string | null): string {
  if (message && [400, 403, 404, 409].includes(status)) return serverSaid(message);
  if (status === 401) return tEs("You are signed out. Sign in again.");
  if (status === 429) return tEs("Too many in the last hour. Wait a while and try again.");
  return tEs("Nothing was sent. Try again shortly.");
}

export async function call<T>(
  url: string,
  init: RequestInit,
  csrf: string | null,
  run: Fetch,
): Promise<{ ok: true; body: T } | { ok: false; status: number; message: string; field: string | null }> {
  try {
    const response = await run(url, {
      ...init,
      cache: "no-store",
      headers: {
        Accept: "application/json",
        ...(init.method === "POST" ? { "Content-Type": "application/json" } : {}),
        ...(csrf ? { "X-CSRFToken": csrf } : {}),
      },
    });
    if (response.ok) return { ok: true, body: (await response.json()) as T };
    let message: string | null = null;
    let field: string | null = null;
    try {
      const body = (await response.json()) as { error?: unknown; field?: unknown };
      message = typeof body.error === "string" ? body.error : null;
      field = typeof body.field === "string" ? body.field : null;
    } catch {
      // No JSON: the status says it.
    }
    return { ok: false, status: response.status, message: refused(response.status, message), field };
  } catch {
    return { ok: false, status: 0, message: refused(0, null), field: null };
  }
}

/** POST /api/stress-suggestions. */
export async function sendSuggestion(origin: string, request: SuggestRequest, csrf: string | null, run: Fetch = fetch): Promise<SuggestOutcome> {
  const r = await call<{ message: string }>(`${origin}/api/stress-suggestions`, { method: "POST", body: JSON.stringify(request) }, csrf, run);
  return r.ok ? { kind: "sent", message: serverSaid(r.body.message) } : { kind: "refused", status: r.status, message: r.message, field: r.field };
}

/** GET /api/stress-suggestions/open (instance admin). */
export async function fetchSuggestions(origin: string, run: Fetch = fetch): Promise<SuggestionItem[] | string> {
  const r = await call<{ suggestions: SuggestionItem[] }>(`${origin}/api/stress-suggestions/open`, { method: "GET" }, null, run);
  return r.ok ? r.body.suggestions : r.message;
}

export type ReviewAction = "approve" | "delete" | "discord";

/** POST /api/stress-suggestions/{id}/{action} (instance admin). */
export async function reviewSuggestion<T = { message: string; status: string; generation?: number | null }>(
  origin: string,
  id: number,
  action: ReviewAction,
  csrf: string | null,
  run: Fetch = fetch,
): Promise<{ ok: true; body: T } | { ok: false; message: string }> {
  const r = await call<T>(`${origin}/api/stress-suggestions/${id}/${action}`, { method: "POST", body: "{}" }, csrf, run);
  return r.ok ? r : { ok: false, message: r.message };
}

/** A suggestion in one line for its heading: "Oak Street: from For experienced cyclists to Fine for adults". */
export function suggestionLine(item: SuggestionItem): string {
  return `${item.road}: from ${levelName(item.current_step, item.current_words)} to ${levelName(item.step, item.words)}`;
}

function levelName(step: number, words: string): string {
  return step === 5 ? "Avoid" : `LTS ${stepLabel(step)} (${words})`;
}

// --- The short form, for anyone the full form is not open to (v0.7.0; core/signed_out_suggestions.py) ---

/** The short form's reason list, as the server gives it with the ticket: [key, words]. */
export type QuickReason = [string, string];

export const QUICK_REASONS_LABEL = tEs("Why");
/** The one-tap reason that reports the road closed (core/signed_out_suggestions.py, CLOSED). */
export const QUICK_CLOSED = "closed";
export const QUICK_OTHER_LABEL = tEs("What else (up to 200 characters)");
export const QUICK_OTHER_MAX = 200;
export const QUICK_NOTE = tEs("Reviewed before anything changes. No account or address is kept.");

/**
 * A step as the short form's slider says it (the owner, 2026-10-13: a half step reads "Between 2 and 3:
 * ..."): "2: Fine for adults", "Between 2 and 3: Fine for most confident adults", "Avoid".
 */
export function quickValueText(step: number): string {
  if (step >= 5) return "Avoid";
  const words = ratingWords(STEP_WORDS[stepLabel(step)] ?? "");
  if (Number.isInteger(step)) return `${step}: ${words}`;
  const low = Math.floor(step);
  return tEs("Between {low} and {high}: {words}", { low, high: step >= 4.5 ? "Avoid" : low + 1, words });
}

/** The short form's own check before sending: the field and its sentence, or null. */
export function quickProblem(
  step: number,
  current: number,
  reasons: readonly string[],
  other: string,
): { field: "step" | "reasons" | "other"; message: string } | null {
  // "Closed" (v0.7.0 closures) is a closure report: the level may stay as it is.
  if (step === current && !reasons.includes(QUICK_CLOSED)) return { field: "step", message: tEs("Move the slider to your level.") };
  if (reasons.length === 0) return { field: "reasons", message: tEs("Pick at least one reason.") };
  if (reasons.includes("other") && !other.trim()) return { field: "other", message: tEs("Say what else, in a few words.") };
  if (other.trim().length > QUICK_OTHER_MAX) return { field: "other", message: tEs("Other is at most {n} characters.", { n: QUICK_OTHER_MAX }) };
  return null;
}

export interface QuickTicket {
  ticket: string;
  reasons: QuickReason[];
}

/** GET /api/stress-suggestions/ticket: asked when the short form opens on a road (it also sets the CSRF cookie). */
export async function fetchQuickTicket(origin: string, wayId: number, run: Fetch = fetch): Promise<QuickTicket | null> {
  const r = await call<QuickTicket>(`${origin}/api/stress-suggestions/ticket?way=${wayId}`, { method: "GET" }, null, run);
  if (!r.ok || typeof r.body.ticket !== "string" || !Array.isArray(r.body.reasons)) return null;
  return r.body;
}

export interface QuickRequest {
  /**
   * Sent from the ride summary (lib/rideFeedback.ts): the server keeps the day only, never the time, and keeps the
   * road out of the per-device count (core/signed_out_suggestions.py, from_ride).
   */
  from_ride?: boolean;
  osm_way_id: number;
  lat: number;
  lon: number;
  step: number;
  reasons: string[];
  other: string;
  ticket: string;
  /** The honeypot: always empty from a person. */
  website: string;
}

/** POST /api/stress-suggestions/signed-out. */
export async function sendQuick(origin: string, request: QuickRequest, csrf: string | null, run: Fetch = fetch): Promise<SuggestOutcome> {
  const r = await call<{ message: string }>(`${origin}/api/stress-suggestions/signed-out`, { method: "POST", body: JSON.stringify(request) }, csrf, run);
  if (r.ok) return { kind: "sent", message: serverSaid(r.body.message) };
  const message = r.status === 429 ? tEs("That's 10 suggestions today. Thank you; try again tomorrow.") : r.message;
  return { kind: "refused", status: r.status, message, field: r.field };
}

/** The map link the admin's Show on map uses: the app's own `#at=lon,lat` (lib/planHash.ts). */
export function mapLink(origin: string, item: Pick<SuggestionItem, "lat" | "lon">): string {
  return `${origin}/#at=${item.lon.toFixed(5)},${item.lat.toFixed(5)}`;
}
