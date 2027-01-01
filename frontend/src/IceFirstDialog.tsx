/**
 * Before Plan looks for a long route on a day with possible ice or snow: adjust for it, less, or not (the owner,
 * 2027-01-01: "When the winter mode happens on a long plan, give a popup to adjust based on winter travel before
 * starting, not after the map was built"). The weather is read along the plan's points, as no route is there yet; the
 * answer is the ice card's own choice (IceCard.tsx), which still shows with the route. Escape plans nothing. The
 * check and the popup are one file, loaded then: where it does not load, the plan goes ahead.
 */
import { useEffect, useId, useLayoutEffect, useRef } from "react";
import { Icon } from "./Icon.tsx";
import { planLanguageAttributes, serverTextAttributes, tEs } from "./lib/i18n.ts";
import type { LonLat } from "./lib/geo.ts";
import { linePoints, rideWeather, winterLevel, type WinterLevel } from "./lib/rideWeather.ts";
import { checkWeather, weatherPoints } from "./lib/weather.ts";
import { ICE_FIRST_WAIT_MS, type IceMode } from "./lib/winterRoute.ts";
import { fetchHours } from "./useRideHours.ts";
import "./iceCard.css";

/** About 11 mph on a way a third longer than the straight line, in metres a second of that line (our default, unmeasured). */
const PACE_MPS = 3.7;

export interface WinterAhead {
  level: WinterLevel;
  why: string[];
}

/** How likely ice or snow is along `line`, left at `startsMs` (now: null); null where none is, or the weather did not come. */
export async function winterAhead(line: readonly LonLat[], startsMs: number | null, waitMs = ICE_FIRST_WAIT_MS): Promise<WinterAhead | null> {
  const now = Date.now();
  const leave = startsMs ?? now;
  const points = linePoints(line, PACE_MPS);
  const sent = weatherPoints(line, 0, PACE_MPS);
  const lateS = Math.max(0, Math.round((leave - now) / 1000));
  const origin = window.location.origin;
  const [hours, report] = await Promise.all([
    fetchHours(origin, points, fetch, waitMs),
    checkWeather(origin, { ...sent, points: sent.points.map(([lon, lat, s]) => [lon, lat, Math.min(48 * 3600, s + lateS)]) }, fetch, waitMs),
  ]);
  if (!hours) return null;
  const sheet = rideWeather(hours, points, leave, PACE_MPS, report?.alerts ?? []);
  const level = winterLevel(sheet);
  return level && { level, why: sheet.winterWhy };
}

const CHOICES: readonly { mode: IceMode; label: () => string }[] = [
  { mode: "full", label: () => tEs("Adjust the route") },
  { mode: "reduced", label: () => tEs("Adjust less") },
  { mode: "off", label: () => tEs("Don't adjust") },
];

export function IceFirstDialog({ why, onChoose, onCancel }: { why: readonly string[]; onChoose: (mode: IceMode) => void; onCancel: () => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const firstRef = useRef<HTMLButtonElement>(null);
  const headingId = useId();
  const leadId = useId();
  const opener = useRef<Element | null>(null);
  useLayoutEffect(() => {
    opener.current = document.activeElement;
    dialogRef.current?.showModal?.();
    firstRef.current?.focus();
  }, []);
  // Once the dialog is off the page (nothing behind it takes the focus before): back where it was, or to the map bar's
  // Route where that is gone or was nowhere.
  useEffect(
    () => () => {
      for (const to of [opener.current, document.querySelector(".plan-map-bar .plan-bar-route")]) {
        if (!(to instanceof HTMLElement) || to === document.body) continue;
        to.focus({ preventScroll: true });
        if (document.activeElement === to) return;
      }
    },
    [],
  );
  return (
    <dialog
      ref={dialogRef}
      className="ask-dialog ice-first-dialog"
      aria-labelledby={headingId}
      aria-describedby={leadId}
      {...planLanguageAttributes()}
      onCancel={(event) => {
        event.preventDefault();
        onCancel();
      }}
    >
      <h2 id={headingId}>
        <Icon name="ice" size={22} /> {tEs("Possible ice or snow")}
      </h2>
      <div id={leadId}>
        {why.length > 0 && (
          <ul className="ice-card-why" {...serverTextAttributes()}>
            {why.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        )}
        <p>{tEs("Avoids steep descents and bridges.")}</p>
      </div>
      <div className="ice-first-choices">
        {CHOICES.map(({ mode, label }, i) => (
          <button key={mode} type="button" ref={i === 0 ? firstRef : undefined} className={i === 0 ? "primary" : "secondary"} onClick={() => onChoose(mode)}>
            {label()}
          </button>
        ))}
      </div>
    </dialog>
  );
}
