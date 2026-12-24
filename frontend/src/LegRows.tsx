/**
 * Go's trip of more than one leg (transit, Bikeshare), one row a leg: its icon, where it takes the rider, its time, and
 * a small line only where that helps (which way the train goes, the bikes at the dock). A real list, read in riding
 * order. The full steps stay behind their fold (TransitSummary.tsx, BikeshareSummary.tsx).
 */
import type { BikesharePlan, RouteResponse, TransitPlan } from "./lib/api.ts";
import { DepartureTimer } from "./DepartureTimer.tsx";
import { Icon } from "./Icon.tsx";
import { dockCountWords, laterHeading } from "./lib/bikeshare.ts";
import { clockOf, sourceWord, wallClockOf } from "./lib/departure.ts";
import { formatDuration } from "./lib/format.ts";
import type { IconName } from "./lib/iconPaths.ts";
import { t } from "./lib/i18n.ts";
import { legWords, stepIcon } from "./lib/transit.ts";
import { linesMark } from "./lib/transitMarks.ts";

interface LegRow {
  icon: IconName;
  title: string;
  time: string;
  /** Under the time: whether a clock time is live or from the timetable. */
  source?: string;
  hint?: string;
}

const walkTo = (place: string | null) => (place ? t("Walk to {place}", { place }) : t("Walk to your destination"));
const rideTo = (place: string | null) => (place ? t("Ride to {place}", { place }) : t("Ride to your destination"));

function transitRows(plan: TransitPlan): LegRow[] {
  const rows: LegRow[] = [];
  let boarded = false;
  plan.steps.forEach((step, index) => {
    // A station's way in and out is in the full steps.
    if (step.mode === "enter" || step.mode === "exit") return;
    const to = step.to?.replace(/^the stop at /, "") ?? null;
    const icon = stepIcon(step);
    if (step.mode === "walk" || step.mode === "take") rows.push({ icon: "walk", title: walkTo(to), time: formatDuration(step.seconds) });
    else if (step.mode === "ride" || step.mode === "bikeshare") rows.push({ icon, title: rideTo(to), time: formatDuration(step.seconds) });
    else {
      const departure = plan.departure?.step === index ? plan.departure : null;
      const line = linesMark(step.system, step.lines, step.mode, legWords()).spoken;
      const next = departure && (departure.next_at ? t("Next after that: {time} {source}.", { time: clockOf(departure.next_at), source: sourceWord(departure) }) : t("No later one within the hour."));
      rows.push({
        icon,
        title: to ? t("{line} to {place}", { line, place: to }) : line,
        time: departure ? clockOf(departure.departs_at) : step.departs ? wallClockOf(step.departs) : step.every_min ? t("every {min} min", { min: step.every_min }) : formatDuration(step.seconds),
        source: departure || step.departs ? sourceWord(departure ?? step) : undefined,
        // The first train's next departures, live where WMATA has them, name its direction too.
        hint: (!boarded && step.live?.text) || [step.toward && t("Toward {place}", { place: step.toward }), next].filter(Boolean).join(" · "),
      });
      boarded = true;
    }
  });
  return rows;
}

function bikeshareRows(plan: BikesharePlan): LegRow[] {
  const { start, end } = plan;
  const later = plan.later ?? [];
  // A trip with stops: these rows go to stop 1, then one row for each later trip.
  const last = later.length > 0 || plan.later_note ? t("Stop {number}", { number: 1 }) : null;
  const rows: LegRow[] = [];
  if (plan.walk_start) {
    rows.push({
      icon: "walk",
      title: walkTo(start.kind === "free_bike" ? t("the e-bike parked outside a dock") : start.name),
      time: formatDuration(plan.walk_start.duration_s),
      hint: start.kind === "dock" ? dockCountWords(start, plan.bike, true) : undefined,
    });
  }
  const docked = end.kind === "dock";
  rows.push({ icon: "bikeshare", title: rideTo(docked ? end.name : last), time: formatDuration(plan.ride_s), hint: docked ? dockCountWords(end, plan.bike, false) : undefined });
  if (plan.walk_end) rows.push({ icon: "walk", title: walkTo(last), time: formatDuration(plan.walk_end.duration_s) });
  for (const trip of later) rows.push({ icon: "bikeshare", title: laterHeading(trip.stop), time: formatDuration(trip.total_s) });
  return rows;
}

export function LegRows({ route, announce, onMissed }: { route: Pick<RouteResponse, "transit" | "bikeshare">; announce?: (text: string) => void; onMissed?: () => void }) {
  const { transit, bikeshare } = route;
  const rows = transit ? transitRows(transit) : bikeshare ? bikeshareRows(bikeshare) : [];
  return (
    <>
      {/* The rows give the departure; here only a close or missed one's notice, its milestones still said. */}
      {transit?.departure && <DepartureTimer noticeOnly departure={transit.departure} announce={announce} onMissed={onMissed} />}
      {/* One leg is the time above, said again. The role: Safari drops an unmarked list's. */}
      {rows.length > 1 && (
        <ol className="leg-rows" role="list" aria-label={t("Your trip")}>
          {rows.map((row, index) => (
            <li key={index}>
              <Icon name={row.icon} />
              <strong>{row.title}</strong>{" "}
              <span className="leg-time">
                {row.time}
                {row.source && <span className="hint"> {row.source}</span>}
              </span>
              {row.hint && <span className="hint leg-hint"> {row.hint}</span>}
            </li>
          ))}
        </ol>
      )}
    </>
  );
}
