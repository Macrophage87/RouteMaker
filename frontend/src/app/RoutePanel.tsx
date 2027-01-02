// The planner's Route section (moved out of App.tsx in UI-CLEANUP step 4, docs/DEVELOPMENT.md "The App.tsx
// split"), laid out as the approved UI mockup of 2026-10-11 has it (reports/v0.5.0/ui-mockup.html): the
// totals in one line with Info beside them, the stress bar, one warning line with its count, one line for
// each note, GPX, Share, Compare and Keep for offline in a row (Start and Update route are the map bar's), then one closed
// line for each fold. Go shows the same route in a few lines: the time, the distance, the stress bar, the warning line and Start. App.tsx keeps
// the state and the effects; the questions, the errors and Start ride are as they were.
import { choiceColours, choicesShownFor } from "../lib/routeChoice.ts";
import { useId, useMemo, useState, type Dispatch, type ReactNode, type RefObject, type SetStateAction } from "react";
import { GROUP_RIDE_NO_TRAILS, routeErrorShown, type BikeshareOption, type RouteError, type RouteResponse } from "../lib/api.ts";
import type { LonLat } from "../lib/geo.ts";
import { climbKnown } from "../lib/climbKnown.ts";
import { formatClimb, formatDistance, formatDuration, unbroken } from "../lib/format.ts";
import { leaveNowArrival } from "../lib/arrival.ts";
import { startMs } from "../lib/startTime.ts";
import { ON_FOOT_PRESETS, rideIdOf, type PresetId } from "../lib/presets.ts";
import { firstWordAndRest, t } from "../lib/i18n.ts";
import { heldBusyText } from "../lib/heldBusy.ts";
import { seasonalFerryLines } from "../lib/seasonalFerries.ts";
import { NOVICE_TRANSIT_CHOICES, noviceBusyFlagged, noviceFlagDetail, noviceOfferText, noviceStretchLines, noviceTripLine, noviceTripShort, type NoviceTrip } from "../lib/noviceOffer.ts";
import { makesSense, useRidePlaces } from "../lib/ridePlaces.ts";
import { segmentClass, segmentStyle, stressSegments, type StressSegment } from "../lib/stressBar.ts";
import { lightLine, type LightMark } from "../lib/lightTimes.ts";
import { distinctAlerts, weatherSaid, type WeatherReport } from "../lib/weather.ts";
import { WeatherLines } from "../WeatherLines.tsx";
import { calmSearchNote, detourLineShort, detourShort, detourView, paceText, stillPlanningSaid, movedPointsNote, noviceWalksNote, walkInNote, walkInShort } from "../lib/summary.ts";
import { isCancelKey } from "../lib/sheet.ts";
import { useStressStyle } from "../useStressStyle.ts";
import { CandidatePicker } from "../lib/candidatePicker.ts";
import { candidateRoute, candidateRows, shortRows } from "../lib/candidates.ts";
import { isStartOption, NEIGHBOUR_NAME, neighbourStarts, withoutStartOptions } from "../lib/neighbours.ts";
import { compareBlock, keepButton, type PlanCompare } from "../lib/compareBlock.ts";
import { loopNote, loopNoteShort, loopRepeatsNone } from "../lib/loop.ts";
import { mtbNotes } from "../lib/mtbMode.ts";
import { roadBikeNotice } from "../lib/roadBike.ts";
import { barrierNote } from "../lib/barriers.ts";
import { steepRoundNote } from "../lib/steepRound.ts";
import { easyMtbNote, offRoadMapNote } from "../lib/easyMtb.ts";
import { FacilityBreakdown } from "../FacilityBreakdown.tsx";
import { IntersectionList } from "../IntersectionList.tsx";
import { AvoidNotice } from "../AvoidNotice.tsx";
import { avoidItems, avoidNoticeFor } from "../lib/avoidJunctions.ts";
import type { ChartTools } from "../ElevationChart.tsx";
import { chartStops } from "../lib/chartStops.ts";
import { VIA_MARKS } from "../lib/pointKinds.ts";
import { rideStresses, ridesTogether, tripRoute, type StressOf } from "../lib/tripRides.ts";
import { chartKind, corkerFigure, corkerShort, foldName, usableProfile } from "../lib/profileChart.ts";
import { IPHONE_RIDE_LINE, rideTooLong } from "../lib/navigate.ts";
import { installState } from "../lib/installOffer.ts";
import { ridesHidden } from "../lib/nativeShell.ts";
import { noBikeLine, restOffered, rideTripOf, rideable as rideableRoute, ridesLine, walksLine } from "../lib/rideTrip.ts";
import { BikeshareNotes, BikeshareOptions } from "../BikeshareOptions.tsx";
import { BikeshareSummary } from "../BikeshareSummary.tsx";
import { LegRows } from "../LegRows.tsx";
import { CheckAlerts } from "../TransitAlerts.tsx";
import { TransitSummary } from "../TransitSummary.tsx";
import { DepartureTimer } from "../DepartureTimer.tsx";
import { LITTLE_M, drawOf, transitOf, transitTimeName, walkToTransit } from "../lib/transit.ts";
import { bikeshareOf, doorToDoor, routeCredits } from "../lib/bikeshare.ts";
import { rideSizeOf, type Dials, type Ending } from "../lib/dials.ts";
import { CAPACITY_FOLD_TITLE, capacitySummary } from "../lib/massCapacity.ts";
import { CapacityFigures, CapacityShort, CapacityStats } from "../lib/massLegend.ts";
import { outsideDcNote } from "../lib/dcBoundary.ts";
import { SaveRoute, type SaveRouteProps } from "../SaveRoute.tsx";
import { SEND_LINK_LABEL, ShareMenu, type ShareChoice } from "./ShareMenu.tsx";
import { SAVE_SHORT } from "../lib/savedRoutes.ts";
import { Fold, QuickFigures } from "../Sidebar.tsx";
import { ROUTE_FOLDS, ROUTE_FOLD_GROUP, chartFoldOpen } from "../lib/sidebar.ts";
import { SIMULATE_HINT, SIMULATE_RIDE, simulatesRides } from "../lib/startOnComputer.ts";
import { BROADCAST_ABOUT, BROADCAST_LABEL, SHARE_LABEL, SHARE_LIVE_HINT, SHARE_RIDE_HINT, SHARE_RIDE_LABEL } from "../lib/share.ts";
import { BROADCAST_HOLD_HINT } from "../lib/broadcastQr.ts";
import { useHold } from "../lib/useHold.ts";
import { SHARE_IMAGE_LABEL } from "../lib/shareCardBasics.ts";
import { EMBED_HINT, EMBED_LABEL } from "../lib/embedCode.ts";
import {
  SHARE_DELETE_AFTER_LABEL,
  SHARE_KEEP_LABEL,
  SHARE_KEEP_OPTIONS,
  SHARE_RIDE_ABOUT,
  SHARE_ROUTE_ABOUT,
  SHARE_UNTIL_DAYS,
  dayFromToday,
  type ShareKeep,
  type ShareKeepChoice,
} from "../lib/sharedRoutes.ts";
import { useCompareFocus } from "./hooks.ts";
import { calmPercent, calmWayShares, calmWaysLabel, groupRideLine, quickFigures, quietPercent, stressBarLabel, stressPlainParts, stressShortParts, surfaceGlanceParts } from "../lib/quickFigures.ts";
import { facilityRows } from "../lib/facilityBar.ts";
import { stretchEnds, worstStretches } from "../lib/worstStretches.ts";
import { junctionItems } from "../lib/intersectionMarkers.ts";
import type { WaterAlong, WaterStatus } from "../lib/waterRestrooms.ts";
import { WaterAlongList } from "../lib/waterLegend.ts";
import type { ClimbAlong } from "../lib/climbs.ts";
import { ClimbsAlongList } from "../lib/climbsLegend.ts";
import { KEEP_LABEL } from "../lib/offlineRoutes.ts";
import { facilityNoticeCount, warningsLabel } from "../lib/routeNotices.ts";
import type { AppMode } from "../lib/appMode.ts";
import type { IconName } from "../lib/iconPaths.ts";
import { Icon } from "../Icon.tsx";
import { planScoped } from "../lib/planScope.ts";
import { OLD_FIGURES } from "../lib/planFirst.ts";
import { descriptionEntries } from "../lib/routeDescription.ts";
import { PLAN_NOTE_ID } from "./PlanPanel.tsx";
import { later } from "./later.tsx";

/** The Directions fold: loaded once the map has drawn (app/later.tsx), since no route is there at first paint. */
const RouteDescription = later(
  () => import("../RouteDescription.tsx").then((m) => m.RouteDescription),
  ({ route }, failed, again) => descriptionEntries(route) && (
    <Fold title={ROUTE_FOLDS.directions.title} heading={ROUTE_FOLDS.directions.title} icon="list" name={ROUTE_FOLD_GROUP}>
      <p className="hint" role="status">
        {failed ? t("Directions did not load. Check your connection and try again.") : t("Loading…")}
      </p>
      {failed && (
        <button
          type="button"
          className="secondary"
          onClick={() =>
            // Open where they were asked for, the focus with them.
            again(() => {
              const fold = document.querySelector<HTMLDetailsElement>("details.route-description");
              if (fold) fold.open = true;
              fold?.querySelector("summary")?.focus();
            })
          }
        >
          {t("Try again")}
        </button>
      )}
    </Fold>
  ),
);

/** The route's chart: behind a tap in both modes (Plan's fold, Go's full sheet), so loaded once the app shows. */
export const ElevationChart = later(
  () => import("../ElevationChart.tsx").then((m) => m.ElevationChart),
  (_, failed) => (
    <p className="hint" role="status">
      {failed ? t("Couldn't load the graph. It needs a connection.") : t("Loading…")}
    </p>
  ),
);

export type Status =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "waiting"; seconds: number; queued?: true }
  | { kind: "ok" }
  | { kind: "error"; error: RouteError }
  | { kind: "confirm"; error: RouteError };

/**
 * Start's words, its first and the rest: "Start ride"; "Start walk" on Walk and Walk + transit, "Start run" on Run
 * (2026-11-02). "Simulate ride" on a computer (lib/startOnComputer.ts).
 */
export function startWords(route: RouteResponse): [string, string] {
  return firstWordAndRest(simulatesRides() ? SIMULATE_RIDE : route.preset === "run" ? t("Start run") : walksLine(route) ? t("Start walk") : t("Start ride"));
}

/** Plan's row under the route: Download GPX, Share (its choices: ShareMenu), Compare and Keep for offline (signed in). */
export interface RouteActionsProps {
  shown: RouteResponse;
  routedPoints: LonLat[];
  routedLoop: boolean;
  federalRoute: readonly string[];
  /** The location line (OWNER-DECISIONS 395), describing Share; "" with none. */
  linkNote: string;
  /** Opens Share as image (ShareCardDialog), a choice of Plan's Share. */
  shareImage: () => void;
  /** Copies the code that shows the route's map on another site (lib/embedCode.ts), a choice of Plan's Share. */
  copyEmbed: () => void;
  keepShown: boolean;
  keepForOffline: () => Promise<unknown>;
  keeping: boolean;
  keepSpoken: { text: string; count: number };
  /** Download GPX through the page: closures checked first, an unedited opened file as it came (v0.7.0). */
  downloadRoute: () => void;
  /**
   * The one Share's own choices (ShareMenu; the owner's call on the 2026-12-02 review): the route's link through the
   * share sheet (Plan's Share route, Go's Send link) and, Plan only, Share ride; what they did, and the link to copy by
   * hand where neither worked; Plan, signed in, how long the link is kept.
   */
  share: {
    route: () => void;
    ride: () => void;
    said: { text: string; count: number };
    box: string;
    keep: ShareKeep;
    onKeep: ((keep: ShareKeep) => void) | null;
  };
  /** Go's Save chip: saved to the account signed in, kept on this device signed out (Plan's bar does the same). */
  save: Omit<SaveRouteProps, "label" | "chip"> | null;
  /** A reopened saved route's line about today's map, with Update route; null otherwise. */
  savedNote: ReactNode;
}

