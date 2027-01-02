/**
 * The ride weather sheet as an image to share (Stephen 2026-12-03: "shareable as an image"). Drawn on the phone, as the
 * route card is (ShareCardDialog.tsx), so nothing of it reaches the server. It holds the route's own name (or none),
 * the leaving time, the issues in rank order, the time checked and the credits; never a position, the rider's place
 * along the route, or coordinates (lib/rideWeather.ts phrases places as miles along the route only).
 */

import { t } from "./i18n.ts";
import { lightClock } from "./lightTimes.ts";
import type { RideWeather } from "./rideWeather.ts";
import { endZone, startZone, wallMs } from "./zones.ts";

const DAY_MS = 86_400_000;
export const CARD_PX = 1080;
export const OPEN_METEO_CREDIT = "Forecast: Open-Meteo (CC BY 4.0)";
export const NWS_CREDIT = "Alerts and WBGT: National Weather Service";

export interface CardLines {
  title: string;
  name: string | null;
  leaving: string;
  rows: { text: string; sub?: string; lead: boolean }[];
  checked: string;
  credits: string[];
}

/** What the image says. `riding`: the sheet is for the rest of a ride under way. */
export function weatherCardLines(sheet: RideWeather, name: string | null, riding: boolean, now = Date.now()): CardLines {
  const sameDay = Math.floor(wallMs(sheet.startMs, startZone()) / DAY_MS) === Math.floor(wallMs(now, startZone()) / DAY_MS);
  const clock = lightClock(sheet.startMs);
  const leaving = riding
    ? t("Rest of the ride, {from} to {to}", { from: clock, to: lightClock(sheet.endMs, endZone()) })
    : sameDay
      ? t("Leaving today {time}", { time: clock })
      : t("Leaving {day} {time}", { day: new Date(sheet.startMs).toLocaleDateString(undefined, { weekday: "short", timeZone: startZone() }), time: clock });
  const rows = sheet.issues.map((issue, i) => ({ text: issue.text, sub: issue.alert ? t("NWS {event}", { event: issue.alert.event }) : undefined, lead: i === 0 }));
  if (sheet.window) rows.splice(Math.min(1, rows.length), 0, { text: sheet.window, sub: undefined, lead: false });
  if (rows.length === 0) rows.push({ text: t("Nothing of note in the forecast for this ride"), sub: undefined, lead: false });
  // The summary's figures after the issues, as many as fit (the drawing stops at the credits).
  for (const row of sheet.summary) rows.push({ text: `${row.label}: ${row.value}`, sub: undefined, lead: false });
  const credits = sheet.summary.some((row) => row.kind === "tide") ? [t(OPEN_METEO_CREDIT), t(NWS_CREDIT), t("Tides: NOAA")] : [t(OPEN_METEO_CREDIT), t(NWS_CREDIT)];
  return { title: t("Ride weather"), name, leaving, rows: rows.slice(0, 10), checked: t("Checked {time}", { time: lightClock(sheet.checked) }), credits };
}

/** Lines of `text` that fit `width` in the context's font. */
function wrap(ctx: CanvasRenderingContext2D, text: string, width: number): string[] {
  const out: string[] = [];
  let line = "";
  for (const word of text.split(" ")) {
    const next = line ? `${line} ${word}` : word;
    if (ctx.measureText(next).width > width && line) {
      out.push(line);
      line = word;
    } else line = next;
  }
  if (line) out.push(line);
  return out;
}

/** The square image, as the mockup lays it out; null where the browser cannot draw. */
export async function drawWeatherCard(lines: CardLines): Promise<Blob | null> {
  if (typeof document === "undefined") return null;
  const canvas = document.createElement("canvas");
  canvas.width = CARD_PX;
  canvas.height = CARD_PX;
  const ctx = canvas.getContext?.("2d");
  if (!ctx) return null;
  const font = (px: number, bold = false) => `${bold ? "700 " : ""}${px}px "Atkinson Hyperlegible", sans-serif`;
  const pad = 64;
  const inner = CARD_PX - 2 * pad;
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, CARD_PX, CARD_PX);
  ctx.textBaseline = "top";
  let y = pad;
  ctx.fillStyle = "#111827";
  ctx.font = font(60, true);
  ctx.fillText(lines.title, pad, y);
  y += 78;
  if (lines.name) {
    ctx.font = font(44, true);
    ctx.fillText(wrap(ctx, lines.name, inner)[0], pad, y);
    y += 60;
  }
  ctx.fillStyle = "#374151";
  ctx.font = font(38);
  ctx.fillText(lines.leaving, pad, y);
  y += 72;
  ctx.fillStyle = "#e5e7eb";
  ctx.fillRect(pad, y, inner, 3);
  y += 20;
  const bottom = CARD_PX - 200;
  for (const row of lines.rows) {
    ctx.font = font(38, row.lead);
    const wrapped = wrap(ctx, row.text, inner);
    const height = wrapped.length * 48 + (row.sub ? 42 : 0) + 20;
    if (y + height > bottom) break;
    ctx.fillStyle = "#111827";
    wrapped.forEach((text, k) => ctx.fillText(text, pad, y + k * 48));
    y += wrapped.length * 48;
    if (row.sub) {
      ctx.font = font(30);
      ctx.fillStyle = "#374151";
      ctx.fillText(row.sub, pad, y + 6);
      y += 42;
    }
    y += 10;
    ctx.fillStyle = "#e5e7eb";
    ctx.fillRect(pad, y, inner, 3);
    y += 14;
  }
  ctx.fillStyle = "#374151";
  ctx.font = font(30);
  ctx.fillText(lines.checked, pad, CARD_PX - 170);
  ctx.font = font(24);
  lines.credits.forEach((credit, k) => ctx.fillText(credit, pad, CARD_PX - 120 + k * 34));
  ctx.fillStyle = "#1d4ed8";
  ctx.font = font(40, true);
  ctx.textAlign = "right";
  ctx.fillText("RouteMaker", CARD_PX - pad, CARD_PX - 100);
  return new Promise((resolve) => canvas.toBlob((blob) => resolve(blob), "image/png"));
}
