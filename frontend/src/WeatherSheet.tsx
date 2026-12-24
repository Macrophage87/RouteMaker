/**
 * The ride weather sheet (Stephen 2026-12-03): "anything weather related that affects the ride with the more urgent
 * stuff front and center", never a verdict. Opened from the weather line before Start (WeatherLead) and from Ride's
 * Weather bubble; it never opens by itself in a ride ("people can tell it's hot").
 *
 * Nearly the whole screen (Stephen 2026-12-05: "a nearly full screen popout. The most important weather should be
 * shown, but all the others should be shown as a summary, including a temperature chart"; this replaces the folded
 * "N more" row of 2026-12-03). Top to bottom: when the rider leaves (default Now; "ask for a ride start time, default
 * now"; hidden in a ride), the lead issue and what it does, the lead's figure over the ride, the easier window as a
 * fact, the other issues each a line that opens to a short description (2026-12-05), the summary of every part (air, feel, rain, wind), the temperature chart,
 * the sources, and one Share image button ("shareable as an image"). The platform's modal <dialog>: Escape and Close
 * close it, and the focus goes back to what opened it.
 */
import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { Icon } from "./Icon.tsx";
import "./weatherSheet.css";
import { t } from "./lib/i18n.ts";
import { lightClock } from "./lib/lightTimes.ts";
import { metricFirst } from "./lib/units.ts";
import { formatTempShort, issueIcon, rideWeather, type HoursReport, type Issue, type ChartBreak, type LinePoint, type TempPoint } from "./lib/rideWeather.ts";
import { drawWeatherCard, NWS_CREDIT, OPEN_METEO_CREDIT, weatherCardLines } from "./lib/weatherCard.ts";
import { ALERTS_UNCHECKED, RAIN_CREDIT_NAME, RAIN_CREDIT_URL, nwsLinkName, type WeatherAlert } from "./lib/weather.ts";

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
  /** Some alerts were not checked, or none yet: said beside the sources. */
  alertsUnchecked?: boolean;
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

/**
 * One of the other issues: its line, folded over a short description of what it does (Stephen 2026-12-05: "Make the
 * other potential hazards shown and given a short description and can be expandable").
 */
function IssueLine({ issue }: { issue: Issue }) {
  return (
    <li>
      <details className="wx-issue">
        <summary>
          <Icon name={issueIcon(issue)} size={18} />
          <span>{issue.text}</span>
          <Icon name="down" size={18} />
        </summary>
        <div className="wx-issue-about">
          {issue.about && <p>{issue.about}</p>}
          {issue.alert && (
            <p>
              <a href={issue.alert.url} target="_blank" rel="noopener noreferrer" aria-label={nwsLinkName(issue.alert)}>
                {t("NWS notice")}: {issue.alert.event}
              </a>
            </p>
          )}
        </div>
      </details>
    </li>
  );
}

const CHART_W = 280;
const CHART_H = 140;
// The left gutter holds the temperature scale (Stephen 2026-12-10: "there's no numbers on the Y axis").
const CHART_PAD = { left: 34, right: 8, top: 14, bottom: 30 };

/**
 * The temperature scale's marks, in °F, for a chart from `lo` to `hi` °F: whole steps of 1, 2, 5, 10 or 20 degrees in
 * the rider's own unit (°C where metric comes first), the smallest step that gives at most four marks.
 */
function tempTicks(lo: number, hi: number, metric: boolean): number[] {
  const toUnit = (f: number) => (metric ? ((f - 32) * 5) / 9 : f);
  const toF = (u: number) => (metric ? (u * 9) / 5 + 32 : u);
  const a = toUnit(lo);
  const b = toUnit(hi);
  const step = [1, 2, 5, 10, 20, 50].find((s) => Math.floor(b / s) - Math.ceil(a / s) + 1 <= 4) ?? 50;
  const out: number[] = [];
  for (let u = Math.ceil(a / step) * step; u <= b; u += step) out.push(toF(u));
  return out;
}

/**
 * The air by the hour as a line, with wind chill at riding speed (dashed) on cold days and WBGT (dotted) on hot ones,
 * and the break points they come near drawn across (Stephen 2026-12-05: "For temperature also put windchill an wbgt,
 * with the various break points if they are relevant"). The ride's own hours shaded, the air's low and high labelled. A picture (role img) named by its ranges; the summary above says the figures as text.
 */
