/**
 * How Ride mode says its cues (WEB-NAV-plan.md sections 3 and 5): the rider's choice of output and
 * level, kept on this device; the throttle that keeps it from chattering; the browser's voice (Web
 * Speech) and screen wake lock behind small environments, as geolocation.ts keeps the browser's
 * geolocation behind `GeoEnv`, so tests stub them and record the calls.
 *
 * A page cannot tell whether a screen reader is running, and saying a cue through both a live region
 * and the voice doubles it for a screen-reader user, so the rider chooses once (plan Q3): "my screen
 * reader", "RouteMaker's voice", both, or neither. Nothing here holds a position.
 */
import { browserStore, type KeyValueStore } from "./accessMode.ts";
import type { Verbosity } from "./navigate.ts";
import { englishOf, language, speechLang, t, voiceTags } from "./i18n.ts";
import { isIos } from "./installOffer.ts";
import { withoutMenuMarks } from "./menuNames.ts";
import { browserChime, chimed } from "./cueTone.ts";

// ---- The rider's choices, kept on this device -----------------------------------------------------

export type CueOutput = "screen-reader" | "voice" | "both" | "neither";

export const OUTPUT_LABELS: Record<CueOutput, string> = {
  "screen-reader": t("My screen reader"),
  // "App voice" (it was RouteMaker's voice): short enough for Settings' dropdown at 390 px.
  voice: t("App voice"),
  // Named in full (Stephen 2026-11-03: "Say cues with both isn't clear").
  both: t("Screen reader + voice"),
  neither: t("Neither (on screen only)"),
};

export interface RidePrefs {
  output: CueOutput;
  verbosity: Verbosity;
  /** Whether the rider has picked in Settings or the ride's settings (no Start ride asks any more: the owner, 2026-10-24). */
  chosen: boolean;
}

export const RIDE_PREFS_KEY = "routemaker.ride";

export const DEFAULT_PREFS: RidePrefs = { output: "voice", verbosity: "full", chosen: false };

const OUTPUTS = Object.keys(OUTPUT_LABELS) as CueOutput[];
const LEVELS: Verbosity[] = ["full", "stoker", "quiet"];

/** The kept choices, or the defaults where none (or something unreadable) is kept. */
export function readRidePrefs(store: KeyValueStore | null = browserStore()): RidePrefs {
  try {
    const raw = store?.getItem(RIDE_PREFS_KEY);
    if (!raw) return DEFAULT_PREFS;
    const parsed = JSON.parse(raw) as Partial<RidePrefs>;
    const output = OUTPUTS.includes(parsed.output as CueOutput) ? (parsed.output as CueOutput) : DEFAULT_PREFS.output;
    const verbosity = LEVELS.includes(parsed.verbosity as Verbosity) ? (parsed.verbosity as Verbosity) : DEFAULT_PREFS.verbosity;
    return { output, verbosity, chosen: parsed.chosen === true };
  } catch {
    return DEFAULT_PREFS;
  }
}

/** Keep the choices (only these three fields: never a position or a route). */
export function writeRidePrefs(prefs: RidePrefs, store: KeyValueStore | null = browserStore()): void {
  try {
    store?.setItem(RIDE_PREFS_KEY, JSON.stringify({ output: prefs.output, verbosity: prefs.verbosity, chosen: prefs.chosen }));
  } catch {
    // Blocked site data: the choice holds for this visit only.
  }
}

// ---- Track-up (v0.7.0, "Go riding fixes" item 1), kept on this device ---------------------------

/**
 * Whether the map turns with the rider's heading in a ride: track-up by default (the owner, 2026-10-15:
 * "Aim for track up rather than north up, but leave that an option"); the ride's compass button turns it off
 * (north up) and on again, and the choice is kept on this device.
 */
export const HEADING_UP_KEY = "routemaker.headingUp";
export const HEADING_UP_DEFAULT = true;

