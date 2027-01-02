/**
 * A trip of more than one leg (transit, Bikeshare) in Go and in Plan, one row a leg: its icon, where it goes, its time, and
 * a small line only where that helps (which way the train goes, the bikes at the dock). A real list, read in riding
 * order. The full steps stay behind their fold (TransitSummary.tsx, BikeshareSummary.tsx).
 */
import { Fragment, type ReactNode } from "react";
import type { BikesharePlan, RouteResponse, TransitPlan, TransitStep } from "./lib/api.ts";
import { DepartureTimer } from "./DepartureTimer.tsx";
import { Icon } from "./Icon.tsx";
import { bikeLabel, dockCountWords, laterHeading } from "./lib/bikeshare.ts";
import { boardZone, clockOf, countdown, sourceWord, wallClockAt, wallClockOf } from "./lib/departure.ts";
import { formatDistance, formatDuration } from "./lib/format.ts";
import type { IconName } from "./lib/iconPaths.ts";
import { t } from "./lib/i18n.ts";
import { LITTLE_M, atChange, drawOf, legWords, parkWords, stepIcon, stopName } from "./lib/transit.ts";
import { linesMark } from "./lib/transitMarks.ts";
import { clockIn } from "./lib/zones.ts";
import { TransitAlerts, TransitWarnings } from "./TransitAlerts.tsx";

interface LegRow {
  icon: IconName;
  title: string;
  time: string;
  /** Under the time: whether a clock time is live or from the timetable. */
  source?: string;
  /** Its parts, a dot between them. */
  hint?: (string | false | null | undefined)[];
  /** A bike ride's step in the trip, for its own stress bar. */
  ride?: number;
}

const walkTo = (place: string | null) => (place ? t("Walk to {place}", { place }) : t("Walk to your destination"));
const rideTo = (place: string | null) => (place ? t("Ride to {place}", { place }) : t("Ride to your destination"));

/** The live train after the one taken: the step's next trains, in minutes from when WMATA was read. */
function nextLive(plan: TransitPlan, step: TransitStep): { time: string; line?: string | null } | null {
  const read = Date.parse(plan.live?.as_of ?? "");
  if (!step.live || !step.departs || !Number.isFinite(read)) return null;
  const zone = boardZone(step);
  const clocks = step.live.minutes.map((minutes) => clockIn(read + minutes * 60_000, zone));
  const at = clocks.indexOf(wallClockOf(step.departs, undefined, zone));
  const line = step.live.lines?.[at + 1];
  return at >= 0 && clocks[at + 1] ? { time: clocks[at + 1], line: line === step.line ? null : line } : null;
}

/**
 * "Leave by 3:42 PM": when to set off to be at the first train or bus as it leaves, down to the minute. Null where that
 * one has no time of its own, and while its countdown shows (cutting it close).
 */
function leaveByText(plan: TransitPlan, index: number): string | null {
  const step = plan.steps[index];
  const departs = step.departs ? wallClockAt(step.departs, Date.now(), boardZone(step)) : null;
  if (departs === null || (plan.departure?.step === index && countdown(plan.departure, Date.now()).close)) return null;
  const way = plan.steps.slice(0, index).reduce((sum, before) => sum + before.seconds + before.wait_s, 0);
  return t("Leave by {time}", { time: clockIn(departs - way * 1000) }).replaceAll(" ", "\u00a0");
}

function transitRows(plan: TransitPlan, lineM: number | undefined, leaveBy: boolean): LegRow[] {
  const rows: LegRow[] = [];
  const rideM = (step: TransitStep) => (step.route_line ? lineM : step.distance_m) ?? 0;
  const rides = plan.steps.filter((step) => drawOf(step) === "ride");
  const first = plan.steps.findIndex((step) => drawOf(step) === "transit");
  // The time's line above has the length of a trip's one ride, where it has a real one.
  const own = rides.length > 1 || rides.reduce((sum, step) => sum + rideM(step), 0) < LITTLE_M;
  plan.steps.forEach((step, index) => {
    const icon = stepIcon(plan.steps, index);
    // A station's way in and out is in the full steps; leaving your own bike there is a leg of the trip.
    if (step.parks_bike) rows.push({ icon, title: parkWords(plan.steps, index), time: formatDuration(step.seconds) });
    if (step.mode === "enter" || step.mode === "exit") return;
    const to = step.to ? stopName(step.to) : null;
    if (step.mode === "walk") rows.push({ icon: "walk", title: walkTo(to), time: formatDuration(step.seconds) });
    else if (step.mode === "take") {
      const hint = [step.bike && bikeLabel(step.bike), step.counted_now && t("check on arrival")];
      rows.push({ icon: "walk", title: walkTo(to), time: formatDuration(step.seconds), hint });
    } else if (step.mode === "ride" || step.mode === "bikeshare")
      rows.push({ icon, ride: index, title: rideTo(to), time: formatDuration(step.seconds), hint: [own && rideM(step) >= 10 && formatDistance(rideM(step))] });
    else {
      const departure = plan.departure?.step === index ? plan.departure : null;
      const named = (lines: readonly string[]) => linesMark(step.system, lines, step.mode, legWords()).spoken;
      const line = named(step.line ? [step.line] : step.lines);
      const after = departure ? departure.next_at && { time: clockOf(departure.next_at), line: departure.next_line } : nextLive(plan, step);
      const clock = departure ? clockOf(departure.departs_at) : (step.departs ?? step.first_train);
      // WMATA's minutes end after a few trains: the last of them is not the last train.
      const every = clock && step.every_min ? t("every {min} min", { min: step.every_min }) : null;
      const next = after ? `${t("Next {time}", { time: after.time }).replaceAll(" ", "\u00a0")}${after.line ? ` (${named([after.line])})` : ""}` : (departure ?? step).source === "live" ? every : departure && t("No later one within the hour.");
      rows.push({
        icon,
        title: to ? t("{line} to {place}", { line, place: to }) : line,
        time: departure && clock ? clock : clock ? wallClockOf(clock, undefined, boardZone(step)) : step.every_min ? t("every {min} min", { min: step.every_min }) : formatDuration(step.seconds),
        source: departure || step.source ? sourceWord(departure ?? step) : undefined,
        hint: [step.toward && t("Toward {place}", { place: stopName(step.toward) }), next, leaveBy && index === first && leaveByText(plan, index)],
      });
    }
  });
  return rows;
}

