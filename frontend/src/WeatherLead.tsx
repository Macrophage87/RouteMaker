import { Icon } from "./Icon.tsx";
import { t } from "./lib/i18n.ts";

/**
 * The line before Start (Go under the totals, Plan with the warnings): the lead issue and "+N", the whole line one button
 * that opens the sheet. On a day with nothing of note, a quiet line with the air at the start, so the sheet (its Leaving
 * time and Share image) is still one press from Start (Stephen 2026-12-03: "available when starting the ride").
 */
export function WeatherLead({ line, temp, urgent, onOpen }: { line: { text: string; more: number } | null; temp: string | null; urgent: boolean; onOpen: () => void }) {
  if (!line && temp === null) return null;
  return (
    <button type="button" className={line ? `weather-lead${urgent ? " weather-lead-urgent" : ""}` : "weather-lead weather-lead-quiet"} aria-haspopup="dialog" onClick={onOpen}>
      <Icon name={line ? "warn" : "weather"} size={18} />
      <span className="note-text">{line ? line.text : t("Weather: {temp} at the start", { temp: temp ?? "" })}</span>
      {line && line.more > 0 && (
        <span className="weather-more">
          <span aria-hidden="true">+{line.more}</span>
          <span className="visually-hidden">, {t("{count} more", { count: line.more })}</span>
        </span>
      )}
      <Icon name="chev" size={18} />
    </button>
  );
}