export function readHeadingUp(store: KeyValueStore | null = browserStore()): boolean {
  try {
    const raw = store?.getItem(HEADING_UP_KEY);
    return raw === "0" ? false : raw === "1" ? true : HEADING_UP_DEFAULT;
  } catch {
    return HEADING_UP_DEFAULT;
  }
}

export function writeHeadingUp(on: boolean, store: KeyValueStore | null = browserStore()): void {
  try {
    store?.setItem(HEADING_UP_KEY, on ? "1" : "0");
  } catch {
    // Blocked site data: the choice holds for this visit only.
  }
}

// ---- Ride text size (the owner, 2026-10-17: "the text size should be moved to the settings page"; 2026-10-20: a size
// "where the text takes up half the page with big text and big arrows", on its own ride button), kept on this device ----

/**
 * Normal (the compact card over the map) or Large (the card half the screen, the turn as big as fits, the map below; for
 * near sight and bright sun). Large replaced Big text, which hid the map: filling the card, its words were no bigger than
 * Large's on a phone (the owner, 2026-10-20: "if you can fit the largest text in the half mode, then you're not gaining much").
 */
export type RideTextSize = "normal" | "large";
/** Kept under Big text's old key, so a rider who had Big text on ("1") gets Large. */
export const BIG_TEXT_KEY = "routemaker.ride.bigText";
/** The Settings page's switch and the ride button's name, and what its (i) says. */
export const RIDE_TEXT_LABEL = t("Large text during a ride");
export const RIDE_TEXT_BUTTON = t("Large text");
export const RIDE_TEXT_HELP =
  t("Next turn on the top half of the screen, map below. For bright sun or near sight. Also the Large text button in a ride. Kept on this device.");

export function readRideText(store: KeyValueStore | null = browserStore()): RideTextSize {
  try {
    const kept = store?.getItem(BIG_TEXT_KEY);
    return kept === "1" || kept === "large" ? "large" : "normal";
  } catch {
    return "normal";
  }
}

export function writeRideText(size: RideTextSize, store: KeyValueStore | null = browserStore()): void {
  try {
    store?.setItem(BIG_TEXT_KEY, size === "large" ? "large" : "0");
  } catch {
    // Blocked site data: the choice holds for this visit only.
  }
}

// ---- Icons only on the ride's side buttons (Stephen 2026-10-29: "allow icon only bubbles in settings"), kept on this device ----

/**
 * Off by default: each side button keeps its word (the UI review, 2026-10-28: an unlabelled icon was tapped to see what
 * it did). On, the words are hidden for more map; each button's name is unchanged, so screen readers say it as before.
 */
export const RIDE_ICONS_KEY = "routemaker.ride.iconsOnly";
export const RIDE_ICONS_LABEL = t("Icons only on ride buttons");
export const RIDE_ICONS_HELP = t("Hides the words on the ride's side buttons, for more map. Screen readers still say them. Kept on this device.");

export function readRideIconsOnly(store: KeyValueStore | null = browserStore()): boolean {
  try {
    return store?.getItem(RIDE_ICONS_KEY) === "1";
  } catch {
    return false;
  }
}

export function writeRideIconsOnly(on: boolean, store: KeyValueStore | null = browserStore()): void {
  try {
    store?.setItem(RIDE_ICONS_KEY, on ? "1" : "0");
  } catch {
    // Blocked site data: the choice holds for this visit only.
  }
}

export function toScreenReader(output: CueOutput): boolean {
  return output === "screen-reader" || output === "both";
}

export function toVoice(output: CueOutput): boolean {
  return output === "voice" || output === "both";
}

// ---- Not too chatty (plan section 3) --------------------------------------------------------------

/** At most one non-urgent sentence every 8 s; a newer one replaces one waiting, never queued behind it. */
export const POLITE_GAP_MS = 8_000;

