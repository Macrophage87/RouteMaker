/**
 * A ride's stop card (Stephen 2026-12-13: "have the stop have a border, like a button, that would pop up when pressed.
 * It would show the spot on a local map, focusing on the stop, with either a dot or an arrow with distance for the
 * rider. From there you can close, skip, or mark done. That way a stray press won't mess with routing.").
 *
 * Opened from the Next line's button or a stop's pin on the ride map. The platform's modal <dialog>, as Ride settings
 * is: the ride's screen behind is inert and keeps its layout, the focus starts on the heading (the stop's name), and
 * Escape, the back gesture, a tap on the dim map around it and Close all close it with nothing changed. Skip and Mark
 * done are RideMode's (onSkip, onDone); the focus then goes back where RideMode puts it. A later stop's card (a pin's,
 * held) also offers Make next (onMakeNext; Stephen 2026-12-13: "if not next, set it to next"), the next stop's never;
 * its four buttons then sit two by two.
 *
 * A stop's details (Stephen 2026-12-13: a shopping list, an interval set) show under its name as plain text: React
 * writes them as text, never HTML, its line breaks kept by the style; a link in them is words, not a link; a long list
 * scrolls inside the card.
 *
 * Viewing a route outside Ride (Go, an opened link; Stephen 2026-12-13: "press the stop and get more details"), the
 * same card is read-only: a tap on a stop's pin opens it with `place` (how far along the route) under the name, and
 * Close alone, as nothing there changes the ride.
 *
 * Its map is a still one, made only while the card is open (rideStopMap.ts, loaded on first use); the stop's pin and the
 * rider's dot or arrow are drawn over it here, placed by lib/rideStopSpot.ts, so they show even with no map.
 */
import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import type { LonLat } from "./lib/geo.ts";
import type { RideStopMark } from "./lib/pointKinds.ts";
import { MAKE_NEXT, MARK_DONE } from "./lib/rideStops.ts";
import { STOP_CLOSE, STOP_DETAILS_REGION, STOP_MAP_LABEL, STOP_SKIP, riderAwaySaid, riderAwayShown, riderOnCard, stopCardLine, stopCardTitle } from "./lib/rideStopSpot.ts";

/** The map's size where it cannot be measured (a test's DOM): a phone's card. */
const FALLBACK = { width: 320, height: 168 };

/** Whether this browser can draw a map at all (a test's DOM cannot). */
function canDrawMap(): boolean {
  try {
    const canvas = document.createElement("canvas");
    return !!(canvas.getContext?.("webgl2") ?? canvas.getContext?.("webgl"));
  } catch {
    return false;
  }
}