function TempChart({ temps, breaks, startMs, endMs }: { temps: TempPoint[]; breaks: ChartBreak[]; startMs: number; endMs: number }) {
  const chills = temps.flatMap((p) => (p.chill === null ? [] : [{ at: p.at, f: p.chill }]));
  const wbgts = temps.flatMap((p) => (p.wbgt === null ? [] : [{ at: p.at, f: p.wbgt }]));
  const air = temps.map((p) => ({ at: p.at, f: p.f }));
  const all = [...air, ...chills, ...wbgts].map((p) => p.f).concat(breaks.map((b) => b.f));
  const lowF = Math.min(...all);
  const highF = Math.max(...all);
  const span = Math.max(4, highF - lowF);
  // At least 4 °F tall even on a flat day, so the scale always has two marks (review of #1583).
  const mid = (lowF + highF) / 2;
  const lo = mid - span * 0.62;
  const hi = mid + span * 0.62;
  const t0 = temps[0].at;
  const t1 = temps[temps.length - 1].at;
  const innerW = CHART_W - CHART_PAD.left - CHART_PAD.right;
  const innerH = CHART_H - CHART_PAD.top - CHART_PAD.bottom;
  const x = (ms: number) => CHART_PAD.left + ((Math.min(t1, Math.max(t0, ms)) - t0) / Math.max(1, t1 - t0)) * innerW;
  const y = (f: number) => CHART_PAD.top + (1 - (f - lo) / (hi - lo)) * innerH;
  // A label near an edge sits inside it, so none is cut off.
  const anchor = (at: number) => (x(at) < CHART_PAD.left + 24 ? "start" : x(at) > CHART_W - CHART_PAD.right - 24 ? "end" : "middle");
  const path = (pts: { at: number; f: number }[]) => pts.map((p) => `${x(p.at).toFixed(1)},${y(p.f).toFixed(1)}`).join(" ");
  const ends = (pts: { at: number; f: number }[]) => {
    if (pts.length === 0) return [];
    const low = pts.reduce((a, b) => (b.f < a.f ? b : a));
    const high = pts.reduce((a, b) => (b.f > a.f ? b : a));
    return Math.round(low.f) === Math.round(high.f) ? [{ ...high, top: true }] : [{ ...high, top: true }, { ...low, top: false }];
  };
  const yTicks = tempTicks(lo, hi, metricFirst());
  // Three hour labels, first, middle and last, so they never crowd on a phone.
  const ticks = [...new Set([0, Math.round((temps.length - 1) / 2), temps.length - 1])].map((k) => temps[k]);
  // Readable without sight (v0.35.1 review): the ride's window, each line's low and high with its hour, and the hour
  // each break point is first reached.
  const at = (p: { at: number; f: number }) => `${formatTempShort(p.f)} ${lightClock(p.at)}`;
  const lowHigh = (pts: { at: number; f: number }[]) => {
    const low = pts.reduce((m, p) => (p.f < m.f ? p : m));
    const high = pts.reduce((m, p) => (p.f > m.f ? p : m));
    return Math.round(low.f) === Math.round(high.f) ? formatTempShort(low.f) : t("{from} to {to}", { from: at(low), to: at(high) });
  };
  const reached = (b: ChartBreak) => (b.series === "chill" ? chills.find((p) => p.f <= b.f) : wbgts.find((p) => p.f >= b.f));
  const label = `${t("Temperature by the hour")}: ${[
    t("Ride {from} to {to}", { from: lightClock(startMs), to: lightClock(endMs) }),
    `${t("Air")}: ${lowHigh(air)}`,
    chills.length > 0 ? `${t("Wind chill")}: ${lowHigh(chills)}` : "",
    wbgts.length > 0 ? `WBGT: ${lowHigh(wbgts)}` : "",
    ...breaks.map((b) => {
      const first = reached(b);
      return first ? `${b.label} ${formatTempShort(b.f)}, ${lightClock(first.at)}` : `${b.label} ${formatTempShort(b.f)}`;
    }),
  ]
    .filter(Boolean)
    .join("; ")}`;
  const lines: { key: string; pts: { at: number; f: number }[]; name: string }[] = [
    { key: "air", pts: air, name: t("Air") },
    { key: "chill", pts: chills, name: t("Wind chill") },
    { key: "wbgt", pts: wbgts, name: "WBGT" },
  ].filter((l) => l.pts.length > 0);
  return (
    <figure className="wx-chart">
      {/* The picture's own name starts with the caption: heard once. */}
      <figcaption className="wx-label" aria-hidden="true">
        {t("Temperature by the hour")}
      </figcaption>
      <svg viewBox={`0 0 ${CHART_W} ${CHART_H}`} role="img" aria-label={label}>
        <rect className="wx-chart-ride" x={x(startMs)} y={CHART_PAD.top} width={Math.max(2, x(endMs) - x(startMs))} height={innerH} />
        {yTicks.map((f) => (
          <g key={f} className="wx-chart-tick">
            <line x1={CHART_PAD.left} x2={CHART_W - CHART_PAD.right} y1={y(f)} y2={y(f)} />
            <text x={CHART_PAD.left - 4} y={y(f) + 4} textAnchor="end">
              {formatTempShort(f)}
            </text>
          </g>
        ))}
        {breaks.map((b) => (
          <g key={`${b.series}${b.f}`} className={`wx-chart-break wx-chart-break-${b.series}`}>
            <line x1={CHART_PAD.left} x2={CHART_W - CHART_PAD.right} y1={y(b.f)} y2={y(b.f)} />
            <text x={CHART_PAD.left + 2} y={y(b.f) - 3}>
              {`${formatTempShort(b.f)} ${b.label}`}
            </text>
          </g>
        ))}
        <line className="wx-chart-axis" x1={CHART_PAD.left} x2={CHART_W - CHART_PAD.right} y1={CHART_PAD.top + innerH} y2={CHART_PAD.top + innerH} />
        {lines.map((l) => (
          <g key={l.key}>
            <polyline className={`wx-chart-line wx-chart-${l.key}`} points={path(l.pts)} />
            {/* The air's low and high labelled; the other lines' figures are in the summary, and labels would crowd. */}
            {(l.key === "air" ? ends(l.pts) : []).map((p) => (
              <text key={p.at} className="wx-chart-value" x={x(p.at)} y={p.top ? y(p.f) - 6 : y(p.f) + 15} textAnchor={anchor(p.at)}>
                {formatTempShort(p.f)}
              </text>
            ))}
          </g>
        ))}
        {ticks.map((p) => (
          <text key={p.at} className="wx-chart-hour" x={x(p.at)} y={CHART_H - 6} textAnchor={anchor(p.at)}>
            {lightClock(p.at)}
          </text>
        ))}
      </svg>
      {lines.length > 1 && (
        <ul className="wx-chart-key" aria-hidden="true">
          {lines.map((l) => (
            <li key={l.key}>
              <svg width="22" height="8" viewBox="0 0 22 8">
                <line className={`wx-chart-line wx-chart-${l.key}`} x1="1" x2="21" y1="4" y2="4" />
              </svg>
              {l.name}
            </li>
          ))}
        </ul>
      )}
    </figure>
  );
}