export interface Said {
  text: string;
  urgent: boolean;
  /** An urgent sentence that waits for the one being said instead of cutting it off (a jog's next turn). */
  after?: boolean;
  /** A turn or off-route cue: a tone before it is said, and at a turn's "now" a buzz for its side (lib/cueTone.ts). */
  mark?: CueMark;
  /** A polite sentence built afresh as the voice comes to it, behind the one being said; null: past, not said. */
  again?: () => string | null;
  /** A safety warning (navigate.ts isWarning): never held back by the throttle, nor dropped for another cue. */
  /** With `urgent`, a stop or the end reached: waits for the turn being said, and no later turn drops it. */
  keep?: boolean;
}

/**
 * What a cue gets besides its words (Stephen 2026-11-13, "All three, no new switches"): "turn" a tone before it, "left"
 * and "right" the tone and a buzz (a turn's "now"), "off" the off-route tone.
 */
export type CueMark = "turn" | "left" | "right" | "off";

/** The tone a mark gets before the voice. */
export function chimeOf(mark: CueMark | undefined): "turn" | "off" | undefined {
  if (!mark) return undefined;
  return mark === "off" ? "off" : "turn";
}

/**
 * The throttle between the engine's events and the outputs. An urgent sentence ("Left now", off
 * route, arrival) goes at once and drops a waiting polite one; a polite one goes if the last polite one
 * was at least POLITE_GAP_MS ago, else waits, replacing any already waiting, until the gap is over.
 */
export class Announcer {
  /** Told of a polite sentence dropped unsaid (replaced while it waited, or dropped by an urgent one): the cue log. */
  onDrop: ((text: string) => void) | null = null;
  private lastPolite: number | null = null;
  /** The last polite turn warning's time: a turn's next warning waits a gap after this one alone. */
  private lastTurn: number | null = null;
  /** When the waiting sentence's timer is due. */
  private dueAt = 0;
  private waiting: Said | null = null;
  /** The waiting sentence built afresh as it is said (say's `again`). */
  private again: (() => string | null) | null = null;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private readonly deliver: (said: Said) => void;
  private readonly now: () => number;
  private readonly schedule: (fn: () => void, ms: number) => ReturnType<typeof setTimeout>;
  private readonly unschedule: (timer: ReturnType<typeof setTimeout>) => void;

  constructor(
    deliver: (said: Said) => void,
    now: () => number = () => Date.now(),
    schedule: (fn: () => void, ms: number) => ReturnType<typeof setTimeout> = (fn, ms) => setTimeout(fn, ms),
    unschedule: (timer: ReturnType<typeof setTimeout>) => void = (timer) => clearTimeout(timer),
  ) {
    this.deliver = deliver;
    this.now = now;
    this.schedule = schedule;
    this.unschedule = unschedule;
  }

  /**
   * `again`, where given, builds a polite sentence afresh when one held back is said at last (review RIDE-4: a
   * distance as it is then, not as it was up to POLITE_GAP_MS before); null from it drops the sentence.
   */
  say(text: string, urgent: boolean, after = false, again?: () => string | null, mark?: CueMark, keep = false): void {
    if (!text) return;
    const marked = { ...(mark ? { mark } : {}), ...(again && (!urgent || (after && keep)) ? { again } : {}) };
    if (urgent) {
      this.drop();
      this.deliver(after ? { text, urgent: true, after: true, ...marked, ...(keep ? { keep } : {}) } : { text, urgent: true, ...marked });
      return;
    }
    const now = this.now();
    if (keep) {
      // A safety warning goes to the voice at once, which says it after the sentence and the turn before it.
      this.lastPolite = now;
      if (mark) this.lastTurn = now;
      this.deliver({ text, urgent: false, ...marked, keep: true });
      return;
    }
    // A turn's warning waits only for the gap after the last turn's, never behind a road note said just before it (the
    // cue bench: "busy road on Maryland Avenue" held G Street's turn warning back to 5 s before the turn at 18 mph). The
    // voice still lets the note finish first.
    const since = mark ? this.lastTurn : this.lastPolite;
    if (since === null || now - since >= POLITE_GAP_MS) {
      this.drop();
      this.lastPolite = now;
      if (mark) this.lastTurn = now;
      this.deliver({ text, urgent: false, ...marked });
      return;
    }
    if (this.waiting) this.onDrop?.(this.waiting.text);
    this.waiting = { text, urgent: false, ...marked };
    this.again = again ?? null;
    // Due a gap after what this one waits on (the last turn warning for a turn's, the last of any for a note): a
    // timer set for the one it replaced is set again when that differs.
    const due = (since ?? now) + POLITE_GAP_MS;
    if (this.timer !== null && this.dueAt !== due) {
      this.unschedule(this.timer);
      this.timer = null;
    }
    if (this.timer === null) {
      this.dueAt = due;
      this.timer = this.schedule(() => {
        this.timer = null;
        const next = this.waiting;
        const fresh = this.again;
        this.waiting = null;
        this.again = null;
        const text = next && fresh ? fresh() : next?.text;
        if (next && !text) this.onDrop?.(next.text);
        if (next && text) {
          this.lastPolite = this.now();
          if (next.mark) this.lastTurn = this.lastPolite;
          this.deliver({ ...next, text });
        }
      }, due - now);
    }
  }