export function RideStopCard({
  stop,
  next,
  rider,
  line,
  onClose,
  onSkip,
  onDone,
  onMakeNext,
  place,
  children,
}: {
  /** The stop shown; null: closed. */
  stop: RideStopMark | null;
  /** Whether it is the next stop (the Next line's), not a later one (a pin's). */
  next: boolean;
  rider: LonLat | null;
  /** The route's line, drawn on the map. */
  line: readonly LonLat[];
  onClose: () => void;
  /** Skip and Mark done; both absent: the read-only card, Close only. */
  onSkip?: (stop: RideStopMark) => void;
  onDone?: (stop: RideStopMark) => void;
  /** The line under the name in place of "Stop 2": the read-only card's "Stop 2 · 4.3 mi from the start". */
  place?: string;
  /** Make next, on a later stop's card (absent: not offered, as on a fixed route). */
  onMakeNext?: (stop: RideStopMark) => void;
  /** The ride's live regions, heard from in here while the modal makes the page's own inert. */
  children?: ReactNode;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const mapRef = useRef<HTMLDivElement>(null);
  const headingId = useId();
  const open = stop !== null;
  const [size, setSize] = useState(FALLBACK);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      dialog.showModal?.();
      if (!dialog.open) dialog.setAttribute("open", "");
      headingRef.current?.focus();
    } else if (!open && dialog.open) dialog.close();
  }, [open]);

  useLayoutEffect(() => {
    const box = mapRef.current;
    if (!open || !box) return;
    const width = box.clientWidth || FALLBACK.width;
    const height = box.clientHeight || FALLBACK.height;
    setSize((s) => (s.width === width && s.height === height ? s : { width, height }));
  }, [open]);

  // The map itself, while open: one per opening, for this stop.
  const point = stop?.point;
  useEffect(() => {
    const host = mapRef.current?.querySelector<HTMLElement>(".ride-stop-card-base");
    if (!point || !host || !canDrawMap()) return;
    let gone = false;
    let remove: (() => void) | null = null;
    void import("./rideStopMap.ts")
      .then(({ showStopMap }) => {
        if (gone) return;
        try {
          remove = showStopMap(host, point, line);
        } catch {
          // No WebGL after all: the box and its marks on their own.
        }
      })
      .catch(() => {});
    return () => {
      gone = true;
      remove?.();
    };
    // The line is the route's when the card opened: a new route meanwhile does not redraw a still map.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [point]);

  const mark = stop && rider ? riderOnCard(stop.point, rider, size.width, size.height) : null;
  const away = stop && rider ? riderAwaySaid(stop.point, rider) : null;
  const cardLine = stop ? stopCardLine(stop, next) : null;
  return (
    <dialog
      ref={dialogRef}
      className="ask-dialog ride-stop-card"
      aria-labelledby={headingId}
      data-idle-close
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      // A tap on the dim map around it closes it, as Close does (its body fills it, so a tap within never does).
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      {stop && (
        <div className="ride-stop-card-body">
          {children}
          <h2 ref={headingRef} id={headingId} tabIndex={-1} dir="auto">
            {stopCardTitle(stop)}
          </h2>
          {(place ?? cardLine) && <p className="ride-stop-card-line">{place ?? cardLine}</p>}
          {stop.details && (
            <div className="ride-stop-card-details" role="region" aria-label={STOP_DETAILS_REGION} tabIndex={0} dir="auto">
              {stop.details}
            </div>
          )}
          <div ref={mapRef} className="ride-stop-card-map" role="img" aria-label={STOP_MAP_LABEL}>
            <div className="ride-stop-card-base" />
            <span className="pin pin-via ride-stop-card-pin" aria-hidden="true">
              {stop.number}
            </span>
            {mark?.kind === "dot" && <span className="ride-stop-card-dot" aria-hidden="true" style={{ left: `${mark.x}px`, top: `${mark.y}px` }} />}
            {mark?.kind === "arrow" && (
              <>
                <span className="ride-stop-card-arrow" aria-hidden="true" style={{ left: `${mark.x}px`, top: `${mark.y}px`, transform: `translate(-50%, -50%) rotate(${mark.angle}deg)` }}>
                  <svg viewBox="0 0 24 24" width="28" height="28">
                    <path d="M12 2 L21 20 L12 15 L3 20 Z" />
                  </svg>
                </span>
                <span
                  className="ride-stop-card-away"
                  aria-hidden="true"
                  style={{ left: `${mark.x - Math.sin((mark.angle * Math.PI) / 180) * 50}px`, top: `${mark.y + Math.cos((mark.angle * Math.PI) / 180) * 30}px` }}
                >
                  {riderAwayShown(mark.metres)}
                </span>
              </>
            )}
          </div>
          {away && (
            <p className={mark?.kind === "arrow" ? "ride-stop-card-said" : "visually-hidden"} dir="auto">
              {away}
            </p>
          )}
          <div className={`ride-stop-card-actions${!next && onMakeNext ? " ride-stop-card-actions-four" : ""}`}>
            <button type="button" className="secondary" onClick={onClose}>
              {STOP_CLOSE}
            </button>
            {onSkip && (
              <button type="button" className="secondary" onClick={() => onSkip(stop)}>
                {STOP_SKIP}
              </button>
            )}
            {onDone && (
              <button type="button" className="primary" onClick={() => onDone(stop)}>
                {MARK_DONE}
              </button>
            )}
            {!next && onMakeNext && (
              <button type="button" className="secondary" onClick={() => onMakeNext(stop)}>
                {MAKE_NEXT}
              </button>
            )}
          </div>
        </div>
      )}
    </dialog>
  );
}

/**
 * A stop's read-only card when viewing a route (Go, an opened link), opened from its pin (lockedStopPin.ts): Close puts
 * the focus back on that pin.
 */
export function ViewStopCard({ stop, place, pin, line, onClose }: { stop: RideStopMark; place?: string; pin: HTMLElement; line: readonly LonLat[]; onClose: () => void }) {
  return (
    <RideStopCard
      stop={stop}
      next={false}
      rider={null}
      line={line}
      place={place}
      onClose={() => {
        pin.focus();
        onClose();
      }}
    />
  );
}