/** Go's few extra controls on the route: its route card, its ride types and the Routes chip. */
export interface GoRouteControls {
  /** A Mass Ride refused outside DC (the error box's one action, in Plan too): the same points as Group Ride with trails off. */
  onGroupRideNoTrails: () => void;
  /** A trip over 124 mi (the error box's one action): Plan, with the same points. */
  onOpenPlan?: () => void;
  /** The sheet is at its smallest (peek): the route's time, Start and the stress bar only. */
  peek: boolean;
  /** The sheet is at full height (or the page is wide, with no sheet): the elevation chart shows (review F8). */
  full: boolean;
  /**
   * A Bikeshare route's options, lettered A, B, C (lib/bikeshareOptions.ts), with the one the shown plan
   * rides (-1: none yet); a press re-plans that pair. Null off Bikeshare, or with one option.
   */
  options: { list: BikeshareOption[]; picked: number; busy: boolean; onPick: (index: number) => void } | null;
  /** Novice and Nervous's offer (v0.7.0, lib/noviceOffer.ts): plan the trip on this transit ride type instead. */
  onNoviceTransit?: (preset: PresetId) => void;
  /** Each offered option's trip, found in the background as the offer shows (App), by ride type. */
  noviceTrips?: Partial<Record<PresetId, NoviceTrip>>;
  /**
   * Go's route card (Go.tsx GoRouteCard) and its ride type chips, under the time and the stress bar and above Start
   * (edit-route redesign, Stephen 2026-10-18): what the route is and how it is ridden, each one press to change.
   */
  routeCard?: ReactNode;
  rides?: ReactNode;
  /**
   * The server's later look found a calmer route than this one (lib/calmerLater.ts): its line, "Calmer route found",
   * in the calmer-route search's note's place, and Use it, which takes it. Null or left out: none found.
   */
  onCalmer?: (() => void) | null;
  /** Go's climb figure is a button (P3): it opens Ride settings at the Hills slider. Left out, the figure is text. */
  onClimb?: (opener: HTMLElement) => void;
  /** Route, while there is no route and none on its way; null otherwise. */
  onRoute?: { label: string; press: () => void } | null;
  /** The destination's name, for a route error's words ("No route to Safeway…"); null on a loop or with none. */
  place?: string | null;
  /** Go's "Add a stop" (Go.tsx GoAddStop), or null: under the route card, one tap away (Stephen 2026-10-18). */
  addStop?: ReactNode;
  /** Go's "End at the bike rack" (lib/bikeParking.ts; Stephen, 2026-11-01), or null with no rack near the end. */
  endRack?: ReactNode;
  /**
   * A tap on Go's stress bar: the map flies to the route's worst stretch (the 2026-11-12 backlog, Go item 9; it opened
   * the colour key before, the owner's P1 of 2026-10-28; the key is in Layers, as every layer's is).
   */
  onWorst?: (line: LonLat[]) => void;
}

/**
 * Novice and Nervous where only a busy road connects (v0.7.0): the road named, and beside the bike route, unasked,
 * "Own bike + transit" and "Bikeshare + transit", each a button with its one-line note (its time door to door, and
 * the busy stretch it avoids) as its description; nothing otherwise. A busy stretch kept is flagged in one line by its
 * road and length, in Plan and in Go (Stephen 2026-12-11); in Plan, why it stays behind a tap.
 */