  /**
   * On demand ("Where am I?"): at once, whatever the throttle says; a polite cue then waits a full gap
   * so it does not cut the answer off, and anything already waiting is dropped (the answer covers it).
   */
  answer(text: string): void {
    if (!text) return;
    this.drop();
    this.lastPolite = this.now();
    this.deliver({ text, urgent: false });
  }

  /**
   * A note about the ride itself (GPS lost, the screen may sleep): at once, never replaced by a cue; a
   * cue waiting is kept and goes when its gap is over.
   */
  note(text: string): void {
    if (!text) return;
    this.lastPolite = this.now();
    this.deliver({ text, urgent: false });
  }

  /** Drop what is waiting (End ride, a re-plan). */
  drop(): void {
    if (this.waiting) this.onDrop?.(this.waiting.text);
    this.waiting = null;
    this.again = null;
    if (this.timer !== null) this.unschedule(this.timer);
    this.timer = null;
  }
}

// ---- The voice (Web Speech) -----------------------------------------------------------------------

/** The parts of the browser's speechSynthesis the voice uses. */
export interface SpeechApi {
  speak(utterance: UtteranceLike): void;
  cancel(): void;
  readonly speaking: boolean;
  /** Queued, not yet started (the browser's; absent in a stub). */
  readonly pending?: boolean;
  /** Paused by the browser (Chrome pauses speech in a page it has hidden); absent in a stub. */
  readonly paused?: boolean;
  resume?(): void;
  /** Plays a cue's tone with no words (lib/cueTone.ts chimed); absent in a stub. */
  tone?(kind: "turn" | "off"): void;
}

export interface UtteranceLike {
  text: string;
  lang: string;
  onend: (() => void) | null;
  voice?: VoiceLike | null;
  /** A tone just before the words (lib/cueTone.ts): the speech env plays it, then speaks. */
  chime?: "turn" | "off";
}

/** A voice the phone has (SpeechSynthesisVoice): its language tag. */
export interface VoiceLike {
  lang: string;
}

export interface SpeechEnv {
  synth: SpeechApi | undefined;
  utterance: (text: string) => UtteranceLike;
  /** The phone's voices; empty while the browser is still listing them. */
  voices?: () => readonly VoiceLike[];
  /** The clock, for a sentence that never ends (`Voice`); Date.now where absent. */
  now?: () => number;
  /** Run `fn` after `ms` (the stuck check); setTimeout where absent. */
  later?: (fn: () => void, ms: number) => void;
  /** Told what became of each sentence (lib/cueRecorder.ts): started, left waiting, replaced, cut off, or stuck. */
  trace?: (what: "said" | "waits" | "replaced" | "cut" | "stuck" | "dropped", text: string) => void;
}

/**
 * A sentence the browser still calls speaking this long after it would have ended (STUCK_BASE_MS, and STUCK_PER_CHAR_MS
 * a character) is taken as stuck: Chrome on Android can lose an utterance's end (audio focus taken by a music app, an
 * utterance cancelled mid-word), and every polite cue after it then waited for an end that never came (the owner: "There are a number of routing calls where
 * it's not announcing the turn").
 */
