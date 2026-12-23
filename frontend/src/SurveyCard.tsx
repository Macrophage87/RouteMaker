/**
 * A survey spot's card (lib/surveySpots.ts; the owner, 2026-11-25): the platform's modal <dialog>, as a route note's
 * (NoteDialog.tsx). "When were you last here?" first, then the spot's own one-tap questions, each with "Not sure".
 * Only "When" must be answered. A long DDOT permit's spot (the owner, 2026-12-14) asks only "Is this road closed?",
 * which must be answered. Send keeps the answers and the spot leaves the rider's map; Cancel keeps nothing.
 * Signed out, the card says to sign in and asks nothing. Escape is Cancel; on close the focus goes back where it was.
 *
 * The owner, 2026-12-16: a small still map shows where the spot is (rideStopMap.ts, the stop card's; the "?" drawn
 * over it here, so it shows where no map can be made). The permit question has four short answers (Fully open,
 * Debris no delays, Open with delays, Fully closed; only Fully closed is a Yes). With a ride's spots one after another
 * (`progress`), the card says "2 of 5" and, while there is a next one, offers Skip: on to the next without sending,
 * the skipped spot still asked on the map and after a later ride (on the last, Cancel covers it). No Skip while an
 * answer is on its way, and a reply that comes back after the card moved on leaves the new spot's card as it is.
 * When the spot changes under an open card, the focus goes to its heading, so a screen reader says the new spot.
 */
import { useEffect, useId, useRef, useState } from "react";
import {
  loadSurveyQuestions,
  sendSurveyAnswers,
  surveyHeading,
  surveyProgress,
  SURVEY_CANCEL,
  SURVEY_DONE,
  SURVEY_FAILED,
  SURVEY_LOADING,
  SURVEY_NEED_ANSWER,
  SURVEY_NEED_WHEN,
  SURVEY_SEND,
  SURVEY_SENT,
  SURVEY_SENT_CHECK,
  SURVEY_SENT_CLOSED,
  SURVEY_SENT_NO,
  SURVEY_SIGN_IN,
  SURVEY_SKIP,
  type Fetch,
  type SurveyMine,
  type SurveyQuestion,
  type SurveySpot,
} from "./lib/surveySpots.ts";
import { language, planLanguageAttributes } from "./lib/i18n.ts";
import { canDrawMap } from "./lib/canDrawMap.ts";

