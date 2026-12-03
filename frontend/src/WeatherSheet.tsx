/**
 * The ride weather sheet (Stephen 2026-12-03): "anything weather related that affects the ride with the more urgent
 * stuff front and center", never a verdict. Opened from the weather line before Start (WeatherLead) and from Ride's
 * Weather bubble; it never opens by itself in a ride ("people can tell it's hot").
 *
 * Top to bottom: when the rider leaves (default Now; "ask for a ride start time, default now"; hidden in a ride), the
 * lead issue and what it does, the lead's figure over the ride, the easier window as a fact, the less important issues
 * folded ("Make the other, less important options expandable"), the sources, and one Share image button ("shareable
 * as an image"). The platform's modal <dialog>: Escape and Close close it, and the focus goes back to what opened it.
 */
import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { Icon } from "./Icon.tsx";
import { t } from "./lib/i18n.ts";
import { lightClock } from "./lib/lightTimes.ts";
import { issueIcon, issueShort, rideWeather, type HoursReport, type Issue, type LinePoint } from "./lib/rideWeather.ts";
import { drawWeatherCard, NWS_CREDIT, OPEN_METEO_CREDIT, weatherCardLines } from "./lib/weatherCard.ts";
import { RAIN_CREDIT_NAME, RAIN_CREDIT_URL, nwsLinkName, type WeatherAlert } from "./lib/weather.ts";

const HALF_HOUR = 30 * 60_000;
/** Leaving times offered: now, then every half hour for a day (the forecast's hours reach two days). */
const LEAVE_STEPS = 48;

export interface WeatherSheetProps {
  open: boolean;
  /** The hours, null while they come; `failed` once they could not. */
  hours: HoursReport | null;
  failed: boolean;
  points: LinePoint[];
  paceMs: number;
  alerts: readonly WeatherAlert[];
  /** Plan's start time, where one is set; else the sheet starts at Now. */
  plannedStartMs?: number | null;
  /** The rest of a ride under way: no Leaving, "Rest of the ride". */
  riding?: boolean;
  /** The route's own name, for the image; null for none. */
  name?: string | null;
  onClose: () => void;
  /** In a ride, its live regions: the modal makes the page's inert, and the cues go on being heard from in here. */
  children?: ReactNode;
}

function IssueLine({ issue }: { issue: Issue }) {
  return (
    <li className="wx-row">
      <Icon name={issueIcon(issue)} size={18} />
      <span>
        {issue.text}
        {issue.alert && (
          <>
            {" "}
            <a href={issue.alert.url} target="_blank" rel="noopener noreferrer" aria-label={t("{event}: National Weather Service notice (opens in a new tab)", { event: issue.alert.event })}>
              {t("NWS notice")}
            </a>
          </>
        )}
      </span>
    </li>
  );
}