export const STUCK_BASE_MS = 6_000;
export const STUCK_PER_CHAR_MS = 120;

/**
 * The phone's voice for the language in force: the first tag it is asked by (lib/i18n.ts voiceTags), matched whole,
 * then by its language alone ("es-MX" for "es"); undefined while the browser has listed none, null if it has none.
 */
export function voiceFor(voices: readonly VoiceLike[], tags: readonly string[] = voiceTags()): VoiceLike | null | undefined {
  if (!voices.length) return undefined;
  const norm = (tag: string) => tag.toLowerCase().replace(/_/g, "-");
  for (const tag of tags) {
    const found = voices.find((v) => norm(v.lang) === norm(tag)) ?? voices.find((v) => norm(v.lang).split("-")[0] === norm(tag));
    if (found) return found;
  }
  return null;
}

/** "Press Resume" said as the verb, not résumé (the owner, 2026-12-17); the screen keeps the word. */
const forEnglishVoice = (text: string) => text.replace(/\b([Rr])esume\b/g, "$1ezoom");

export function browserSpeech(): SpeechEnv {
  const page = typeof window !== "undefined" && "speechSynthesis" in window ? (window.speechSynthesis as unknown as SpeechApi) : undefined;
  // A turn cue's tone first (lib/cueTone.ts), through Web Audio.
  const synth = page ? chimed(page, (kind) => browserChime(kind)) : undefined;
  const utterance = (text: string): UtteranceLike =>
    typeof SpeechSynthesisUtterance === "function" ? (new SpeechSynthesisUtterance(text) as unknown as UtteranceLike) : { text, lang: "", onend: null };
  const voices = (): readonly VoiceLike[] => {
    try {
      return synth ? (window.speechSynthesis.getVoices() as readonly VoiceLike[]) : [];
    } catch {
      return [];
    }
  };
  return { synth, utterance, voices };
}

/** A safety warning that waits its turn (Said.keep). */
interface Kept {
  text: string;
  /** A turn's, told with a closure: its tone, the first time it is said. */
  chime?: "turn" | "off";
  again?: () => string | null;
  /** A stop or the end reached: before a turn's warning that waits too. */
  first?: boolean;
}

/**
 * One utterance at a time: an urgent one cancels whatever is speaking or waiting; a polite one waits
 * for the one speaking to end, replacing any polite one already waiting.
 */
export class Voice {
  private waiting: string | null = null;
  /** Whether what waits is urgent sentences said after the one being said (`after`), which nothing polite replaces. */
  private waitingAfter = false;
  /** The tone the waiting sentence gets. */
  private waitingChime: "turn" | "off" | undefined = undefined;
  /** The waiting sentence built afresh as it is said (Said.again). */
  private waitingAgain: (() => string | null) | undefined = undefined;
  /** Safety warnings waiting (Said.keep), after a turn's sentence and before any other; each goes only once past. */
  private kept: Kept[] = [];
  /** The safety warning being said, put back if a turn's "now" cuts it off. */
  private saying: Kept | null = null;
  /** The utterance being said, held so the browser cannot collect it before its end fires (a Chrome bug). */
  private current: UtteranceLike | null = null;
  /** Its words as asked for (the English said in place of a language with no voice is still this sentence). */
  private currentText = "";
  /** When it was started, and by when it should have ended. */
  private endsBy = 0;
  private timer: true | null = null;
  private readonly env: SpeechEnv;

  constructor(env: SpeechEnv) {
    this.env = env;
  }

  get available(): boolean {
    return this.env.synth !== undefined;
  }

  /** In the Start ride press: iOS speaks only after a gesture has spoken once. */
  unlock(text: string): void {
    this.speak(text, true);
  }