export function WeatherSheet({ open, hours, failed, points, paceMs, alerts, alertsUnchecked = false, plannedStartMs = null, riding = false, name = null, onClose, children }: WeatherSheetProps) {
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
    const lines = weatherCardLines(sheet, name, riding);
    if (alertsUnchecked) lines.checked += ` · ${ALERTS_UNCHECKED}`;
    void drawWeatherCard(lines).then((blob) => {
      if (live && blob) setFile(new File([blob], "ride-weather.png", { type: "image/png" }));
    });
    return () => {
      live = false;
    };
  }, [open, sheet, name, riding, alertsUnchecked]);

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
                  {lead.about && <p className="wx-effect">{lead.about}</p>}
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
              <ul className="wx-list" role="list">
                {rest.map((issue) => (
                  <IssueLine key={`${issue.kind}-${issue.text}`} issue={issue} />
                ))}
              </ul>
            )}
            {sheet.summary.length > 0 && (
              <>
                <p className="wx-label">{t("Summary")}</p>
                <dl className="wx-summary">
                  {sheet.summary.map((row) => (
                    <div key={row.kind}>
                      <dt>{row.label}</dt>
                      <dd>{row.value}</dd>
                    </div>
                  ))}
                </dl>
              </>
            )}
            {sheet.temps.length > 0 && <TempChart temps={sheet.temps} breaks={sheet.breaks} startMs={sheet.startMs} endMs={sheet.endMs} />}
            <p className="wx-sources">
              <a href={RAIN_CREDIT_URL} target="_blank" rel="noopener noreferrer" aria-label={RAIN_CREDIT_NAME}>
                {t(OPEN_METEO_CREDIT)}
              </a>
              {" · "}
              {t(NWS_CREDIT)}
              {" · "}
              {hours?.tide && (
                <>
                  {t("Tides: NOAA")}
                  {" · "}
                </>
              )}
              {t("Checked {time}", { time: lightClock(sheet.checked) })}
              {alertsUnchecked && (
                <>
                  {" · "}
                  {ALERTS_UNCHECKED}
                </>
              )}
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