function bikeshareRows(plan: BikesharePlan): LegRow[] {
  const { start, end } = plan;
  const later = plan.later ?? [];
  // With no counts of the system the plan's note says so, once.
  const counted = plan.counts_published !== false;
  // A trip with stops: these rows go to stop 1, then one row for each later trip.
  const last = later.length > 0 || plan.later_note ? t("Stop {number}", { number: 1 }) : null;
  const rows: LegRow[] = [];
  if (plan.walk_start) {
    rows.push({
      icon: "walk",
      title: walkTo(start.kind === "free_bike" ? t("the e-bike parked outside a dock") : start.name),
      time: formatDuration(plan.walk_start.duration_s),
      hint: [counted && start.kind === "dock" && dockCountWords(start, plan.bike, true)],
    });
  }
  const docked = end.kind === "dock";
  rows.push({ icon: "bikeshare", title: rideTo(docked ? end.name : last), time: formatDuration(plan.ride_s), hint: [counted && docked && dockCountWords(end, plan.bike, false)] });
  if (plan.walk_end) rows.push({ icon: "walk", title: walkTo(last), time: formatDuration(plan.walk_end.duration_s) });
  for (const trip of later) rows.push({ icon: "bikeshare", title: laterHeading(trip.stop), time: formatDuration(trip.total_s) });
  return rows;
}

/**
 * `rideBar`: a trip of two or more bike rides, whose stress bars are each in its ride's row; null for a ride whose
 * stress is not known, which is said; undefined for one too short to have any. `leaveBy`: Plan's one line more, when to
 * leave for the first train or bus, where it is timed.
 */
export function LegRows({ route, announce, onMissed, rideBar, leaveBy = false }: { route: Pick<RouteResponse, "transit" | "bikeshare"> & Partial<Pick<RouteResponse, "distance_m">>; announce?: (text: string) => void; onMissed?: () => void; rideBar?: (step: number, name: string) => ReactNode; leaveBy?: boolean }) {
  const { transit, bikeshare } = route;
  const rows = transit ? transitRows(transit, route.distance_m, leaveBy) : bikeshare ? bikeshareRows(bikeshare) : [];
  return (
    <>
      {transit && <TransitWarnings plan={transit} parked />}
      {/* The rows give the departure; here only a close or missed one's notice, its milestones still said. */}
      {transit?.departure && <DepartureTimer noticeOnly departure={transit.departure} change={atChange(transit)} announce={announce} onMissed={onMissed} />}
      {transit && <TransitAlerts plan={transit} />}
      {/* One leg is the time above, said again. The role: Safari drops an unmarked list's. */}
      {rows.length > 1 && (
        <ol className="leg-rows" role="list" aria-label={t("Your trip")}>
          {rows.map((row, index) => {
            const bar = row.ride === undefined ? undefined : rideBar?.(row.ride, row.title);
            const unknown = bar === null && (transit?.steps[row.ride!].seconds ?? 0) > 0 && t("busy roads unknown");
            // Each part keeps its own order on a right-to-left page.
            const hint = [...(row.hint ?? []), unknown].filter((part): part is string => !!part);
            return (
              <li key={index}>
                <Icon name={row.icon} />
                <strong>{row.title}</strong>{" "}
                <span className="leg-time">
                  <bdi>{row.time}</bdi>
                  {row.source && <span className="hint"> {row.source}</span>}
                </span>
                {hint.length > 0 && (
                  <span className="hint leg-hint">
                    {hint.map((part, i) => (
                      <Fragment key={part}>
                        {i > 0 ? " · " : " "}
                        <bdi>{part}</bdi>
                      </Fragment>
                    ))}
                  </span>
                )}
                {bar}
              </li>
            );
          })}
        </ol>
      )}
    </>
  );
}