  speak(text: string, urgent: boolean, after = false, chime?: "turn" | "off", again?: () => string | null, keep = false): void {
    const synth = this.env.synth;
    if (!synth || !text) return;
    // Paused by the browser (a hidden page), speech would queue and never be heard.
    if (synth.paused) synth.resume?.();
    const busy = this.busy();
    if (urgent && after && keep && busy) {
      this.kept.push({ text, again, first: true });
      this.env.trace?.("waits", text);
      this.watch();
      return;
    }
    if (urgent && after && busy) {
      // A jog's next turn, or a group alert: straight after the sentence being said, not over it (no tone: the turn
      // before had it). Two such waiting are both said, in turn: neither replaces the other. Watched as a polite cue
      // is, so a sentence that never ends (STUCK_BASE_MS) does not hold them back.
      if (this.waitingAfter && this.waiting !== null) {
        this.waiting = `${this.waiting} ${text}`;
        this.env.trace?.("waits", text);
      } else {
        this.wait(text);
        this.waitingAfter = true;
      }
      this.watch();
      return;
    }
    if (urgent) {
      this.replace();
      // Cancelled only where something is being said: Chrome on Android can drop an utterance spoken straight after a
      // cancel of nothing.
      if (synth.speaking || synth.pending) {
        if (this.current) this.env.trace?.("cut", this.currentText);
        if (this.saying) this.kept.unshift(this.saying);
        synth.cancel();
      }
      this.start(text, chime);
      return;
    }
    if (keep && busy) {
      this.kept.push({ text, again, chime });
      this.env.trace?.("waits", text);
      this.watch();
      return;
    }
    if (busy) {
      // An urgent sentence waiting (a jog's next turn, a group alert) is never replaced by a polite one.
      if (this.waitingAfter) {
        this.env.trace?.("replaced", text);
        return;
      }
      this.wait(text, chime, again);
      this.watch();
      return;
    }
    // A newer polite cue takes the place of any older one still waiting.
    this.replace();
    this.start(text, chime, keep ? { text, again } : null);
  }

  /** `text` waits for the sentence being said, in place of any already waiting. */
  private wait(text: string, chime?: "turn" | "off", again?: () => string | null): void {
    this.replace();
    this.waiting = text;
    this.waitingChime = chime;
    this.waitingAgain = again;
    this.env.trace?.("waits", text);
  }

  /** Nothing waits any more: one that did is dropped unsaid. */
  private replace(): void {
    if (this.waiting !== null) this.env.trace?.("replaced", this.waiting);
    this.waiting = null;
    this.waitingAfter = false;
  }

  /** With a cue waiting, check once the sentence being said should have ended: stuck, the cue goes then, not later. */
  private watch(): void {
    if (this.timer !== null) return;
    const later = this.env.later ?? ((fn: () => void, ms: number) => {
      const timer = setTimeout(fn, ms) as unknown as { unref?: () => void };
      timer.unref?.();
    });
    this.timer = true;
    later(() => {
      this.timer = null;
      const waits = this.waiting !== null || this.kept.length > 0;
      if (waits && !this.busy()) this.next();
      else if (waits) this.watch();
    }, Math.max(250, this.endsBy - this.now() + 50));
  }

  stop(): void {
    this.waiting = null;
    this.waitingAfter = false;
    this.kept = [];
    this.saying = null;
    this.current = null;
    this.env.synth?.cancel();
  }

  /** Whether a sentence is being said: the browser's word, unless that sentence is long past its end (STUCK_BASE_MS). */
  private busy(): boolean {
    const synth = this.env.synth;
    if (!synth?.speaking) return false;
    if (this.current === null || this.now() <= this.endsBy) return true;
    // Stuck: let it go, so the cue waiting behind it is said.
    this.env.trace?.("stuck", this.currentText);
    this.current = null;
    synth.cancel();
    return false;
  }

  private now(): number {
    return (this.env.now ?? Date.now)();
  }