export function WeatherSheet({ open, hours, failed, points, paceMs, alerts, plannedStartMs = null, riding = false, name = null, onClose, children }: WeatherSheetProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const opener = useRef<Element | null>(null);
  const headingId = useId();
  const leaveId = useId();
  // Leaving: null is Now (the clock moves on), else a chosen time.
  const [leave, setLeave] = useState<number | null>(() => (plannedStartMs !== null && plannedStartMs > Date.now() ? plannedStartMs : null));
  const [now, setNow] = useState(() => Date.now());
  const [file, setFile] = useState<File | null>(null);
  const [said, setSaid] = useState("");

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      opener.current = document.activeElement;
      const at = Date.now();
      setNow(at);
      // A Plan start time already past is Now (the options never hold a past time).
      setLeave(plannedStartMs !== null && plannedStartMs > at ? plannedStartMs : null);
      setSaid("");
      dialog.showModal?.();
    } else if (!open && dialog.open) dialog.close();
  }, [open, plannedStartMs]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    const closed = () => {
      onClose();
      if (opener.current instanceof HTMLElement && opener.current.isConnected) opener.current.focus();
    };
    dialog.addEventListener("close", closed);
    return () => dialog.removeEventListener("close", closed);
  }, [onClose]);

  const startMs = riding ? now : (leave ?? now);
  const sheet = useMemo(() => (hours && points.length > 0 ? rideWeather(hours, points, startMs, paceMs, alerts, riding) : null), [hours, points, startMs, paceMs, alerts, riding]);
  const [lead, ...rest] = sheet?.issues ?? [];
  // What the sheet found, said once it comes and again when Leaving changes it, through the status region mounted
  // empty with the sheet (a region mounted with its words in it is often not read: v0.34.0 review).
  const found = !open ? "" : sheet ? (lead ? lead.text : t("Nothing of note in the forecast for this ride.")) : failed ? t("The forecast is not available right now.") : "";
  const [heard, setHeard] = useState("");
  useEffect(() => {
    // The newer message wins: a Share note gives way to what a new Leaving time found.
    setSaid("");
    setHeard(found);
  }, [found]);

  // The image, made as the sheet changes, so the press shares at once (the share sheet opens only inside a press).
  useEffect(() => {
    setFile(null);
    if (!open || !sheet) return;
    let live = true;
    void drawWeatherCard(weatherCardLines(sheet, name, riding)).then((blob) => {
      if (live && blob) setFile(new File([blob], "ride-weather.png", { type: "image/png" }));
    });
    return () => {
      live = false;
    };
  }, [open, sheet, name, riding]);

  const share = () => {
    if (!file) return;
    let shareable = false;
    try {
      shareable = typeof navigator.share === "function" && typeof navigator.canShare === "function" && navigator.canShare({ files: [file] });
    } catch {
      shareable = false;
    }
    if (shareable) {
      navigator.share({ files: [file], title: t("Ride weather") }).catch((error: { name?: string }) => {
        if (error?.name !== "AbortError") setSaid(t("The image could not be shared."));
      });
      return;
    }
    const url = URL.createObjectURL(file);
    const a = document.createElement("a");
    a.href = url;
    a.download = file.name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
    setSaid(t("Image downloaded."));
  };

  const leaveOptions = useMemo(() => {
    const first = Math.ceil((now + 5 * 60_000) / HALF_HOUR) * HALF_HOUR;
    const times = Array.from({ length: LEAVE_STEPS }, (_, i) => first + i * HALF_HOUR);
    if (plannedStartMs !== null && !times.includes(plannedStartMs) && plannedStartMs > now) times.unshift(plannedStartMs);
    return times;
  }, [now, plannedStartMs]);
  const dayWord = (ms: number) => (new Date(ms).toDateString() === new Date(now).toDateString() ? "" : `${new Date(ms).toLocaleDateString(undefined, { weekday: "short" })} `);

  return (
    <dialog ref={dialogRef} className="wx-sheet" aria-labelledby={headingId}>
      <div className="wx-sheet-body">
        {open && children}
        <div className="wx-top">
          <h2 id={headingId}>{t("Ride weather")}</h2>
          <button type="button" className="secondary" onClick={() => dialogRef.current?.close()}>
            <Icon name="x" size={20} />
            {t("Close")}
          </button>
        </div>
        {riding ? (
          sheet && <p className="wx-when">{t("Rest of the ride, {from} to {to}", { from: lightClock(sheet.startMs), to: lightClock(sheet.endMs) })}</p>
        ) : (
          <div className="wx-leave-row">
            <label htmlFor={leaveId}>{t("Leaving")}</label>
            <select id={leaveId} className="wx-leave" value={leave === null ? "now" : String(leave)} onChange={(event) => setLeave(event.currentTarget.value === "now" ? null : Number(event.currentTarget.value))}>
              <option value="now">{t("Now")}</option>
              {leaveOptions.map((ms) => (
                <option key={ms} value={String(ms)}>
                  {dayWord(ms)}
                  {lightClock(ms)}
                </option>
              ))}
            </select>
            {sheet && <span className="wx-when">{t("{from} to {to}", { from: lightClock(sheet.startMs), to: lightClock(sheet.endMs) })}</span>}
          </div>
        )}
        {!sheet ? (
          <p className="wx-when">
            {failed ? t("The forecast is not available right now.") : t("Checking the forecast…")}
          </p>
        ) : (
          <>
            {lead ? (
              <div className={`wx-lead${lead.rank <= 2 ? " wx-urgent" : ""}`}>
                <Icon name={issueIcon(lead)} size={22} />
                <div>
                  <p className="wx-lead-line">{lead.text}</p>
                  {lead.effect && <p className="wx-effect">{lead.effect}</p>}
                  {lead.alert && (
                    <p className="wx-effect">
                      <a href={lead.alert.url} target="_blank" rel="noopener noreferrer" aria-label={nwsLinkName(lead.alert)}>
                        {t("NWS notice")}: {lead.alert.event}
                      </a>
                    </p>
                  )}
                </div>
              </div>
            ) : (
              <p className="wx-row">{t("Nothing of note in the forecast for this ride.")}</p>
            )}
            {sheet.strip && (
              <>
                <p className="wx-label">{sheet.strip.title}</p>
                <ol className="wx-strip" role="list">
                  {sheet.strip.cells.map((c) => (
                    <li key={c.at} className={c.over ? "hi" : undefined}>
                      <small>{lightClock(c.at)}</small>
                      <b>{c.value}</b>
                    </li>
                  ))}
                </ol>
              </>
            )}
            {sheet.window && (
              <p className="wx-row">
                <Icon name="clock" size={18} />
                <span>{sheet.window}</span>
              </p>
            )}
            {rest.length > 0 && (
              <details className="wx-more">
                <summary>
                  <span>{t("{count} more: {list}", { count: rest.length, list: rest.map(issueShort).join(", ") })}</span>
                  <Icon name="down" size={18} />
                </summary>
                <ul className="wx-list" role="list">
                  {rest.map((issue) => (
                    <IssueLine key={`${issue.kind}-${issue.text}`} issue={issue} />
                  ))}
                </ul>
              </details>
            )}
            <p className="wx-sources">
              <a href={RAIN_CREDIT_URL} target="_blank" rel="noopener noreferrer" aria-label={RAIN_CREDIT_NAME}>
                {t(OPEN_METEO_CREDIT)}
              </a>
              {" · "}
              {t(NWS_CREDIT)}
              {" · "}
              {t("Checked {time}", { time: lightClock(sheet.checked) })}
              {hours?.unchecked.includes("wbgt") && (
                <>
                  {" · "}
                  {t("Heat (WBGT) not available right now")}
                </>
              )}
            </p>
            <button type="button" className="secondary wx-share" onClick={share} disabled={!file}>
              <Icon name="link" size={20} />
              {t("Share image")}
            </button>
          </>
        )}
        <p className="visually-hidden" role="status">
          {said || heard}
        </p>
      </div>
    </dialog>
  );
}