const NoviceTransitOffer = planScoped(function NoviceTransitOffer({
  route,
  preset,
  onTake,
  trips,
  go,
}: {
  route: RouteResponse;
  preset: PresetId;
  onTake?: (preset: PresetId) => void;
  trips?: Partial<Record<PresetId, NoviceTrip>>;
  /** Go: the flag is the line alone, no fold (Go stays clean: the transit choices are its controls). */
  go: boolean;
}) {
  const text = noviceOfferText(route, preset);
  const detail = go ? null : noviceFlagDetail(route, preset);
  // Every busy stretch by name, where there is more than the one the line names (the R7 panel, Novice 2.4).
  const stretches = go ? [] : noviceStretchLines(route, preset);
  const id = useId();
  // Not offered where there is no transit or bikeshare (the owner, 2026-12-23).
  const near = useRidePlaces();
  const choices = NOVICE_TRANSIT_CHOICES.filter((choice) => makesSense(choice.preset, near));
  if (!text || !route.novice || (choices.length === 0 && !noviceBusyFlagged(route.novice))) return null;
  const note = route.novice;
  const lead = (
    <>
      <Icon name="warn" size={16} />
      <span id={id}>{text}</span>
    </>
  );
  return (
    <div className="novice-offer" role="group" aria-labelledby={id}>
      {/* A busy stretch kept (Stephen 2026-12-11: "it should be clearly flagged"): one short line, its road and length;
          in Plan, why it stays and every stretch by name on tap (the transit choices below say how to skip it). */}
      {detail ? (
        <details className="notice novice-flag">
          <summary>{lead}</summary>
          <p>{detail}</p>
          {stretches.length > 0 && (
            <ul className="novice-stretches">
              {stretches.map((line, at) => (
                <li key={at}>{line}</li>
              ))}
            </ul>
          )}
        </details>
      ) : (
        <p className="notice">{lead}</p>
      )}
      {onTake && choices.length > 0 && (
        <ul className="novice-trips">
          {choices.map((choice) => (
            <li key={choice.preset}>
              <button type="button" className="chip" aria-describedby={`${id}-${choice.preset}`} onClick={() => onTake(choice.preset)}>
                {choice.label}
              </button>
              {/* Shown short; the whole line (time, and the road it avoids) is the button's description. */}
              <span className="novice-trip-note" aria-hidden="true">
                {noviceTripShort(trips?.[choice.preset])}
              </span>
              <span id={`${id}-${choice.preset}`} className="visually-hidden">
                {noviceTripLine(trips?.[choice.preset], note)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
});

/** A route error: what went wrong and what to do (lib/api.ts routeErrorShown), with one Try again where it can help. */
const RouteErrorBox = planScoped(function RouteErrorBox({ error, errorRef, retry, goPlace, offline, onGroupRide, onPlan }: { error: RouteError; errorRef: RefObject<HTMLDivElement | null>; retry: () => void; goPlace: string | null; offline: boolean; onGroupRide: () => void; onPlan?: () => void }) {
  const shown = routeErrorShown(error, goPlace, offline);
  const titleId = useId();
  // The words are the alert, said once as they come; the box that takes the focus (App: from Go's Where to?, or back
  // from a sheet) is a group named by its title, so the focus does not read the whole error a second time (the
  // 2026-10-29 a11y review).
  return (
    <div ref={errorRef} tabIndex={-1} className={`error error-${error.kind}`} role="group" aria-labelledby={titleId}>
      {!shown.title && (
        <span id={titleId} hidden>
          {t("Route problem")}
        </span>
      )}
      <p role="alert">
        {shown.title && <strong id={titleId}>{shown.title}.</strong>} {shown.message}
      </p>
      {shown.retry && (
        <button type="button" onClick={retry}>
          {t("Try again")}
        </button>
      )}
      {error.kind === "mass-outside-dc" && (
        <button type="button" onClick={onGroupRide}>
          {t(GROUP_RIDE_NO_TRAILS)}
        </button>
      )}
      {error.kind === "very-long" && onPlan && (
        <button type="button" onClick={onPlan}>
          {t("Open Plan")}
        </button>
      )}
    </div>
  );
});

export interface RouteSectionProps {
  /** A re-plan is under way: the section is aria-busy. */
  stale: boolean;
  routeHeadingRef: RefObject<HTMLHeadingElement | null>;
  status: Status;
  announcement: string;
  slow: boolean;
  preset: PresetId;
  dials: Dials;
  /** Cargo and Tandem: the barriers this plan goes around (planDials.barrierAvoid, lib/barriers.ts). */
  barrierAvoid?: [number, number][];
  points: LonLat[];
  cancelLong: () => void;
  planButtonRef: RefObject<HTMLButtonElement | null>;
  confirmLong: () => void;
  errorRef: RefObject<HTMLDivElement | null>;
  retry: () => void;
  /** Plan's card for a trip over 124 mi (LongTripCard.tsx), in the error's place; null otherwise. */
  longTrip?: ReactNode;
  shown: RouteResponse | null;
  answer: RouteResponse | null;
  choice: number;
  aroundAvoid: boolean;
  setAroundAvoid: (around: boolean) => void;
  routedPoints: LonLat[];
  federalRoute: readonly string[];
  narrow: boolean;
  setJunctionFocus: Dispatch<SetStateAction<{ index: number; nonce: number } | null>>;
  setScrubPoint: (point: LonLat | null) => void;
  choose: (index: number) => void;
  startRide: () => void;
  /** Go's option Starts (NeighbourStarts): chooses that row of the choice and starts the ride on it. */
  startChoice?: (index: number) => void;
  /** Start pressed before Ride mode's code is in (lib/rideCodeWait.ts): shown busy while it waits. */
  startBusy?: boolean;
  /** Go: the route shown is from before a change still being planned, or one that waits for a signal; nothing starts on it. */
  startWaits?: "planning" | "offline";
  /** Broadcast, beside Start: Share ride's link (the sharer leads), then the ride. Null without a share sheet. */
  // `onHold`: held (or right-clicked), its link as a QR code (lib/broadcastQr.ts).
  broadcastRide: { onPress: () => void; onHold: () => void; note: { text: string; count: number } } | null;
  startRideRef: RefObject<HTMLButtonElement | null>;
  /** The route's own fallback map, offered above Start (RouteMapOffer.tsx); null while riding. */
  mapOffer?: ReactNode;
  rideSize: number | undefined;
  setDials: Dispatch<SetStateAction<Dials>>;
  waterStatus: WaterStatus;
  waterAlong: WaterAlong[] | null;
  addWaterStop: (item: WaterAlong) => void;
  /** The climbs the route rides (lib/climbs.ts); null with the Climbs layer off, or before they are in. */
  climbsAlong: ClimbAlong[] | null;
  /** Go or Plan (lib/appMode.ts). */
  mode: AppMode;
  /** Plan's Download GPX, Share and Keep for offline, beside Start. */
  actions: Omit<RouteActionsProps, "shown" | "routedPoints" | "federalRoute">;
  /** Bikeshare's "Choose a station" fold (NearbyStations), or nothing. */
  stations: ReactNode;
  go: GoRouteControls;
  /** The transit ride types' options and departure (TransitSummary). */
  transitControls: TransitControls;
  /** The light times on the route near dawn or dusk (lib/lightTimes.ts), leaving now or at Plan's start; empty otherwise. */
  light: readonly LightMark[];
  /** When the route shown ends leaving now, or at Plan's start time (lib/arrival.ts leaveNowArriveMs); else null. */
  arriveMs: number | null;
  /** Weather along the route, leaving now (lib/weather.ts), once checked; else null. */
  weather: WeatherReport | null;
  /** The ride weather sheet's line (WeatherSheet.tsx WeatherLead), once its hours came; it takes the weather lines' place. */
  weatherLead?: ReactNode;
  /** On a route on a beach path, its note with the day's low tides (lib/beaches.ts beachNote); else null. */
  beachText?: string | null;
  /** The planner out of reach while the page is offline: the error box says offline, the one message (P11). */
  offline?: boolean;
  /** Plan's Check a route (CheckRoute.tsx) on a route that follows an opened file; null otherwise. */
  check?: ReactNode;
  /** Plan's chart tools (ElevationChart.tsx): click to centre the map, pick a stretch and avoid it; null in Go. */
  chartTools?: ChartTools | null;
  /** Plan, the plan changed since this route was drawn: its figures dim, and a line says so. */
  edited?: PlanEdited | null;
  /** Plan's Keep to compare (lib/compareBlock.ts): its button in the row, its table under it; null in Go or while routing. */
  compare?: PlanCompare | null;
  /**
   * Plan on a phone with a route: the section in two, the ride card (RideCard.tsx) between them. "top": the numbers, the
   * warnings, the stress and the routes to choose from; "rest": GPX, Share, Compare and the folds. Left out: all in one.
   */
  part?: "top" | "rest";
}

/**
 * Plan's route card after an edit (intuitiveness review, 2026-11-21: a stray click added a via point and the card kept
 * its old figures and a live Start). Update route is the map bar's: the card has it only while the bar is away
 * (styles.css .bar-away), with the bar's own label and press.
 */
export interface PlanEdited {
  label: string;
  /** Null while the plan cannot be routed (an end removed): the card stays dimmed and says `why`. */
  onUpdate: (() => void) | null;
  /** Routing now: the button stays, pressed and busy, so the focus is not lost (the PR review's 1). */
  busy: boolean;
  why: string | null;
}

/** A transit plan's controls: plan another option, and the departure's milestones and a miss. */
export interface TransitControls {
  onPick: (key: string) => void;
  announce: (text: string) => void;
  onMissed: () => void;
  /** Ride the rest (lib/rideTrip.ts): a ride for the trip's last riding leg, after the transit. */
  onRideRest: () => void;
}

/** The planner's Route section: planning, the long-ride question, errors, the route summary and Start ride. */
export const RouteSection = planScoped(function RouteSection(props: RouteSectionProps) {
  const { stale, routeHeadingRef, status, announcement, slow, preset, dials, points, cancelLong, planButtonRef, confirmLong, errorRef, retry, shown, answer, choice, aroundAvoid, setAroundAvoid, routedPoints, federalRoute, narrow, setJunctionFocus, setScrubPoint, choose, startRide, startChoice, startBusy, broadcastRide, startRideRef, rideSize, setDials, waterStatus, waterAlong, addWaterStop, climbsAlong, mode, actions, stations, go, transitControls, light, arriveMs, weather } = props;
  const goMode = mode === "go";
  // Go's two most consequential options are Start buttons of their own above Start (RouteSummary), so Go's radio group
  // holds the router's own routes to choose from and the other options, where there are any. While a Start's is the
  // route chosen (a ride on it just ended, or its line pressed on the map), the group holds every route, so the chosen
  // one shows checked (the v0.41.0 accessibility review, S1): none checked would say no route is chosen.
  const startChosen = choice > 0 && isStartOption(candidateRoute(answer, choice)?.neighbour);
  // Go's answer comes without the later look's other calm corridors that Plan lists (App's goAnswer; Stephen, 2026-12-22).
  const goRoutes = goMode && !startChosen ? withoutStartOptions(answer) : answer;
  const pickerRows = candidateRows(goRoutes);
  const compare = props.compare ?? null;
  const { sectionRef, pressed } = useCompareFocus(compare ? `${compare.kept}-${compare.rows !== null}-${compare.edited}` : null, routeHeadingRef);
  const part = props.part;
  const summary = shown && (
    <RouteSummary
      // Keyed, so the folds stay open as a phone turns and the section around them changes (App's "route-more").
      key="summary"
      part={part}
      stations={stations}
      route={shown}
      answer={answer}
      choice={choice}
      around={aroundAvoid}
      onAround={setAroundAvoid}
      points={routedPoints}
      federal={federalRoute}
      narrow={narrow}
      onSelectJunction={(index) => setJunctionFocus((f) => ({ index, nonce: (f?.nonce ?? 0) + 1 }))}
      onScrub={setScrubPoint}
      picker={
        pickerRows === null ? null : (
          <CandidatePicker answer={goRoutes} choice={choice} onChoose={choose} colours={choicesShownFor(goMode, goRoutes) ? choiceColours(goRoutes) : null} short={part && shortRows(goRoutes)} />
        )
      }
      pickerCount={pickerRows?.length ?? 0}
      ride={{ onStart: startRide, onStartChoice: startChoice, busy: startBusy, onBroadcast: broadcastRide?.onPress ?? null, onBroadcastHold: broadcastRide?.onHold ?? null, broadcastNote: broadcastRide?.note, startRef: startRideRef, waits: props.startWaits, mapOffer: props.mapOffer }}
      rideSize={rideSizeOf({ rideSize })}
      onEnding={(ending) => setDials((d) => ({ ...d, ending }))}
      ending={dials.ending ?? "dock"}
      water={waterStatus === "ready" ? { items: waterAlong, onAddStop: addWaterStop } : null}
      climbs={climbsAlong}
      actions={{ ...actions, shown, routedPoints, federalRoute }}
      mode={mode}
      preset={preset}
      go={go}
      transitControls={{ ...transitControls, busy: stale }}
      light={light}
      beachText={props.beachText ?? null}
      arriveMs={arriveMs}
      startsMs={mode === "plan" ? startMs(dials.startAt) : null}
      weather={weather}
      weatherLead={props.weatherLead ?? null}
      check={props.check ?? null}
      chartTools={props.chartTools ?? null}
      barrierAvoid={props.barrierAvoid}
      edited={mode === "plan" ? (props.edited ?? null) : null}
      compare={compare && { ...compare, onKeep: pressed(compare.onKeep), onUse: pressed(compare.onUse), onStop: pressed(compare.onStop) }}
    />
  );
  if (part === "rest") {
    return (
      <section ref={sectionRef} aria-labelledby="route-more-heading" className="route-section">
        <h2 id="route-more-heading" className="visually-hidden">
          {t("More about the route")}
        </h2>
        {summary}
      </section>
    );
  }
  return (
    <section ref={sectionRef} aria-labelledby="route-heading" aria-busy={stale} className={goMode ? "route-section go-route" : "route-section"}>
      <h2 id="route-heading" ref={routeHeadingRef} tabIndex={-1} className={goMode || part ? "visually-hidden" : undefined}>
        {t("Route")}
      </h2>
      {/* Plan's wait is its popup (app/PlanSteps.tsx). What the route's live region says (routeStatus, outside the
          panel), shown here; a screen reader hears it there, so it is not read twice. */}
      {goMode && status.kind === "loading" && <p className="loading">{announcement}</p>}
      {goMode && status.kind === "loading" && <progress className="planning" aria-label={t("Planning the route")} />}
      <div className="status-shown" aria-hidden="true">
        {goMode && status.kind === "loading" && slow && <p className="loading">{stillPlanningSaid(preset, dials)}</p>}
        {goMode && status.kind === "waiting" && <p className="loading">{announcement}</p>}
      </div>
      {/* Read where it stands, not spoken: it never changes while shown (recheck N-new-2). */}
      {!props.longTrip && <>{status.kind === "idle" && points.length < 2 && !goMode && <p className="hint">{t("No route yet.")}</p>}</>}
      {status.kind === "confirm" && (
        <div
          className="confirm"
          role="alertdialog"
          aria-labelledby="confirm-title"
          aria-describedby="confirm-text"
          onKeyDown={(event) => {
            if (isCancelKey(event.key)) {
              event.preventDefault();
              cancelLong();
            }
          }}
        >
          <p id="confirm-title">
            <strong>{status.error.title}</strong>
          </p>
          <p id="confirm-text">{status.error.message}{" "}{t("Plan it?")}</p>
          <div className="actions">
            <button type="button" ref={planButtonRef} onClick={confirmLong}>
              {t("Plan it")}
            </button>
            <button type="button" className="secondary" onClick={cancelLong}>
              {t("Cancel")}
            </button>
          </div>
        </div>
      )}
      {props.longTrip}
      {/* In Plan a very long trip has its card, or nothing once its points changed: Route is next. */}
      {status.kind === "error" && (goMode || status.error.kind !== "very-long") && (
        <RouteErrorBox error={status.error} errorRef={errorRef} retry={retry} goPlace={goMode ? (go.place ?? null) : null} offline={props.offline === true} onGroupRide={go.onGroupRideNoTrails} onPlan={go.onOpenPlan} />
      )}
      {/* Go keeps the trip under an error (P11), or a long trip not planned: where to, and the ride types, one tap to
          try another. */}
      {(status.kind === "error" || go.onRoute) && goMode && !go.peek && go.routeCard}
      {(status.kind === "error" || go.onRoute) && goMode && !go.peek && go.rides && (
        <div className="go-route-rides">{go.rides}</div>
      )}
      {/* Nothing routes by itself now (a long trip not planned): Route, where Start ride goes. */}
      {go.onRoute && (
        <div className="actions go-start">
          <button type="button" className="start-button" onClick={go.onRoute.press}>
            <Icon name="routes" />
            {go.onRoute.label}
          </button>
        </div>
      )}
      {summary}
      {!goMode && !part && stations}
    </section>
  );
});

/**
 * Go's two most consequential options as Start buttons, in the options' own order (lib/neighbours.ts keptNeighbours;
 * first More direct and Calmer: the owner, 2026-12-14: "have a separate button for those, which state
 * the costs and benefits of those"; then "Too many words. Do a "Direct <start icon>" then show - 4 min, + 4 mi busy"
 * and "make the button one large color. Grey for more direct, green for calmer"): side by side above Start ride, each
 * one solid colour, its short name and the start icon, then its figures signed against the rider's own route
 * (lib/neighbours.ts shortTradeoff), read as its description. Its name is the name shown, then Start's own words
 * (`startLabel`, "Start ride", where the icon is), so what a rider sees is what they say (WCAG 2.5.3). One press
 * chooses the option, as a press on its line on the map does, and starts the ride on it. Above Start ride, so Start
 * ride does not move under the thumb when they come in after the route (the review's B3); nothing without them.
 * While the ride opens, the one whose route is chosen (`choice`, as its press left it) is marked busy, in Start ride's
 * place; the other is only unavailable.
 */
export const NeighbourStarts = planScoped(function NeighbourStarts({ answer, choice, onStart, busy, startLabel }: { answer: RouteResponse | null; choice: number; onStart: (index: number) => void; busy: boolean; startLabel: string }) {
  const id = useId();
  const starts = neighbourStarts(answer);
  if (starts.length === 0) return null;
  return (
    <div className="neighbour-starts">
      {starts.map(({ index, kind, short }) => (
        <button
          key={index}
          type="button"
          className={`neighbour-start neighbour-start-${kind}`}
          onClick={() => busy || onStart(index)}
          aria-busy={(busy && choice === index) || undefined}
          aria-disabled={busy || undefined}
          aria-labelledby={`${id}-name-${index} ${id}-start-${index}`}
          aria-describedby={short ? `${id}-line-${index}` : undefined}
        >
          <span className="neighbour-start-name">
            <span id={`${id}-name-${index}`}>{NEIGHBOUR_NAME[kind]}</span>
            <Icon name="play" size={16} />
            <span id={`${id}-start-${index}`} className="visually-hidden">
              {startLabel}
            </span>
          </span>
          {short && (
            <span className="neighbour-start-line" id={`${id}-line-${index}`}>
              {short}
            </span>
          )}
        </button>
      ))}
    </div>
  );
});

/**
 * Under Share in the Route file sheet: how long the shared link's exact line is kept. A year after it was last opened is the
 * default; "Until a date" shows the date, starting a month out (the owner, 2026-10-16).
 */
const ShareKeepField = planScoped(function ShareKeepField({ value, onChange }: { value: ShareKeep; onChange: (keep: ShareKeep) => void }) {
  const id = useId();
  const choose = (keep: ShareKeepChoice) =>
    onChange({ keep, deleteAfter: keep === "until" && !value.deleteAfter ? dayFromToday(SHARE_UNTIL_DAYS) : value.deleteAfter });
  return (
    <div className="share-keep">
      <label htmlFor={`${id}-keep`}>{SHARE_KEEP_LABEL()}</label>
      <select id={`${id}-keep`} value={value.keep} onChange={(event) => choose(event.target.value as ShareKeepChoice)}>
        {SHARE_KEEP_OPTIONS().map(([choice, label]) => (
          <option key={choice} value={choice}>
            {label}
          </option>
        ))}
      </select>
      {value.keep === "until" && (
        <>
          <label htmlFor={`${id}-date`}>{SHARE_DELETE_AFTER_LABEL()}</label>
          <input id={`${id}-date`} type="date" min={dayFromToday(1)} value={value.deleteAfter} onChange={(event) => onChange({ ...value, deleteAfter: event.target.value })} />
        </>
      )}
    </div>
  );
});

/**
 * The row under Plan's route: Download GPX as an icon button, then Share (ShareMenu: Share route, Share ride,
 * Share live, Share as image, Copy embed code, and how long the link is kept), Compare (Keep to compare), and Keep for offline where
 * offered (the owner's choice 8; the 2026-12-02 call folding Plan's sharing into one Share). The said lines stay outside
 * Share's list, so a press is heard however it stands. `start` is Start ride for while the map bar is away.
 */
const RouteActions = planScoped(function RouteActions(props: RouteActionsProps & { start: ReactNode; live: ShareChoice | null; compare: PlanCompare | null }) {
  const { compare, linkNote, shareImage, copyEmbed, keepShown, keepForOffline, keeping, keepSpoken, start, downloadRoute, share, live } = props;
  return (
    <div className="route-actions">
      <div className="route-actions-row">
        {start}
        <button type="button" className="secondary icon-button gpx-download" onClick={() => downloadRoute()} aria-label={t("Download GPX")}>
          <Icon name="download" />
          <span aria-hidden="true">GPX</span>
        </button>
        <ShareMenu
          className="route-share"
          choices={[
            // Share route copies the link where there is no share sheet, so no Copy link beside it.
            { key: "route", label: SHARE_LABEL(), onPress: share.route, about: SHARE_ROUTE_ABOUT() },
            // The two that start a ride together say so in a line under them (Plan only; Go's are named enough).
            { key: "ride", label: SHARE_RIDE_LABEL(), onPress: share.ride, about: SHARE_RIDE_ABOUT(), hint: SHARE_RIDE_HINT() },
            ...(live ? [{ ...live, hint: SHARE_LIVE_HINT() }] : []),
            // Its QR code's link keeps as chosen under these choices.
            { key: "image", label: SHARE_IMAGE_LABEL(), onPress: shareImage, dialog: true },
            { key: "embed", label: EMBED_LABEL(), onPress: copyEmbed, about: EMBED_HINT(), hint: EMBED_HINT() },
          ]}
          detail={share.onKeep && <ShareKeepField value={share.keep} onChange={share.onKeep} />}
          said={share.said}
          box={share.box}
          describedBy={linkNote ? "link-note" : undefined}
        />
        {compare && keepButton(compare)}
        {/* Keep for offline (signed in; signed out, Save keeps the route): its own button, no More for one item. */}
        {keepShown && (
          <button type="button" className="secondary keep-offline" onClick={() => void keepForOffline()} aria-disabled={keeping} aria-describedby="keep-offline-said">
            {KEEP_LABEL()}
          </button>
        )}
      </div>
      {keepShown && (
        <p id="keep-offline-said" className="hint keep-said" role="status">
          {keepSpoken.text}
          {keepSpoken.count % 2 === 1 ? " " : ""}
        </p>
      )}
      {linkNote && (
        <p id="link-note" className="hint link-note">
          {linkNote}
        </p>
      )}
    </div>
  );
});

/** The route's notes, one line each with an icon (the owner's choice 5), their full words behind Info. */
interface NoteLine {
  key: string;
  className: string;
  icon: IconName;
  text: string;
  /**
   * Shown in the text's place where the whole sentence runs past a phone's line (the audit's P14), and allowed to wrap
   * rather than be cut: the text stays for screen readers, and in full in Info.
   */
  short?: string | null;
  /** One button after the words (the later look's Use it). */
  action?: { label: string; onPress: () => void };
}

function noteLines(
  route: RouteResponse,
  points: LonLat[],
  light: readonly LightMark[] = [],
  goMode = false,
  barrierAvoid: readonly [number, number][] = [],
  beachText: string | null = null,
  onCalmer: (() => void) | null = null,
): NoteLine[] {
  const lines: NoteLine[] = [];
  // A point inside the National Zoo was moved to its bike racks (291(4)): shown here, and said with the route.
  // A stop or the end not open to the public is a warning, shown with the route's alerts under its totals (RouteAlerts).
  const moved = movedPointsNote({ ...route, point_notes: [] }, points);
  if (moved) lines.push({ key: "moved", className: "notice moved-points", icon: "pin", text: moved });
  // The ride stops short of a point, and the rider walks the bike the rest (the API's `walk_in`).
  const walkIn = walkInNote(route);
  if (walkIn) lines.push({ key: "walk-in", className: "notice walk-in", icon: "pin", text: walkIn, short: walkInShort(route) });
  // Novice and Nervous walk the bike past a short busy stretch on the sidewalk (v0.11.0; the API's `novice.walks`).
  const pastBusy = noviceWalksNote(route);
  if (pastBusy) lines.push({ key: "novice-walks", className: "notice walk-in", icon: "pin", text: pastBusy });
  // A Mass Ride that leaves the District (OWNER-DECISIONS 418a): shown here, and said in the route's
  // live region with the rest of the route's sentence (lib/summary.ts announceRoute).
  const outsideDc = outsideDcNote(route);
  if (outsideDc) lines.push({ key: "outside", className: "notice mass-outside-dc", icon: "warn", text: outsideDc });
  // Go has no Traffic slider to point to: its line is the short one ("2.3× as far, to skip 0.8 mi of busy roads.").
  const detour = goMode ? detourShort(route, points) : detourView(route, points);
  // In Plan a mild detour is what the route is, not a thing to act on: a plain line, amber kept for the longer ones.
  const plainDetour = !goMode && detour?.level === "note";
  if (detour) {
    lines.push({
      key: "detour",
      className: `${plainDetour ? "hint" : "notice"} detour detour-${detour.level}`,
      icon: plainDetour ? "info" : "warn",
      text: detour.text,
      short: detourLineShort(route, points, goMode),
    });
  }
  // A calmer route found after the search ran out of time (lib/calmerLater.ts): said in place of "ran out of time".
  const search = route.calm_search;
  const calm = calmSearchNote(onCalmer && search ? { ...route, calm_search: { ...search, limited: null } } : route, goMode);
  // Why it stopped short (out of time, no way round, nothing within the target) is for the rider to act on.
  const calmLimit = search?.no_fit || (search?.limited && !onCalmer);
  if (calm) lines.push({ key: calmLimit ? "calm-limit" : "calm", className: "hint calm-search", icon: "info", text: calm });
  // First of the notes: the one thing on the sheet to act on now (and at peek, RouteSummary).
  if (onCalmer) lines.unshift({ key: "calmer-found", className: "hint calmer-found", icon: "info", text: t("Calmer route found."), action: { label: t("Use it"), onPress: onCalmer } });
  const loop = !goMode && loopRepeatsNone(route) ? null : loopNote(route);
  if (loop) lines.push({ key: "loop", className: "hint loop-note", icon: "loop", text: loop, short: loopNoteShort(route) });
  // Mountain Bike (slice 6): what the trail rules could not hold, said first, then how much is trail.
  const mtb = mtbNotes(route.mtb);
  for (const text of mtb.warnings) lines.push({ key: `mtb-${text}`, className: "notice mtb-warning", icon: "warn", text });
  if (mtb.notes.length > 0) lines.push({ key: "mtb-note", className: "hint mtb-note", icon: "mtb", text: mtb.notes.join(" ") });
  // Easy MTB trails: a harder trail it could not leave, or the off-road map down (lib/easyMtb.ts).
  const easy = easyMtbNote(route);
  if (easy) lines.push({ key: "easy-mtb", className: "notice easy-mtb-warning", icon: "warn", text: easy.text, short: easy.short });
  // Gravel or Mountain Goat answered on the standard map, the off-road one not answering (lib/easyMtb.ts).
  const offRoad = offRoadMapNote(route);
  if (offRoad) lines.push({ key: "off-road-map", className: "notice easy-mtb-warning", icon: "warn", text: offRoad.text, short: offRoad.short });
  // Cargo and Tandem: an impassable barrier no way round was found for, or the barriers on the route (lib/barriers.ts).
  const barrier = barrierNote(route, barrierAvoid.map(([lon, lat]) => ({ lon, lat })));
  if (barrier) {
    lines.push(
      barrier.warn
        ? { key: "barriers", className: "notice barrier-warning", icon: "warn", text: barrier.text, short: barrier.short }
        : { key: "barriers", className: "hint barrier-note", icon: "info", text: barrier.text, short: barrier.short },
    );
  }
  // A very steep climb or descent the steep round found no way round (lib/steepRound.ts).
  const steepLeft = steepRoundNote(route);
  if (steepLeft) lines.push({ key: "steep-left", className: "notice steep-left", icon: "warn", text: steepLeft });
  // Road Bike planned on a fallback map while its own is down: the standard map for the paved-only one,
  // the paved-only map for the weekend one (lib/roadBike.ts).
  const roadBike = roadBikeNotice(route);
  if (roadBike) lines.push({ key: "road-bike", className: "notice road-bike-warning", icon: "warn", text: roadBike.text, short: roadBike.short });
  // Near dawn or dusk: where the rider will be at each light time (lib/lightTimes.ts), one line, in Go too.
  const lightText = lightLine(light);
  if (lightText) lines.push({ key: "light", className: "hint light-times", icon: "sun", text: lightText });
  // On a beach path (lib/beaches.ts; the owner, 2026-11-23): ride it at low tide, and that day's low tides.
  if (beachText) lines.push({ key: "beach", className: "hint beach-tide", icon: "info", text: beachText });
  return lines;
}

/**
 * The warning line (the owner's choice 5): the Avoid-rated junction first (AvoidNotice, an alert whose
 * whole sentence is read), with Avoid it beside it, and a count of the route's other warnings (the roads
 * best avoided, a traffic-tolerant ride, what the hills search found), listed behind it.
 */
const RouteAlerts = planScoped(function RouteAlerts({ route, answer, choice, around, onAround, points }: { route: RouteResponse; answer: RouteResponse | null; choice: number; around: boolean; onAround: (around: boolean) => void; points: readonly LonLat[] }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const others = facilityNoticeCount(route);
  const hasAvoid = avoidNoticeFor(answer, choice) !== null;
  // A stop or the end on a road not open to the public (the owner, 2026-10-29): shown and counted with the
  // warnings (the v0.15.0 end review). Said with the route (lib/summary.ts announceRoute).
  const notPublic = route.point_notes?.length ? movedPointsNote({ ...route, moved_points: [] }, points) : null;
  if (!hasAvoid && others === 0 && !notPublic) return null;
  return (
    <div className="route-alerts">
      {/* First in the route's warnings and announced first (335): the route goes through an Avoid-rated junction. */}
      {hasAvoid && answer && <AvoidNotice answer={answer} choice={choice} around={around} onAround={onAround} />}
      {notPublic && (
        <p className="note-line notice not-public-end">
          <Icon name="warn" size={16} />
          <span className="note-text">{notPublic}</span>
        </p>
      )}
      {others > 0 && (
        <>
          <button type="button" className="secondary alert-more" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
            <Icon name="warn" size={16} />
            {warningsLabel(others, hasAvoid)}
          </button>
          <div id={id} className="alert-details" hidden={!open}>
            <FacilityBreakdown route={route} part="notices" />
          </div>
        </>
      )}
    </div>
  );
});

/**
 * The stress bar and its key: patterns as well as colours, and the shares in words (312). In Go (the owner's P1,
 * 2026-10-28: "add paths and protected bike lanes to the chart") a slim strip under the bar marks the route's share on
 * a traffic-free path and on a protected lane, the line under them is plain words ("Mostly calm · 1.1 mi on paths and
 * protected lanes · busy road for 0.2 mi, worst on K Street"), and a tap on the bar flies the map to that worst stretch
 * (the 2026-11-12 backlog, Go item 9; the colour key is in Layers). Plan (`route`) shows the bar and the same plain
 * words. A screen reader still hears every share: the bar's name, and the strip's. `line` takes the key's place, or the plain words', where the ride
 * type says it its own way (Group Ride, lib/quickFigures.ts groupRideLine; the audit's P6). `ride`: the figure is one
 * ride's of a trip with more (Go's rows, LegRows.tsx), named for it. `worstOn`: the ride a tap goes to, where `route` is
 * every ride together (peek).
 */
export const StressFigure = planScoped(function StressFigure({ segments, go, line = null, route = go?.route, short, ride, worstOn = route }: { segments: StressSegment[]; line?: string | null; short?: { open: boolean; button: ReactNode }; route?: StressOf; ride?: string; worstOn?: StressOf; go?: { route: StressOf; peek: boolean; onWorst?: (line: LonLat[]) => void } }) {
  const keyHintId = useId();
  const captionId = useId();
  // A street's own name only: "worst on path" (an unnamed way's description) said nothing (intuitiveness review).
  const namedStreet = (street: string | null | undefined) => (street && /^\p{Lu}|^\d/u.test(street) ? street : null);
  const worst = useMemo(() => (worstOn ? (worstStretches(worstOn, 1)[0] ?? null) : null), [worstOn]);
  // Plan on a phone: a short line; Details opens the whole of it, which a screen reader always has.
  const brief = short && !short.open && route ? stressShortParts(route, line) : null;
  const parts = !route ? [] : line ? [line, ...surfaceGlanceParts(route.stress_spans)] : stressPlainParts(route, namedStreet(worst?.street));
  // One image to a screen reader, named with each share; the line under it says the same in text.
  const bar = (
    <div className="stress-bar" role="img" aria-label={ride ? `${ride}: ${stressBarLabel(segments)}` : stressBarLabel(segments)}>
      {segments
        .filter((s) => s.fraction > 0)
        .map((s) => (
          <span
            key={s.key}
            className={`stress-seg ${segmentClass(s)}`}
            style={{ width: `${s.fraction * 100}%`, ...segmentStyle(s) }}
            title={t("{short}: {percent}%", { short: s.short, percent: s.percent })}
          />
        ))}
    </div>
  );
  if (!go) {
    return (
      <figure className="stress stress-main" aria-labelledby="stress-figure-caption">
        <figcaption id="stress-figure-caption" className="visually-hidden">
          {t("Traffic stress along the route")}
        </figcaption>
        {bar}
        {/* No "LTS 1: 52%, ..." line under the bar (intuitiveness review, 2026-11-21): the bar, the fold's "97% quiet"
            and its one table say it. Go's line in plain words, with the unpaved riding by kind at its end. */}
        <div className={short && "stress-short"}>
          {parts.length > 0 && (
            <p className="stress-key stress-plain">
              <span aria-hidden="true">{short ? unbroken((brief ?? parts).join(" · ")) : parts.join(" · ")}</span>
              <span className="visually-hidden">{`${parts.join(", ")}.`}</span>
            </p>
          )}
          {short?.button}
        </div>
      </figure>
    );
  }
  // Painted lanes on busy roads count for neither, so the strip needs no Layers switch (lib/facilityBar.ts).
  const ways = calmWayShares(facilityRows(go.route.facility_m));
  const strip =
    ways.length > 0 ? (
      // A stress bar's border, and its colours kept in forced colours (styles.css), in the rails' colours.
      <div className="stress-bar calm-ways" role="img" aria-label={calmWaysLabel(ways)}>
        {ways.map((way) => (
          <span key={way.key} className={`stress-seg calm-way calm-way-${way.key}`} style={{ width: `${way.fraction * 100}%` }} />
        ))}
      </div>
    ) : null;
  const onWorst = worst && go.onWorst;
  return (
    <figure className="stress stress-main stress-go" aria-labelledby={captionId}>
      <figcaption id={captionId} className="visually-hidden">
        {ride ? `${ride}, ${t("Traffic stress")}` : t("Traffic stress along the route")}
      </figcaption>
      {onWorst ? (
        <button type="button" className="stress-key-button" aria-describedby={keyHintId} onClick={() => onWorst(stretchEnds(worstOn ?? go.route, worst).line)}>
          {bar}
          {strip}
        </button>
      ) : (
        <>
          {bar}
          {strip}
        </>
      )}
      {onWorst && (
        <span id={keyHintId} className="visually-hidden">
          {t("Shows the busiest stretch on the map.")}
        </span>
      )}
      {parts.length > 0 && (
        // At peek (the time, the bars and Start) it is said, not shown: the sheet fits without a scroll.
        <p className={go.peek ? "stress-key stress-plain visually-hidden" : "stress-key stress-plain"}>
          <span aria-hidden="true">{parts.join(" · ")}</span>
          <span className="visually-hidden">{`${parts.join(", ")}.`}</span>
        </p>
      )}
    </figure>
  );
});

const routeTime = (route: RouteResponse) => {
  const transit = transitOf(route);
  const bikeshare = bikeshareOf(route);
  return transit ? t("{min} min", { min: transit.minutes }) : formatDuration(bikeshare ? doorToDoor(bikeshare).seconds : route.duration_s);
};

/**
 * The route's time and arrival in the head of Plan's phone sheet, beside the Go and Plan switch. Shown there, and read
 * with the route's other figures (RouteSummary).
 */
export const SheetTime = planScoped(function SheetTime({ route, arriveMs, startsMs, old }: { route: RouteResponse; arriveMs: number | null; startsMs: number | null; old: boolean }) {
  return (
    <p className={old ? "sheet-time totals-old" : "sheet-time"} aria-hidden="true">
      <strong>{routeTime(route)}</strong>
      {arriveMs !== null && <span>{leaveNowArrival(arriveMs, undefined, startsMs).shown}</span>}
    </p>
  );
});

const climbCount = (n: number) => (n === 1 ? t("1 climb") : t("{count} climbs", { count: n }));

/** " · arrive 8:27 AM" after the route's time: when the ride ends if it starts now, as the ride shows it. */
const ArriveAt = planScoped(function ArriveAt({ arriveMs, startsMs }: { arriveMs: number; startsMs: number | null }) {
  const { shown, said } = leaveNowArrival(arriveMs, undefined, startsMs);
  return (
    <span className="route-arrive">
      <span aria-hidden="true">
        <span className="route-arrive-dot"> · </span>
        {shown}
      </span>
      <span className="visually-hidden">, {said}</span>
    </span>
  );
});

export const RouteSummary = planScoped(function RouteSummary({
  route,
  answer,
  choice,
  around,
  onAround,
  points,
  federal,
  narrow,
  onSelectJunction,
  onScrub,
  picker,
  pickerCount,
  ride,
  rideSize,
  onEnding,
  ending,
  water,
  climbs,
  actions,
  mode,
  preset,
  go,
  transitControls,
  light = [],
  beachText = null,
  arriveMs = null,
  startsMs = null,
  weather = null,
  weatherLead = null,
  check = null,
  chartTools = null,
  barrierAvoid = [],
  edited = null,
  compare = null,
  part,
  stations,
}: {
  part?: "top" | "rest";
  /** Bikeshare's "Choose a station": here with the trip, in the parted route. */
  stations?: ReactNode;
  /** Plan, the plan changed since this route: its figures dim, and its row goes. */
  edited?: PlanEdited | null;
  /** Plan's Keep to compare; null in Go. */
  compare?: PlanCompare | null;
  /** Cargo and Tandem: the barriers this plan goes around (lib/barriers.ts), [lon, lat]. */
  barrierAvoid?: readonly [number, number][];
  route: RouteResponse;
  answer: RouteResponse | null;
  choice: number;
  around: boolean;
  onAround: (around: boolean) => void;
  points: LonLat[];
  /** A Mass Ride's federal-land lines for the description (lib/federalStops.ts federalLines, item 239). */
  federal: readonly string[];
  narrow: boolean;
  /** Ride mode's Start ride (WEB-NAV-plan.md Q1): offered beside the totals and with the directions. */
  ride: { onStart: () => void; onStartChoice?: (index: number) => void; busy?: boolean; waits?: "planning" | "offline"; onBroadcast?: (() => void) | null; onBroadcastHold?: (() => void) | null; broadcastNote?: { text: string; count: number }; startRef: RefObject<HTMLButtonElement | null>; mapOffer?: ReactNode };
  onSelectJunction: (index: number) => void;
  /** The chart's scrub: the map point it reads, or null. */
  onScrub: (point: LonLat | null) => void;
  /** The routes to choose from (CandidatePicker), or null with one route. */
  picker: ReactNode;
  pickerCount: number;
  /** Mass Ride's anticipated ride size, riders (PLAN items 128, 139): the corker load's group length. */
  rideSize: number;
  onEnding: (ending: Ending) => void;
  /** The bikeshare ending asked for: the next plan's, in Plan until Update route. */
  ending?: Ending;
  transitControls?: TransitControls & { busy: boolean };
  /** Water and restrooms along the route, once loaded (listed with the map layer off too); else null. */
  water: { items: WaterAlong[] | null; onAddStop: (item: WaterAlong) => void } | null;
  /** The climbs the route rides, while the Climbs layer is on and loaded; else null. */
  climbs: ClimbAlong[] | null;
  actions: RouteActionsProps;
  mode: AppMode;
  preset: PresetId;
  go: GoRouteControls;
  /** The light times on the route near dawn or dusk (lib/lightTimes.ts): one line, the map marks' accessible form. */
  light?: readonly LightMark[];
  /** On a beach path: ride it at low tide, with the day's low tides (lib/beaches.ts beachNote); null otherwise. */
  beachText?: string | null;
  /** When the ride ends leaving now (lib/arrival.ts leaveNowArriveMs), shown after the route's time; null for none. */
  arriveMs?: number | null;
  /** Plan's start time (lib/startTime.ts), when set: the arrival is for leaving then, not now. */
  startsMs?: number | null;
  /** Weather along the route (lib/weather.ts): the NWS alerts and rain coming, with the warnings. */
  weather?: WeatherReport | null;
  /** The ride weather sheet's line (WeatherSheet.tsx), in the weather lines' place: Go under its totals, Plan here. */
  weatherLead?: ReactNode;
  /** Plan's Check a route on an opened file (CheckRoute.tsx), under the warnings; null otherwise. */
  check?: ReactNode;
  /** Plan's chart tools (ElevationChart.tsx); null in Go. A transit trip's joined chart has none. */
  chartTools?: ChartTools | null;
}) {
  useStressStyle();
  const [info, setInfo] = useState(false);
  // The routes to choose from start closed in both modes: Go's "N routes" chip opens them and the map draws them
  // anyway, so Go's half sheet fits one phone screen (the 2026-10-29 fix plan).
  const [routesOpen, setRoutesOpen] = useState(false);
  const infoId = useId();
  const routesId = useId();
  const editedId = useId();
  // Broadcast held (or right-clicked): its link as a QR code (lib/broadcastQr.ts).
  const broadcastHold = useHold(ride.onBroadcastHold);
  // Share live, as one of Share's choices (the owner's call on the 2026-12-02 review): Go's and Plan's alike, on a
  // route a ride can start on, as Start.
  const live: ShareChoice | null = ride.onBroadcast && rideableRoute(route)
    ? { key: "live", label: BROADCAST_LABEL(), about: `${BROADCAST_ABOUT()} ${BROADCAST_HOLD_HINT}`, onPress: ride.onBroadcast, hold: broadcastHold }
    : null;
  // A Mass Ride's panel is about riders per minute, in place of the LTS breakdown (OWNER-DECISIONS 325).
  const capacity = capacitySummary(route.stress_spans);
  // A transit option with no ride (P10): no stress bar (it was 100% not rated) and no distance ridden; a line says
  // which option rides instead.
  const noBike = noBikeLine(route);
  // A walk to the train, the train and more walks: the line is the first walk alone, so its length ("220 ft") and stress
  // are not the trip's, and are left out as well (2026-12-24).
  const noLine = noBike !== null || walkToTransit(route);
  // Nor are a walk's roads rated: no bar all "not rated", and no fold to say it again.
  const onFoot = ON_FOOT_PRESETS.includes(preset);
  // From the route's sections where it has them, so a half step is its own colour here as on the line.
  const segments = capacity || noLine || onFoot ? [] : stressSegments(route.stress_m, route.stress_spans);
  // A trip of two or more rides has each one's bar in its own row; at peek, with no rows, one bar of them all.
  const rides = useMemo(() => rideStresses(route), [route]);
  const together = useMemo(() => (rides && go.peek ? ridesTogether(rides) : null), [rides, go.peek]);
  const rideBar = rides
    ? (step: number, name: string) => {
        const own = rides.get(step);
        return own === undefined ? undefined : own ? <StressFigure segments={stressSegments(own.stress_m, own.stress_spans)} ride={name} go={{ route: own, peek: false, onWorst: go.onWorst }} /> : null;
      }
    : undefined;
  // Group Ride: quiet roads and its turns, in place of the shares (the 2026-10-28 audit, P6).
  const groupLine = preset === "group-ride" ? groupRideLine(route) : null;
  // Use it takes the calmer route (said once, by the app's route region: "Calmer route shown."). Its line and button
  // go with the route they offered, so the focus goes on to Start, the next step, rather than to the page.
  const onCalmer = go.onCalmer;
  const takeCalmer = onCalmer
    ? () => {
        onCalmer();
        ride.startRef.current?.focus();
      }
    : null;
  const lines = noteLines(route, points, light, mode === "go", barrierAvoid, beachText, takeCalmer);
  // On a phone no figure breaks over two lines.
  const notes = part ? lines.map((note) => ({ ...note, text: unbroken(note.text), short: note.short && unbroken(note.short) })) : lines;
  const pace = paceText(route);
  // A transit trip's rides joined (lib/tripRides.ts): the distance ridden, the climb and the chart are every ride's.
  const trip = tripRoute(route);
  const profile = usableProfile(trip);
  // The Avoid-rated junctions count with the rest, and keep the fold where the others could not be read.
  const avoidCount = avoidItems(route).length;
  const junctions = route.intersections == null ? (avoidCount > 0 ? avoidCount : null) : junctionItems(route).length + avoidCount;
  const bikeshare = bikeshareOf(route);
  // A transit ride type (lib/transit.ts): the line is the first ride; the trip, its total and its steps are `transit`.
  const transit = transitOf(route);
  const timeName = transit ? transitTimeName(transit) : !bikeshare ? t("Moving time") : doorToDoor(bikeshare).whole ? t("Door-to-door time") : t("To stop 1, not counting breaks");
  // Short: its name still says scheduled or live, and so does each train's row.
  const timeText = routeTime(route);
  // A trip that rides across a street to the train has no ride to speak of: its length is in its row (LegRows.tsx).
  const littleRide = transit !== null && !walksLine(route) && trip.distance_m < LITTLE_M;
  const timeShown = (
    <>
      {/* <bdi>: "31 min" keeps its order on a right-to-left page (DC's languages, 2026-10-28). */}
      <bdi>{timeText}</bdi>
      {arriveMs != null && <ArriveAt arriveMs={arriveMs} startsMs={startsMs} />}
    </>
  );
  const calm = mode === "go" ? calmPercent(route.stress_m) : quietPercent(route.stress_m);
  // On a Bikeshare or transit plan Start ride follows the riding leg, the line (lib/rideTrip.ts: the walk to the dock
  // and the boarding are said around it); the bike computer rule is that leg's. One Start: Go's in the sheet, Plan's in
  // the bar at the top of the map.
  const rideable = rideableRoute(route);
  const simulates = simulatesRides();
  const goMode = mode === "go";
  const [startWord, rideWord] = startWords(route);
  // "Elevation and climbs" (the mockup); a Mass Ride's three charts keep their own name.
  const elevationTitle = profile && chartKind(route) === "mass" ? foldName("mass") : ROUTE_FOLDS.elevation.title;
  // Start: the big button (Go). In a browser, short rides only; a longer one goes to a bike computer (OD 255). The phone app rides any length.
  // Plan's is the map bar's (App.tsx), which has the ref the focus comes back to; the card's shows only while a card
  // on the map takes the bar away (styles.css .bar-away).
  const start = rideable ? (
    <>
      {/* Not marked busy where the ride opening is on one of Go's option Starts: its own is (NeighbourStarts). */}
      <button type="button" className={goMode ? "start-button" : "start-button bar-away"} ref={goMode ? ride.startRef : undefined} onClick={() => { if (!ride.waits) ride.onStart(); }} aria-busy={(ride.busy && (go.peek || !isStartOption(route.neighbour))) || undefined} aria-disabled={ride.busy || ride.waits !== undefined || undefined} aria-describedby={ride.waits ? undefined : "start-ride-hint"}>
        {ride.waits === "planning" ? (
          `${t("Planning the route")}…`
        ) : (
          <>
            <Icon name="play" />
            {startWord}
            <span className={goMode ? undefined : "visually-hidden"}>{rideWord}</span>
          </>
        )}
      </button>
      {/* Share live (Broadcast, Stephen 2026-10-22) is a choice of the one Share beside Start (ShareMenu): the share
          sheet opens, and the ride starts once the link is sent, with the sharer as its leader. */}
      {/* What went wrong (the route not ready, the sheet failed, the link without its leader), shown and said. */}
      {ride.onBroadcast && (
        <p className="hint broadcast-note" role="status">
          {ride.broadcastNote?.text}
          {(ride.broadcastNote?.count ?? 0) % 2 ? " " : ""}
        </p>
      )}
    </>
  ) : null;
  // An iPhone or iPad has no RouteMaker app yet (Stephen 2026-11-13: after Android), so a ride there stops when the screen
  // locks: said in one shown line (under Start in Go), with the long-ride answer (backlog 2026-11-12, ride item 14).
  const iphone = !ridesHidden() && installState().ios;
  const startHint = rideable ? (
    simulates ? (
      <p id="start-ride-hint" className="visually-hidden start-ride-hint">
        {SIMULATE_HINT}
      </p>
    ) : iphone ? (
      // Shown on iPhone, and said with Start as the hint is elsewhere.
      <p id="start-ride-hint" className="hint start-ride-hint iphone-ride-line">
        <span className="visually-hidden">{t("Turn-by-turn directions on this phone, said as you chose.")} </span>
        {IPHONE_RIDE_LINE}
      </p>
    ) : (
      // Said with Start, not shown under it: Plan's since Stephen 2026-10-20 ("it needs to be simpler, still a wall of
      // text"), Go's since the owner's P1 (2026-10-28: it was shown on every route).
      <p id="start-ride-hint" className="visually-hidden start-ride-hint">
        {t("Turn-by-turn directions on this phone, said as you chose.")}{ridesHidden() ? "" : t(" Keep the screen on and this page in front.")}
      </p>
    )
  ) : noBike ? (
    <p className="hint no-bike-line">{noBike}</p>
  ) : !ridesLine(route) ? null : (
    <p className="hint start-ride-long">{rideTooLong(iphone)}</p>
  );
  const heldBusy = heldBusyText(route);
  const seasonal = seasonalFerryLines(route);
  const alerts = (
    <>
      <RouteAlerts route={route} answer={answer} choice={choice} around={around} onAround={onAround} points={points} />
      <NoviceTransitOffer route={route} preset={preset} onTake={go.onNoviceTransit} trips={go.noviceTrips} go={goMode} />
      {/* Trailmaxxing: a heavy-traffic road it could not get round, flagged in one line (lib/heldBusy.ts). */}
      {heldBusy && (
        <p className="notice held-busy">
          <Icon name="warn" size={16} />
          <span>{heldBusy}</span>
        </p>
      )}
      {/* A seasonal ferry it takes (lib/seasonalFerries.ts). */}
      {seasonal.map(({ text }) => (
        <p className="notice seasonal-ferry" key={text}>
          <Icon name="warn" size={16} />
          <span>{text}</span>
        </p>
      ))}
      {/* Weather along the route (Stephen 2026-10-24): the NWS alerts, each linked to its notice, and rain coming. A
          notice only: Start never waits for it. Go shows the alerts under its totals (the owner's P1), and the rain here. */}
      {weatherLead && !goMode ? weatherLead : <WeatherLines report={weather} riding={false} now={Date.now()} part={goMode ? (weatherLead ? "unchecked" : "rain") : "all"} />}
      {/* The same in words for a screen reader as it arrives, after the route (the region is always there). */}
      <p className="visually-hidden weather-status" role="status">
        {weatherSaid(weather, Date.now())}
      </p>
    </>
  );
  // A busy stretch kept on a Novice and Nervous route counts as one: at peek the totals still flag it (Stephen 2026-12-11).
  const alertCount =
    (avoidNoticeFor(answer, choice) ? 1 : 0) + facilityNoticeCount(route) + (route.point_notes?.length ? 1 : 0) + distinctAlerts(weather?.alerts ?? [], Date.now()).length +
    (noviceFlagDetail(route, preset) ? 1 : 0) +
    (heldBusy ? 1 : 0) +
    seasonal.filter((ferry) => ferry.off).length;
  // The sources once, in Info (P10): the trip's schedules are among them, so its panel no longer says them again.
  const credit = (
    <>
      <p className="route-credit">{t("Route data: {sources}.", { sources: routeCredits(route).join("; ") })}</p>
      {transit?.live && <p className="route-credit">{t("Live departures: {credit}.", { credit: transit.live.credit })}</p>}
    </>
  );
  // On a phone the routes to choose from are a line each (candidates.ts shortRows): the chosen one's full words are here.
  const chosenRow = part && candidateRows(answer)?.[choice];
  // What Info holds: the pace, the notes in full, how to reshape the line and the route's sources (the owner's choice 5).
  // Go's notes wrap on the sheet, so Info does not say them again; its sources are behind Data sources (the owner's P1).
  const infoBody = (
    <div id={infoId} className="route-info" hidden={!info}>
      {/* Go's Mass Ride: the four capacity figures, under the one line the sheet shows (P6); Plan shows them as they were. */}
      {goMode && <CapacityStats route={route} corkers={corkerFigure(route, profile, rideSize)} />}
      {(bikeshare || (transit?.scheduled && !noLine && !(rides && trip.ridePieces))) && (
        <p className="hint">{t("The distance, climb and stress are for the first ride, the line on the map. The whole trip is in its steps.")}</p>
      )}
      {chosenRow && (
        <p className="hint">
          <strong>{unbroken(chosenRow.name)}.</strong> {unbroken(chosenRow.line)}
        </p>
      )}
      {pace && <p className="hint pace">{t("Moving time at {pace}, without stops.", { pace })}</p>}
      {/* Go's sheet shows a note whole, so Info gives only the ones it shortened (P1 with P14). */}
      {notes
        .filter((note) => !goMode || note.short)
        .map((note) => (
          <p key={note.key} className="hint note-full">
            {note.text}
          </p>
        ))}
      {/* Riders often arrive by a shared link, straight into a route, and a
          phone has no hover to show the handle: say that the line moves. */}
      {/* Not in Go, where the route stays put until Edit route is open (the owner, 2026-11-21): the hint told a rider
          to drag a line that would not move (intuitiveness review, 2026-11-21). */}
      {!goMode && (
        <p className="hint reshape">
          {narrow ? t("To reshape the route, press and hold the line, then drag it.") : t("To reshape the route, drag the line.")}
        </p>
      )}
      {goMode ? (
        <details className="route-credit-fold">
          <summary>{t("Data sources")}</summary>
          {credit}
        </details>
      ) : (
        credit
      )}
    </div>
  );
  const infoButton = (
    <button type="button" className="link icon-button info-button route-info-button" aria-expanded={info} aria-controls={infoId} onClick={() => setInfo(!info)}>
      <Icon name="info" />
      {/* "Details", not "Info" (P12): Info also meant Plan's tips and the road panel. */}
      <span>{t("Details")}</span>
    </button>
  );
  const noteListOf = (shown: NoteLine[]) =>
    shown.length > 0 ? (
      <ul className="note-lines" role="list">
        {shown.map((note) => (
          <li key={note.key} className={`note-line ${note.className}`}>
            <Icon name={note.icon} size={16} />
            {note.short ? (
              <>
                <span className="note-text" aria-hidden="true">
                  {note.short}
                </span>
                <span className="visually-hidden">{note.text}</span>
              </>
            ) : (
              <span className="note-text">{note.text}</span>
            )}
            {note.action && (
              <button type="button" className="link note-action" onClick={note.action.onPress}>
                {note.action.label}
              </button>
            )}
          </li>
        ))}
      </ul>
    ) : null;
  const noteList = noteListOf(notes);
  // At peek the notes are folded away, but a calmer route found stays above Start: its one Use it, never two.
  const calmerAtPeek = noteListOf(notes.filter((note) => note.key === "calmer-found"));
  const bikeshareFold = bikeshare ? (
    // Closed in Plan as in Go (Stephen, 2026-12-27): the trip's rows are the answer, the rest is behind a tap.
    <Fold title={t("Bikeshare plan")} open={false} className="bikeshare-fold" icon="bikeshare">
      <BikeshareSummary plan={bikeshare} ending={ending} onEnding={onEnding} go={goMode} />
    </Fold>
  ) : null;

  // The trip's own ride type, not the chip last pressed: offline, a kept transit plan stands in for whatever
  // was asked (seen live: "Default trip" over a transit plan; backlog 2026-11-12).
  const tripRide = rideIdOf(route.preset ?? preset, route.dials);
  const transitFolds = transit ? (
    <TransitSummary
      plan={transit}
      preset={tripRide}
      onPick={transitControls?.onPick}
      busy={transitControls?.busy}
      onRideRest={restOffered(rideTripOf(route, points)) ? transitControls?.onRideRest : undefined}
      // A ride not routed in time has no length to add: the list's estimate then.
      rideM={transit.steps.every((step) => drawOf(step) !== "ride" || step.route_line || step.distance_m != null) ? trip.distance_m : null}
    />
  ) : null;
  // Riding the whole way is quicker: said, right under the time.
  const quicker = transit?.riding_quicker && !transit.direct && transit.bike_only_s !== null && <p className="go-quicker">{t("Quicker to ride: {time}", { time: formatDuration(transit.bike_only_s) })}</p>;

  if (goMode) {
    // Go (the approved mockup's route sheets): the time big, the distance and climb in a line, Info, the
    // stress bar, the warning line, Start, then the ride, the routes and Plan in detail. At its smallest
    // (peek) the sheet keeps the time, Start and the stress bar, and counts the warnings.
    return (
      <div className={`summary go-summary${go.peek ? " peek" : ""}`}>
        <div className={ride.waits ? "go-head totals-edited" : "go-head"}>
          <h3 className="visually-hidden">{t("Totals")}</h3>
          <dl className="stats totals go-totals">
            <div className="total-time">
              <dt className="visually-hidden">{timeName}</dt>
              <dd>{timeShown}</dd>
            </div>
          </dl>
          {!go.peek && infoButton}
          <dl className="stats totals go-totals">
            {!noLine && !littleRide && (
              <div className="stat-distance">
                <dt className="visually-hidden">{transit && !walksLine(route) ? t("Distance ridden") : t("Distance")}</dt>
                <dd>
                  <bdi>{formatDistance(trip.distance_m)}</bdi>
                </dd>
              </div>
            )}
            {go.peek && alertCount > 0 ? (
              <div className="total-alerts">
                <dt className="visually-hidden">{t("Warnings")}</dt>
                <dd>
                  <Icon name="warn" size={14} />
                  {alertCount === 1 ? t("1 alert") : t("{count} alerts", { count: alertCount })}
                </dd>
              </div>
            ) : noLine || littleRide || !climbKnown(trip) ? null : (
              // Walk, and a route planned on the phone, know no heights: no climb, rather than a wrong 0 ft.
              <div className="total-climb">
                <dt className="visually-hidden">{t("Climb")}</dt>
                <dd>
                  {/* Styled as the figure (P3): a press opens the Hills slider, for a flatter (or hillier) route. */}
                  {go.onClimb ? (
                    <button type="button" className="go-climb" onClick={(event) => go.onClimb?.(event.currentTarget)} aria-describedby="go-climb-hint">
                      <Icon name="mountain" size={14} />
                      <bdi>{formatClimb(trip.climb_m)}</bdi>
                      <span id="go-climb-hint" hidden>
                        {t("Opens the Hills setting.")}
                      </span>
                    </button>
                  ) : (
                    <>
                      <Icon name="mountain" size={14} />
                      <bdi>{formatClimb(trip.climb_m)}</bdi>
                    </>
                  )}
                </dd>
              </div>
            )}
          </dl>
        </div>
        {/* Only where riding the whole way is quicker: "Transit saves about 112 min" told a rider who chose transit what
            the time above already says (intuitiveness review, 2026-11-21). */}
        {!go.peek && quicker}
        {go.peek && calmerAtPeek}
        {/* An NWS alert, one line under the totals (the owner's P1: it sat after the ride types), red for Severe or
            Extreme; its notice behind the link. At peek the totals count it. */}
        {!go.peek && (weatherLead || <WeatherLines report={weather} riding={false} now={Date.now()} part="alerts" />)}
        {!go.peek && infoBody}
        {/* At peek the trip's panel is folded away, but an infrequent departure's countdown keeps
            running (and its milestones and a miss are still said): one compact line. */}
        {go.peek && transit?.departure && (
          <DepartureTimer
            compact
            departure={transit.departure}
            announce={transitControls?.announce}
            onMissed={transitControls?.onMissed}
          />
        )}
        {/* A trip of more than one leg, a row a leg, right under its time: what the rider does, in order. */}
        {!go.peek && <LegRows route={route} announce={transitControls?.announce} onMissed={transitControls?.onMissed} rideBar={rideBar} />}
        {together && <StressFigure segments={stressSegments(together.all.stress_m, together.all.stress_spans)} worstOn={together.worst} go={{ route: together.all, peek: true, onWorst: go.onWorst }} />}
        {!rides && segments.length > 0 && <StressFigure segments={segments} line={groupLine} go={{ route, peek: go.peek, onWorst: go.onWorst }} />}
        {!go.peek && transit && <CheckAlerts plan={transit} />}
        {/* The station options and the trip's steps after the time, distance and stress bar (the 2026-10-29 review:
            above them, they pushed the trip time off a half sheet). */}
        {!go.peek && bikeshare && <BikeshareNotes plan={bikeshare} />}
        {!go.peek && go.options && bikeshare && <BikeshareOptions options={go.options} plan={bikeshare} />}
        {!go.peek && bikeshareFold}
        {!go.peek && transitFolds}
        {!go.peek && <CapacityShort route={route} corkers={corkerShort(route, profile, rideSize)} />}
        {/* The route's warnings next, on the half sheet's first screen (Stephen 2026-11-12: answer, stress, warnings,
            stops, ride type): a rider who taps Start from there has seen a closure, rain or the sunset first. */}
        {!go.peek && alerts}
        {!go.peek && noteList}
        {/* The card, Add a stop beside it, and the bike rack under them. */}
        {!go.peek && (
          <div className="go-stop-row">
            {go.routeCard}
            {go.addStop}
            {go.endRack}
          </div>
        )}
        {!go.peek && go.rides && (
          <div className="go-route-rides">{go.rides}</div>
        )}
        {!go.peek && actions.savedNote}
        {!go.peek && picker && (
          <div className="go-chips" role="group" aria-label={t("Route options")}>
            <button type="button" className="chip go-routes-chip" aria-expanded={routesOpen} aria-controls={routesId} onClick={() => setRoutesOpen(!routesOpen)}>
              {t("{count} routes", { count: pickerCount })}
            </button>
          </div>
        )}
        {/* The elevation chart (Stephen 2026-10-13: "on Go, add an elevation chart to the map as well, even if
            relatively flat"), at the full sheet only (review F8: at half it made the sheet more than a screen), under
            the route's options; its key and tables stay in Plan. */}
        {go.full && profile && chartKind(route) !== "mass" && <ElevationChart route={trip} profile={profile} onScrub={onScrub} compact />}
        {!go.peek && picker && (
          <div id={routesId} className="go-routes" hidden={!routesOpen}>
            {picker}
          </div>
        )}
        {/* Start ride and Broadcast last, pinned to the sheet's bottom edge (sticky, styles.css), where a thumb
            reaches, at every size: at peek they were beside the totals, and Broadcast was cut off at 390 px. The
            page's one Start ride (the owner's P1, 2026-10-28: the map's bar had a second), last in the order as it
            is last on screen. */}
        {/* Always there, Start or not: Send link needs no ride (Share live comes with Start alone). */}
        <div className="actions start-ride go-start">
          {/* Above them all, so nothing under it moves as it comes in. */}
          {!go.peek && start && ride.mapOffer}
          {/* Go's two option Starts, above Start ride: they come in after the route, and above
              it Start ride stays where it is, at the sheet's bottom edge (the 2026-12-14 review, B3). */}
          {!go.peek && start && ride.onStartChoice && (
            <NeighbourStarts
              answer={answer}
              onStart={ride.onStartChoice}
              choice={choice}
              busy={ride.busy === true || ride.waits !== undefined}
              startLabel={`${startWord}${rideWord}`}
            />
          )}
          {start}
          {/* Shown "Save", named "Save route". */}
          {!go.peek && actions.save && <SaveRoute {...actions.save} shown={SAVE_SHORT()} chip />}
          {/* Go's one Share (the owner's call on the 2026-12-02 review, U1): Send link or Share live. */}
          <ShareMenu
            className="go-share"
            choices={[{ key: "link", label: SEND_LINK_LABEL(), onPress: actions.share.route }, ...(live ? [live] : [])]}
            // The location line (OWNER-DECISIONS 395): read with the choices, before the sheet opens.
            detail={actions.linkNote ? <p id="go-link-note" className="hint link-note">{actions.linkNote}</p> : null}
            said={actions.share.said}
            box={actions.share.box}
            describedBy={actions.linkNote ? "go-link-note" : undefined}
          />
          {startHint}
        </div>
      </div>
    );
  }

  // Plan on a phone with a route: the numbers, the warnings, the stress and the routes to choose from, then the ride card
  // (RideCard.tsx), then the rest. `part` left out (a computer): all in one, as below.
  const top = part === "top";
  // A trip of trains or a share bike: Go's rows, then what they leave out, closed.
  const tripRows = (transit || bikeshare) && (
    <div className="plan-trip">
      {quicker}
      <LegRows route={route} announce={transitControls?.announce} onMissed={transitControls?.onMissed} rideBar={rideBar} leaveBy />
      {transit && <CheckAlerts plan={transit} />}
      {bikeshare && <BikeshareNotes plan={bikeshare} />}
      {transitFolds}
      {bikeshareFold}
    </div>
  );
  // Not warnings, and in Details in full: how the loop comes back, a mild detour, how the search went, how much is trail.
  // The light times are no warning either, and the map has them: under the card.
  const warned = noteListOf(notes.filter((note) => !(["loop", "calm", "mtb-note", "light"].includes(note.key) || note.className.startsWith("hint detour"))));
  // On a phone the second unit (metric, or US in metric mode) is lighter, so the distance and the climb fit one line.
  const figure = (text: string) => {
    const [first, other] = text.split(" (");
    return top && other ? (
      <>
        {first} <span className="stat-other">({other}</span>
      </>
    ) : (
      text
    );
  };
  const stress = !rides && segments.length > 0 && <StressFigure segments={segments} route={route} line={groupLine} short={top ? { open: info, button: infoButton } : undefined} />;
  const totals = (
    <div className={edited ? "totals-row totals-edited" : "totals-row"}>
      <h3 className="visually-hidden">{t("Totals")}</h3>
      <dl className="stats totals">
        <div className={top ? "total-time visually-hidden" : "total-time"}>
          <dt className="visually-hidden">{timeName}</dt>
          <dd>{timeShown}</dd>
        </div>
        {/* No distance ridden or climb on a transit option with no ride (P10): "No bike on this option" says why. */}
        {!noLine && !littleRide && (
          <>
            <div className="stat-distance">
              <dt className="visually-hidden">{transit && !walksLine(route) ? t("Distance ridden") : t("Distance")}</dt>
              <dd>
                <bdi>{figure(formatDistance(trip.distance_m))}</bdi>
              </dd>
            </div>
            {climbKnown(trip) && (
              <>
                <div className="total-climb">
                  <dt className="visually-hidden">{t("Climb")}</dt>
                  <dd>
                    <span aria-hidden="true">↑ </span>
                    <bdi>{figure(formatClimb(trip.climb_m))}</bdi>
                  </dd>
                </div>
                <div className={info ? "total-descent" : "total-descent visually-hidden"}>
                  <dt className="visually-hidden">{t("Descent")}</dt>
                  <dd>
                    <span aria-hidden="true">↓ </span>
                    <bdi>{figure(formatClimb(trip.descent_m))}</bdi>
                  </dd>
                </div>
              </>
            )}
          </>
        )}
      </dl>
      {!(top && stress) && infoButton}
    </div>
  );
  const capacityStats = <CapacityStats route={route} corkers={corkerFigure(route, profile, rideSize)} />;
  if (top) {
    return (
      <div className="summary plan-top">
        {totals}
        {noBike && startHint}
        {tripRows}
        {alerts}
        {warned}
        {actions.savedNote}
        {stress}
        {infoBody}
        {capacityStats}
        {picker}
      </div>
    );
  }
  return (
    <div className="summary">
      {!part && totals}
      {!part && infoBody}
      {!part && tripRows}
      {part && stations}
      {part && check}
      {!part && (
        <>
          {capacityStats}
          {stress}
          {alerts}
          {/* Check a route (the 2026-11-13 backlog, item 3): an opened file's busiest stretches, under its warnings. */}
          {check}
          {noteList}
          {actions.savedNote}
        </>
      )}
      {part && noteListOf(notes.filter((note) => note.key === "light"))}
      {edited ? (
        // No GPX, Share or Compare for a route that no longer matches the plan (intuitiveness review, 2026-11-21).
        <div className="actions start-ride route-edited">
          {edited.onUpdate || edited.busy ? (
            <button
              type="button"
              className="update-route bar-away"
              aria-describedby={part ? PLAN_NOTE_ID : editedId}
              aria-disabled={edited.busy || undefined}
              onClick={() => {
                if (!edited.busy) edited.onUpdate?.();
              }}
            >
              <Icon name="routes" size={20} />
              {edited.label}
            </button>
          ) : (
            !part && edited.why && <p className="hint">{edited.why}</p>
          )}
          {/* On a phone it is by Reset (PlanPanel), over the figures it is about. */}
          {!part && (
            <p id={editedId} className="hint">
              {OLD_FIGURES}
            </p>
          )}
        </div>
      ) : (
        <div className="actions start-ride">
          {start && ride.mapOffer}
          <RouteActions {...actions} start={start} live={live} compare={compare} />
          {/* Plan streamline (Stephen 2026-10-17): the how-to is Start's description, out of sight; the too-long line shows. */}
          {rideable && !iphone ? <div className="visually-hidden">{startHint}</div> : !(part && noBike) && startHint}
        </div>
      )}
      {/* The kept route beside this one, after this one's own numbers. */}
      {compare && compareBlock(compare)}
      {(profile || climbs) && (
        <Fold
          title={elevationTitle}
          heading={elevationTitle}
          icon="chart"
          count={climbs && climbs.length > 0 ? climbCount(climbs.length) : null}
          // Closed by default, on a computer too (the owner's choice 7).
          open={chartFoldOpen(narrow)}
          className="elevation-fold"
          name={ROUTE_FOLD_GROUP}
        >
          {profile && <ElevationChart route={trip} profile={profile} onScrub={onScrub} rideSize={rideSize} tools={trip === route ? (chartTools ?? undefined) : undefined} stops={trip === route ? chartStops(route, points, VIA_MARKS.isVia, VIA_MARKS.iconOf) : undefined} />}
          {/* The climbs on the route (the Climbs layer's list), in this fold (the mockup's table). */}
          {climbs && <ClimbsAlongList items={climbs} headingId="climbs-along-planner-heading" level="h4" />}
        </Fold>
      )}
      {capacity && (
        // A Mass Ride's fold is about riders per minute, in place of the stress and facility figures (OWNER-DECISIONS 325).
        <Fold title={CAPACITY_FOLD_TITLE} heading={CAPACITY_FOLD_TITLE} open={ROUTE_FOLDS.facilities.open} icon="road" name={ROUTE_FOLD_GROUP}>
          <CapacityFigures route={route} />
        </Fold>
      )}
      {!capacity && !onFoot && (
        <Fold
          title={ROUTE_FOLDS.facilities.title}
          heading={ROUTE_FOLDS.facilities.title}
          open={ROUTE_FOLDS.facilities.open}
          icon="road"
          count={calm === null || noLine ? null : t("{percent}% quiet", { percent: calm })}
          className="facilities-fold"
          name={ROUTE_FOLD_GROUP}
        >
          {/* The four quick figures, first in the fold (the owner's choice 4). */}
          <QuickFigures figures={quickFigures(route, calm)} />
          <FacilityBreakdown route={route} part="figures" />
        </Fold>
      )}
      <RouteDescription route={route} fold federal={federal} />
      {junctions !== null && (
        <Fold title={ROUTE_FOLDS.junctions.title} count={junctions} heading={ROUTE_FOLDS.junctions.title} open={ROUTE_FOLDS.junctions.open} icon="junction" name={ROUTE_FOLD_GROUP}>
          <IntersectionList route={route} onSelect={onSelectJunction} />
        </Fold>
      )}
      {picker && !part && (
        <Fold title={ROUTE_FOLDS.choices.title} count={pickerCount} heading={ROUTE_FOLDS.choices.title} open={ROUTE_FOLDS.choices.open} icon="routes" name={ROUTE_FOLD_GROUP}>
          {picker}
        </Fold>
      )}
      {water && (
        // Water and restrooms along the route: one closed fold here, no longer also in Layers (the mockup's table).
        <Fold
          title={ROUTE_FOLDS.water.title}
          count={water.items?.length ?? null}
          heading={ROUTE_FOLDS.water.title}
          open={ROUTE_FOLDS.water.open}
          icon="water"
          className="water-fold"
          name={ROUTE_FOLD_GROUP}
        >
          <WaterAlongList items={water.items} onAddStop={water.onAddStop} headingId="water-along-planner-heading" level="h4" />
        </Fold>
      )}
    </div>
  );
});