  private start(text: string, chime?: "turn" | "off", saying: Kept | null = null): void {
    this.saying = saying;
    // A language the phone has no voice for (Amharic, Tigrinya and others on many phones): the screen keeps the
    // language and the voice speaks the English, read back from the app's catalog and the route's sentences
    // (lib/i18n.ts englishOf), rather than an English voice spelling out words it cannot read. A sentence with no
    // English is left to the screen, its tone played so the rider looks (a turn's tone where it had none), and traced.
    const voice = language() === "en" ? undefined : voiceFor(this.env.voices?.() ?? []);
    const ascii = /^[\x20-\x7e]*$/.test(text);
    // Text already in English (a name, a number) is spoken as it came.
    const english = voice === null ? (englishOf(text) ?? (ascii ? text : null)) : null;
    if (voice === null && english === null) {
      this.env.trace?.("dropped", text);
      this.env.synth?.tone?.(chime ?? "turn");
      return this.next();
    }
    const said = english !== null || language() === "en" ? forEnglishVoice(english ?? text) : text;
    const utterance = this.env.utterance(said);
    utterance.lang = english !== null ? speechLang("en") : speechLang();
    if (voice && english === null) utterance.voice = voice;
    if (chime) utterance.chime = chime;
    utterance.onend = () => {
      // Only the sentence being said ends it: a cancelled one's late end does not start the next over it.
      if (this.current === utterance) this.next();
    };
    this.current = utterance;
    this.currentText = text;
    this.env.trace?.("said", text);
    this.endsBy = this.now() + STUCK_BASE_MS + STUCK_PER_CHAR_MS * said.length;
    this.env.synth?.speak(utterance);
  }

  private next(): void {
    this.current = null;
    this.saying = null;
    // A safety warning, unless a turn waits: its words as they are now, the next one where it is past.
    while (this.kept.length && !(this.waiting !== null && (this.waitingAfter || (this.waitingChime && !this.kept[0].first)))) {
      const kept = this.kept.shift()!;
      const text = kept.again ? kept.again() : kept.text;
      if (text) return this.start(text, kept.chime, { ...kept, chime: undefined });
      this.env.trace?.("dropped", kept.text);
    }
    const next = this.waiting;
    const chime = this.waitingChime;
    // With the distance as it is now, not as it was when the sentence before it began ("In 80 feet" at the turn itself).
    const text = next && this.waitingAgain ? this.waitingAgain() : next;
    this.waiting = null;
    this.waitingAfter = false;
    this.waitingChime = undefined;
    this.waitingAgain = undefined;
    if (text) return this.start(text, chime);
    if (next) {
      this.env.trace?.("dropped", next);
      this.next();
    }
  }
}

// ---- The screen wake lock (plan section 5) --------------------------------------------------------

export interface WakeLockSentinelLike {
  release(): Promise<void>;
  readonly released: boolean;
  /** The browser's own release (a low battery, a system setting), not only a hidden page's. */
  addEventListener?(type: "release", listener: () => void): void;
}

export interface WakeEnv {
  request: (() => Promise<WakeLockSentinelLike>) | undefined;
  /** Whether the page is in front; a lock let go while it is hidden is asked again when it shows. */
  visible?: () => boolean;
}

export function browserWake(): WakeEnv {
  const wakeLock = typeof navigator !== "undefined" ? (navigator as Navigator & { wakeLock?: { request(type: "screen"): Promise<WakeLockSentinelLike> } }).wakeLock : undefined;
  return { request: wakeLock ? () => wakeLock.request("screen") : undefined, visible: () => typeof document === "undefined" || document.visibilityState === "visible" };
}

/** What the rider is told when the screen may turn off; the phone's own steps follow it (wakeSaid). */
export const WAKE_UNAVAILABLE = t("This browser cannot keep the screen on. Set your phone to keep it on for this ride.");

/** Said instead when the screen was kept on earlier in the ride and the browser stopped (review RIDE-8). */
export const WAKE_LOST = t("The screen may turn off now. Set your phone to keep it on for this ride.");

/**
 * The same note as shown, one line (the UI review, 2026-10-28: the three-line note stayed for the whole ride); the
 * steps are behind its How (ScreenSleepNote.tsx), and the voice and screen readers keep the whole sentence.
 */