export function SurveyCard({
  spot,
  origin,
  signedIn,
  onSent,
  onClose,
  progress,
  onSkip,
  fetcher,
}: {
  spot: SurveySpot | null;
  origin: string;
  signedIn: boolean;
  /** After a send the server took (the spot is kept as answered on this device): the rider's count. The card says
   * thanks and stays till closed. */
  onSent: (spot: SurveySpot, mine: SurveyMine) => void;
  /** `sent` when it closes on Done after a send (the next spot passed may follow); false on Cancel or Escape. */
  onClose: (sent: boolean) => void;
  /** Which of a ride's spots this is: "2 of 5" shows when there is more than one, and Skip before the last. */
  progress?: { at: number; of: number } | null;
  /** Skip: on to the next spot without sending. */
  onSkip?: () => void;
  fetcher?: Fetch;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const mapRef = useRef<HTMLDivElement>(null);
  const opener = useRef<Element | null>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  /** The spot open now, for a send's reply that comes back after the card moved on. */
  const openSpot = useRef<SurveySpot | null>(spot);
  openSpot.current = spot;
  const shownSpot = useRef<SurveySpot | null>(null);
  const headingId = useId();
  const progressId = useId();
  const [questions, setQuestions] = useState<SurveyQuestion[] | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [said, setSaid] = useState("");
  const [sent, setSent] = useState(false);
  const [sending, setSending] = useState(false);
  const open = spot !== null;
  /** The questions come from the server in English. */
  const english = language() === "en";
  const loading = open && signedIn && !sent && questions === null && !said;

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      opener.current = document.activeElement;
      dialog.showModal?.();
    } else if (!open && dialog.open) {
      dialog.close();
      if (opener.current instanceof HTMLElement && opener.current.isConnected) opener.current.focus();
    }
  }, [open]);

  useEffect(() => {
    setAnswers({});
    setSaid("");
    setSent(false);
    setSending(false);
    setQuestions(null);
    if (!spot || !signedIn) return;
    let live = true;
    void loadSurveyQuestions(origin, spot.id, fetcher).then((q) => {
      if (!live) return;
      if (q) setQuestions(q);
      else setSaid(SURVEY_FAILED);
    });
    return () => {
      live = false;
    };
  }, [spot, signedIn, origin, fetcher]);

  // The spot's small map, while its card is open: one per spot. The box and its "?" show on their own where no map can
  // be made (no WebGL, a test's DOM).
  useEffect(() => {
    const host = mapRef.current;
    if (!spot || !host || !canDrawMap()) return;
    let gone = false;
    let remove: (() => void) | null = null;
    void import("./rideStopMap.ts")
      .then(({ showStopMap }) => {
        if (gone) return;
        try {
          remove = showStopMap(host, [spot.lon, spot.lat], []);
        } catch {
          // No map after all: the box and its mark on their own.
        }
      })
      .catch(() => {});
    return () => {
      gone = true;
      remove?.();
    };
  }, [spot]);

  // A ride's next spot under the open card (after Skip or Done): its heading takes the focus, so it is announced.
  useEffect(() => {
    const before = shownSpot.current;
    shownSpot.current = spot;
    if (before && spot && before.id !== spot.id) headingRef.current?.focus();
  }, [spot]);

  const queued = progress && progress.of > 1 ? progress : null;
  const skippable = queued && queued.at < queued.of ? onSkip : undefined;

  const send = async () => {
    if (!spot || sending) return;
    // "When" where the spot asks it; else (a permit's spot) every question.
    const asksWhen = questions?.some((q) => q.key === "when") ?? true;
    if (asksWhen ? !answers.when : questions?.some((q) => !answers[q.key])) {
      setSaid(asksWhen ? SURVEY_NEED_WHEN : SURVEY_NEED_ANSWER);
      return;
    }
    setSending(true);
    const result = await sendSurveyAnswers(origin, spot.id, answers, fetcher);
    if (openSpot.current?.id !== spot.id) {
      // The card moved on while this was on its way: the answer was kept, but the new spot's card stays as it is.
      if (result.ok) onSent(spot, result.mine);
      return;
    }
    setSending(false);
    if (result.ok) {
      setSent(true);
      const permitSaid = answers.road_closed !== "closed" ? SURVEY_SENT_NO : result.mine.closed ? SURVEY_SENT_CLOSED : SURVEY_SENT_CHECK;
      setSaid(asksWhen ? SURVEY_SENT : permitSaid);
      onSent(spot, result.mine);
    } else setSaid(result.said);
  };

  return (
    <dialog
      ref={dialogRef}
      className="ask-dialog survey-card"
      aria-labelledby={headingId}
      {...planLanguageAttributes()}
      onCancel={(event) => {
        event.preventDefault();
        onClose(false);
      }}
    >
      {spot && (
        <form
          method="dialog"
          onSubmit={(event) => {
            event.preventDefault();
            if (sent) onClose(true);
            else void send();
          }}
        >
          <h2 id={headingId} ref={headingRef} tabIndex={-1} aria-describedby={queued ? progressId : undefined}>
            {surveyHeading(spot.road)}
          </h2>
          {queued && (
            <p id={progressId} className="survey-progress">
              {surveyProgress(queued.at, queued.of)}
            </p>
          )}
          {/* The heading names the road; the map's drawing and its "?" are for the eye only (rideStopMap.ts hides the
              canvas), while the map's attribution in the box stays reachable. */}
          <div className="survey-card-map">
            <div ref={mapRef} className="survey-card-base" />
            <span className="survey-card-pin" aria-hidden="true">
              ?
            </span>
          </div>
          {!signedIn && <p>{SURVEY_SIGN_IN}</p>}
          {signedIn &&
            !sent &&
            questions?.map((q) => (
              <fieldset key={q.key} className="survey-question" lang={english ? undefined : "en"}>
                <legend>{q.text}</legend>
                {q.options.map((o) => (
                  <label key={o.value}>
                    <input
                      type="radio"
                      name={`survey-${q.key}`}
                      value={o.value}
                      checked={answers[q.key] === o.value}
                      onChange={() => {
                        setAnswers((a) => ({ ...a, [q.key]: o.value }));
                        setSaid("");
                      }}
                    />
                    {o.label}
                  </label>
                ))}
              </fieldset>
            ))}
          <p className="survey-said" role="status">
            {loading ? SURVEY_LOADING : said}
          </p>
          <div className="closure-choices survey-actions">
            {signedIn && !sent && questions && (
              <button type="submit" className="primary" aria-disabled={sending ? true : undefined}>
                {SURVEY_SEND}
              </button>
            )}
            {skippable && !sent && !sending && (
              <button type="button" className="secondary" onClick={skippable}>
                {SURVEY_SKIP}
              </button>
            )}
            <button type="button" className="secondary" onClick={() => onClose(sent)}>
              {sent ? SURVEY_DONE : SURVEY_CANCEL}
            </button>
          </div>
        </form>
      )}
    </dialog>
  );
}