export const WAKE_SHORT = t("Screen may sleep: keep it on.");

/** Which phone's steps to give: an iPhone's (an iPad too), Android's, or general words for any other. */
export type PhoneKind = "ios" | "android" | "other";

export function phoneKind(nav: { userAgent: string; platform?: string; maxTouchPoints?: number } | undefined = globalThis.navigator): PhoneKind {
  if (!nav) return "other";
  if (isIos(nav.userAgent, nav.platform ?? "", nav.maxTouchPoints ?? 0)) return "ios";
  return /Android/.test(nav.userAgent) ? "android" : "other";
}

/** How to keep the screen on by hand, for the rider's own phone only (the review: an Android phone was given an iPhone's). */
export const WAKE_STEPS: Record<PhoneKind, string> = {
  ios: t("On an iPhone: **Settings**, **Display & Brightness**, **Auto-Lock**, **Never**."),
  android: t("On Android: **Settings**, **Display**, **Screen timeout**, the longest time."),
  other: t("In your phone's display settings, set the screen to stay on longer."),
};

/** The whole note, said and read by screen readers: the sentence, then the phone's steps; none for no note. */
export function wakeSaid(note: string, kind: PhoneKind): string {
  return note ? `${note} ${withoutMenuMarks(WAKE_STEPS[kind])}` : "";
}

/** How many times a ride asks again for a lock the browser let go in front, before it stops asking. */
export const WAKE_REASKS = 3;

/** Holds the screen on while riding: asked at Start ride, again when the page shows, let go at End ride. */
export class ScreenWake {
  private sentinel: WakeLockSentinelLike | null = null;
  private wanted = false;
  private everHeld = false;
  private reasks = 0;
  private readonly env: WakeEnv;

  constructor(env: WakeEnv) {
    this.env = env;
  }

  /** True when held; false when unsupported or refused (the rider is then told WAKE_UNAVAILABLE). */
  async hold(): Promise<boolean> {
    this.wanted = true;
    if (!this.env.request) return false;
    if (this.sentinel && !this.sentinel.released) return true;
    // One request at a time: a second hold while one is pending waits for it.
    this.pending ??= this.request();
    return this.pending;
  }

  private pending: Promise<boolean> | null = null;
  private lost: ((held: boolean) => void) | null = null;

  /** Told whether a lock the browser let go mid-ride was got back. */
  whenLost(listener: ((held: boolean) => void) | null): void {
    this.lost = listener;
  }

  /** The screen note for a hold's outcome: none when held, else whether it never was or was let go. */
  noteFor(held: boolean): string {
    if (held) return "";
    return this.everHeld ? WAKE_LOST : WAKE_UNAVAILABLE;
  }

  private async request(): Promise<boolean> {
    try {
      const sentinel = await this.env.request!();
      if (!this.wanted) {
        await sentinel.release().catch(() => undefined);
        return false;
      }
      this.sentinel = sentinel;
      this.everHeld = true;
      // Let go by the browser while the page is in front (review RIDE-8): asked again at once, and
      // whether it came back is told (`whenLost`), so a lock that is gone is said, not assumed.
      // A browser that keeps letting go is asked WAKE_REASKS times in a ride, then told as gone.
      sentinel.addEventListener?.("release", () => {
        if (this.sentinel !== sentinel || !this.wanted || !(this.env.visible?.() ?? true)) return;
        if (this.reasks >= WAKE_REASKS) {
          this.lost?.(false);
          return;
        }
        this.reasks += 1;
        void this.hold().then((held) => this.lost?.(held));
      });
      return true;
    } catch {
      return false;
    } finally {
      this.pending = null;
    }
  }

  /** The page is visible again: the browser let the lock go when it was hidden. */
  async again(): Promise<boolean> {
    return this.wanted ? this.hold() : false;
  }

  async letGo(): Promise<void> {
    this.wanted = false;
    const sentinel = this.sentinel;
    this.sentinel = null;
    if (sentinel && !sentinel.released) await sentinel.release().catch(() => undefined);
  }
}
