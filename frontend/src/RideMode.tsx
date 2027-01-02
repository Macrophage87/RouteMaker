/**
 * Ride mode (WEB-NAV-plan.md; OWNER-DECISIONS 255, 434, 465): follow a planned route on a phone with the
 * screen on and the page in front. The engine is lib/navigate.ts; the outputs, the throttle and the wake
 * lock are lib/rideOutput.ts; the one position watch is lib/rideWatch.ts. This component wires them to
 * the screen:
 *
 * - The cue card: the next turn, flagged junction or stop, its distance (US units first, metric in
 *   brackets) and the API's sentence for it. Not a live region: it changes with every fix.
 * - To go: distance, time and arrival clock time to the next stop and to the end, at the rider's pace against the route's (lib/arrival.ts).
 * - Two live regions of its own, polite for advance cues and assertive for "now", leaving the route
 *   and arrival; each repeats the count trick so the same sentence twice is said twice. A cue never
 *   moves the focus.
 * - Where am I? (a button, and the W or C key): said on demand, outside the throttle; it re-centres the map too (the two
 *   buttons merged, the owner, 2026-10-20).
 * - Off route: re-planned automatically after the gate (plan Q5), or "Keep the planned route", which
 *   shows the way back. A fixed route (`fixed`: a link shared as a ride, or a Mass Ride or Group Ride not shared as a route)
 *   is never re-planned on its own: everyone on it stays on the same line, and the way back is shown instead. A re-plan never touches the plan in the address bar (plan Q2): it is the ride's
 *   own route, held here and in App's ride state only.
 * - Large text (the owner, 2026-10-20; it replaced Big text): the card half the screen, the turn as big as fits, the map
 *   below; its button in More (and the T key) and Settings' switch are the one choice; heading-up (track-up by default since v0.7.0); and
 *   Road closed ahead and End ride always in view at the top of the card (since v0.9.0; the Settings bubble beside More,
 *   the last side button, opens the ride's settings under that row), with Undo after End ride. End ride part way leaves the plan starting where the rider is.
 * - The map along the route, kept for dead spots (lib/corridor.ts, N5), and Log for 311 with the place in
 *   the route's street names (lib/report311.ts, lib/report311Log.ts; N6; OWNER-DECISIONS 369, 465).
 * - The side buttons (the owner, 2026-10-17: "Remove that bottom part when routing by default. instead put
 *   these as circle icons on the side"): Where am I? (re-centring too), Share live while the ride is shared, Detour (water, restroom, food, repair or a search, lib/detourSearch.ts), on a share bike the dock button with the time undocked
 *   (lib/rideDock.ts), 311 anywhere on the route, and More; each a round icon with its name for screen readers, its menu
 *   opening beside it. More opens a row of bubbles beside it (2026-10-26: "just expanded as more bubble buttons, not in
 *   settings"): Large text, Share live (2026-10-24: "Let people broadcast from a ride"), the route's changes (Less traffic and Fewer hills, one step down the traffic or hills slider and a new
 *   route from here, lib/rideEase.ts), the graphs, the weather and
 *   Settings, the ride's settings opening as a popup over the map. The bottom panel shows only when it
 *   has something to say or ask: GPS and screen notes, off route, Ride the rest.
 *   Answers asked for (Where am I?, a detour's progress) show for a few seconds by the buttons.
 *
 * Privacy (plan section 7): positions stay in memory for the ride; nothing is stored or logged; the only
 * ones sent are a re-plan's start point and, when the rider asks for the nearest water or restroom, the
 * search's own (POST /api/nearest), each in a POST body, as planning with "Use my location" sends it.
 */
import { NEXT_LEG } from "./lib/tripStops.ts";
import { BROADCAST_HOLD_HINT } from "./lib/broadcastQr.ts";
import { useHold } from "./lib/useHold.ts";
import { Fragment, useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore, type CSSProperties, type FocusEvent, type PointerEvent } from "react";
import { HoldTimer } from "./lib/holdTimer.ts";
import { leftStretch, rejoinsFirst, startsWayBack, steadyPoint, toStartRoute, wayBackRoute, wayBackShown } from "./lib/rejoin.ts";
import { fetchOfflineNetwork, offlineWayBackRoute, type OfflineNetwork } from "./lib/offlineWayBack.ts";
import { ridePacks } from "./lib/openPacks.ts";
import { OFFLINE_RECHECK_MOST_MS, OFFLINE_RECHECK_MS, dockedOffline, releaseOfflinePack } from "./lib/offlinePlan.ts";
import { OUT, answerOrOut, outKind, plannerOut, plannerReachable } from "./lib/plannerOut.ts";
import {
  ON_DETOUR_SAID,
  ON_STANDARD_SAID,
  ROAD_CLOSED_FINDING,
  ROAD_CLOSED_NAME,
  ROAD_CLOSED_TEXT,
  ROAD_CLOSED_NO_PLACE,
  closedAhead,
  closedUntil,
  onOtherLine,
  withClosed,
} from "./lib/roadClosed.ts";
import { MTB_DONE_FINDING, MTB_DONE_NAME, MTB_DONE_NO_PLACE, MTB_DONE_TEXT, mtbTrailAhead } from "./lib/mtbDone.ts";
import { askTwice, requestRoute, requestStations, unreached, type ErrorKind, type RouteResponse, type RouteResult } from "./lib/api.ts";
import { VIA_MARKS, drawnLegs, plannedStopNumbers, stopNames, viaIndices, type RideStopMark } from "./lib/pointKinds.ts";
import { PAGE_NOTES, type NoteIcon } from "./lib/routeNotes.ts";
import {
  RESTART_AUTO_M,
  detourButtonName,
  insteadLabel,
  insteadName,
  insteadSaid,
  markDoneJumps,
  markedDoneSaid,
  restartKept,
  restartReplanSaid,
  restartSaid,
  restartStops,
  restartUnchanged,
  skipOnLine,
  withStopBack,
  followsOrder,
  stopBackSaid,
  undoDropsReplan,
  UNDO_ON_NOTE,
  inOrder,
  madeNextOrder,
  madeNextSaid,
  pickedFirst,
  withoutStop,
  type RestartStop,
} from "./lib/rideStops.ts";
import { RestartStopsDialog } from "./RestartStopsDialog.tsx";
import { RideStopCard } from "./RideStopCard.tsx";
import { STOP_PIN_HINT } from "./rideStopPin.ts";
import { STOP_DETAILS_REGION, firstLine, nextStopButtonName, skippedSaid, stopOfCount, stopsSkippedSaid } from "./lib/rideStopSpot.ts";
import { START_FIRST_SAID, START_REACHED_SAID, StartFirstDialog, startAsk as startAskWords, type AboardKind } from "./StartFirstDialog.tsx";
import { SuddenClosureDialog, type SuddenAsk } from "./SuddenClosureDialog.tsx";
import { REMIND_M, WATCH_MS, closedAheadSaid, closuresStamp, lineFromIndex, newWatchState, watchStep, watchedOf, type Watched } from "./lib/closureWatch.ts";
import { checkClosures } from "./lib/closureCheck.ts";
import { STILL_BRAKING_MS, STILL_MS, stillAnchor, stillAtLight, type StillAnchor } from "./lib/gpsStill.ts";
import { keepLeftRide, keepLeftRideDocked, keepLeftRidePast, keepLeftRideReplans, keepLeftRideStation, rideReplans, seeLeftRide, unseeLeftRide, type RideReplans } from "./lib/rideResume.ts";
import { partyOf, type Bike, type Dials } from "./lib/dials.ts";
import { haversineM, type LonLat } from "./lib/geo.ts";
import { GpsMark } from "./GpsMark.tsx";
import { placeLetter } from "./lib/letteredPlaces.ts";
import type { PresetId } from "./lib/presets.ts";
import { isMassRide } from "./lib/massCapacity.ts";
import { quickestOrder, requestStopOrder, type StopOrderResult } from "./lib/stopOrder.ts";
import { formatDistance, formatDistanceOneUnit, formatDuration, spokenDistance, unitsFirst } from "./lib/format.ts";
import { subscribeUnits, units } from "./lib/units.ts";
import { arrivalClock, atPace, paceFactor, paceStart, paceStep, type PaceTrack } from "./lib/arrival.ts";
import { cueParts, shortStreets } from "./lib/cueShown.ts";
import { keptUntilSaid, steepBeside, walkBeside } from "./lib/rideCues.ts";
import { blazeName, withBlaze } from "./BlazeChip.tsx";
import { jogArrowPath } from "./lib/jogArrow.ts";
import { rideLightCorner } from "./lib/lightTimes.ts";
import { LOCATE_MESSAGES } from "./lib/geolocation.ts";
import { IosLocationHelp } from "./IosLocationHelp.tsx";
import {
  ARRIVE_M,
  POOR_FIX_M,
  offThreshold,
  OFF_SURE_M,
  GPS_WEAK_SAID,
  weighFix,
  CUE_SHEET_SAID,
  cueSheet,
  cueSheetAfterMs,
  cueSheetShown,
  CUE_SHEET_CHECK_MS,
  type GpsWeakness,
  REPLAN_FAILED,
  REPLAN_FOUND,
  REPLAN_NO_AHEAD,
  isStartUTurn,
  saidLater,
  REPLAN_NO_SIGNAL,
  FALLBACK_MODE,
  FALLBACK_OFF,
  REPLAN_OFFLINE,
  REPLAN_REJOIN,
  REPLAN_REJOIN_AHEAD,
  REPLAN_FINDING,
  REPLAN_STILL_WAITING,
  crossArrow,
  nextAction,
  replanKept,
  endsOnStart,
  nextStopShown,
  ADVANCE_MIN_M,
  viaSkippedNote,
  replanTold,
  rideModel,
  secondsBetween,
  startState,
  startsAway,
  START_M,
  START_NEAR_M,
  stopsAhead,
  stopPointIndex,
  toGo,
  withWalkOn,
  pointAt,
  stretchAt,
  wayBack,
  wrongWay,
  closureAt,
  END_HELD_MS,
  TURN_BACK,
  wayRidden,
  compassWord,
  withoutFullStop,
  arrivedShown,
  snap,
  heldProgressM,
  voidsAutoReplan,
  CUE_SHEET_SHOWN,
  type Cue,
  type RideEvent,
  type RideFix,
  type RideModel,
  type RideState,
  endWords,
  ARRIVED_SAID,
  OFF_ROUTE_KEPT_SAID,
} from "./lib/navigate.ts";
import { planAfterEnd, loopShapePoint, shapesHome, viaOnLine } from "./lib/replanning.ts";
import { whereAmI, whereAmIShown } from "./lib/whereAmI.ts";
import { type EstimateGround, estimateStep, weakNoteAfterMs } from "./lib/estimate.ts";
import { legFocusOf, leftNearStop, lingerStep, nearStopsStep, type Linger } from "./lib/nearStops.ts";
import { replanFromM, skippableVia, viaSkipLimitS, viaSkipWorth, UTURN_START, type UTurnState, uturnAheadOnly, uturnStep, setsOffBack, withUTurn, ReplanGate, replanHeld } from "./lib/replanning.ts";
import { IconArt, useIconStyle } from "./app/iconArt.tsx";
import { statsPause, statsStart, statsStep, withClosedStretch, type RideStats } from "./lib/rideStats.ts";
import {
  Announcer,
  RIDE_TEXT_BUTTON,
  ScreenWake,
  chimeOf,
  phoneKind,
  toScreenReader,
  readRideIconsOnly,
  toVoice,
  wakeSaid as wakeWords,
  type RidePrefs,
  type RideTextSize,
  type Said,
} from "./lib/rideOutput.ts";
import { ScreenSleepNote } from "./ScreenSleepNote.tsx";
import { BatteryNote } from "./BatteryNote.tsx";
import { RAIL_INSET_PX, railLeastPx, useRailFitMoves } from "./lib/railFit.ts";
import type { SimRide } from "./lib/simWindow.ts";
import { FAILURE_SHOWN_AFTER_MS, WAITING_FOR_GPS, failureShown, handOver, readOnce, rideWatchOptions, watchRide, type RideGeoEnv } from "./lib/rideWatch.ts";
import { HEARTBEAT_MAX_SPEED_MS, PAUSE_CHECK_MS, PausedFixes, STAY_MISSED_MS, beatKeepsGps, heartbeatFix, movedFromPause, rideStayPausedSaid, stayStep, stayedLong, type Stay } from "./lib/ridePause.ts";
import { rideBuzz, rideGeoEnv, rideWake, ridesHidden, showTurnCard, speaksAloud } from "./lib/nativeShell.ts";
import { cardAtM, noteCard, turnCard } from "./lib/turnCard.ts";
import { stationCard, transitTurnCard, type BoardingNext } from "./lib/transitCard.ts";
import { RidePip, pageOutOfSight, useCornerWindow } from "./RidePip.tsx";
import { cueMark } from "./lib/cueTone.ts";
import { rideCueLog } from "./lib/cueRecorder.ts";
import {
  DETOUR_BUSY,
  DETOUR_FULL,
  DETOUR_HELP,
  NO_FIX_YET,
  STILL_SEARCHING,
  detourPoints,
  detourRowShown,
  nearbyText,
  requestNearest,
  type Nearby,
} from "./lib/nearest.ts";
import {
  DETOUR_CHOICES,
  DETOUR_SEARCH_BUTTON,
  DETOUR_SEARCH_HINT,
  DETOUR_SEARCH_LABEL,
  DETOUR_SUMMARY,
  detourFindingSaid,
  detourLettered,
  findDetour as searchDetour,
  type DetourAsk,
  type DetourDeps,
  type DetourFound,
  type DetourKind,
} from "./lib/detourSearch.ts";
import { detourShowName, detourShownSaid } from "./lib/showOnMap.ts";
import type { FoodPlace } from "./lib/food.ts";
import type { NearestPlace } from "./lib/nearest.ts";
import type { RepairPlace } from "./lib/repair.ts";
import { NEXT_RACK_TEXT, arrivalRacks as racksOnArrival, rackPoint, rideNextRackLine, type BikeRack, type RackNear } from "./lib/bikeParking.ts";
import type { WaterPoint } from "./lib/waterRestrooms.ts";
import type { TrailMiles } from "./lib/trailMiles.ts";
import { WATER_CAUTION } from "./lib/waterRestrooms.ts";
import { corridorWorry, type PrefetchResult } from "./lib/corridor.ts";
import { copyCorridor, endCorridor, keepCorridor } from "./lib/corridorStore.ts";
import { lastRideAdopter } from "./lib/offlineKeep.ts";
import { blockOf, rescueRideFocus, type RideBlock } from "./lib/rideFocus.ts";
import { REPORT_MAYBE_SENT, REPORT_SENT, report311Enabled, sendReport311, reportPlace, type ReportKind } from "./lib/report311.ts";
import { entryText } from "./lib/report311Checklist.ts";
import { kindShown, report311Log, type LogEntry } from "./lib/report311Log.ts";
import { RIDE_311_NAME, RIDE_311_TEXT, Ride311Menu, ride311Shown } from "./lib/ride311.ts";
import { WINTER_SENT_EVENT } from "./lib/winterLevels.ts";
import { useIceAhead } from "./lib/iceAhead.ts";
import { RIDE_WINTER_NAME, RideWinterMenu, Snowflake, sendWinterReport, winterReportNear, winterSaid, type WinterLevel } from "./lib/rideWinter.ts";

import {
  DOCKED_SHOWN,
  DOCK_NAME,
  DOCK_WAYS,
  LEFT_DOCK_M,
  RESTART_TIME,
  TIME_RESTARTED,
  dockAt,
  dockButtonName,
  dockedSaid,
  docksAround,
  dockFinding,
  fetchDocks,
  findDock,
  CHOSEN_STILL_MS,
  DOCKED_M,
  stillAtLength,
  stillStep,
  undockedMinutes,
  undockedShown,
  undockedWarning,
  warningDue,
  dockShown,
  DOCK_UNAVAILABLE,
  type DockWay,
  type Still,
} from "./lib/rideDock.ts";
import { keepLeftRideBike } from "./lib/rideResume.ts";
import { DOCK_WATCH_MS, DROPOFF_NEAR_M, askWalkOn, dockKey, dockRunOut, dropoffFullSaid, findWatched, leftWords, NEAR_DOCK_M, NEXT_DOCK_FINDING, NEXT_DOCK_NONE, pickupOutSaid, tripDockedAt, walkOnFrom, walkOnOf, walkOnTo, watchedLeg, watchPath, type WatchedDock } from "./lib/dockWatch.ts";
import { Icon } from "./Icon.tsx";
import { TOPO_LINES_LABEL, setTopoLines, topoArchive, useTopoLines } from "./lib/topoLines.ts";
import { TOPO_LINES_ROW_UNAVAILABLE } from "./lib/terrainSection.ts";
import { DepartureTimer } from "./DepartureTimer.tsx";
import { clockOf, stationNow, stillAhead, vehicleName } from "./lib/departure.ts";
import { NextVehicleLine } from "./NextVehicleLine.tsx";
import type { VehicleMark } from "./lib/nextVehicle.ts";
import { EASE_AT_END, EASE_NAME, EASE_SAME, EASE_SHOWN, easeFinding, eased, sameLine, type Ease } from "./lib/rideEase.ts";
import { RING, junctionPaths, ringPaths, type JunctionShape } from "./lib/junctionShape.ts";
import { NOTHING_DISMISSED, NO_ALERTS, RIDE_WEATHER_MS, dismissWeather, nothingSaid, weatherNews, weatherPoints, weatherToShow } from "./lib/weather.ts";
import { useWeather } from "./useWeather.ts";
import { useRideHours } from "./useRideHours.ts";
import { WeatherSheet } from "./WeatherSheet.tsx";
import { linePoints, shorePoints } from "./lib/rideWeather.ts";
import { WeatherLines } from "./WeatherLines.tsx";
import {
  RIDE_REST,
  RIDE_REST_FINDING,
  approachWords,
  legDials,
  shareBikeOf,
  rodeDirt,
  restAutoReady,
  restFrom,
  REST_NEAR_M,
  restNear,
  restReadySaid,
  stopReachedSaid,
  withFinish,
  type RestAnswer,
  type RideTrip,
  walkLineTurns,
} from "./lib/rideTrip.ts";
import { OFF_DOCK_M, WALKED_OFF_M, arrivedAt, dockLeaveStep, goneIn, tripRideStart, tripStep, type DockLeave } from "./lib/tripRide.ts";
import { GET_OFF_SHOWN_MS, STATION_QUIET_MS, gettingOff, missedNow, missedSaid, onAnother, onwardFrom, gpsQuietHere, walkLeft, walkOverdue, onwardActive, onwardResumed, onwardStart, onwardStep, onwardWhere, rideWhere } from "./lib/onwardFollow.ts";
import type { OnwardPart, OnwardState } from "./lib/onward.ts";
import { OFF_AT_START, arrivalLongPast, awayFromLine, clearlyOff, hushed, nextStopNow, startsPastTrains, quietly, stationOfParts, stationQuietStart, stationQuietStep, type FromStation, type OffAt } from "./lib/stationQuiet.ts";
import { carriesOn, trainArrivesAt } from "./lib/carryOn.ts";
import { OFF_ROUGH_MS, OFF_TRAIN_START, TRAIN_SPEED_MS, clearOfTrack, offForSure, offStep, offTrainStep, type OffTrain } from "./lib/offTrain.ts";
import { lowPowerOnBoard, onBoardPath, STALE_MS, type OnBoardPath } from "./lib/onBoard.ts";
import { maybeAboard, offLeg, onBoardFrom } from "./lib/onBoardStep.ts";
import { LIVE_RIDE_MS, liveStop, trainsDue, withTrains } from "./lib/liveRide.ts";
import { requestStationTimes, TIMES_TTL_MS } from "./lib/stationTimes.ts";
import { BOARDING_MS, TRIP_CHECK_MS } from "./lib/tripCheck.ts";
import { nextWalkTurn, walkModel, walkTurnLine } from "./lib/walkCues.ts";
import { METRO_EXITS } from "./lib/railData.ts";
import { exitAt } from "./lib/stationExit.ts";
import { BoardingCard, OnBoardCard } from "./OnBoardCard.tsx";
import { fullStop, t } from "./lib/i18n.ts";
import { ratedDotFill, ratedLevelText } from "./lib/ratedDot.ts";
import { railWord } from "./lib/railWords.ts";
import { countText } from "./lib/rideGroup.ts";
import type { SeeEveryone } from "./app/useSeeEveryone.ts";
import { SeeEveryoneButton } from "./SeeEveryoneButton.tsx";
import { AheadGraph, aheadLeastPx } from "./AheadGraph.tsx";
import {
  CHECKING_CLOSURES,
  CLOSURE_SLOW_MS,
  RIDE_ENDED_FROM_HERE_NOTE,
  RIDE_ENDED_NO_FIX_NOTE,
  RIDE_ENDED_SAID,
  RIDE_STARTED,
  RUN_STARTED,
  START_NOTE_MS,
  VOICE_ON,
  WALK_STARTED,
  primeRideVoice,
  rideVoice,
  startRideGesture,
  voiceTurnedOn,
  type EndedPlan,
  type EndedRiding,
  type RideView,
} from "./rideStart.ts";
import { RideSettingsFields } from "./RideSettingsFields.tsx";
// Shown by App as a ride ends, and in this file's code so it is on the phone by then.
export { RideSummaryCard } from "./RideSummaryCard.tsx";
// Moved out so App and Settings need not load this file at once (src/rideStart.ts); still exported from here.
export {
  CHECKING_CLOSURES,
  CLOSURE_SLOW_MS,
  RIDE_ENDED_FROM_HERE_NOTE,
  RIDE_ENDED_NO_FIX_NOTE,
  RIDE_ENDED_SAID,
  RIDE_STARTED,
  RUN_STARTED,
  START_NOTE_MS,
  VOICE_ON,
  WALK_STARTED,
  RideSettingsFields,
  primeRideVoice,
  rideVoice,
  startRideGesture,
  voiceTurnedOn,
  type EndedPlan,
  type EndedRiding,
  type RideView,
};
import { ContrastRow, ThemeSetting, UnitsSetting } from "./DisplaySettings.tsx";
import type { DockInfo } from "./lib/bikeshareDocks.ts";
import { RideDockActions } from "./RideDockActions.tsx";
import { RebalanceDockCard, type DockAsk } from "./RebalanceDockCard.tsx";
import { DOCK_AWAY_M, DOCK_CHOOSE_LEDE, DOCK_FINDING, DOCK_NONE_NEEDS, DOCK_ROUTE_FAILED, dockChoices, dockChosenSaid, dockReachedSaid, dockRouting, type DockChoice, type RebalanceDocked } from "./lib/rebalanceDock.ts";
import { showAllOnMap } from "./stressStyle.js";
import { zoneAt, type Zone } from "./lib/zones.ts";
import { AHEAD_NAME, AHEAD_WORD, aheadNoRoom, aheadOff, aheadOn, aheadViews, readAhead, writeAhead, RIDER_OFF_ROUTE_M, RIDERS_REACH_M, type AheadView } from "./lib/aheadGraph.ts";

/** The bottom panel's padding and top edge (styles.css .ride-controls), and the graph's margin under it. */
const SHEET_CHROME_PX = 21;
const AHEAD_MARGIN_PX = 4;
/** How far past the least room for a graph the room must go before the graph comes or goes. */
const AHEAD_HYSTERESIS_PX = 6;
/** The panel's side padding, and the graph's widest (styles.css .ride-controls, .ride-ahead). */
const SHEET_SIDES_PX = 28;
const AHEAD_MAX_W = 520;

/** The top row's words made smaller a step at a time where a word does not fit (the owner, 2026-10-31), to at most half size. */
const TOP_FIT_STEP = 0.05;
/** How long after End MTB a tap on Go round, now in its place, is taken as the same press (our default, unmeasured). */
const DOUBLE_TAP_MS = 1000;
const TOP_FIT_MIN = 0.5;
/** The smallest the top row's words go to keep each button on one line, before they take two at full size (our default, unmeasured). */
const TOP_ONE_LINE_MIN = 0.8;

/** The always-visible End ride button's words (the owner, 2026-10-16: "add a method of ending navigation"). */
export const END_RIDE_NAME = t("End ride");
/** Its words on a walk. */
export const END_WALK_NAME = t("End walk");
/** Its words on a run. */
export const END_RUN_NAME = t("End run");
/** The least a long instruction shrinks to at normal text, from its own size (styles.css .cue-text, 1.5rem): the ride's
 *  20 px for street names (the owner, 2026-10-20); longer still, its second line ends in "…". */
const CUE_TEXT_MIN_PX = 20;
/** Its words once arrived, filled (the UI review, 2026-10-28); the name goes on with End ride. */
export const RIDE_DONE_TEXT = t("Done");
/**
 * ", 8 min · 6:42 AM" after a distance to go: the minutes and the clock time of arrival (the owner, 2026-10-26: "Add
 * estimated clock time of arrival to the ride." and "Stops too"). "about" and "arriving about" are for screen readers
 * only: fewer words on screen (the owner, 2026-10-20), every word for speech, and still an estimate.
 */
function TimeToGo({ seconds, nowMs, zone }: { seconds: number; nowMs: number; zone?: Zone }) {
  return (
    <>
      , <span className="visually-hidden">{t("about")} </span>
      {formatDuration(seconds)}
      <span aria-hidden="true"> · </span>
      <span className="visually-hidden">{t(", arriving about")} </span>
      <span className="ride-arrive">{arrivalClock(nowMs, seconds, undefined, zone)}</span>
    </>
  );
}

/** End ride is a slide to end until the rider has arrived (the owner, 2026-10-19: "Add a swipe confirmation on ending the ride unless at the destination"). */
export const SLIDE_TO_END = t("Move it to the end to end the ride");
/** The keys that move a range: only these count as a step of End ride's slide. */
const SLIDE_KEYS = new Set(["ArrowRight", "ArrowUp", "ArrowLeft", "ArrowDown", "PageUp", "PageDown", "Home", "End"]);
/** End ride's slide left part way goes back after this long. */
const SLIDE_BACK_MS = 4_000;
/** Said and shown when End ride is tapped rather than slid. */
export const SLIDE_TO_END_HINT = t("Slide right to end the ride.");
/** The words on End ride's slide (and End roam's): what to do, its name for screen readers keeping what it ends. */
export const SLIDE_TO_END_LABEL = t("Slide to end");
/**
 * The last side button opens these, under the top row (the owner, 2026-10-16: "the buttons to change the settings seem
 * hidden"; a gear in the rack since v0.9.0): since 2026-10-24 More, the route's changes above the settings (Stephen:
 * "put options like skip a stop, lower traffic and hills in an expansion with settings").
 */
export const RIDE_SETTINGS_TEXT = t("More");
/** The words under Less traffic and Fewer hills in More (the UI review, 2026-10-28); their names stay EASE_NAME. */
export const EASE_WORD: Record<Ease, string> = { calmer: t("Calmer"), flatter: t("Flatter") };
export const RIDE_MORE_NAME = t("More: large text, share live, change the route, and ride settings");
/** Topo lines from Ride settings (Stephen 2026-10-26: "In the ... section allow topo lines to be toggled on and off during a ride"): Map layers' own switch (lib/topoLines.ts). */
export const RIDE_TOPO_ON = t("Topo lines on.");
export const RIDE_TOPO_OFF = t("Topo lines off.");
export const RIDE_TOPO_OFFLINE = t("Topo lines need a connection.");
export const RIDE_SETTINGS_TITLE = t("Ride settings");
export const RIDE_CHANGE_TITLE = t("Change the route");
/** Broadcast on the ride screen (Stephen 2026-10-24: "Let people broadcast from a ride"): Plan's and Go's Broadcast, the ride already going. */
/** The name starts with the word shown under the button (P12, WCAG 2.5.3). */
export const RIDE_BROADCAST_NAME = t("Share live");
/** More > Riders: the riders panel, its count now on Broadcast. */
export const RIDERS_NAME = t("Riders");
/** The plan End ride leaves, without the ride's own via points (a loop's shape point, VIA_MARKS.shape): only the rider's. */
export function withoutShapes(ended: EndedPlan): EndedPlan {
  return ended && typeof ended === "object" ? { points: ended.points.filter((p) => !VIA_MARKS.isShape(p)) } : ended;
}
/** How long the 311 line ("Logged for 311: Pothole.") stays (review F4); held the same way. */
export const SAID_311_MS = 8_000;
/** Said when a 311 pick has no place on the route yet. */
export const NO_PLACE_311 = t("Not logged: waiting for GPS.");
/** Said when it is picked off the route: a report is placed along it. */
export const OFF_ROUTE_311 = t("Not logged: you are off the route.");
/** Said when a problem is logged: "Logged for 311: Pothole." */
export function loggedSaid(entry: LogEntry): string {
  return t("Logged for 311: {kind}.", { kind: kindShown(entry.kind) });
}

/** A stop marked done and undone, to go back into a re-route (lib/rideStops.ts withStopBack): it, and the plan's order then. */
interface StopBack {
  point: LonLat;
  order: readonly LonLat[];
}
/** Undo on the "Marked … done." note (the 2026-12-13 review): the stop, the note, and what Done changed, to put back. */
interface DoneMark {
  stop: RideStopMark;
  said: string;
  order: readonly LonLat[];
  jumped: boolean;
  reorder: boolean;
  /** The ticket of the re-route Done or Skip asked at once (replanTicket), null if none: the only one its Undo drops. */
  ticket: number | null;
  /**
   * Make next's (no stop passed over): the stop made next before it, and the order then due, to put back; `order`, the
   * one it made due, so its Undo drops only a re-route asked in that order.
   */
  next?: { made: LonLat | null; due: readonly LonLat[] | null; was: LonLat | null; wasStop: RideStopMark | null; order: readonly LonLat[] };
}

/**
 * A short-lived message's timer (lib/holdTimer.ts) with the handlers that hold it: while the focus is inside, or a
 * mouse is over it (a touch's emulated hover is not a hover: it would hold the message until the next tap).
 */
function useHoldTimer(ms: number, onDone: () => void) {
  const done = useRef(onDone);
  done.current = onDone;
  const timer = useRef<HoldTimer | null>(null);
  if (timer.current === null) timer.current = new HoldTimer(ms, () => done.current());
  useEffect(() => () => timer.current?.stop(), []);
  const hold = useMemo(
    () => ({
      onFocus: () => timer.current?.focus(true),
      onBlur: (event: FocusEvent<HTMLElement>) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) timer.current?.focus(false);
      },
      onPointerEnter: (event: PointerEvent<HTMLElement>) => {
        if (event.pointerType === "mouse") timer.current?.hover(true);
      },
      onPointerLeave: (event: PointerEvent<HTMLElement>) => {
        if (event.pointerType === "mouse") timer.current?.hover(false);
      },
    }),
    [],
  );
  return { timer: timer.current, hold };
}
/** Hidden this long, the watch stops (privacy and battery) and the ride offers Resume (plan section 5). */
export const HIDDEN_STOP_MS = 10 * 60_000;
export const PAUSED_SAID = t("Ride paused in the background. Press Resume.");
/** A re-plan that has not answered in this long is said as no signal (a hung connection); its answer still counts. */
export const REPLAN_TIMEOUT_MS = 25_000;
/** A planner busy for no longer than this is asked again before the phone finds its own way back (our default, unmeasured). */
const BUSY_ASK_AGAIN_S = 5;
/** How long a re-route waits for the stops' quickest order after a stop was jumped, then keeps the plan's. Our default, unmeasured. */
export const ORDER_WAIT_MS = 8_000;
/** No fix at all for this long from a rider who was moving: taken as weak GPS. Our default, unmeasured. */
const GPS_SILENT_MS = 10_000;
/** No fix for this long and a failure from the watch: the rider is told (once) that GPS is lost. */
export const GPS_LOST_MS = 30_000;
export const GPS_LOST_SAID = t("No GPS signal: cues paused.");

/** The rider's responsibility and the battery, in the ride's settings (plan sections 5 and 10). */
const SAFETY_RIDER = [t("You are responsible for riding safely"), t("Obey the rules of the road")];
export const RIDE_SAFETY_BROWSER: readonly string[] = [...SAFETY_RIDER, t("Keep the screen on and this page in front"), t("GPS and a lit screen drain the battery fast")];
/** In the phone app (v0.8.0) the cues go on with the screen locked, so the screen line is not said. */
export const RIDE_SAFETY_APP: readonly string[] = [...SAFETY_RIDER, t("Cues go on with the screen locked, until you end the ride"), t("GPS drains the battery")];
export const RIDE_SAFETY = ridesHidden() ? RIDE_SAFETY_APP : RIDE_SAFETY_BROWSER;
/** The one line shown in the ride's settings; the rest is under "About Ride mode". */
export const RIDE_SAFETY_SHORT = t("Ride with care: the route can have mistakes.");



/** The first train, bus or ferry of these steps. */
function firstRide(parts: readonly OnwardPart[]) {
  return parts.find((part) => part.kind === "transit");
}

/** A train's part (a bus stop or a ferry dock has no exits to name). */
function isRailPart(part: OnwardPart | undefined): boolean {
  return part?.kind === "transit" && !part.leg.bus && !part.leg.ferry;
}

/** Off a train, the exit is shown until the walk is this far along (lib/stationExit.ts). Our default. */
const EXIT_SHOWN_M = 30;

function arrowFor(
  cue: Cue | null,
): "left" | "right" | "bear_left" | "bear_right" | "uturn" | "straight" | "stop" | "end" | "warn" | NonNullable<ReturnType<typeof crossArrow>> {
  if (!cue) return "straight";
  if (cue.kind === "end") return "end";
  if (cue.kind === "stop") return "stop";
  // Across a road, then the turn (lib/navigate.ts crossArrow).
  const across = crossArrow(cue);
  if (across) return across;
  if (cue.movement) return cue.movement;
  if (cue.kind === "hazard" || cue.kind === "walk") return "warn";
  // A route note (lib/routeNotes.ts): a caution is a warning sign; a point of interest is on the way, straight on.
  if (cue.kind === "note") return cue.note?.kind === "caution" ? "warn" : "straight";
  return "straight";
}

/**
 * The card's shape for the cue: an arrow, a stop or a finish mark, a warning sign. A shape, never colour alone. A
 * turn at an unusual junction (v0.10.0; lib/junctionShape.ts) is drawn as the junction: the way taken solid with
 * its arrowhead, the other ways dashed.
 */
function CueShape({ shape, junction, exit, jog, icon }: { shape: ReturnType<typeof arrowFor>; junction?: JunctionShape; exit?: number; jog?: string | null; icon?: NoteIcon }) {
  const iconStyle = useIconStyle();
  // A stop with an icon (Stephen 2026-11-19: "use the stop symbol in the directions guide"): its icon, as on the map.
  if (shape === "stop" && icon) {
    return (
      <span className="cue-shape cue-stop-icon" aria-hidden="true">
        <IconArt icon={icon} style={iconStyle} />
      </span>
    );
  }
  if (junction?.ring && exit && shape !== "uturn" && shape !== "stop" && shape !== "end" && shape !== "warn") {
    // A circle: the ring with the exit's number in it, the way round solid, the exits passed dashed.
    const drawn = ringPaths(junction);
    return (
      <svg className="cue-shape cue-junction" viewBox="0 0 48 56" aria-hidden="true" focusable="false">
        <path d={drawn.ring} fill="none" stroke="currentColor" strokeWidth="1.5" />
        {drawn.others.map((d) => (
          <path key={d} d={d} fill="none" stroke="currentColor" strokeWidth="3" strokeDasharray="4 2.5" strokeLinecap="butt" />
        ))}
        <path d={drawn.route} fill="none" stroke="currentColor" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
        <text x={RING.x} y={RING.y} textAnchor="middle" dominantBaseline="central" fontSize="12" fontWeight="700" fill="currentColor">
          {exit}
        </text>
      </svg>
    );
  }
  // Turns in quick succession (lib/jogArrow.ts): one arrow through them all, in place of the first turn's junction.
  if (jog) {
    return (
      <svg className="cue-shape cue-jog" viewBox="0 0 48 56" aria-hidden="true" focusable="false">
        <path d={jog} fill="none" stroke="currentColor" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    );
  }
  if (junction && shape !== "uturn" && shape !== "stop" && shape !== "end" && shape !== "warn") {
    const drawn = junctionPaths(junction);
    return (
      <svg className="cue-shape cue-junction" viewBox="0 0 48 56" aria-hidden="true" focusable="false">
        {drawn.main ? <path d={drawn.main} fill="none" stroke="currentColor" strokeWidth="1.5" /> : null}
        {drawn.others.map((d) => (
          <path key={d} d={d} fill="none" stroke="currentColor" strokeWidth="3" strokeDasharray="4 4" strokeLinecap="butt" />
        ))}
        <path d={drawn.route} fill="none" stroke="currentColor" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    );
  }
  const paths: Record<typeof shape, string> = {
    left: "M30 52 V28 H14 M22 18 L12 28 L22 38",
    right: "M18 52 V28 H34 M26 18 L36 28 L26 38",
    bear_left: "M30 52 V30 L14 14 M14 26 V14 H26",
    bear_right: "M18 52 V30 L34 14 M22 14 H34 V26",
    uturn: "M32 52 V22 A10 10 0 0 0 12 22 V38 M4 30 L12 40 L20 30",
    straight: "M24 52 V10 M14 20 L24 10 L34 20",
    // Across the road (CrossRoad), then the turn along the path on its far side.
    cross: "M24 52 V8 M15 17 L24 8 L33 17",
    cross_left: "M30 52 V18 H8 M15 11 L8 18 L15 25",
    cross_right: "M18 52 V18 H40 M33 11 L40 18 L33 25",
    // Off a way alongside the road (AlongRoad), over it, then the turn on its far side: back along it, or on ahead.
    along_left: "M38 52 V28 H7 M14 21 L7 28 L14 35",
    along_left_left: "M38 52 V14 H9 V46 M3 40 L9 46 L15 40",
    along_left_right: "M38 52 V32 H9 V8 M3 14 L9 8 L15 14",
    along_right: "M10 52 V28 H41 M34 21 L41 28 L34 35",
    along_right_right: "M10 52 V14 H39 V46 M45 40 L39 46 L33 40",
    along_right_left: "M10 52 V32 H39 V8 M45 14 L39 8 L33 14",
    stop: "M14 10 V52 M14 12 H38 L32 20 L38 28 H14",
    end: "M14 10 V52 M14 12 H38 V28 H14 M26 12 V28 M14 20 H38",
    warn: "M24 8 L44 46 H4 Z M24 20 V32 M24 38 V40",
  };
  const across = shape === "cross" || shape === "cross_left" || shape === "cross_right";
  const along = shape.startsWith("along_left") ? "left" : shape.startsWith("along_right") ? "right" : null;
  return (
    <svg className="cue-shape" viewBox="0 0 48 56" aria-hidden="true" focusable="false">
      {across ? <CrossRoad turn={shape !== "cross"} /> : null}
      {along ? <AlongRoad side={along} /> : null}
      <path d={paths[shape]} fill="none" stroke="currentColor" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/**
 * A walk's next turn as a ride's is shown (Stephen, 2026-11-08: "Walk isn't using the arrows like with the bike"): the
 * turn's arrow (a crossing's over the road), the distance large and the words under it; the whole sentence for screen
 * readers. Nothing before a fix or past the last turn.
 */
function WalkTurnCard({ model, state, weak }: { model: RideModel; state: RideState | null; weak: boolean }) {
  const next = state ? nextWalkTurn(model, state) : null;
  if (!next || !state) return null;
  const { cue, metres } = next;
  const distance = formatDistance(metres);
  const metricAt = distance.indexOf(" (");
  return (
    <div className="cue-next">
      <CueShape shape={cue.movement ? arrowFor(cue) : "cross"} />
      <div>
        <p className={weak ? "cue-distance cue-distance-weak" : "cue-distance"} aria-hidden="true">
          <span dir="auto">
            {metricAt < 0 ? distance : distance.slice(0, metricAt)}
            {metricAt >= 0 && <span className="cue-distance-metric"> {distance.slice(metricAt + 1)}</span>}
          </span>
        </p>
        <p className="cue-text">
          <span aria-hidden="true">{withoutFullStop(cue.text)}</span>
          <span className="visually-hidden">{walkTurnLine(model, state)}</span>
        </p>
      </div>
    </div>
  );
}

/**
 * The side the destination or a stop is on, its words with a bold arrow pointing that way (Stephen, 2026-12-16: "add
 * an arrow to the destination so it's more obvious"): the left arrow before the words, the right one after them.
 * Shown only (the card's line is aria-hidden); never cut short (styles.css .cue-text-side, .cue-more-side).
 */
export function SideWords({ side, words, street, blaze }: { side: "left" | "right"; words: string; street?: string | null; blaze?: string | null }) {
  const arrow = (
    <svg className={`cue-side-arrow cue-side-arrow-${side}`} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path
        d={side === "left" ? "M21 12 H4.5 M11 5 L4 12 L11 19" : "M3 12 H19.5 M13 5 L20 12 L13 19"}
        fill="none"
        stroke="currentColor"
        strokeWidth="3.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
  return (
    <span className="cue-side" dir="ltr">
      {side === "left" && arrow}
      {/* A blazed trail's painted blaze after its name, as on the card without a side (BlazeChip.tsx). */}
      <span dir="auto">{withBlaze(words, street, blaze, shortStreets)}</span>
      {side === "right" && arrow}
    </span>
  );
}

/**
 * The road a "cross" arrow goes over, drawn so it reads as a road (the owner, 2026-11-07: two thin lines were
 * "not descriptive enough"): a shaded band with its edges and a dashed centre line. With a turn after it, the
 * path turned onto is dotted along the far side, so the arrow is seen joining it.
 */
function CrossRoad({ turn }: { turn: boolean }) {
  return (
    <g className="cue-cross-road">
      <rect x="1" y="30" width="46" height="14" fill="currentColor" opacity="0.22" />
      <path d="M1 30 H47 M1 44 H47" fill="none" stroke="currentColor" strokeWidth="1.5" />
      <path d="M1 37 H47" fill="none" stroke="currentColor" strokeWidth="1.5" strokeDasharray="4 3" />
      {turn ? <path d="M1 18 H47" fill="none" stroke="currentColor" strokeWidth="2" strokeDasharray="0.1 4" strokeLinecap="round" /> : null}
    </g>
  );
}

/**
 * The road an "along" arrow turns over: one running alongside the way the rider was on, on the side turned to (the
 * owner, at West Basin Drive: "Left across road then right"), shaded with its edges and centre line as
 * CrossRoad's.
 */
function AlongRoad({ side }: { side: "left" | "right" }) {
  const x = side === "left" ? 16 : 18;
  return (
    <g className="cue-along-road">
      <rect x={x} y="1" width="14" height="54" fill="currentColor" opacity="0.22" />
      <path d={`M${x} 1 V55 M${x + 14} 1 V55`} fill="none" stroke="currentColor" strokeWidth="1.5" />
      <path d={`M${x + 7} 1 V55`} fill="none" stroke="currentColor" strokeWidth="1.5" strokeDasharray="4 3" />
    </g>
  );
}

/**
 * End ride as a slide (the owner, 2026-10-19), so a bump while riding does not end it: a range from 0 to
 * 100 in quarters, the ride ended when it reaches the end. A native range, so the keyboard's arrows and a
 * screen reader's adjust gestures move it too. A tap on the track that jumps it half way or more is a tap,
 * not a slide: it springs back and says how. Let go short of the end, or left part way, it springs back; let go
 * by a finger or a mouse, it says how too, so a tap anywhere on it (the thumb, or the track short of half way) is
 * answered (the audit's P14: a tap in the middle did nothing). The words on it say what to do, "Slide to end ››";
 * its name keeps what it ends ("End ride: slide to end").
 */
export function SlideToEnd({ onEnd, onTap, name = END_RIDE_NAME }: { onEnd: () => void; onTap: () => void; name?: string }) {
  const [value, setValue] = useState(0);
  const last = useRef(0);
  const key = useRef(false);
  // Said already for this press (a jump), so letting go does not say it again.
  const told = useRef(false);
  const back = () => {
    key.current = false;
    last.current = 0;
    setValue(0);
  };
  // Left part way (a screen reader's adjust gestures move it without the focus, so no blur comes): back after a few seconds.
  useEffect(() => {
    if (value === 0 || value >= 100) return;
    const timer = window.setTimeout(back, SLIDE_BACK_MS);
    return () => window.clearTimeout(timer);
  }, [value]);
  return (
    // Slid left to right in every language: a right-to-left page would turn the range round under its arrows.
    <div className="ride-end ride-slide" dir="ltr">
      <span className="ride-slide-text" aria-hidden="true">
        {SLIDE_TO_END_LABEL}
        <span className="ride-slide-arrows">››</span>
      </span>
      <input
        type="range"
        className="ride-slide-range"
        min={0}
        max={100}
        step={25}
        value={value}
        aria-label={t("{name}: slide to end", { name })}
        aria-valuetext={value === 0 ? SLIDE_TO_END : `${value}%`}
        onKeyDown={(event) => {
          // Only the keys that move a range count as a step, so a stray key never lets a tap through.
          key.current = SLIDE_KEYS.has(event.key);
        }}
        onPointerDown={() => {
          key.current = false;
          told.current = false;
        }}
        onChange={(event) => {
          const next = Number(event.currentTarget.value);
          const byKey = key.current;
          key.current = false;
          if (!byKey && next - last.current >= 50) {
            back();
            told.current = true;
            onTap();
            return;
          }
          last.current = next;
          setValue(next);
          if (next >= 100) onEnd();
        }}
        onPointerUp={() => {
          if (last.current >= 100) return;
          back();
          if (!told.current) onTap();
          told.current = true;
        }}
        onPointerCancel={back}
        onBlur={() => {
          if (last.current < 100) back();
        }}
      />
    </div>
  );
}

/** A live region that says the same sentence twice when it is set twice (App's count trick). */
/**
 * The cues' live regions inside the ride's settings popup, while it is open: the modal makes the screen behind it
 * inert, out of a screen reader's reach, so a cue said meanwhile is said from here. Empty at first, so a cue already
 * said is not said again as the popup opens.
 */
function PopupLiveRegions({ polite, assertive }: { polite: { text: string; count: number }; assertive: { text: string; count: number } }) {
  const [at] = useState(() => ({ polite: polite.count, assertive: assertive.count }));
  const fresh = (said: { text: string; count: number }, was: number) => (said.count === was ? { text: "", count: said.count } : said);
  return (
    <>
      <LiveRegion said={fresh(polite, at.polite)} urgent={false} />
      <LiveRegion said={fresh(assertive, at.assertive)} urgent />
    </>
  );
}

export function LiveRegion({ said, urgent }: { said: { text: string; count: number }; urgent: boolean }) {
  return (
    <p className="visually-hidden" role={urgent ? "alert" : "status"} aria-live={urgent ? "assertive" : "polite"}>
      {said.text}
      {said.count % 2 === 1 ? " " : ""}
    </p>
  );
}

/** Off a fixed route, the way back is said again after this far. Our default, unmeasured. */
const BACK_AGAIN_M = 200;

/** The way back to the planned route, said: "The planned route is 300 feet to the left." */
function wayBackSaid(back: { metres: number; direction: string; street?: string | null }): string {
  const where = t("The planned route is {distance} to the {direction}.", { distance: spokenDistance(back.metres), direction: back.direction });
  // Its street where it has a name (backlog 2026-11-12, area 08 item 1), so a rider with no signal knows what to look for.
  return back.street ? `${where} ${t("It is on {street}.", { street: back.street })}` : where;
}

/** What a rider off the route is told to do: turn back where they ride it the wrong way, else the way to it. */
function backSaid(model: RideModel, state: RideState): string {
  if (wrongWay(state)) return TURN_BACK;
  const back = wayBack(model, state);
  return back ? wayBackSaid(back) : "";
}

/**
 * No signal for a re-plan, said with the way back to the planned line where there is one ("No connection: the planned
 * route is still shown. The planned route is 400 feet to the northeast."), from what is on the phone: the rider is
 * not left with only the first half (backlog 2026-11-12, area 06 item 4a). The screen shows the way back on its own.
 * On the line there is no way back to say. `note`: NO_WAY_ROUND_SAID after Go round.
 */
function noSignalSaid(model: RideModel, state: RideState, note: string = REPLAN_NO_SIGNAL): string {
  const back = wayBack(model, state);
  return wrongWay(state) || (back && back.metres > offThreshold(state.fix?.accuracyM ?? 0)) ? `${note} ${backSaid(model, state)}` : note;
}

/** Go round with no signal, and no way round on the phone's own map (or no map): said plainly, with what is still shown. */
const NO_WAY_ROUND_SAID = `${t("No way round found.")} ${REPLAN_NO_SIGNAL}`;

/** No food, repair or place search given (a test's ride): those detours say they are unavailable. */
const noPlaces = async () => null;
const NO_DOTS: readonly LonLat[] = [];
/** Each graph's bubble icon (lib/iconPaths.ts): a small chart of its own kind. */
const AHEAD_ICON = { stress: "graph-stress", elevation: "graph-elevation", flow: "graph-flow", corkers: "graph-corkers" } as const;
const noSearch: DetourDeps["geocode"] = async () => ({ ok: false, status: 0 });

/** Asked if they are on the bus, the question stays this far, a few minutes' ride on it (RESTART_AUTO_M is 20 s of one). Our default, unmeasured. */
const ABOARD_ASK_M = 800;

/** How long after a bus's or ferry's stop with no good fix since Ride the rest is offered (a train's: STATION_QUIET_MS): longer than lib/offTrain.ts takes with rough fixes. Our default. */
const REST_WAIT_SAID_MS = 75_000;
/** A simulated ride's Next step says a handoff's words come up this shortly before where it lands (our default, unmeasured). */
const STILL_SAID_MS = 120_000;

export function RideMode({
  route: plannedRoute,
  points: plannedPoints,
  loop: plannedLoop,
  preset,
  dials,
  prefs,
  onPrefs,
  saveSettingsNow,
  follow,
  onFollow,
  headingUp,
  onHeadingUp,
  textSize,
  onTextSize,
  onView,
  onShowPlace,
  onEnd,
  resumeStats = null,
  water,
  food = noPlaces,
  repair = noPlaces,
  campsites = noPlaces,
  racks,
  onShowRack,
  geocode = noSearch,
  stopName,
  trailMiles = null,
  winter = false,
  geoEnv,
  sim = null,
  groupAlert = null,
  keepLastRide = false,
  trip: plannedTrip = null,
  resumedPast = null,
  fromStation = null,
  onRideRest,
  onRestReady,
  onTripCheck,
  onNewPickup,
  onNextLeg,
  fixed = false,
  onBroadcast = null,
  onBroadcastHold = null,
  passingOn = false,
  broadcasting = false,
  riders = null,
  onRiders = null,
  everyone = null,
  keepLeft = false,
  startNote = "",
  startFirst = false,
  resumedQuietly = false,
  replans = null,
  knownClosures = null,
  riderDots = NO_DOTS,
  onSheetHeight,
  gpsMark = false,
  undockedAt = null,
}: {
  route: RouteResponse;
  /** The points the route was planned with, and whether it is a loop: what a re-plan builds on. */
  points: LonLat[];
  loop: boolean;
  preset: PresetId;
  dials: Dials;
  prefs: RidePrefs;
  onPrefs: (prefs: RidePrefs) => void;
  /** Signed in: save this device's settings to the account before Units reloads the page (App's, as in Settings). */
  saveSettingsNow?: () => Promise<boolean>;
  follow: boolean;
  onFollow: (on: boolean) => void;
  headingUp: boolean;
  onHeadingUp: (on: boolean) => void;
  /** Normal, or Large (the card half the screen, the turn as big as fits); kept by App, also in Settings. */
  textSize: RideTextSize;
  onTextSize: (size: RideTextSize) => void;
  /** The ride's route and the rider's position, for the map. */
  onView: (view: RideView) => void;
  /** A Detour row's Show on map: the map frames the place and the rider (following is off until Where am I? or 30 s idle). */
  onShowPlace?: (point: LonLat) => void;
  /** End ride: with the plan the ride leaves (part way, from here; lib/replanning.ts planAfterEnd) and the ride's figures. */
  /**
   * `docked`: a Rebalance Ride's drop-off, chosen at the pick-up dock (lib/rebalanceDock.ts), with the ride to it as it
   * stands, so Keep riding carries on to it.
   * `riding`: the ride as it stands (not on a trip), its route, points and dials after its re-plans and what they had
   * learnt, so Keep riding carries on with that rather than the route as it was at Start (the hunt, round 2, R2-6).
   */
  onEnd: (after: EndedPlan, stats: RideStats, docked?: RebalanceDocked | null, riding?: EndedRiding | null) => void;
  /** Undo after End ride: the ended ride's figures, to carry on from. */
  resumeStats?: RideStats | null;
  /** The water layer's points, loaded if they are not yet (App's ensureWater); for the detours. */
  water?: () => Promise<WaterPoint[] | null>;
  /** Find food's places nearest the rider (app/foodData.ts foodNear); for the detours (Stephen 2026-10-24). */
  food?: (from: LonLat, query: string) => Promise<FoodPlace[] | null>;
  /** The repair stands and bike shops, loaded if they are not yet; for the detours. */
  repair?: () => Promise<RepairPlace[] | null>;
  /** The campsites (lib/campsites.ts loadCampsitePlaces): fetched as this opens, so the service worker keeps them for a detour with no signal. */
  campsites?: () => Promise<NearestPlace[] | null>;
  /**
   * The bike racks, loaded if they are not yet (App's ensureRacks): once arrived near a rack, the next ones for a full
   * rack (Stephen, 2026-11-01: "In DC often the problem is that Bike racks are full. So maybe a way to find other ones").
   */
  racks?: () => Promise<BikeRack[] | null>;
  /** The rack the arrival line shows, pinned on the map; null to take the pin away. */
  onShowRack?: (near: RackNear | null) => void;
  /** The place search, through the page's one geocoding gate; for Detour's search box. */
  geocode?: DetourDeps["geocode"];
  /** A stop's name to show and say: its own (lib/pointKinds.ts), else the map's name for the spot. */
  stopName?: (point: LonLat) => string | undefined;
  /**
   * The trail mile markers (lib/trailMiles.ts; OWNER-DECISIONS 465), once App has them: the 311 report and
   * "Where am I?" name a trail's mile with them, on the device. Null before, or with none.
   */
  trailMiles?: TrailMiles | null;
  /** Possible ice or snow when the ride started (App, lib/winterRoute.ts): the snowflake report button shows (lib/rideWinter.ts). */
  winter?: boolean;
  geoEnv?: RideGeoEnv;
  /**
   * A simulated ride (lib/simWindow.ts): its label and buttons in the bottom panel, `geoEnv` its made-up location. It
   * offers no 311, says no weather, and keeps no map, cue log or place to resume.
   */
  sim?: SimRide | null;
  /**
   * A Group or Mass Ride alert (RideGroup's onAlert; `n` counts them): said through the rider's outputs, urgent but
   * after the sentence being said, so a turn cue is never cut off (the owner, 2026-12-02).
   */
  groupAlert?: { text: string; n: number } | null;
  /**
   * The installed app (OWNER-DECISIONS 465a; lib/offlineKeep.ts): at End ride the map the ride kept is
   * handed to the last ride's kept route before it is cleared. Read once, at Start ride.
   */
  keepLastRide?: boolean;
  /**
   * A Bikeshare or transit plan's riding leg (lib/rideTrip.ts): the walk to the first dock said until the
   * rider reaches it (never "off route"), and the dock or the boarding said at the end. Null otherwise.
   */
  trip?: RideTrip | null;
  /**
   * A trip resumed past its line (lib/rideResume.ts, Stephen 2026-11-04: switching apps on the train ended the ride):
   * the walk or train it was following, carried on from; the line itself is taken as ridden. Null: from the start.
   */
  resumedPast?: OnwardState | null;
  /** A ride after a train: the station it came from, quiet near it (lib/stationQuiet.ts). */
  fromStation?: FromStation | null;
  /** Ride the rest: plans the trip's last riding leg from `here` and starts it; else the words to say why not. */
  onRideRest?: (here: LonLat | null, offAt?: FromStation | null) => Promise<RestAnswer>;
  /** The same ride only planned, for a rider who may still be on the bus: `onRideRest` then starts it at once. Null: none to be had now. */
  onRestReady?: (here: LonLat | null) => Promise<{ route: RouteResponse } | null>;
  /**
   * A transit trip's check (lib/tripCheck.ts): planned again from `here`, leaving now, every TRIP_CHECK_MS till its first
   * boarding; a quicker trip replaces this ride, a delay comes back as the words to say.
   */
  onTripCheck?: (here: LonLat, open: () => boolean) => Promise<string | null>;
  /**
   * The share bike's pick-up dock has no bike of its kind now (lib/dockWatch.ts): the trip planned again from `here`;
   * true where a ride from another start has begun (it says the news itself), false where nothing changed. `open`: the
   * ride screen still walks to that dock (not paused, not ended, the bike not taken meanwhile), asked again at the answer.
   */
  onNewPickup?: (here: LonLat, was: WatchedDock, bike: Bike, open: () => boolean, left?: number, broken?: string) => Promise<boolean>;
  /**
   * A trip with stops (lib/tripStops.ts): at the stop, once this trip is done, plans the rest from `here`, leaving now,
   * and rides its first trip; else the words to say why not. Absent: no stops left.
   */
  onNextLeg?: (here: LonLat | null) => Promise<string | null>;
  /**
   * The route everyone shares (the owner, 2026-10-18: "For sharing mass rides and group rides, rerouting defeats the
   * purpose. It should be fixed as everyone is using the same route"): off route, it is kept as Keep the planned route
   * keeps it, with the way back said and shown, never re-planned unless the rider presses Re-plan from here or Road
   * closed ahead. Read once, at Start ride.
   */
  fixed?: boolean;
  /**
   * Broadcast from the ride (Stephen 2026-10-24: "Let people broadcast from a ride"): the share sheet with Share ride's
   * link, the rider its leader; answers what to say. Null where the ride cannot be shared as a ride (a ride opened from
   * someone else's link that is not their broadcast, Ride the rest). Following a broadcast, it passes its link on.
   */
  onBroadcast?: (() => Promise<string>) | null;
  /** Broadcast held (or right-clicked): its link as a QR code (lib/broadcastQr.ts); answers what to say. */
  onBroadcastHold?: (() => Promise<string>) | null;
  /** Following someone's broadcast: Broadcast passes their link on (they stay its leader). */
  passingOn?: boolean;
  /** This ride is broadcast, led by this rider: Broadcast shows on, and a press shares the same link again. */
  broadcasting?: boolean;
  /**
   * How many are on this broadcast, the leader included (RideGroup's count), shown in Broadcast itself (Stephen
   * 2026-10-27: "the number of riders under the broadcast button and include the leader", "Make it part of the
   * broadcast button"). Null: no broadcast to count.
   */
  riders?: number | null;
  /** More > Riders: the riders panel (who is where, Show me as a dot, your role). */
  onRiders?: (() => void) | null;
  /** See everyone (lib/seeEveryone.ts): the riders' dots framed together, offered while any are on the map. */
  everyone?: SeeEveryone | null;
  /** The ride is kept on this device to resume (lib/rideResume.ts): each new route is kept in its place. */
  keepLeft?: boolean;
  /** Said once, as an answer, just after the ride starts: Broadcast's link copied where there was no share sheet. */
  startNote?: string;
  /**
   * A ride just started from Start ride (not resumed, not Ride the rest): if its first fix is away from the start and off
   * the line (lib/navigate.ts startsAway), the way to the start is ridden first, the start its first stop (Stephen,
   * 2026-11-06). Not on a Bikeshare or transit trip, whose walk to the dock comes first already, nor on foot.
   */
  startFirst?: boolean;
  /** Resumed within minutes of the page being put away (lib/rideResume.ts resumesQuietly): no "Already done?". */
  resumedQuietly?: boolean;
  /** Resumed or kept riding: what the ride's re-plans had learnt (lib/rideResume.ts RideReplans), which they go on with. */
  replans?: RideReplans | null;
  /** The closures Start ride showed the rider (App checkThen): any other on the route is asked about. Null: not known. */
  knownClosures?: readonly string[] | null;
  /** The other riders' dots on a shared ride: drawn on the graph of the road ahead, which reaches back to the last one. */
  riderDots?: readonly LonLat[];
  /** The bottom panel's height in CSS pixels (0 while it is hidden), at each change: the map's follow camera keeps the
   *  rider's arrow above it (MapView ridePanelH). */
  onSheetHeight?: (px: number) => void;
  /** The rider's GPS position in small print in a corner (GpsMark.tsx), for screenshots sent with bug reports; beta builds. */
  gpsMark?: boolean;
  /** Resumed or kept riding on the trip's share bike (its `approach` gone): when it was undocked. */
  undockedAt?: number | null;
}) {
  // A ride starts with every level, bike facility and trail difficulty at full strength on the map (stressStyle.js
  // mapLevelFilter): a row faded from a map key in Go or Plan would otherwise stay faded in Ride mode, where no key shows it.
  // Once a ride (App keys RideMode by its start).
  useEffect(() => {
    showAllOnMap();
  }, []);
  // A Rebalance Ride (lib/rebalanceDock.ts): at the crowded dock it holds and asks where to dock, then rides there.
  // Kept riding after the end (Keep riding), its route is the ride to the chosen dock, on the bike's own ride type.
  const rebalance = plannedRoute.preset === "rebalance" || !!plannedTrip?.docked;
  // On to a dock chosen before (Keep riding, Resume): the finish names that dock, as when it was chosen (chooseDock).
  const [trip, setTrip] = useState<RideTrip | null>(() => {
    if (plannedTrip?.docked) {
      const dock = t("Dock at {place}.", { place: plannedTrip.docked });
      return { ...plannedTrip, finish: { shown: dock, spoken: dock }, ends: dock, endsAt: plannedTrip.docked };
    }
    return rebalance && plannedTrip?.approach?.name ? { ...plannedTrip, approach: { ...plannedTrip.approach, reached: dockReachedSaid(plannedTrip.approach.name) } } : plannedTrip;
  });
  const [docking, setDocking] = useState<DockAsk | null>(null);
  const dockingRef = useRef<DockAsk | null>(null);
  dockingRef.current = docking;
  // The drop-off chosen there, for the summary.
  const dockChosen = useRef<string | null>(plannedTrip?.docked ?? null);
  const [route, setRoute] = useState(plannedRoute);
  const routeRef = useRef(route);
  // The rough way back found on the phone (lib/offlineWayBack.ts) being ridden, if it is: planned again on the server when
  // the signal returns. So is a ride started on a route Go planned on the phone with no signal (lib/offlinePlan.ts).
  const offlineRoute = useRef<RouteResponse | null>(plannedRoute.offline ? plannedRoute : null);
  // The rider has ridden a dirt trail on a ride type that skips them (the owner, 2026-10-21: "If someone goes onto a
  // dirt trail, any reroutes should include dirt"): every re-plan of the ride may ride any dirt trail. Set from what
  // the rider rode (rideTrip.ts rodeDirt, at each fix), never from the route alone: a plan or re-plan whose route uses
  // a dirt trail (`dirt_trails`, a stop on one) opened every dirt trail to every later re-plan before the rider had
  // touched one (the hunt, 2026-11-08, V5). A stop, via or end on a trail is still ridden through (core/trail_touch.py).
  // Resumed or kept riding: as the ride had it (lib/rideResume.ts RideReplans), as are the two below and blockedRef.
  const dirtRidden = useRef(replans?.dirtRidden === true);
  // Road closed on a dirt trail (the owner, 2026-10-21: "assume that means bad riding conditions until it's opted
  // back in"): no re-plan of the ride rides one, even once that stretch has dropped out of the ones sent.
  const dirtClosed = useRef(replans?.dirtClosed === true);
  // End MTB pressed (lib/mtbDone.ts; the owner, 2026-11-08): every re-plan of the rest of the ride keeps off
  // mountain-bike trails, and the button goes.
  const mtbDone = useRef(replans?.mtbDone === true);
  const [mtbDonePressed, setMtbDonePressed] = useState(mtbDone.current);
  // End MTB pressed while a re-plan was under way: that one is voided and this one made once it settles, with
  // the rider's heading (unlike Road closed's, turning round is not the point).
  const mtbDonePending = useRef(false);
  // When it was pressed: Go round widens into its place, so a second tap must not close the road ahead (roadClosed).
  const mtbDoneAt = useRef(-Infinity);
  // Reroute around it pressed on a closure ahead (SuddenClosureDialog) while a re-plan was under way.
  const suddenPending = useRef(false);
  routeRef.current = route;
  // The dials every re-plan and detour of this ride asks with: the plan's at first, then a step calmer or flatter
  // for each Calmer or Flatter press that found a route (lib/rideEase.ts); Plan's own sliders are left as they were.
  const dialsRef = useRef(dials);
  // The share bike a Bikeshare or transit leg is ridden on, or null on the rider's own: its pace and weight go with
  // every request of the ride on the leg's plain ride type (rideTrip.ts legDials).
  const legBike = useRef(shareBikeOf(plannedRoute, dials) ?? plannedTrip?.shareDocks?.bike ?? null).current;
  // The ride is a loop (Make it a loop, or points that end on the start), and stays one through its re-plans, whose
  // points end on the start but begin at the rider (lib/replanning.ts loopShapePoint; lib/rejoin.ts rejoinsFirst).
  // Resumed after a re-plan, the kept points no longer end where they begin: the kept flag says it (the hunt, round 2, R2-4).
  const loopRide = useRef(plannedLoop || endsOnStart(plannedPoints) || replans?.loopRide === true).current;
  // A Calmer or Flatter press under way: its re-plan's ticket, the route before it, and how it came out.
  const easing = useRef<{ which: Ease; ticket: number; before: RouteResponse; outcome: "pending" | "found" | "rejoin" } | null>(null);
  // What a re-plan builds on: the plan's points at first, then the last re-plan's (never a loop: its end is sent).
  const plan = useRef({ points: plannedPoints, loop: plannedLoop });
  // The plan the ride began with: its stop numbers stay the stops' numbers through every re-route (plannedStopNumbers).
  const firstPlan = useRef(plannedPoints);
  // The via points are not announced (v0.7.0): the model leaves them out of its cues.
  // A re-route that turns the rider round starts with "Make a U-turn." (lib/replanning.ts withUTurn).
  const uturnRoute = useRef<RouteResponse | null>(null);
  // Re-routes in a row that asked for a U-turn the rider rode on past, and whether, with no way ahead even then
  // (REPLAN_NO_AHEAD), the U-turn route is held: left up and not re-planned again on its own (lib/replanning.ts uturnStep).
  const uturns = useRef<UTurnState>(UTURN_START);
  const checking = useRef(false);
  // The start, made the ride's first stop (rideToStart, below): stop 1 for the rest of the ride, the plan's stops one
  // on from their own numbers (Stephen, 2026-11-06: "the starting point will be the first stop").
  const startStop = useRef<LonLat | null>(null);
  const stopNumbers = (points: readonly LonLat[]) => {
    const first = startStop.current;
    const at = first ? points.indexOf(first) : -1;
    if (at < 0) return plannedStopNumbers(points, firstPlan.current, VIA_MARKS.isVia);
    // Numbered without the start stop (so a loop's finish or a detour takes its usual next number), then one on.
    const numbers = plannedStopNumbers(points.filter((_, i) => i !== at), firstPlan.current, VIA_MARKS.isVia);
    const out = new Map<number, number>([[at, 1]]);
    for (const [i, n] of numbers) out.set(i < at ? i : i + 1, n + 1);
    return out;
  };
  const modelOf = (r: RouteResponse, points: readonly LonLat[]) => {
    // Walk and Walk + 🚆🚌 (2026-11-02): the line is a walk, its cues its turns (lib/walkCues.ts).
    // A re-plan on foot (rideTrip.ts rideLegOf: Walk's own) brings its own turns; the planned walk's are its own.
    const onFoot = trip?.onFoot ? walkModel({ coordinates: r.geometry.coordinates as LonLat[], turns: walkLineTurns(r) ?? trip.onFoot.turns, to: null }, trip.ends ?? endWords(null)) : null;
    if (onFoot) return onFoot;
    // A stop's own name (2026-10-24) is said and shown with its number, the plan's number after a re-route too.
    // The route's notes (lib/routeNotes.ts), said and shown as the rider reaches them (Stephen 2026-11-10).
    const built = rideModel(r, viaIndices(points, VIA_MARKS.isVia), stopNames(points, VIA_MARKS.nameOf, VIA_MARKS.isVia, plan.current.loop), stopNumbers(points), PAGE_NOTES.list, loopRide && !trip);
    // The line ends at a dock, a station or a stop, not the destination: its card says which.
    if (trip?.ends) built.cues = built.cues.map((c) => (c.kind === "end" ? { ...c, text: trip.ends!, side: undefined, card: undefined, home: undefined, ...(trip.shareBike ? { farSide: undefined, dock: true } : {}) } : c));
    return r === uturnRoute.current ? withUTurn(built) : built;
  };
  const model = useMemo(() => modelOf(route, plan.current.points), [route]);
  // A stop's icon (Stephen 2026-11-19), from the points the model was planned with: on the cue card and the graph's turns row.
  const stopIconOf = useCallback(
    (cue: Pick<Cue, "kind" | "point" | "stop">): NoteIcon | undefined => {
      const index = stopPointIndex(cue);
      const point = index === null ? undefined : plan.current.points[index];
      return point ? VIA_MARKS.iconOf(point) : undefined;
    },
    [model], // eslint-disable-line react-hooks/exhaustive-deps
  );
  const modelRef = useRef(model);
  modelRef.current = model;
  // A new route (a re-plan, Keep, the other line): its cue numbers start again, so the cue log says where.
  const firstModel = useRef(model);
  useEffect(() => {
    if (model !== firstModel.current) rideCueLog.note("new-route (cue numbers start again)", Date.now());
  }, [model]);
  // v0.8.2 (lib/roadClosed.ts): the other line beside the ride's route, the standard way through a marked closure
  // (or the detour, on the standard way), which the rider is followed onto if they take it.
  const [other, setOther] = useState<RouteResponse | null>(plannedRoute.closure_through ?? null);
  const otherRef = useRef(other);
  otherRef.current = other;
  const otherModel = useMemo(
    () =>
      other
        ? rideModel(
            other,
            viaIndices(plan.current.points, VIA_MARKS.isVia),
            stopNames(plan.current.points, VIA_MARKS.nameOf, VIA_MARKS.isVia, plan.current.loop),
            stopNumbers(plan.current.points),
            PAGE_NOTES.list,
            loopRide && !trip,
          )
        : null,
    [other],
  );
  const otherModelRef = useRef(otherModel);
  otherModelRef.current = otherModel;
  const onStandard = useRef(false);
  // Road closed (lib/roadClosed.ts): the stretches the rider marked closed, left out of every re-plan of this ride;
  // where the last ends on the route it was marked on; and a press while a re-plan was under way.
  const blockedRef = useRef<LonLat[][]>(replans?.blocked ?? []);
  const blockedUntil = useRef<{ model: RideModel; untilM: number } | null>(null);
  const closedPending = useRef(false);
  // The closures ahead the rider chose to go round (SuddenClosureDialog): the server knows them; the phone's own way
  // back, found with no signal, is told.
  const suddenClosed = useRef<LonLat[][]>([]);
  // The way round a Go round press still owes: the route it was pressed on and where the closed stretch ends along it
  // (null off the line: owed until back on it). Asked again as the signal returns, while that route is still ridden and
  // the stretch is ahead.
  const roundDue = useRef<{ model: RideModel; untilM: number | null } | null>(null);
  const roundOwed = () => {
    const due = roundDue.current;
    return due !== null && due.model === modelRef.current && !rideRef.current.arrived && (due.untilM === null || (rideRef.current.progressM ?? 0) < due.untilM);
  };
  const milesRef = useRef(trailMiles);
  milesRef.current = trailMiles;
  // Resumed past the line: arrived at its end, the part after it followed on from where it was.
  const resumedBefore = resumedPast?.before === true;
  const [ride, setRide] = useState<RideState>(() => (resumedPast && !resumedBefore ? { ...startState(), arrived: true } : startState()));
  // A Bikeshare or transit plan's walk to its first dock (lib/rideTrip.ts): until the rider reaches the
  // line's start, the walk is said and shown, and no fix is taken as off route.
  const approach = trip?.approach ?? null;
  const [walking, setWalking] = useState(approach !== null && (!resumedPast || resumedBefore));
  // The walk, whether it has been said, and the last good fix (lib/rideTrip.ts tripStep); its `ride` is rideRef's.
  const tripRef = useRef(resumedPast && !resumedBefore ? { ...tripRideStart(trip, { ...startState(), arrived: true }), walking: false, walk: null } : { ...tripRideStart(trip), walkSaid: resumedBefore });
  // What follows the line once it ends (lib/onward.ts): walks turn by turn, transit stop by stop (2026-11-02).
  const onwardParts = useMemo(() => trip?.onward ?? [], [trip]);
  // A train or bus before the line (rideTrip.ts `parts`): the steps to it, followed in the same way until the line begins.
  const partsBefore = useCallback((): readonly OnwardPart[] | null => (tripRef.current.walking ? (approach?.parts ?? null) : null), [approach]);
  // Where in them the rider is; of the parts before the line while it is walked to, then of those after it.
  const [resumedOnward] = useState(() => onwardResumed(resumedBefore && !approach?.parts ? null : resumedPast, Date.now()));
  const onwardRef = useRef<OnwardState | null>(resumedOnward);
  // A train is followed after the line and a ride comes after it: that ride starts by itself once off (restAuto, below).
  const restNextRef = useRef(false);
  // Off that train, by the fixes since its stop was reached (lib/offTrain.ts): never while it still moves.
  const offTrainRef = useRef<OffTrain>(OFF_TRAIN_START);
  // `offSureRef`: and by a halt at its stop, if a bus: the ride after it may start by itself. Without one, the button alone.
  const offSureRef = useRef(false);
  const [offTrain, setOffTrain] = useState(false);
  // Maybe off it, or on a bus at a light by its stop (lib/offBus.ts `ready`): the ride after it is planned and its first
  // turn on the card, under "Get off here"; nothing of it is said and this ride goes on, so a wrong guess does no harm.
  const [offReady, setOffReady] = useState(false);
  const [nextTurn, setNextTurn] = useState<string | null>(null);
  const restPlanned = useRef(false);
  // Clear of the lines between the stops of the bus followed: maybe off it early, maybe on it round a corner, so the button alone.
  const asideRef = useRef<OffTrain>(OFF_TRAIN_START);
  const [offAside, setOffAside] = useState(false);
  // No good fix since that train's stop, for long enough to be up on the street (trainBehind, below).
  const [offUnseen, setOffUnseen] = useState(false);
  // Near the station the ride came from, or carried past it (lib/stationQuiet.ts): never "off route", nor a new route by
  // itself. `raw`: the ride as each fix left it, off its line or not, behind the quiet one shown (`shown`).
  const stationQuiet = useRef(stationQuietStart(fromStation));
  // The ride began by itself off a bus or ferry, maybe with the rider still on it: "Get off here" stays first on the card,
  // over the first turn, and of being off the route nothing is said, till they are clearly off (lib/stationQuiet.ts clearlyOff),
  // or GET_OFF_SHOWN_MS on where that ride is over by then, or begins with a walk or a train (everyTick). Kept by the ride before it too while that one is asked for (restAuto,
  // `line` null): the two share the stop, so once gone the line does not come back.
  const offAtRef = useRef(fromStation?.getOff?.length ? { stop: fromStation, line: plannedRoute as RouteResponse | null, was: { ...OFF_AT_START, nearM: fromStation.nearM ?? Infinity } as OffAt } : null);
  const [offAt, setOffAt] = useState(offAtRef.current?.stop.getOff ?? null);
  const clearOffAt = () => {
    if (offAtRef.current) offAtRef.current.stop.getOff = [];
    offAtRef.current = null;
    setOffAt(null);
  };
  // The steps before the line are over (its dock reached, or the bike taken).
  const leaveBefore = (before: readonly OnwardPart[], at: number) => {
    onwardRef.current = null;
    setOnward(null);
    keepLeftRidePast(null);
    const station = stationOfParts(before, at);
    if (station && keepLeft) keepLeftRideStation(station);
    stationQuiet.current = stationQuietStart(station);
  };
  const quietRide = useRef<{ raw: RideState; shown: RideState } | null>(null);
  const [quietAway, setQuietAway] = useState(false);
  // The one new route made as the quiet ends, under way: quiet till it is in.
  const quietReplan = useRef(false);
  const [onward, setOnward] = useState<OnwardState | null>(onwardRef.current);
  // Opened again (a ride resumed, the page back in front), and no good fix since: nothing long past is said (lib/carryOn.ts).
  const reopened = useRef(resumedPast !== null);
  // Put away on the train and opened again, the ride carries on with no Resume to press.
  const carriesOnNow = useRef<() => boolean>(() => false);
  // Arrived with nothing to follow, the ride is over: put away then, it asks (below, tripGoesOn).
  const tripOver = useRef(false);
  carriesOnNow.current = () => !tripOver.current && carriesOn(partsBefore() ?? onwardParts, onwardRef.current, stationQuiet.current.station, Date.now());
  // Kept with the trip left going, so switching apps and back (a page reloaded) carries on from here (lib/rideResume.ts).
  // Written when the part, the stop reached or the boarding changes, not at each timetable tick.
  const pastKey = onward ? `${onward.index}|${onward.board?.at ?? ""}|${onward.board?.boardedAt ?? ""}|${onward.board?.done ?? ""}` : null;
  useEffect(() => {
    if (onwardRef.current) keepLeftRidePast(partsBefore() ? { ...onwardRef.current, before: true } : onwardRef.current);
  }, [pastKey]);
  // At the share bike's dock, the bike not ridden off yet (tripStep `atDock`).
  const [atDock, setAtDock] = useState(false);
  const rideRef = useRef(ride);
  const prefsRef = useRef(prefs);
  prefsRef.current = prefs;
  const [polite, setPolite] = useState({ text: "", count: 0 });
  const [assertive, setAssertive] = useState({ text: "", count: 0 });
  const [gps, setGps] = useState<string>(WAITING_FOR_GPS);
  const [wakeNote, setWakeNote] = useState("");
  // Whose steps the screen-on note gives: an iPhone's, Android's, or general words (lib/rideOutput.ts).
  const phone = useMemo(() => phoneKind(), []);
  const [replanning, setReplanning] = useState(false);
  const [replanNote, setReplanNote] = useState("");
  // "Keep the planned route": no automatic re-plan until the rider is back on it (or presses it again).
  const [keepPlanned, setKeepPlanned] = useState(false);
  // A fixed route (`fixed`) is kept always: its own ref, so a Keep press or back on route does not undo it.
  const fixedRef = useRef(fixed);
  const keepRef = useRef(keepPlanned);
  keepRef.current = keepPlanned;
  const [paused, setPaused] = useState(false);
  const pausedRef = useRef(false);
  const pausedSaid = useRef(false);
  const pausedHidden = useRef(false);
  // Why: the page hidden too long (browser), or stayed at the destination (lib/ridePause.ts), which takes a reading
  // every 30 s and carries on by itself once the rider rides off (in a browser only with the page in front, so it is
  // not promised there: rideStayPausedSaid); where that pause began.
  const [pausedWhy, setPausedWhy] = useState<"hidden" | "arrived">("hidden");
  const pauseSpot = useRef<LonLat | null>(null);
  // The last GPS failure and wake note said, so each is said once, not on every repeat.
  const gpsSaid = useRef<string | null>(null);
  const wakeSaid = useRef("");
  const lastFixAt = useRef(Date.now());
  // The last good fix and whether the weak-GPS note is up (lib/navigate.ts weighFix); a new watch starts afresh.
  const gpsWeak = useRef<GpsWeakness>({ goodAt: Date.now(), weak: false });
  // On a train or bus past the line, or waiting for it (Stephen, 2026-11-04: "stop the GPS is weak notifications on
  // metrorail"), or in the station on the way to or from it (2026-11-08; lib/stationQuiet.ts gpsQuietHere): the stops follow
  // any rough fix or the timetable, and the exit is said, so a weak or lost GPS is neither said nor shown.
  const gpsQuietRef = useRef(false);
  // On a train or bus until "Next stop" (lib/onBoard.ts lowPowerOnBoard): the watch's low-power stretch.
  const lowPowerRef = useRef(false);
  // Weak GPS for long enough (cueSheetShown): the card shows the turns ahead as a list.
  const [cueSheetOn, setCueSheetOn] = useState(false);
  const cueSheetRef = useRef(false);
  const cueSheetId = useId();
  const headingRef = useRef<HTMLHeadingElement>(null);
  const whereRef = useRef<HTMLButtonElement>(null);
  const sectionRef = useRef<HTMLElement>(null);
  // Ended (End ride, or unmounted): a re-plan answering late says nothing and changes nothing.
  const ended = useRef(false);
  // The ride's own figures for the summary at End ride (lib/rideStats.ts), from the Start press.
  // Undo after End ride carries on from the figures so far, not from nought (the step across the pause not counted).
  const paceRef = useRef<PaceTrack>(paceStart());
  // The arrival clock for "Where am I?": the plan's seconds at the rider's own pace, from now.
  const arrivingAt = useCallback((seconds: number) => arrivalClock(Date.now(), seconds / paceFactor(paceRef.current)), []);
  const statsRef = useRef<RideStats>(resumeStats ? statsPause(resumeStats) : statsStart(Date.now()));
  // Each re-plan's ticket: "Keep the planned route" or a newer re-plan voids an older one's answer.
  const replanTicket = useRef(0);
  // The last re-route asked (its ticket) and the order it was asked in (orderDue then): Undo after Make next drops one
  // still under way only where it is Make next's own.
  const askedOrder = useRef<{ ticket: number; order: readonly LonLat[] | null } | null>(null);
  // The ticket of the automatic re-plan under way (off route, not asked for), voided once back on the planned route.
  const autoReplan = useRef<number | null>(null);
  // The ticket of the last one asked on the line of a rough route found on the phone, to replace it (onOnline).
  const upgradeTicket = useRef<number | null>(null);
  // Set by the planner's checks: the next one a minute from now, however far apart they had come.
  const recheckSoon = useRef(() => {});
  const onRough = () => offlineRoute.current !== null && offlineRoute.current === routeRef.current;
  // Where the last new route was asked from, until the rider is on its line (lib/navigate.ts replanHeld).
  const replannedFrom = useRef<LonLat | null>(null);
  // The stops and via points the rider came near (NEAR_STOP_M): left again, a re-route takes them as reached.
  const nearStopsRef = useRef(new WeakSet<LonLat>());
  // Lingering by a later stop (lib/nearStops.ts lingerStep), and whether a stop was jumped to reach one: a re-route then
  // asks for the stops left in the quickest order. The stops reached by lingering are left out of a re-route even while
  // the rider still stands by them, and `reorderDue` asks for that re-route at once, on the next fix (not 30 s later).
  // A count of stops reached, so the screen follows.
  const lingerRef = useRef<Linger | null>(null);
  const jumpedRef = useRef(false);
  const lingeredRef = useRef(new WeakSet<LonLat>());
  const reorderDue = useRef(false);
  // The stops the rider marked done (Done, a pin's Mark done): passed over where the line still runs through them, so
  // their arrival is neither shown nor said and the next one counts (nearStopsStep) at once.
  const markedRef = useRef(new WeakSet<LonLat>());
  // Undo after Done with the stop already left out by a re-route, waiting for one to be asked (a fix, none in flight).
  const restoreDue = useRef<StopBack | null>(null);
  // Make next, on a later stop's card (Stephen 2026-12-13: "if not next, set it to next"): the order the next re-route
  // follows (lib/rideStops.ts inOrder), that stop first and the rest in the plan's order, or Undo's, the plan's again;
  // let go once a route in that order is taken. `madeNext`: that stop, named on the Next line until then.
  const orderDue = useRef<readonly LonLat[] | null>(null);
  const [madeNext, setMadeNext] = useState<LonLat | null>(null);
  const markedCue = useCallback((cue: Cue) => {
    if (cue.kind !== "stop") return false;
    const index = stopPointIndex(cue);
    const point = index === null ? undefined : plan.current.points[index];
    return point !== undefined && markedRef.current.has(point);
  }, []);
  const [reachedCount, setReachedCount] = useState(0);
  const settingsId = useId();
  // More, the last side button (closed at Start): it opens a row of bubbles beside it (Stephen 2026-10-26: "Have many
  // of those options just expanded as more bubble buttons, not in settings"): Less traffic, Fewer hills
  // and Settings, the last opening the ride's settings as a popup.
  const [moreOpen, setMoreOpen] = useState(false);
  const railRef = useRef<HTMLDivElement>(null);
  // Icons only (Settings > Display): read as the ride opens; the buttons' names are unchanged either way.
  const [iconsOnly] = useState(() => readRideIconsOnly());
  // Text and Share live are in More (Stephen 2026-12-27: "Simplicity should be the default"), but Share live stays in
  // the rail while the ride is being shared, so it is not forgotten. Short of room even for pills (a Mass Ride with
  // Large text on a small phone) it moves into More after all (lib/railFit.ts railMoves), and More itself shows it on.
  const sharingLive = !!onBroadcast && !ride.arrived && (broadcasting || passingOn);
  const { fit: railFit, moved: railMoved } = useRailFitMoves(railRef, iconsOnly, sharingLive ? 1 : 0);
  const liveInRail = sharingLive && railMoved === 0;
  const liveOnMore = sharingLive && !liveInRail;
  const [settingsOpen, setSettingsOpen] = useState(false);
  const settingsPanel = useRef<HTMLDialogElement>(null);
  const settingsTitle = useRef<HTMLHeadingElement>(null);
  const settingsButton = useRef<HTMLButtonElement>(null);
  const settingsBubble = useRef<HTMLButtonElement>(null);
  // More closed closes the settings too; the focus, if it was in them, back to More. (The idle close looks for typing
  // in the bubbles alone, More's aria-controls: the settings have no text field.)
  const toggleMore = () => {
    if (!moreOpen) {
      openMenu(null);
      setMoreOpen(true);
      return;
    }
    const held = settingsPanel.current?.contains(document.activeElement) ?? false;
    // Closed first, so More is no longer behind the modal when the focus goes to it.
    if (settingsPanel.current?.open) settingsPanel.current.close();
    setMoreOpen(false);
    setSettingsOpen(false);
    if (held) settingsButton.current?.focus();
  };
  // The ride's settings are a popup over the map (Stephen 2026-11-03: "Settings should be a popup, not in a scroll"):
  // the platform's modal <dialog>, so the ride's screen behind is inert and keeps its layout, Escape and the back
  // gesture close it, and the focus starts on its heading so a screen reader says what opened.
  useEffect(() => {
    const dialog = settingsPanel.current;
    if (!dialog) return;
    if (settingsOpen && !dialog.open) {
      dialog.showModal?.();
      settingsTitle.current?.focus();
    } else if (!settingsOpen && dialog.open) dialog.close();
  }, [settingsOpen]);
  // However it closed (Done, Escape, a tap outside it, the screen left alone): the state follows, and the focus goes
  // back to the Settings bubble, or to More where the bubbles have closed.
  const settingsClosed = () => {
    setSettingsOpen(false);
    settingsBubble.current?.focus();
    if (document.activeElement !== settingsBubble.current) settingsButton.current?.focus();
  };
  // The 311 button's menu (lib/ride311.ts; the owner's choice 9). One tap logs; no note in a ride (Stephen,
  // 2026-10-21: "Don't bother with a note as people use it riding"): the checklist in Reports keeps the rest.
  const [menu311, setMenu311] = useState(false);
  const menu311Id = useId();
  const menu311Heading = useRef<HTMLHeadingElement>(null);
  const button311 = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (menu311) menu311Heading.current?.focus();
  }, [menu311]);
  const close311 = () => {
    setMenu311(false);
    button311.current?.focus();
  };
  // Whether the server sends reports to DC 311 itself (v0.7.0 "Go riding fixes" item 3): asked once a ride.
  const [serverOn311, setServerOn311] = useState(false);
  useEffect(() => {
    let current = true;
    void report311Enabled(window.location.origin).then((on) => {
      if (current) setServerOn311(on);
    });
    return () => {
      current = false;
    };
  }, []);
  // What the pick did, shown under the 311 button and said through the rider's outputs (it answers a tap).
  const [said311, setSaid311] = useState("");
  // The line clears after SAID_311_MS (review F4: it stayed for the whole ride), held while focused or hovered.
  const said311Timer = useHoldTimer(SAID_311_MS, () => setSaid311(""));
  const said311Shown = said311 !== "" && !menu311;
  useEffect(() => {
    if (said311Shown) said311Timer.timer.start();
    else said311Timer.timer.reset();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the timer is the same object every render
  }, [said311, said311Shown]);
  const tell311 = useCallback((text: string) => {
    setSaid311(text);
    announcer.current?.answer(text);
    if (prefsRef.current.output === "neither") setPolite((s) => ({ text, count: s.count + 1 }));
  }, []);
  // One tap: the problem picked is logged (lib/report311Log.ts), with the place and the GPS position; in DC,
  // where the server has DC's key, it is sent there too and checked off. The focus goes back to the 311
  // button as the menu closes, never into a form.
  const pick311 = (kind: ReportKind) => {
    setMenu311(false);
    button311.current?.focus();
    const progress = rideRef.current.off ? null : rideRef.current.progressM;
    if (progress === null) {
      tell311(rideRef.current.off ? OFF_ROUTE_311 : NO_PLACE_311);
      return;
    }
    const place = reportPlace(modelRef.current, progress, milesRef.current);
    const entry = report311Log().add(kind, place);
    if (serverOn311 && entry.where === "dc") {
      setSaid311(t("Sending to DC 311…"));
      void sendReport311(window.location.origin, kind, place, entryText(entry)).then((result) => {
        if (ended.current) return;
        if (result === "sent") report311Log().setReported(entry.id, true);
        tell311(result === "sent" ? REPORT_SENT : result === "maybe_sent" ? REPORT_MAYBE_SENT : loggedSaid(entry));
      });
    } else tell311(loggedSaid(entry));
  };
  // An answer the rider asked for (Where am I?, a detour's progress, a new route), shown by the side buttons
  // for SAID_311_MS and held while focused or hovered; it is said through the rider's outputs as well.
  const [toast, setToast] = useState({ text: "", n: 0 });
  const toastTimer = useHoldTimer(SAID_311_MS, () => setToast((t) => ({ text: "", n: t.n })));
  // A simulated ride's Next step is riding the way there at once: what comes up on it is neither said nor shown.
  const skipping = useRef(false);
  /** The last of a handoff's words that came up on it. */
  const onTheWay = useRef<{ text: string; at: number } | null>(null);
  const showToast = useCallback((text: string) => void (skipping.current || setToast((t) => ({ text, n: t.n + 1 }))), []);
  useEffect(() => {
    if (toast.text) toastTimer.timer.start();
    else toastTimer.timer.reset();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the timer is the same object every render
  }, [toast]);
  // The snow and ice report (lib/rideWinter.ts; the owner, 2026-12-06): a snowflake in the map's upper left corner on a
  // ride started with ice or snow possible. One tap opens the levels, one more sends the spot and the level. 0 is
  // offered only where a report is near (asked as the menu opens), and clears it.
  const [menuWinter, setMenuWinter] = useState(false);
  const [winterNear, setWinterNear] = useState(false);
  const menuWinterId = useId();
  const menuWinterHeading = useRef<HTMLHeadingElement>(null);
  const buttonWinter = useRef<HTMLButtonElement>(null);
  const winterAt = useRef<LonLat | null>(null);
  const winterSpot = useRef<LonLat | null>(null);
  useEffect(() => {
    if (!menuWinter) return;
    menuWinterHeading.current?.focus();
    setWinterNear(false);
    const at = winterAt.current;
    // The spot is the one the menu opened at: a rider who rolls on while choosing still reports the ice, not 100 ft past it.
    winterSpot.current = at;
    if (!at) return;
    let current = true;
    void winterReportNear(window.location.origin, at).then((level) => {
      if (current) setWinterNear(level !== null);
    });
    return () => {
      current = false;
    };
  }, [menuWinter]);
  const closeWinter = () => {
    setMenuWinter(false);
    buttonWinter.current?.focus();
  };
  const pickWinter = (level: WinterLevel) => {
    closeWinter();
    const at = winterSpot.current;
    if (!at) return;
    void sendWinterReport(window.location.origin, level, at).then((sent) => {
      // The map's marks are asked again, so the rider's own report (or its clearing) shows (app/WinterMarks.ts), and it is not said back to them (lib/iceAhead.ts).
      if (sent) window.dispatchEvent(new CustomEvent(WINTER_SENT_EVENT, { detail: { at, level } }));
      const text = winterSaid(level, sent);
      announcer.current?.answer(text);
      if (prefsRef.current.output === "neither") setPolite((s) => ({ text, count: s.count + 1 }));
      showToast(text);
    });
  };
  // The side buttons' menus: one open at a time (the detour's, the dock's, 311's), each beside the buttons.
  const [detourOpen, setDetourOpen] = useState(false);
  const detourOpenRef = useRef(false);
  detourOpenRef.current = detourOpen;
  const detourId = useId();
  const detourHeading = useRef<HTMLHeadingElement>(null);
  const detourButton = useRef<HTMLButtonElement>(null);
  // The kind picked (Water, Restroom, Food, Repair, Campsite): its row of buttons gives way to its name and Change (the UI review,
  // 2026-10-28), so the list comes up the menu; Change brings the buttons back. Each opening starts with them.
  const [detourKind, setDetourKind] = useState<DetourKind | null>(null);
  const detourChange = useRef<HTMLButtonElement>(null);
  const detourKinds = useRef<HTMLDivElement>(null);
  const pickedFocus = useRef<"change" | "kinds" | null>(null);
  // A row's Show on map (the owner, 2026-10-28: Food's popup behaviour, "make sure that happens in a ride too") closes
  // the menu with all in it kept, its pins left on the map: the row it was pressed in, so reopening Detour shows the
  // same list with the focus on that row's Show on map. Any other close starts afresh and takes the pins away.
  const shownRow = useRef<number | null>(null);
  const [detourPinsKept, setDetourPinsKept] = useState(false);
  const detourRows = useRef<HTMLOListElement>(null);
  useEffect(() => {
    if (detourOpen || shownRow.current !== null) return;
    setDetourKind(null);
    setDetourPinsKept(false);
  }, [detourOpen]);
  useEffect(() => {
    // The pressed button goes: the focus to what took its place.
    const to = pickedFocus.current;
    pickedFocus.current = null;
    if (to === "change") detourChange.current?.focus();
    if (to === "kinds") detourKinds.current?.querySelector<HTMLButtonElement>("button")?.focus();
  }, [detourKind]);
  const [dockOpen, setDockOpen] = useState(false);
  const dockId = useId();
  const dockHeading = useRef<HTMLHeadingElement>(null);
  const dockButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!detourOpen) return;
    const row = shownRow.current;
    shownRow.current = null;
    const back = row === null ? null : detourRows.current?.querySelectorAll("li")[row]?.querySelector<HTMLButtonElement>("button");
    if (back) back.focus();
    else detourHeading.current?.focus();
  }, [detourOpen]);
  useEffect(() => {
    if (dockOpen) dockHeading.current?.focus();
  }, [dockOpen]);
  // One side menu open at a time: each opens to the buttons' left, More's bubbles too.
  const openMenu = (which: "detour" | "dock" | "311" | "winter" | null) => {
    setMenuWinter(which === "winter");
    setDetourOpen(which === "detour");
    setDockOpen(which === "dock");
    setMenu311(which === "311");
    if (which) {
      setMoreOpen(false);
      setSettingsOpen(false);
    }
  };
  // Another menu opened (the dock's, 311's, More) after a row's Show on map: that is a close too, so Detour starts afresh
  // and its pins go.
  useEffect(() => {
    if (!dockOpen && !menu311 && !moreOpen) return;
    shownRow.current = null;
    setDetourKind(null);
    setDetourPinsKept(false);
  }, [dockOpen, menu311, moreOpen]);
  // A share bike (lib/rideDock.ts): undocked at the last fix at the first dock (tripRide.ts), or the start where there is
  // no walk to it; reaching a dock ridden to with the dock button starts the time again.
  const shareBike = !!trip?.shareBike;
  // Resumed past the line with no bike kept: it was docked and walked away from.
  const bikeOver = resumedPast !== null && !resumedBefore && undockedAt === null;
  const [undockAt, setUndockAt] = useState<number | null>(() => (trip?.shareBike && !trip.approach && !bikeOver ? (undockedAt ?? Date.now()) : null));
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (undockAt === null) return;
    setNow(Date.now());
    const timer = window.setInterval(() => setNow(Date.now()), 15_000);
    return () => window.clearInterval(timer);
  }, [undockAt]);
  // The spoken warning at 35 minutes and every 5 after (lib/rideDock.ts warningDue); not while docked or at the end.
  const warnedAt = useRef<number | null>(null);
  useEffect(() => {
    warnedAt.current = null;
  }, [undockAt]);
  const undockRef = useRef(undockAt);
  // Kept with the trip left going, so a page reloaded or Keep riding is still on the bike (lib/rideResume.ts).
  useEffect(() => {
    if (keepLeft && undockAt !== null) keepLeftRideBike({ undockAt });
  }, [keepLeft, undockAt]);
  undockRef.current = undockAt;
  // Docked again (lib/rideDock.ts): the dock's name while docked, its place, and where the rider stands still.
  const [docked, setDocked] = useState<string | null>(null);
  const dockedRef = useRef<LonLat | null>(null);
  const still = useRef<Still | null>(null);
  // The dock the rider chose with the dock button: stopped there a short while is enough.
  const chosenDock = useRef<{ point: LonLat; name: string } | null>(null);
  const restartTime = () => {
    dockedRef.current = null;
    still.current = null;
    setDocked(null);
    setUndockAt(Date.now());
  };
  const arrived = ride.arrived;
  // Arrived at the drop-off, the button stays for a dock found full, until the rider has walked off (lib/tripRide.ts dockLeaveStep).
  const [offBike, setOffBike] = useState(bikeOver);
  useEffect(() => {
    if (keepLeft && offBike) keepLeftRideBike(null);
  }, [keepLeft, offBike]);
  const leaving = useRef<DockLeave | null>(null);
  const dockStays = shareBike && (!arrived || (!!trip?.shareDocks?.dropoff && !offBike));
  // When the dock button goes at the end: a focus in it (or its menu) goes to Where am I?.
  useEffect(() => {
    if (!arrived || dockStays) return;
    setDockOpen(false);
    const active = document.activeElement;
    if (!active || active === document.body || !active.isConnected) whereRef.current?.focus({ preventScroll: true });
  }, [arrived, dockStays]);
  useEffect(() => {
    if (undockAt === null || docked || arrived || ended.current) return;
    const mark = warningDue(undockedMinutes(undockAt, now), warnedAt.current);
    if (mark === null) return;
    warnedAt.current = mark;
    const text = undockedWarning(mark);
    // Said at once through the rider's outputs (and the polite region with neither chosen), and shown.
    announcer.current?.answer(text);
    if (prefsRef.current.output === "neither") setPolite((p) => ({ text, count: p.count + 1 }));
    showToast(text);
  }, [undockAt, now, docked, arrived, showToast]);
  const gate = useRef(new ReplanGate()).current;
  // In the phone app (lib/nativeShell.ts) the lock and the watch are the native ones; in a browser, the browser's.
  const wake = useRef(new ScreenWake(rideWake())).current;
  const env = useRef(geoEnv ?? rideGeoEnv()).current;

  // The outputs: the screen reader's regions and the voice, as the rider chose; through the throttle.
  const deliver = useCallback((said: Said) => {
    const output = prefsRef.current.output;
    // A jog's next turn (`after`) in the polite region, so it is read after the turn before rather than in place of it.
    if (toScreenReader(output)) (said.urgent && !said.after ? setAssertive : setPolite)((s) => ({ text: said.text, count: s.count + 1 }));
    // The voice as chosen; in the phone app also "my screen reader" while the page is hidden or in the corner window
    // (nativeShell.ts, RidePip.tsx pageOutOfSight).
    // A turn cue's tone goes with the voice (lib/cueTone.ts): a rider with the voice off hears neither.
    if (speaksAloud(output, pageOutOfSight())) rideVoice.speak(said.text, said.urgent, said.after, chimeOf(said.mark), said.again, said.keep);
    // A turn's "now" buzzes for its side with any output but Neither (Stephen 2026-11-13: no new switches).
    if (output !== "neither" && (said.mark === "left" || said.mark === "right")) rideBuzz(said.mark);
  }, []);
  const announcer = useRef<Announcer | null>(null);
  if (announcer.current === null) {
    announcer.current = new Announcer(deliver);
    // A cue the throttle dropped unsaid, in the ride's cue log (lib/cueRecorder.ts).
    announcer.current.onDrop = (text) => rideCueLog.voice("dropped", text, Date.now());
  }
  // The ride's cue log starts with the ride (a Resume starts a new one); a new route's cues are numbered afresh.
  // Not a simulated one's: the last real ride's stays for its summary.
  useEffect(() => {
    if (sim) return;
    rideCueLog.start(Date.now());
    return () => rideCueLog.end();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps -- once, at Start ride

  // After the page comes back from the background: say where the rider is once, on the next fix.
  const sayWhereNext = useRef(false);
  // `onward`: a walk or train after the line (lib/onward.ts), whose cues are not measured along it.
  const say = useCallback((events: RideEvent[], onward = false) => {
    // A cue held back by the throttle is said with the distance as it is then (review RIDE-4), from the rider's place.
    for (const made of events) {
      // A stop marked done that the line still runs through: ridden past, not arrived at; a turn said with it alone.
      const event = made.cue && markedCue(made.cue) ? made.turn : made;
      if (!event) continue;
      if (skipping.current && event.cue?.kind === "end" && !event.respoken) onTheWay.current = { text: event.spoken, at: Date.now() };
      rideCueLog.made(event, onward ? null : rideRef.current.progressM, rideRef.current.fix?.accuracyM ?? 0, Date.now());
      const line = modelRef.current;
      const again =
        event.respoken &&
        (() => {
          // A cue of the route before a re-route: not said.
          if (line !== modelRef.current) return null;
          // A walk's turns are measured along the walk, not the ride's line.
          const at = onward ? onwardRef.current?.walk : tripRef.current.walking ? tripRef.current.walk : rideRef.current;
          const text = at ? saidLater(event, at) : event.spoken;
          if (text) rideCueLog.alias(text, event.spoken);
          return text;
        });
      announcer.current?.say(
        event.spoken,
        event.urgent,
        // A walk after the line waits for the dock's or the stop's sentence, never cuts it off.
        event.after || (onward && event.urgent),
        again,
        cueMark(event),
        keptUntilSaid(event),
      );
      // Which way to walk is on no card: shown too.
      if (event.kind === "way") showToast(event.spoken);
    }
  }, [markedCue, showToast]);
  // A note about the ride itself (no GPS, the screen may sleep, paused): said once, politely, through the
  // rider's outputs, and through the polite region with "neither" chosen, since it changes what the rider
  // must do. Not with the voice as well: a screen reader on "voice" heard it twice (review RIDE-10).
  const notify = useCallback((text: string) => {
    if (!text) return;
    if (skipping.current) return void (onTheWay.current = { text, at: Date.now() });
    announcer.current?.note(text);
    if (prefsRef.current.output === "neither") setPolite((s) => ({ text, count: s.count + 1 }));
  }, []);
  const noteWake = useCallback(
    (held: boolean) => {
      // "Set your phone to keep it on" is no word for a computer.
      if (sim) return;
      // Never held: the browser cannot; held earlier this ride and let go: it stopped (review RIDE-8).
      const note = wake.noteFor(held);
      // Said whole, with this phone's own steps; shown as one line (ScreenSleepNote).
      if (note && note !== wakeSaid.current) notify(wakeWords(note, phone));
      wakeSaid.current = note;
      setWakeNote(note);
    },
    [notify, wake, phone, sim],
  );
  // The browser letting the lock go mid-ride (review RIDE-8): asked again, and said if it is not back.
  useEffect(() => {
    wake.whenLost(noteWake);
    return () => wake.whenLost(null);
  }, [wake, noteWake]);

  // The detour's own status (below): said like an answer, since the rider asked for it.
  useEffect(() => {
    void campsites();
  }, [campsites]);
  const [detourStatus, setDetourStatus] = useState("");
  const [detourList, setDetourList] = useState<DetourFound | null>(null);
  // A new list (a new search, a detour or Instead chosen, a re-plan): a kept row's index would point at another place,
  // so the row and the pins kept after Show on map go; with the menu closed, it starts afresh too.
  useEffect(() => {
    shownRow.current = null;
    setDetourPinsKept(false);
    if (!detourOpenRef.current) setDetourKind(null);
  }, [detourList]);
  const [detourQuery, setDetourQuery] = useState("");
  // `shown`, where given, is the screen's shorter words for the same news; `text` is still said whole.
  const sayDetour = useCallback((text: string, shown = text) => {
    setDetourStatus(shown);
    // Shown in the detour's menu while it is open; by the side buttons otherwise (the dock's, a re-plan's outcome).
    if (!detourOpenRef.current) showToast(shown || text);
    // On demand, as Where am I? is: through the rider's outputs, and the polite region with neither chosen.
    announcer.current?.answer(text);
    if (prefsRef.current.output === "neither") setPolite((s) => ({ text, count: s.count + 1 }));
  }, [showToast]);
  // A ride's one route request (a re-plan, a detour, the way to the start): the route alone, at the ride's own dials,
  // as the leg's ride type takes them (a Bikeshare or transit leg's plain one: rideTrip.ts legDials).
  const askRoute = (to: LonLat[], heading: number | null, aheadOnly: boolean, left: LonLat[] | null = null) =>
    requestRoute(to, preset, { dials: legDials({ ...dialsRef.current, loop: false }, preset, legBike), vias: viaIndices(to, VIA_MARKS.isVia), straight: drawnLegs(to), routeOnly: true, confirmLong: true, blocked: blockedRef.current, heading, aheadOnly, left, rideReplan: true, dirtRidden: dirtRidden.current, dirtClosed: dirtClosed.current, mtbDone: mtbDone.current });
  // The re-plan (plan section 4): one POST /api/route from here through the stops not yet passed to the end.
  // With `via`, a detour: from here to that place first, then on through what was left (the nearest water
  // or restroom, below). A detour's place becomes a stop of the new route, so it is cued and arrived at.
  const replan = useCallback(
    async (here: LonLat, via?: LonLat, asked = false, turnRound = false, check = false, skip?: number, done?: ReadonlySet<number>, back?: StopBack, unsaid = false): Promise<boolean> => {
      if (ended.current) return false;
      // Begun at the last station, its plan not in yet: the rider's own ask is for that one, never back to the first station.
      if (lastLegAsking.current) {
        if (asked || via) lastLegRef.current();
        return false;
      }
      const current = rideRef.current;
      // The way the rider is going (the owner, 2026-10-18: "Penalize U turns", "For rerouting"): the new route sets
      // off ahead unless turning round saves half a mile. Not after Road closed, where turning round is the point.
      const heading = turnRound ? null : (current.goodFix?.headingDeg ?? null);
      // Two U-turns ridden past: the rider means to stay on this way, so this one sets off ahead whatever turning saves.
      const aheadOnly = uturnAheadOnly(uturns.current, heading);
      // A re-route: every stop and via point still ahead is kept (2026-10-24, 2026-10-27; only the next via point may be
      // left out, below), a via point the rider rode past beside the line is not (replanFromM); the stop the rider
      // skipped (a place chosen instead of it) is left out; one marked Done is reached (lingeredRef, below).
      // The same kept points for the way back below, so its stops keep their numbers in the new plan.
      // A restart part way (`done`, RestartStopsDialog): the stops the rider left unticked, behind or not.
      // Not yet placed (held for the way the rider is going): from the first pass near here, never the start (heldProgressM).
      const progressM = heldProgressM(modelRef.current, current, here);
      const fromM = replanFromM(modelRef.current, progressM, here);
      const keptAll = done
        ? restartKept(modelRef.current, progressM, plan.current.points, plan.current.loop, done)
        : replanKept(modelRef.current, progressM, plan.current.points, plan.current.loop, fromM).filter((i) => i !== skip);
      // A stop or via point the rider came near and rode away from is reached (NEAR_STOP_M; a via point once near, NEAR_VIA_M); a restart's own picks stand.
      // A stop reached by lingering is reached at once, the rider still by it (lingeredRef).
      const keptPoints = done
        ? keptAll
        : keptAll.filter((i) => !leftNearStop(nearStopsRef.current, plan.current.points[i], here) && !lingeredRef.current.has(plan.current.points[i]));
      // Each via point where the planned line passes it, so the re-route rides the way the planned route did (viaOnLine).
      // Undo after Done, the stop already left out by a re-route (`back`): put back where it sat in the plan's order.
      const keptHere = withoutStop(viaOnLine(modelRef.current, plan.current.points, VIA_MARKS), keptPoints, here, skip ?? -1);
      const keptBack = back ? withStopBack(keptHere, back.point, back.order) : keptHere;
      // Make next's order, or Undo's (orderDue): the points it holds in its sequence. Not for a restart (its own picks).
      const order = done ? null : orderDue.current;
      const keptLeft = order ? inOrder(keptBack, order) : keptBack;
      // A loop's way home keeps to the loop (lib/replanning.ts loopShapePoint): through the middle of what was planned for
      // it, a via point, so the re-plan to the start is not the way out again. Only the end left ahead, and not for a
      // detour or a restart; left out again as a via point is, where it costs more than VIA_SKIP_EXTRA_S (below).
      // Not before an end that ends a drawn leg: that leg would run straight from the shape point (shapesHome, R2-8).
      const endDrawn = keptLeft.length > 0 && VIA_MARKS.isDrawn(keptLeft[keptLeft.length - 1]);
      const shape = shapesHome({ loopRide, detour: !!via, restart: !!done, keptPoints: keptPoints.length, endDrawn }) ? loopShapePoint(modelRef.current, fromM) : null;
      const left = shape ? [keptLeft[0], VIA_MARKS.shape([shape.point[0], shape.point[1]]), ...keptLeft.slice(1)] : keptLeft;
      // `let`: a re-route that leaves out the next via point (VIA_SKIP_EXTRA_S, below) rides the points without it.
      let points = via ? detourPoints(left, via) : left;
      if (!points) {
        sayDetour(DETOUR_FULL);
        return false;
      }
      // A held U-turn's silent check does not take the gate, so the rider's own asks are never held up by it; one of
      // theirs voids it (the ticket).
      // The re-route a stop reached out of order calls for (reorderDue) does not wait out the gap since the last one.
      // So does Undo's, putting a stop marked done back (`back`).
      const prompt = (reorderDue.current || !!back) && !via && !check && !done;
      if (prompt) gate.lift();
      if (check ? gate.busy || checking.current : !gate.begin(Date.now())) {
        // Only a detour is the rider's own ask; an automatic re-plan held back by the gate says nothing.
        if (via) sayDetour(DETOUR_BUSY);
        return false;
      }
      const ticket = (replanTicket.current += 1);
      askedOrder.current = { ticket, order };
      autoReplan.current = !asked && !via && !done && !unsaid ? ticket : null;
      // The re-route a stop reached out of order calls for: made once, and not voided by being on a line again (the rider
      // may stand on the one planned while they lingered, through the stop).
      if (prompt) {
        reorderDue.current = false;
        autoReplan.current = null;
      }
      if (back) restoreDue.current = null;
      if (check) checking.current = true;
      // Riding a rough route found on the phone, asked again as the signal returns (onOnline): with no new route the
      // ride goes on as it is, nothing said.
      const upgrade = autoReplan.current === ticket && !check && !current.off && onRough();
      if (upgrade) upgradeTicket.current = ticket;
      // A held U-turn's check for a way ahead (UTURN_RECHECK_MS) is silent: nothing shown or said unless it finds one.
      // Nor of the one made as a station's quiet ends (`unsaid`, lib/stationQuiet.ts), found or not.
      // Nor of a rough route asked again (`upgrade`), each time the planner is checked.
      if (!check && !unsaid && !upgrade) {
        setReplanning(true);
        setReplanNote("");
      }
      // The quiet level hears nothing unprompted but arrival, and the stoker only that a new route was
      // found (plan section 3, off route said once); the note stays on screen for all. A detour's outcome
      // answers the rider's ask, so it is said whatever the level (sayDetour); so is Re-plan from here's.
      const tell = (note: string) => {
        if (via) {
          sayDetour(note);
          return;
        }
        const told = replanTold(asked, prefsRef.current.verbosity, note);
        if (told === "say") announcer.current?.say(note, note === REPLAN_NO_AHEAD);
        if (told === "answer") {
          announcer.current?.answer(note);
          if (prefsRef.current.output === "neither") setPolite((s) => ({ text: note, count: s.count + 1 }));
        }
      };
      // No answer in REPLAN_TIMEOUT_MS: the rider is told there is no signal, and the gate is let go as a failure
      // (`released`), so a request hung on a half-open connection no longer holds every re-route back: the next
      // automatic try (after the gate's gap or back-off), the `online` retry and Re-plan from here can start. The
      // request goes on, and a late new route is still taken unless a newer re-plan has started since (the ticket).
      // The gate is let go even for a re-plan voided meanwhile (back on route, Keep the planned route, a dock chosen):
      // only what is said depends on the ticket (the 2026-12-02 review, Ride R2).
      let released = false;
      const noSignal = turnRound || (asked && roundOwed()) ? NO_WAY_ROUND_SAID : REPLAN_NO_SIGNAL;
      const timer = check ? undefined : window.setTimeout(() => {
        if (ended.current) return;
        released = true;
        gate.finish(false);
        if (ticket !== replanTicket.current) return;
        setReplanning(false);
        if (upgrade || unsaid) return;
        setReplanNote(noSignal);
        tell(noSignalSaid(modelRef.current, rideRef.current, noSignal));
      }, REPLAN_TIMEOUT_MS);
      // The rider is riding a plan already made: a long one is not asked to be confirmed again (a signed-out
      // rider's re-plan of a long ride was refused for want of it).
      // An automatic re-route keeps off the stretch of the planned line the rider just turned off, unless going back
      // saves half a mile, and its way back joins past it (lib/rejoin.ts leftStretch). Not when asked, a detour, Road
      // closed, a held U-turn's check, a restart, a skipped or restored stop, a new order or a fixed route; nor when the
      // rider is not off the line (a stop reached out of order or marked Done, a rough way back retried online).
      const leftLine = current.off && !prompt && !jumpedRef.current && !asked && !via && !turnRound && !check && !done && skip === undefined && !back && !order && !fixedRef.current ? leftStretch(modelRef.current, progressM, keptPoints) : null;
      // Where the phone finds a way back itself (phoneWay, below), a request that stalls with the server out of reach is not
      // waited for (lib/plannerOut.ts): it counts as one that did not get through. A planner busy for a moment is asked
      // once more first.
      const phoneCan = !via && !check && !done && !upgrade && (offlineNet.current !== null || regionPacks.current.any());
      const ask = async (to: LonLat[]): Promise<RouteResult> => {
        const send = () => askRoute(to, heading, aheadOnly, leftLine?.line ?? null);
        if (!phoneCan) return send();
        const asking = askTwice(send, () => !voided(), BUSY_ASK_AGAIN_S);
        const answer = await answerOrOut(asking);
        if (answer !== OUT) return answer;
        return (await phoneWay()) ? { ok: false, error: unreached() } : asking;
      };
      let found: RouteResponse | null = null;
      let failed: ErrorKind | null = null;
      let note = REPLAN_FOUND;
      let skippedVia = false;
      const voided = () => ended.current || ticket !== replanTicket.current;
      // Never back onto a road the rider marked closed: a way back joins the route past it.
      // Marked off the line, or a closure asked about: past where the line itself runs along it.
      const shutRoads = [...blockedRef.current, ...suddenClosed.current];
      const closed = Math.max(blockedUntil.current?.model === modelRef.current ? blockedUntil.current.untilM : -Infinity, closedUntil(modelRef.current, shutRoads, progressM));
      // The way back found on the phone, over the network kept with the route (lib/offlineWayBack.ts), looked for once. Not
      // for a detour, a held U-turn's check or a restart (phoneCan), whose places the planned line does not lead to. Ridden
      // only until the signal is back: the `online` retry below then plans again from where the rider is (offlineRoute).
      let phoneFound: Promise<RouteResponse | null> | undefined;
      const phoneWay = () => (phoneFound ??= findPhoneWay());
      const findPhoneWay = async (): Promise<RouteResponse | null> => {
        // The last network fetched, even for an earlier route of this ride (a new one is fetched only with a signal): it
        // covers the planned line this ride set out on, which a way back or a re-plan mostly keeps to.
        const net = offlineNet.current;
        // Never back onto a road the rider marked closed: joined past it, as the server's way back is, and never along it.
        const joinFrom = Math.max(progressM, closed);
        const over = (network: OfflineNetwork) => offlineWayBackRoute(network, routeRef.current, here, joinFrom, keptPoints, shutRoads);
        let way = net ? over(net.network) : null;
        // Off that network (or none was fetched): the fallback maps kept that cover the rider and the route ahead, if
        // any are (lib/openPacks.ts), opened the first time they are needed and held while they are the ones near, priced
        // as the ride is when its own prices were fetched. Not readable this time (storage busy, say): tried again at the
        // next re-plan.
        const ahead = { line: routeRef.current.geometry.coordinates as LonLat[], progressM: joinFrom };
        // Squares near first, then once more of those kept.
        for (const look of [() => regionPacks.current.open(here, ahead), () => regionPacks.current.more(here)]) {
          if (way || voided()) break;
          const pack = await look();
          if (pack && !voided()) way = over({ graph: pack.graph, levelFactor: net?.network.levelFactor ?? pack.levelFactor });
        }
        return way;
      };
      // Off a route the rider chose over the first, the way back to it ahead first (routing audit D15; the owner,
      // 2026-10-27: "stops need to be made and via points should be followed as the default unless there's an
      // overriding reason to change"), so a new plan does not pull them back toward the route they turned down; a new
      // plan only where there is no way back. A way back is a short ask or three, not a plan to the end. On a loop too, so
      // the rest of the loop stays the loop (the hunt, 2026-11-08, V1).
      // A stop jumped (a later one reached first, lingerStep): the stops left go in the quickest order, by Best order's own
      // answer (lib/stopOrder.ts quickestOrder), the end kept last, so the rider is not sent back along the list. Not for a
      // detour, a check, a restart, a Mass Ride (its field keeps the organiser's order) or a leg drawn by hand. No answer
      // in ORDER_WAIT_MS: the plan's order. A new plan, never the way back to the route that led to the jumped stop.
      let reordered: LonLat[] | null = null;
      if (jumpedRef.current && !order && !via && !check && !done && !trip?.onFoot && !isMassRide(preset) && !points.some((p) => VIA_MARKS.isDrawn(p))) {
        const orderDials = legDials({ ...dialsRef.current, loop: false }, preset, legBike);
        // Answered in time (changed or not, or refused), or nothing to order: not asked again by a later re-route.
        let answered = true;
        const quicker = await quickestOrder(points, VIA_MARKS.isVia, (stops) => {
          answered = false;
          return new Promise<StopOrderResult | null>((resolve) => {
            const timer = window.setTimeout(() => resolve(null), ORDER_WAIT_MS);
            requestStopOrder(stops, preset, orderDials)
              .catch(() => null)
              .then((result) => {
                window.clearTimeout(timer);
                if (result) answered = true;
                resolve(result);
              });
          });
        });
        if (quicker && !voided()) {
          points = quicker;
          reordered = quicker;
        } else if (answered && !quicker) jumpedRef.current = false;
      }
      // Nor where the phone itself planned the route still ridden: the server plans the whole of it, once.
      const backFirst = !reordered && !(routeRef.current.phone_plan && onRough()) && rejoinsFirst(routeRef.current, { asked, detour: !!via, check, restart: !!done, skip: skip !== undefined || !!back || !!order }, loopRide);
      if (backFirst) {
        const back = await wayBackRoute(routeRef.current, modelRef.current, progressM, here, keptPoints, ask, voided, closed, leftLine?.untilM);
        if ("route" in back) {
          found = back.route;
          // The planned route ahead, so its kept points without a loop's shape point (its stops numbered as joined).
          points = keptBack;
          note = REPLAN_REJOIN_AHEAD;
        } else failed = back.failed;
      }
      // No signal for the way back: a plan to the end would not get through either.
      if (!found && failed !== "network" && !voided()) {
        const result = await ask(points);
        found = result.ok ? result.route : null;
        failed = result.ok ? null : result.error.kind;
        // A re-route may leave out the next via point, never a later one and never a stop (Stephen, 2026-10-27: "Vias can
        // be skipped a little more, for instance if a road is closed, you shouldn't expect a 20 minute detour just to get
        // to the other side."): where the new route takes longer to reach it than the planned one would have from the
        // rider's place on it now (replanFromM) by more than viaSkipLimitS (5 minutes when asked, 15 on an automatic
        // re-route, so a small wrong turn keeps a via point placed to lengthen the ride), it is planned once more
        // without it. A loop's shape point (above, or kept from an earlier re-route) goes as one asked for, unsaid.
        const eased = easing.current?.ticket === ticket;
        // Not after a new order: its first point is no longer the planned next one.
        // Nor with a stop put back (`back`), which may be the first point.
        const next = result.ok && !reordered && !back && !order ? (shape ?? skippableVia(modelRef.current, keptPoints)) : null;
        const limitS = viaSkipLimitS({ asked, detour: !!via, check, restart: !!done, eased, shape: !!next && VIA_MARKS.isShape(points[1]) });
        if (result.ok && next && limitS !== null && viaSkipWorth(modelRef.current, fromM, next.atM, modelOf(result.route, points), 1, limitS) && !voided()) {
          const dropped = points[1];
          const without = points.filter((_, i) => i !== 1);
          const again = await ask(without);
          if (again.ok) {
            found = again.route;
            points = without;
            // Said only for a via point the rider placed: a loop's shape point, this one's or one kept from an earlier
            // re-route (VIA_MARKS.shape), goes unsaid.
            skippedVia = !VIA_MARKS.isShape(dropped);
          }
        }
        // No new route to the end: the way back to the planned route, which goes on from there (lib/rejoin.ts;
        // the owner, 2026-10-17), unless it was tried first. Not for a detour, whose place the planned route does not
        // pass. The no-signal timer runs on through it.
        if (!result.ok && !backFirst && !via && !check && !upgrade && startsWayBack(result.error.kind) && !voided()) {
          const kept = keptPoints;
          const back = await wayBackRoute(routeRef.current, modelRef.current, progressM, here, kept, ask, voided, closed, leftLine?.untilM);
          if ("route" in back) {
            found = back.route;
            points = keptBack;
          } else if (back.failed) failed = back.failed;
          note = REPLAN_REJOIN;
        }
      }
      // No signal for a re-plan or the way back, or the planner out: the phone's own way back, said as rough.
      let rough = false;
      if (!found && phoneCan && outKind(failed) && !voided()) {
        found = await phoneWay();
        if (found) {
          rough = true;
          points = keptBack;
          note = REPLAN_OFFLINE;
        }
      }
      window.clearTimeout(timer);
      // Answered: no longer under way (a new route taken now is the one the rider then rides).
      if (autoReplan.current === ticket) autoReplan.current = null;
      if (check) checking.current = false;
      else if (!released) gate.finish(found !== null);
      // Let go at the timeout and answered late with a route that is still taken (nothing newer since): the back-off
      // starts afresh.
      else if (found && !voided() && !gate.busy) gate.finish(true);
      // Road closed pressed while this one was under way: this answer did not leave that road out, so it is
      // dropped (the press voided it) and the ride is planned again from where the rider is now.
      if (!check && closedPending.current && !ended.current) {
        closedPending.current = false;
        // An End MTB press waiting too is in this one (askRoute sends mtbDone), and so is a closure ahead
        // (Reroute around it): the closures are read again for it.
        mtbDonePending.current = false;
        suddenPending.current = false;
        gate.online();
        void replanRef.current(rideRef.current.goodFix?.point ?? here, undefined, true, true);
        return false;
      }
      // End MTB pressed meanwhile (mtbDonePress): this answer may ride the trails, so it is dropped too. So is
      // one asked before a closure ahead was said (Reroute around it, SuddenClosureDialog).
      if (!check && (mtbDonePending.current || suddenPending.current) && !ended.current) {
        mtbDonePending.current = false;
        suddenPending.current = false;
        closedPending.current = false;
        gate.online();
        void replanRef.current(rideRef.current.goodFix?.point ?? here, undefined, true);
        return false;
      }
      if (voided()) return false;
      // Still no way ahead: the held route stays as it is, and nothing is said.
      if (check && (!found || heading === null || setsOffBack(found.geometry.coordinates, heading))) return false;
      setReplanning(false);
      // The planner answered, with none: no way round is owed any more.
      const unheard = outKind(failed);
      if (!found && !unheard) roundDue.current = null;
      if (!found) {
        // Already told "No signal" at the timeout: not said again.
        if (released || upgrade) return false;
        if (unsaid) return false;
        const lost = failed === "network" || (unheard && noSignal === NO_WAY_ROUND_SAID);
        const said = lost ? noSignal : REPLAN_FAILED;
        setReplanNote(said);
        tell(lost ? noSignalSaid(modelRef.current, rideRef.current, noSignal) : said);
        return false;
      }
      plan.current = { points, loop: false };
      // In the order Make next (or its Undo) made due: done with it, and the new line's first stop is the one named. Also
      // where a re-route asked before it (or in another order) happens to follow it.
      const due = orderDue.current;
      if (due && followsOrder(points, due)) {
        orderDue.current = null;
        setMadeNext(null);
      }
      // Ridden in the quickest order now: a later re-route keeps it, until another stop is jumped.
      if (reordered && points === reordered) jumpedRef.current = false;
      replannedFrom.current = here;
      // The first route, without the picker, during a ride (plan section 4).
      announcer.current?.drop();
      // Turned round (the API keeps a U-turn only where it saves half a mile): said plainly, and the first cue.
      const turned = heading !== null && setsOffBack(found.geometry.coordinates, heading);
      uturnRoute.current = turned ? found : null;
      // Counted, said and held there; a way back that turns round is not held (the rider was told to follow it), and
      // a re-route made while stopped (no heading; not Road closed) leaves the count as it is.
      // A Calmer or Flatter press is not riding past a U-turn either: it leaves the count as it is (lib/rideEase.ts).
      const press = easing.current?.ticket === ticket ? easing.current : null;
      const counted = uturnStep(uturns.current, { kind: "rerouted", turned, atSignal: found.turns_at_m != null, aheadOnly, stopped: (heading === null && !turnRound) || press !== null, note, now: Date.now() });
      uturns.current = counted.state;
      note = counted.note ?? note;
      // "Skipping via point. New route found." (or its U-turn or keep-ahead form), briefly.
      if (skippedVia) note = viaSkippedNote(note);
      if (press) {
        press.outcome = note === REPLAN_REJOIN ? "rejoin" : "found";
        if (press.outcome === "found" && !turned && sameLine(found.geometry.coordinates, press.before.geometry.coordinates)) note = EASE_SAME[press.which];
      }
      const model = modelOf(found, points);
      modelRef.current = model;
      // A route that rides a dirt trail is not the rider on one: that is set as they ride it (onFix, rodeDirt).
      if (found.dirt_closed) dirtClosed.current = true;
      setRoute(found);
      const wasRough = onRough();
      offlineRoute.current = rough ? found : null;
      if (rough) recheckSoon.current();
      // The ride as it now stands is what a page closed mid-ride resumes (lib/rideResume.ts); never a trip's leg.
      if (!trip && keepLeft) keepLeftRide({ route: found, points, loop: false, preset, dials: dialsRef.current, fixed: fixedRef.current, replans: rideReplans(loopRide, blockedRef.current, dirtRidden.current, dirtClosed.current, mtbDone.current) }, VIA_MARKS, Date.now());
      // The new route's own standard way through a closure it goes round, if any (none past a road marked closed).
      const through = blockedRef.current.length ? null : (found.closure_through ?? null);
      otherRef.current = through;
      setOther(through);
      onStandard.current = false;
      // The rider stays where they are on the map until the next fix places them on the new route.
      const fresh = { ...startState(), fix: rideRef.current.fix, goodFix: rideRef.current.goodFix };
      rideRef.current = fresh;
      setRide(fresh);
      setKeepPlanned(false);
      if (unsaid) return true;
      if (wasRough && !rough) note = `${FALLBACK_OFF} ${note}`;
      setReplanNote(note);
      tell(note);
      return true;
    },
    [preset, gate, sayDetour, trip, keepLeft, loopRide, legBike],
  );
  const replanRef = useRef(replan);
  replanRef.current = replan;

  // The ride started away from its start (Stephen, 2026-11-06: "If you start a route and aren't near the starting point,
  // the starting point will be the first stop"): asked once, at the first good enough fix before the rider is placed on
  // the line. Not on a Bikeshare or transit trip (its walk to the dock comes first), on foot (Walk's turns are the planned
  // walk's own, lib/walkCues.ts), on a resumed ride or after Undo.
  const startToRide = !trip?.approach && !trip?.onFoot;
  const startChecked = useRef(!startFirst || !startToRide || resumeStats !== null || resumedPast !== null);
  // And, on any trip, whether they may be on its first train or bus already.
  const aboardChecked = useRef(!startFirst || resumeStats !== null || resumedPast !== null);
  const askedAboard = useRef<LonLat | null>(null); // that train's or bus's first stop
  // Started at the last station, the trains already behind the rider (lib/stationQuiet.ts startsPastTrains): the last leg is
  // planned from there, and till it is in, fixes move the marker only. Asked at the first good fix, as the start is, and on
  // a resumed ride too: one closed before its first station and opened at the last.
  const lastLegChecked = useRef(!trip || resumedPast !== null);
  const lastLegAsking = useRef(false);
  const [lastLeg, setLastLeg] = useState(false);
  const lastLegRef = useRef<() => void>(() => undefined);
  // Go to the start or Join from here asked, or the way to the start under way: fixes move the marker only, so the
  // rider is not placed part way along meanwhile.
  const toStartAsking = useRef(false);
  // Asked with what the rider may be on already, if anything ("bus"); null: not asked.
  const [startAsk, setStartAsk] = useState<{ aboard: AboardKind | null } | null>(null);
  // Where it was asked: ridden RESTART_AUTO_M from there unanswered, it closes by itself (onFix).
  const startAskAt = useRef<LonLat | null>(null);
  // The route as planned, kept while the rider rides to its start: back within START_NEAR_M of the start (anywhere
  // round a big place such as Union Station or Dupont Circle, any entrance), it is the ride's route again from where
  // they are (startReached, onFix). Stephen, 2026-11-06: "Make sure to route from there, because many locations can be
  // quite large ... We shouldn't expect them to go to a specific one."
  const beforeStart = useRef<{ route: RouteResponse; plan: { points: LonLat[]; loop: boolean }; asked: boolean; rough: boolean } | null>(null);
  // What the rider can change on the way there, as it was: changed, the planned route is not put back (startReached).
  const startWith = useRef({ dials, blocked: blockedRef.current, mtbDone: mtbDone.current });
  // The way to the start (lib/rejoin.ts toStartRoute): from here to the start, planned on its own, then the planned
  // route unchanged, so a chosen route, a file or a group's shared line stays as it was. Answers whether it was taken;
  // not taken (no route, no signal, a newer ask), the ride goes on as before.
  const rideToStart = useCallback(
    async (here: LonLat, asked: boolean): Promise<boolean> => {
      const start = plan.current.points[0];
      // Not through the re-plan gate: a failed ask here never holds back the first re-route, and Re-plan from here
      // pressed meanwhile goes ahead (its newer ticket drops this answer). Automatic re-plans wait (toStartAsking).
      if (ended.current || !start) return false;
      const ticket = (replanTicket.current += 1);
      setReplanning(true);
      setReplanNote("");
      // A moving rider's heading goes with it, as a re-route's does: the way to the start sets off ahead unless turning
      // round saves half a mile (the hunt, 2026-11-08, V6: it was asked with none, so it could turn a rider round).
      const result = await Promise.race([
        askRoute([here, start], rideRef.current.goodFix?.headingDeg ?? null, false),
        new Promise<null>((done) => window.setTimeout(() => done(null), REPLAN_TIMEOUT_MS)),
      ]).catch(() => null);
      const found = result && result.ok ? result.route : null;
      if (ended.current || ticket !== replanTicket.current) return false;
      setReplanning(false);
      if (!found) {
        // The rider asked for it (or rode on away from the line): said, and the ride goes on as Join from here.
        const said = !result || (!result.ok && result.error.kind === "network") ? REPLAN_NO_SIGNAL : REPLAN_FAILED;
        setReplanNote(said);
        // No signal: the ride goes on as Join from here, so the way back to the planned line is said with it, as drawn.
        sayDetour(said === REPLAN_NO_SIGNAL ? noSignalSaid(modelRef.current, rideRef.current) : said);
        return false;
      }
      const was = plan.current;
      const rough = onRough();
      beforeStart.current = { route: routeRef.current, plan: was, asked, rough };
      startWith.current = { dials: dialsRef.current, blocked: blockedRef.current, mtbDone: mtbDone.current };
      // The start as a stop of its own, named and numbered 1, so the cue says "Stop 1, Start."; the plan's own pairs after it.
      const first = VIA_MARKS.named([start[0], start[1]], t("Start"));
      startStop.current = first;
      const points = [here, first, ...was.points.slice(1), ...(was.loop ? [start] : [])];
      const joined = toStartRoute(found, routeRef.current, was.points.length, was.loop);
      plan.current = { points, loop: false };
      replannedFrom.current = here;
      announcer.current?.drop();
      const model = modelOf(joined, points);
      modelRef.current = model;
      setRoute(joined);
      // The rest of it is still the phone's own.
      offlineRoute.current = rough ? joined : null;
      if (!trip && keepLeft) keepLeftRide({ route: joined, points, loop: false, preset, dials: dialsRef.current, fixed: fixedRef.current, replans: rideReplans(loopRide, blockedRef.current, dirtRidden.current, dirtClosed.current, mtbDone.current) }, VIA_MARKS, Date.now());
      otherRef.current = null;
      setOther(null);
      onStandard.current = false;
      const fresh = { ...startState(), fix: rideRef.current.fix, goodFix: rideRef.current.goodFix };
      rideRef.current = fresh;
      setRide(fresh);
      setReplanNote(START_FIRST_SAID);
      sayDetour(START_FIRST_SAID);
      return true;
    },
    // modelOf reads refs only.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [preset, sayDetour, trip, keepLeft],
  );
  // The rider's answer (StartFirstDialog), or the ride's own once they ride on: to the start, its stop 1, or on from here
  // as a ride off its line, re-planned to the route ahead, with Already done? asked about the stops behind as usual.
  const chooseStart = (start: boolean, at?: LonLat) => {
    const askedAt = startAskAt.current;
    if (!askedAt) return;
    startAskAt.current = null;
    setStartAsk(null);
    // On foot, or walked to a dock or a station first, the trip goes on as planned: nothing is planned to its start.
    if (!startToRide) start = false;
    // A rough fix since the ask (a Wi-Fi guess under trees) is not planned from: the ask's own fix is.
    const last = rideRef.current.fix;
    const here = at ?? (last && last.accuracyM <= POOR_FIX_M ? last.point : askedAt);
    if (!start || !here) {
      toStartAsking.current = false;
      return;
    }
    // The stops behind the rider are not asked about: none are, the whole route is ahead.
    const asked = restartAsked.current;
    restartAsked.current = true;
    void rideToStart(here, asked).then((taken) => {
      toStartAsking.current = false;
      if (!taken) restartAsked.current = asked;
    });
  };
  // "I'm on the bus": what comes before it is behind them, and it is followed from where they are.
  const alreadyAboard = () => {
    const now = Date.now();
    const before = partsBefore();
    const parts = before ?? onwardParts;
    const first = firstRide(parts);
    const fix = rideRef.current.fix;
    startAskAt.current = null;
    toStartAsking.current = false;
    setStartAsk(null);
    if (!first || !fix) return;
    if (!before) {
      const { ride: there } = arrivedAt(modelRef.current, rideRef.current);
      rideRef.current = there;
      tripRef.current = { ...tripRef.current, ride: there, walking: false };
      setWalking(false);
      setRide(there);
    }
    tripRef.current.walkSaid = true;
    onwardRef.current = { ...onwardFrom(parts, parts.indexOf(first), now), board: onBoardFrom(first.leg, fix.point, now) };
    followOnward({ ...fix, at: now });
    askWhere();
  };
  const chooseStartRef = useRef(chooseStart);
  chooseStartRef.current = chooseStart;
  // Near the start on the way there: the planned route again, unchanged, and the ride starts from here as any ride
  // started within START_NEAR_M of its start does (placed on the line, or joined to it as when off it).
  const startReached = () => {
    const back = beforeStart.current;
    if (!back) return;
    beforeStart.current = null;
    // Less traffic, a road closed, a stop done or skipped, a new order: the route ridden now has it and runs through the
    // start as its next stop, so it stays.
    const was = startWith.current;
    if (dialsRef.current !== was.dials || blockedRef.current !== was.blocked || mtbDone.current !== was.mtbDone || orderDue.current || back.plan.points.some((p) => lingeredRef.current.has(p))) return;
    startStop.current = null;
    // A re-plan still under way on the way there is dropped: its answer would bring the way to the start back.
    autoReplan.current = null;
    replanTicket.current += 1;
    setReplanning(false);
    // Already done? is asked about the planned route's stops as on any ride begun here.
    restartAsked.current = back.asked;
    plan.current = back.plan;
    replannedFrom.current = null;
    announcer.current?.drop();
    modelRef.current = modelOf(back.route, back.plan.points);
    setRoute(back.route);
    offlineRoute.current = back.rough ? back.route : null;
    if (!trip && keepLeft) keepLeftRide({ route: back.route, points: back.plan.points, loop: back.plan.loop, preset, dials: dialsRef.current, fixed: fixedRef.current, replans: rideReplans(loopRide, blockedRef.current, dirtRidden.current, dirtClosed.current, mtbDone.current) }, VIA_MARKS, Date.now());
    otherRef.current = null;
    setOther(null);
    onStandard.current = false;
    const fresh = { ...startState(), fix: rideRef.current.fix, goodFix: rideRef.current.goodFix };
    rideRef.current = fresh;
    setRide(fresh);
    setReplanNote(START_REACHED_SAID);
    sayDetour(START_REACHED_SAID);
  };
  const startReachedRef = useRef(startReached);
  startReachedRef.current = startReached;

  // The rider took the other line (lib/roadClosed.ts onOtherLine): it is the ride's route from here, the one left
  // the other line, with no re-plan and no "off route" (the owner, 2026-10-17: "If you take the standard route, just
  // keep going, if you move to the detour take that").
  const takeOther = useCallback((alongM: number, fix: RideFix) => {
    const was = routeRef.current;
    const next = otherRef.current;
    const nextModel = otherModelRef.current;
    if (!next || !nextModel) return;
    replanTicket.current += 1;
    uturns.current = uturnStep(uturns.current, { kind: "other-line" }).state;
    onStandard.current = !onStandard.current;
    announcer.current?.drop();
    routeRef.current = next;
    modelRef.current = nextModel;
    otherRef.current = was;
    setRoute(next);
    setOther(was);
    const fresh: RideState = { ...startState(), fix, goodFix: fix, goodAt: fix.at, progressM: alongM, speedMs: rideRef.current.speedMs };
    rideRef.current = fresh;
    setRide(fresh);
    setReplanning(false);
    setReplanNote("");
    setKeepPlanned(false);
    if (prefsRef.current.verbosity !== "quiet") announcer.current?.say(onStandard.current ? ON_STANDARD_SAID : ON_DETOUR_SAID, false);
  }, []);

  // Off a fixed route: where the way back was last said, and whether as the wrong way.
  const backAt = useRef<{ point: LonLat; wrong: boolean } | null>(null);
  // Weak GPS: poor fixes since the last good one (a stopped rider's GPS sends none at all: never reckoned on).
  const poorSeen = useRef(false);
  const estimateGround = useCallback(
    (): EstimateGround => ({
      poorSeen: poorSeen.current,
      lastSpeedMs: lastRealFix.current?.speedMs ?? null,
      free: !tripRef.current.walking && !tripRef.current.atDock && !dockingRef.current && !toStartAsking.current,
    }),
    [],
  );
  // No good fix for a minute, or for longer than the next turn is away: the turns ahead as a list, said
  // once; a good fix brings the turn-by-turn card back (the owner, 2026-10-16). Asked on each fix and on
  // a timer (below), so it comes when the fixes stop altogether too.
  const checkCueSheet = useCallback(
    (now: number) => {
      const state = rideRef.current;
      if (ended.current || state.arrived || pausedRef.current || partsBefore()) return;
      // Weak GPS on the line: the next turn still said, as an estimate, for up to ESTIMATE_MS (lib/navigate.ts
      // estimateStep). Not on the way to the dock or the start, nor while a question holds the ride.
      if (gpsWeak.current.goodAt < now) {
        const est = estimateStep(modelRef.current, state, now - gpsWeak.current.goodAt, prefsRef.current.verbosity, estimateGround());
        if (est.state !== state) {
          rideRef.current = est.state;
          setRide(est.state);
          say(est.events);
        }
      }
      const sheet = cueSheetShown(gpsWeak.current, now, cueSheetAfterMs(modelRef.current, state.progressM ?? 0, state.speedMs));
      if (sheet && !cueSheetRef.current) notify(CUE_SHEET_SAID);
      cueSheetRef.current = sheet;
      setCueSheetOn(sheet);
    },
    [notify, say, estimateGround, partsBefore],
  );
  // The GPS sends nothing at all, though the rider was moving at the last fix (one standing still gets none either): weak,
  // as rough fixes are, so the next turn is still said as an estimate. Not after a good fix under STILL_BRAKING_MS, seen to
  // brake or not: with the 4 m filter that is as likely the last before a red light, where "Left now" would be wrong. Then
  // nothing for STILL_MS, and after it the note alone.
  const checkSilence = (now: number) => {
    const last = lastRealFix.current;
    if (sim || ended.current || pausedRef.current || gpsQuietRef.current || !last || (last.speedMs ?? 0) < HEARTBEAT_MAX_SPEED_MS || now - realFixAt.current < GPS_SILENT_MS) return;
    const slow = last.accuracyM <= POOR_FIX_M && (last.speedMs ?? 0) < STILL_BRAKING_MS;
    if (slow && now - realFixAt.current <= STILL_MS) {
      gpsWeak.current = { goodAt: now, weak: false };
      return;
    }
    if (!slow) poorSeen.current = true;
    const silent = weighFix(gpsWeak.current, Infinity, now, weakNoteAfterMs(modelRef.current, rideRef.current, estimateGround(), prefsRef.current.verbosity));
    gpsWeak.current = { goodAt: silent.goodAt, weak: silent.weak };
    if (silent.sayNow && !gpsSaid.current) {
      rideCueLog.note("gps-weak", now);
      notify(GPS_WEAK_SAID);
      setGps(GPS_WEAK_SAID);
    }
  };
  const silence = useRef(checkSilence);
  silence.current = checkSilence;
  // Whether the page was in front at the last look: a page just shown again has had no fix, and one is on its way.
  const wasInFront = useRef(false);
  useEffect(() => {
    // The same timer gives the app's heartbeat and the destination's stay check (everyTick, below), so no timer more.
    const timer = window.setInterval(() => {
      everyTick.current(Date.now());
      const inFront = document.visibilityState !== "hidden" || ridesHidden();
      if (inFront && wasInFront.current) silence.current(Date.now());
      wasInFront.current = inFront;
      checkCueSheet(Date.now());
    }, CUE_SHEET_CHECK_MS);
    return () => window.clearInterval(timer);
  }, [checkCueSheet]);

  // The last real fix (never a heartbeat's), and how long the rider has stayed put since arriving (lib/ridePause.ts).
  const lastRealFix = useRef<RideFix | null>(null);
  // When the last real fix came (Date.now()), never moved by the heartbeat: a watch failure shows by it (failureShown).
  const realFixAt = useRef(0);
  // What a rough fix at a light is weighed against (Date.now clock; lib/gpsStill.ts).
  const stillAt = useRef<StillAnchor | null>(null);
  // The latest fix was a rough one at a light: until another comes, the clock keeps time as the beats do (STILL_MS).
  const stillRef = useRef(false);
  const failureLater = useRef(0);
  const stay = useRef<Stay | null>(null);
  const everyTick = useRef((now: number) => void now);

  // On a share bike: stopped at a dock for a while is taken as docked; riding off from it again starts the time from 0.
  const stepDockRef = useRef((fix: RideFix) => void fix);
  stepDockRef.current = (fix: RideFix) => {
    if (!trip?.shareBike || undockRef.current === null || fix.accuracyM > POOR_FIX_M) return;
    // At the drop-off: docked or not is not guessed, only when the rider has left it.
    if (rideRef.current.arrived) {
      if (trip.shareDocks?.dropoff) {
        // The walk on over already: a short one ends nearer than WALKED_OFF_M.
        const over = onwardParts.length > 0 && !!onwardRef.current && !onwardActive(onwardParts, onwardRef.current);
        leaving.current = dockLeaveStep(leaving.current, fix, trip.shareDocks.dropoff.at, over ? DOCKED_M : WALKED_OFF_M);
      }
      if (leaving.current?.left) setOffBike(true);
      return;
    }
    const at = dockedRef.current;
    if (at) {
      if (haversineM(fix.point, at) > LEFT_DOCK_M) restartTime();
      return;
    }
    still.current = stillStep(still.current, fix.point, fix.at);
    const chosen = chosenDock.current;
    if (chosen && haversineM(still.current.point, chosen.point) <= DOCKED_M && stillAtLength(still.current, fix.at, CHOSEN_STILL_MS)) {
      still.current = { ...still.current, checked: true };
      chosenDock.current = null;
      dockedRef.current = chosen.point;
      setDocked(chosen.name);
      notify(dockedSaid(chosen.name));
    } else if (stillAtLength(still.current, fix.at)) {
      still.current = { ...still.current, checked: true };
      const where = still.current.point;
      void docksAround(where, fetchDocks).then((docks) => {
        const dock = dockAt(where, docks);
        if (!dock || ended.current || dockedRef.current) return;
        dockedRef.current = [dock.lon, dock.lat];
        setDocked(dock.name);
        notify(dockedSaid(dock.name));
      });
    }
  };

  // Restarting part way: asked at the first fix past a stop, never after Undo (it carries on) or on a trip's leg (its
  // walk to the dock comes first). The defaults ride on as the ride is; other picks plan again from here.
  // Resumed soon after the page was put away (resumedQuietly): the ride carries on, no "Already done?".
  const restartAsked = useRef(resumeStats !== null || trip !== null || resumedQuietly);
  const [restart, setRestart] = useState<RestartStop[] | null>(null);
  // While it is asked, no re-route of its own: the stops it lists are the plan's as it stands (review of #444).
  const restartOpen = useRef(false);
  restartOpen.current = restart !== null;
  // Where it was asked: ridden RESTART_AUTO_M from there unanswered, it goes on with the stops as marked.
  const restartAt = useRef<LonLat | null>(null);
  const restartList = useRef<RestartStop[]>([]);
  // One fix (or, on transit, the clock alone) into what follows the line: started at the first one after arriving.
  // Which exit each walk after a train leaves the station by (Stephen, 2026-11-08: "the cue should mention which exit
  // to use"), from DC's entrances near the walk's start (lib/stationExit.ts); null where none is known.
  const exitOf = useCallback((parts: readonly OnwardPart[], i: number) => {
    const part = parts[i];
    return part?.kind === "walk" && isRailPart(parts[i - 1]) ? exitAt(METRO_EXITS, part.model.coordinates[0]) : null;
  }, []);
  // A stop in the middle of a trip (lib/tripStops.ts): reaching it is not the end of the route.
  const midStop = !!onNextLeg && !trip?.rest;
  // Off the last train with the ride next, nothing followed between: the way out of the station, and its exit's street.
  const wayOut = useMemo(() => (trip?.rest?.out ? [trip.rest.out, exitAt(METRO_EXITS, trip.rest.from)].filter(Boolean).join(" ") : null), [trip]);
  // The line's own Where am I?: shown as two short lines, said whole.
  const lineWhere = useCallback(
    (state: RideState) => state.arrived && midStop ? { shown: [t("You have reached your stop.")], spoken: stopReachedSaid(NEXT_LEG) } : ({
      shown: whereAmIShown(modelRef.current, state, milesRef.current, arrivingAt),
      spoken: whereAmI(modelRef.current, state, false, milesRef.current, arrivingAt),
    }),
    [arrivingAt, midStop],
  );
  const followOnward = useCallback(
    (fix: RideFix | null) => {
      const now = Date.now();
      const before = partsBefore();
      const parts = before ?? onwardParts;
      let state = onwardRef.current ?? onwardStart(parts, now);
      // After the last of them, only to see that the rider was carried past its stop.
      if (!onwardActive(parts, state) && !state.again?.length && (before || !fix || !restNextRef.current || offSureRef.current)) return;
      // Opened again well after the train got in, the rider somewhere off its line: they got off while the page was away,
      // so the timetable ends it, not "you may have passed your stop".
      // One train after another, where the page was away for two.
      let gotOff = false;
      for (let i = state.index; i < parts.length; i += 1) {
        const riding = parts[i];
        if (!(reopened.current && state.index === i && state.board && riding.kind === "transit" && fix && fix.accuracyM <= POOR_FIX_M && arrivalLongPast(trainArrivesAt(parts, state), now) && offLeg(riding.leg, fix.point))) break;
        state = onwardStep(parts, { ...state, board: { ...state.board, awayAt: null, resumedAt: undefined } }, now, null, prefsRef.current.verbosity).state;
        gotOff = true;
      }
      const out = gotOff ? { state: { ...state, getOff: null }, events: [], said: [], missed: undefined } : onwardStep(parts, state, now, fix, prefsRef.current.verbosity, offTrainRef.current.halted === "no");
      // A part ended: the stay at the end counts from here, not from the platform (no fix may come underground).
      // And a turn still waiting to be said was the ended part's.
      if (out.state.index !== state.index) {
        stay.current = null;
        announcer.current?.drop();
      }
      onwardRef.current = out.state;
      setOnward(out.state);
      say(out.events, true);
      // The next stop and the stop to get off are said as notes are, whatever the voice level: they are the trip's.
      // With the ride after them about to start by itself, the last walk's end is no arrival (the release review).
      // Nor is the end of the steps before the line.
      // Opened again on the street, the stop long behind: neither "Get off here" nor the way out of the station.
      const next = parts[out.state.index];
      const longPast = reopened.current && !!state.board && next?.kind !== "transit" && arrivalLongPast(trainArrivesAt(parts, state), now);
      if (fix && fix.accuracyM <= POOR_FIX_M) reopened.current = false;
      if (longPast) out.state.getOff = null;
      const lines = longPast
        ? []
        : out.said
            .filter((line) => !((before || restNextRef.current) && line === t(ARRIVED_SAID)))
            .map((line) => (midStop && line === t(ARRIVED_SAID) ? stopReachedSaid(NEXT_LEG) : line));
      // One note with what comes next, as a later note would take its place: off the train, the way out of the station,
      // the next part's words, and before the line with no walk to follow, what is left to do.
      const exit = out.state.index !== state.index ? exitOf(parts, out.state.index) : null;
      if (exit && !longPast && (!state.board || out.state.getOff)) lines.splice(state.board ? 1 : 0, 0, exit);
      if (before && approach && state.board && !onwardActive(before, out.state)) lines.push(approach.extra);
      if (!before && wayOut && !longPast && state.board && out.state.getOff && !onwardActive(parts, out.state)) lines.push(wayOut);
      // The stop to get off missed: on the card too, while it holds (missedNow).
      if (out.missed) lines.push(out.missed);
      if (lines.length > 0) notify(lines.join(" "));
      // One long buzz with "Next stop", for a phone in a pocket: a turn's own (`deliver`), so it follows the same choices.
      if (nextStopNow(state, out.state) && prefsRef.current.output !== "neither") rideBuzz("left");
    },
    [onwardParts, partsBefore, approach, exitOf, midStop, wayOut, say, notify],
  );
  const onFix = useCallback(
    // `beat`: the app's heartbeat (lib/ridePause.ts heartbeatFix), the last fix again with the time now while a stopped
    // rider's GPS sends none. It runs only the stillness clocks (the dock, the stay at the destination); never the
    // weak-GPS clock or the last fix's time (except after a stopped rider's good fix: beatKeepsGps), so a slow rider who
    // loses GPS under trees still hears so and gets the turn list; never placed on the line or taken as off route (the owner, 2026-11-01: battery audit).
    (fix: RideFix, beat = false) => {
      if (ended.current) return;
      if (beat) {
        stay.current = rideRef.current.arrived ? stayStep(stay.current, fix) : null;
        stepDockRef.current(fix);
        // Stopped at a light with no fix (the 4 m filter): the GPS is not lost, so its clocks keep time too.
        if (beatKeepsGps(lastRealFix.current, lastRealFix.current?.at ?? 0, fix.at)) {
          lastFixAt.current = Date.now();
          gpsWeak.current = { goodAt: lastFixAt.current, weak: false };
        }
        return;
      }
      gpsSaid.current = null;
      lastRealFix.current = fix;
      realFixAt.current = Date.now();
      lastFixAt.current = Date.now();
      // Only poor fixes for a while: the cues are paused, so the GPS note says so, once (review RIDE-3).
      // Poor fixes since the last good one: the GPS is weak, not just quiet (estimateStep reckons only then).
      // A rough fix at a light, where the last good one was (lib/gpsStill.ts): standing still, not weak GPS.
      // Not once the note is up: only a good fix takes it down, so it is never said twice over one weak spell.
      const still = !gpsWeak.current.weak && stillAtLight(stillAt.current, fix, lastFixAt.current);
      stillRef.current = still;
      stillAt.current = stillAnchor(stillAt.current, fix, lastFixAt.current);
      if (still) gpsWeak.current = { goodAt: lastFixAt.current, weak: false };
      poorSeen.current = fix.accuracyM > POOR_FIX_M && !still;
      const weighed = weighFix(gpsWeak.current, fix.accuracyM, lastFixAt.current, weakNoteAfterMs(modelRef.current, rideRef.current, estimateGround(), prefsRef.current.verbosity));
      gpsWeak.current = { goodAt: weighed.goodAt, weak: weighed.weak };
      if (weighed.sayNow) rideCueLog.note("gps-weak", Date.now());
      if (weighed.sayNow && !gpsQuietRef.current) notify(GPS_WEAK_SAID);
      setGps(weighed.weak && !gpsQuietRef.current ? GPS_WEAK_SAID : "");
      checkCueSheet(lastFixAt.current);
      // Arrived: how long the rider has stayed within STAY_M, for the pause at the destination (checkStay).
      stay.current = rideRef.current.arrived ? stayStep(stay.current, fix) : null;
      let pastTrains = false;
      if (!lastLegChecked.current && fix.accuracyM <= POOR_FIX_M) {
        lastLegChecked.current = true;
        // (Not on the first ride's own line, where it passes near the last station: resumed there, that ride goes on.)
        const onLine = (snap(modelRef.current, fix.point)?.offM ?? Infinity) <= offThreshold(fix.accuracyM);
        const from = startsPastTrains(trip, modelRef.current.coordinates[0], fix.point, onLine);
        pastTrains = from === "line";
        if (from === "rest") {
          startChecked.current = true;
          lastLegAsking.current = true;
          setLastLeg(true);
          tripRef.current.lastGood = { point: fix.point, at: fix.at };
          lastLegRef.current();
        }
      }
      // Till that plan is in (no signal, a closure), wherever the rider goes: the line here begins at the trip's first station.
      if (lastLegAsking.current) {
        if (fix.accuracyM <= POOR_FIX_M) tripRef.current.lastGood = { point: fix.point, at: fix.at };
        const held = { ...rideRef.current, fix };
        rideRef.current = held;
        setRide(held);
        return;
      }
      // Away from the start at the first fix (lib/navigate.ts startsAway): Go to the start or Join from here
      // (StartFirstDialog). While it is asked, and until the way to the start is answered, the marker only moves.
      // Past the first stop of the first train or bus, on its way: they may be on it, so that is an answer too.
      if (!(startChecked.current && aboardChecked.current) && rideRef.current.progressM === null && fix.accuracyM <= POOR_FIX_M) {
        const away = startsAway(modelRef.current, fix);
        const leg = away && !aboardChecked.current && haversineM(fix.point, plan.current.points[0]) >= START_NEAR_M ? firstRide(partsBefore() ?? onwardParts)?.leg : null;
        const aboard = leg && maybeAboard(leg, fix.point) ? (leg.bus ? "bus" : leg.ferry ? "ferry" : "train") : null;
        const asks = (away && !startChecked.current) || aboard !== null;
        startChecked.current = true;
        aboardChecked.current = true;
        if (asks) {
          toStartAsking.current = true;
          startAskAt.current = fix.point;
          askedAboard.current = aboard && leg ? leg.stops[0].point : null;
          setStartAsk({ aboard });
          const { heading, lead } = startAskWords(aboard, startToRide);
          notify(lead ? `${heading}${fullStop()} ${lead}` : heading);
        }
      }
      // Left unanswered while the rider rides on (RESTART_AUTO_M, as Already done?): the start if they rode toward it and
      // are still away from it and off the line; else (riding away from the start, toward the line) joined from here,
      // never turned back. Asked if they are aboard, and come back near the start or that first stop: No, they are not.
      const startAskedAt = startAskAt.current;
      const startAt = plan.current.points[0];
      const cameTo = (place: LonLat) => haversineM(fix.point, place) <= Math.min(START_NEAR_M, haversineM(startAskedAt!, place) / 2);
      const notAboard = !!startAskedAt && !!askedAboard.current && fix.accuracyM <= POOR_FIX_M && (cameTo(askedAboard.current) || cameTo(startAt));
      if (notAboard) chooseStartRef.current(false, fix.point);
      else if (startAskedAt && fix.accuracyM <= POOR_FIX_M && haversineM(fix.point, startAskedAt) >= (askedAboard.current ? ABOARD_ASK_M : RESTART_AUTO_M)) {
        const toward = !!startAt && haversineM(fix.point, startAt) < haversineM(startAskedAt, startAt);
        chooseStartRef.current(toward && startsAway(modelRef.current, fix), fix.point);
      }
      // Only while the start is still the next point: skipped, passed, or a detour put before it, the way there is over.
      const startWas = beforeStart.current?.plan.points[0];
      if (startWas && startStop.current && plan.current.points[1] !== startStop.current) beforeStart.current = null;
      // Nor while a re-route the rider asked for is under way: its answer decides.
      else if (startWas && !toStartAsking.current && !(gate.busy && autoReplan.current === null) && fix.accuracyM <= POOR_FIX_M && haversineM(fix.point, startWas) <= START_NEAR_M) {
        startReachedRef.current();
      }
      // Choosing where to dock (a Rebalance Ride at its crowded dock): the marker only moves until a dock is chosen.
      if (dockingRef.current) {
        const held = { ...rideRef.current, fix, goodFix: fix.accuracyM <= POOR_FIX_M ? fix : rideRef.current.goodFix };
        rideRef.current = held;
        setRide(held);
        return;
      }
      if (toStartAsking.current) {
        if (fix.accuracyM <= POOR_FIX_M) tripRef.current.lastGood = { point: fix.point, at: fix.at };
        const held = { ...rideRef.current, fix };
        rideRef.current = held;
        setRide(held);
        return;
      }
      // "Already done?" left unanswered while the rider rides on (gloves, the phone on the bars): once they are
      // RESTART_AUTO_M from where it was asked, it closes with the stops as marked, says so, and re-routing runs again.
      const askedAt = restartAt.current;
      if (restartOpen.current && askedAt && fix.accuracyM <= POOR_FIX_M && haversineM(fix.point, askedAt) >= RESTART_AUTO_M) {
        restartOpen.current = false;
        restartAt.current = null;
        setRestart(null);
        notify(stopsSkippedSaid(restartList.current.filter((stop) => stop.passed)));
      }
      const auto = !keepRef.current && !fixedRef.current && !restartOpen.current;
      // Walking to the dock, nothing is placed on the line or taken as off route (lib/rideTrip.ts).
      const wasWalking = tripRef.current.walking;
      const wasOffBike = wasWalking || tripRef.current.atDock === true;
      const before = partsBefore();
      if (pastTrains) tripRef.current.walking = false;
      else if (before) followOnward(fix);
      // The steps before the line moved on at this fix (Ride started at the station): the walk to it is not said after them.
      if (before && (onwardRef.current?.index ?? 0) > 0) tripRef.current.walkSaid = true;
      tripRef.current.aboard = !!before && before[onwardRef.current?.index ?? 0]?.kind === "transit" && onwardRef.current?.board?.boardedAt != null;
      tripRef.current.trainAhead = !!before?.slice(onwardRef.current?.index ?? 0).some((part) => part.kind === "transit");
      // Off route says "finding a new way" only where one is asked for at this fix (below): not held after "No route found
      // ahead", nor by the gate after a re-route ridden past.
      const finds = auto && !uturns.current.held && gate.ready(Date.now()) && fix.accuracyM <= OFF_SURE_M && !replanHeld(replannedFrom.current, fix.point);
      const raw = quietRide.current?.shown === rideRef.current ? quietRide.current.raw : rideRef.current;
      const stepped = tripStep(modelRef.current, trip, { ...tripRef.current, ride: raw }, fix, prefsRef.current.verbosity, finds);
      const wasQuiet = stationQuiet.current;
      stationQuiet.current = stationQuietStep(wasQuiet, fix);
      if (keepLeft && !tripOver.current && stationQuiet.current.station && stationQuiet.current.station !== wasQuiet.station) keepLeftRideStation(stationQuiet.current.station);
      const quietEnds = wasQuiet.quiet && !stationQuiet.current.quiet;
      // (Nor at the share bike's dock by the station, the bike still to take: no Reroute, no new route from there.)
      const rideAway = (quietEnds || stationQuiet.current.quiet) && !stepped.state.walking && !stepped.state.atDock && awayFromLine(stepped.state.ride, fix.accuracyM);
      if ((quietEnds || stationQuiet.current.quiet || quietReplan.current) && !stepped.state.walking) {
        const hushed = quietly({ state: stepped.state.ride, events: stepped.events });
        quietRide.current = quietEnds ? null : { raw: stepped.state.ride, shown: hushed.state };
        stepped.state.ride = hushed.state;
        stepped.events = hushed.events;
      } else quietRide.current = null;
      setQuietAway(rideAway && !quietEnds);
      tripRef.current = stepped.state;
      // At a dock known to be out of bikes, that and not "Take a bike".
      for (const note of stepped.notes) notify((note === approach?.reached && pickupOut.current) || note);
      if (wasWalking && !stepped.state.walking) {
        setWalking(false);
        if (before) leaveBefore(before, fix.at);
        // At the dock; or, a bike taken elsewhere and the line joined along it, from there.
        if (rebalance && approach) askDocksRef.current(haversineM(fix.point, approach.at) > DOCK_AWAY_M ? fix.point : approach.at);
      }
      setAtDock(stepped.state.atDock === true);
      if (trip?.shareBike && wasOffBike && !stepped.state.walking && !stepped.state.atDock) setUndockAt(stepped.undockAt ?? Date.now());
      stepDockRef.current(fix);
      const out = { state: stepped.state.ride, events: midStop && !trip?.finish ? withFinish(stepped.events, { shown: "", spoken: stopReachedSaid(NEXT_LEG) }) : stepped.events };
      if (roundDue.current?.untilM === null && !out.state.off && out.state.progressM !== null) roundDue.current = null;
      // On a dirt trail the route rides, ridden along it: every later re-plan may ride dirt (rodeDirt).
      const wasAtM = rideRef.current.off ? null : rideRef.current.progressM;
      if (!dirtRidden.current && !out.state.off && !out.state.alongside && rodeDirt(routeRef.current, modelRef.current.lengthM, wasAtM, out.state.progressM)) {
        dirtRidden.current = true;
        // Kept with the ride at once: a page reloaded before the next re-plan still re-plans on dirt (R2-5).
        if (!trip && keepLeft) keepLeftRideReplans(rideReplans(loopRide, blockedRef.current, true, dirtClosed.current, mtbDone.current));
      }
      // Opened again at the stop this leg goes to: reached, though a first fix by a line's end is no arrival elsewhere (navigate.ts).
      if (midStop && !plan.current.loop && (out.state.fromM ?? 0) > modelRef.current.lengthM - ARRIVE_M) out.state = { ...out.state, fromM: 0 };
      if (offAtRef.current) {
        const { stop, line, was } = offAtRef.current;
        const clear = clearlyOff(stop, was, routeRef.current === line ? out.state : null, fix);
        // Carried past the stop: said once, as of a bus still followed, and on the card in place of "Get off here".
        if (clear.carried && !was.carried && stop.name) {
          const passed = missedSaid({ index: 0, name: stop.name, past: true });
          notify(passed);
          setOffAt([passed]);
        }
        if (clear.off) clearOffAt();
        else {
          stop.nearM = clear.nearM;
          offAtRef.current = { stop, line, was: clear };
          out.events = hushed(out.events);
        }
      }
      const wasUnsure = rideRef.current.unsure === true;
      rideRef.current = out.state;
      setRide(out.state);
      // Far from the line with only rough fixes (lib/navigate.ts UNSURE_MS): never re-routed on them, but the rider is
      // told the GPS is weak, once, and Reroute shows (below), as off route's does.
      // The weak-GPS clock marked weak too, so poorer fixes after it do not say the note a second time (weighFix).
      if (out.state.unsure && !gpsQuietRef.current) {
        if (!wasUnsure && !gpsWeak.current.weak) notify(GPS_WEAK_SAID);
        gpsWeak.current = { ...gpsWeak.current, weak: true };
        setGps(GPS_WEAK_SAID);
      }
      statsRef.current = stepped.state.walking
        ? statsPause(statsRef.current)
        : statsStep(statsRef.current, fix, out.state, modelRef.current, routeRef.current.profile);
      // The rider's pace against the plan, for the arrival times (lib/arrival.ts).
      const line = modelRef.current;
      paceRef.current = paceStep(paceRef.current, {
        atMs: fix.at,
        progressM: out.state.progressM,
        line: `${line.lengthM}:${line.coordinates.length}`,
        paceMs: line.paceMs,
        plan: (fromM, toM) => secondsBetween(line, fromM, toM),
        riding: !stepped.state.walking && !stepped.state.atDock && !pausedRef.current && !out.state.off && !out.state.arrived && fix.accuracyM <= POOR_FIX_M,
      });
      // Walking to the line's start: its turns said (lib/walkCues.ts), nothing else.
      if (stepped.state.walking) {
        say(out.events);
        return;
      }
      // Near the next stop or via point (NEAR_STOP_M; a via point NEAR_VIA_M): once away from it again, a re-route takes it as reached. Sure fixes only.
      // A later stop the rider stays at (LINGER_MS) off the line is reached too, out of order; one jumped stays to be ridden
      // to, and a re-route made at once puts what is left in the quickest order (jumpedRef). On the line only the next stop counts.
      // Not yet placed on a new route (off it from its first fix): every stop of it is still ahead.
      if (fix.accuracyM <= OFF_SURE_M) {
        const took = out.state.progressM !== null && nearStopsStep(nearStopsRef.current, modelRef.current, out.state.progressM, plan.current.points, plan.current.loop, fix.point, out.state.off, undefined, markedRef.current);
        const lingered = lingerStep(lingerRef.current, nearStopsRef.current, modelRef.current, out.state.progressM ?? 0, plan.current.points, plan.current.loop, fix, out.state.off);
        lingerRef.current = lingered.linger;
        if (lingered.reached) {
          nearStopsRef.current.add(lingered.reached);
          lingeredRef.current.add(lingered.reached);
          // A stop jumped: re-routed now, without the stop reached and the rest in the quickest order (the route planned
          // while the rider lingered still runs through it, in the plan's order).
          if (lingered.jumped) {
            jumpedRef.current = true;
            reorderDue.current = true;
          }
        }
        if (took || lingered.reached) setReachedCount((n) => n + 1);
      }
      // That re-route, as soon as none is in flight (a fixed route or Keep the planned route: none).
      if (reorderDue.current && !gate.busy && fix.accuracyM <= OFF_SURE_M && !keepRef.current && !fixedRef.current && !restartOpen.current) void replan(fix.point);
      // Undo after Done, the stop already left out and no re-route to be asked then (one in flight, no fix): asked now.
      else if (restoreDue.current && !gate.busy && fix.accuracyM <= OFF_SURE_M && !keepRef.current && !fixedRef.current && !restartOpen.current) void replan(fix.point, undefined, false, false, false, undefined, undefined, restoreDue.current);
      // Restarted part way (Stephen 2026-10-24): the first place on the line past a stop asks, once, which are done.
      if (!restartAsked.current && out.state.progressM !== null) {
        restartAsked.current = true;
        const stops = restartStops(modelRef.current, out.state.progressM);
        if (stops) {
          const named = stops.map((s) => (s.name ? s : { ...s, name: stopName?.(plan.current.points[s.index]) }));
          restartOpen.current = true;
          restartAt.current = fix.point;
          restartList.current = named;
          setRestart(named);
          notify(restartSaid(named));
        }
      }
      // Off this line (or alongside it, a block over) but on the other one (the standard way, or the detour): followed
      // there, not re-planned. Not when
      // off for riding this line the wrong way (backAtM): the rider is still on it, and on the other line where they share
      // a street, so the two would swap every block (2026-11-05 review). Never on a fixed route: its line stays.
      if ((out.state.off || out.state.alongside) && out.state.backAtM === undefined && fix.accuracyM <= POOR_FIX_M) {
        const at = fixedRef.current ? null : onOtherLine(otherModelRef.current, modelRef.current, fix.point, fix.accuracyM, out.state.progressM ?? -Infinity);
        if (at !== null) {
          takeOther(at, fix);
          return;
        }
      }
      say(out.events);
      // Arrived at the line's end: the walk or the transit after it, followed from here (lib/onward.ts), once the end is said.
      if (out.state.arrived && onwardParts.length > 0) followOnward(fix);
      const trains = onwardParts.flatMap((p) => (p.kind === "transit" ? [p] : []));
      const train = trains.at(-1);
      if (trip?.rest && train && onwardRef.current !== null) {
        const trainBehind = onwardRef.current.index > onwardParts.lastIndexOf(train);
        const near = trainBehind && restNear(trip.rest, fix.point, true);
        // Away from the stop, or from every train and bus still to come (not taken): off them by a rider's pace for longer.
        const early = onwardRef.current.clearSince != null && onwardParts[onwardRef.current.index]?.kind === "transit";
        const away = trainBehind || early || offTrainRef.current.off || trains.every((p) => offLeg(p.leg, fix.point));
        offTrainRef.current = offStep(train.leg, offTrainRef.current, fix, near, away, trip.rest.brief);
        offSureRef.current = offForSure(train.leg, offTrainRef.current);
        setOffTrain(offSureRef.current);
        setOffReady(!offSureRef.current && !!offTrainRef.current.ready);
        const bus = onwardRef.current.board?.boardedAt != null ? onwardParts[onwardRef.current.index] : null;
        const lines = bus?.kind === "transit" && bus.leg.bus ? (bus.leg.track ?? bus.leg.stops.map((stop) => stop.point)) : null;
        asideRef.current = offTrainStep(asideRef.current, fix, lines !== null && (asideRef.current.off || clearOfTrack(lines, fix)), { most: TRAIN_SPEED_MS, forMs: OFF_ROUGH_MS });
        setOffAside(asideRef.current.off || offTrainRef.current.off);
      }
      // Turned round as asked: the next U-turn re-route counts from one again.
      uturns.current = uturnStep(uturns.current, { kind: "along", onUTurnRoute: uturnRoute.current === routeRef.current, off: out.state.off, progressM: out.state.progressM, turnsAtM: routeRef.current?.turns_at_m }).state;
      // A fixed route: leaving it says the way back, as Keep the planned route does, and again every BACK_AGAIN_M or
      // once it is the wrong way (Full only: the stoker hears it once).
      if (!fixedRef.current || !out.state.off) backAt.current = null;
      else if (out.events.some((e) => e.kind === "off-route")) {
        backAt.current = { point: fix.point, wrong: wrongWay(out.state) };
        // After "Off the planned route." (say, above); the wrong way was said as such (step).
        if (!backAt.current.wrong) announcer.current?.answer(backSaid(modelRef.current, out.state));
      } else if (backAt.current && prefsRef.current.verbosity === "full" && fix.accuracyM <= OFF_SURE_M) {
        const wrong = wrongWay(out.state);
        if (haversineM(backAt.current.point, fix.point) >= BACK_AGAIN_M || (wrong && !backAt.current.wrong)) {
          backAt.current = { point: fix.point, wrong };
          announcer.current?.answer(backSaid(modelRef.current, out.state));
        }
      }
      // With no signal and a kept map open: the squares the rider rides into, opened as they get there.
      if (navigator.onLine === false && out.state.goodFix) regionPacks.current.moved(out.state.goodFix.point, () => ({ line: routeRef.current.geometry.coordinates as LonLat[], progressM: out.state.progressM ?? 0 }));
      // Back on the planned route: "Keep" has done its work; leaving it again re-plans as usual.
      if (out.events.some((e) => e.kind === "back-on-route") || (keepRef.current && !out.state.off)) setKeepPlanned(false);
      // Back on it with an automatic re-plan still under way: its answer is dropped (voided, as Keep does), so a late
      // new route from the off-route spot never replaces the one the rider is riding (2026-11-04 review). The rider's
      // own asks (Re-plan from here, a detour, Road closed) stand, and so does one asked on a rough route's line to replace it.
      if (voidsAutoReplan(out.state, autoReplan.current, replanTicket.current, upgradeTicket.current === autoReplan.current)) {
        autoReplan.current = null;
        replanTicket.current += 1;
        setReplanning(false);
        setReplanNote("");
      }
      // Never from a rough fix (OFF_SURE_M): a re-plan from a Wi-Fi guess 300 m out would be wrong at once.
      // Not after "No route found ahead": that route stays up (Re-plan from here still asks again), checked quietly.
      // On the line again: the next automatic re-plan need not wait for the rider to move (REPLAN_MOVED_M).
      if (!out.state.off && out.state.offCount === 0 && out.state.progressM !== null) replannedFrom.current = null;
      // Out of the station's quiet and off the line: one new route from here, of which nothing is said.
      if (quietEnds && rideAway && auto && !gate.busy) {
        quietReplan.current = true;
        void replan(fix.point, undefined, false, false, false, undefined, undefined, undefined, true).finally(() => (quietReplan.current = false));
      }
      if (out.state.off && auto && !gate.busy && fix.accuracyM <= OFF_SURE_M && out.state.goodFix && !replanHeld(replannedFrom.current, fix.point)) {
        const offRoute = uturnStep(uturns.current, { kind: "off-route", now: Date.now() });
        uturns.current = offRoute.state;
        if (offRoute.replan === "ask") void replan(out.state.goodFix.point, undefined, false, false, false, undefined, undefined, undefined, !!offAtRef.current);
        // Held: a quiet look now and then for a way ahead (the owner, 2026-10-20: "check periodically... but should do so silently").
        else if (offRoute.replan === "check") void replan(out.state.goodFix.point, undefined, false, false, true);
      }
      if (sayWhereNext.current && out.state.progressM !== null) {
        sayWhereNext.current = false;
        // Past the line, the part followed now, as Where am I? answers: never the line's "You have arrived" mid-trip, nor
        // with the ride after the train about to start.
        const rideNext = out.state.arrived && restNextRef.current && !onwardActive(onwardParts, onwardRef.current);
        if (!rideNext) announcer.current?.answer(rideWhere(out.state.arrived, onwardParts, onwardRef.current, () => lineWhere(out.state)).spoken);
      }
    },
    [gate, replan, say, notify, checkCueSheet, approach, trip, takeOther, stopName, arrivingAt, followOnward, rideToStart, keepLeft, loopRide, midStop, onwardParts, partsBefore, lineWhere],
  );
  const onFixRef = useRef(onFix);
  onFixRef.current = onFix;

  // The watch: started with the ride (the Start press), stopped at End ride, after a long hide, on unmount.
  const stopWatch = useRef<(() => void) | null>(null);
  // Paused at the destination in the app, the watch runs on and its fixes are only held (lib/ridePause.ts PausedFixes).
  const pausedFixes = useRef(new PausedFixes()).current;
  // Whether the running watch has the on-board options (lib/rideWatch.ts ON_BOARD_WATCH_OPTIONS), or null with none.
  const watchOnBoard = useRef<boolean | null>(null);
  // Started (or, running, swapped: the new watch before the old one stops, lib/rideWatch.ts handOver) with the options
  // for where the rider is now: low power on a train or bus, high accuracy otherwise.
  const startWatch = useCallback(() => {
    gpsWeak.current = { goodAt: Date.now(), weak: false };
    const onBoard = lowPowerRef.current;
    watchOnBoard.current = onBoard;
    stopWatch.current = handOver(stopWatch.current, () => watchRide(
      env,
      (fix) => {
        // Paused: no line, map or cue work, only held for the 30 s check (the owner, 2026-11-01: battery audit).
        if (pausedRef.current) pausedFixes.hold(fix);
        else onFixRef.current(fix);
      },
      (reason) => {
        // Paused, a lone failure says nothing: the rider is not riding. A watch stopped for good still stops.
        if (pausedRef.current && reason !== "denied" && reason !== "insecure" && reason !== "unsupported") return;
        // Underground on a train, no fix is expected: the timetable places it (lib/onBoard.ts), nothing is said.
        if (gpsQuietRef.current && reason !== "denied" && reason !== "insecure" && reason !== "unsupported") return;
        if (reason === "timeout") {
          // Many phones report a lost signal as a timeout: said once no fix has come for GPS_LOST_MS.
          if (gpsSaid.current !== reason && Date.now() - lastFixAt.current >= GPS_LOST_MS) {
            notify(GPS_LOST_SAID);
            gpsSaid.current = reason;
          }
          setGps(WAITING_FOR_GPS);
        } else {
          // Said once: at once where the watch has stopped for good, else only once no fix has come for
          // GPS_LOST_MS (a lone failure between fixes is common, and would talk over the cues).
          const final = reason === "denied" || reason === "insecure" || reason === "unsupported";
          if (gpsSaid.current !== reason && (final || Date.now() - lastFixAt.current >= GPS_LOST_MS)) {
            notify(LOCATE_MESSAGES[reason]);
            gpsSaid.current = reason;
          }
          // Shown only once real fixes have stopped for a few seconds (lib/rideWatch.ts failureShown): a lone failure
          // between good fixes showed the note and took it away a second later, a flicker that redrew the ride's panel
          // and the map. A failure too soon is looked at again then, in case no other comes.
          const shown = () => failureShown(reason, rideRef.current.fix !== null, Date.now() - realFixAt.current);
          window.clearTimeout(failureLater.current);
          if (shown()) setGps(LOCATE_MESSAGES[reason]);
          else {
            failureLater.current = window.setTimeout(() => {
              // Paused or underground since, nothing is shown, as the failure itself would not have been.
              if (!ended.current && !pausedRef.current && !gpsQuietRef.current && shown()) setGps(LOCATE_MESSAGES[reason]);
            }, FAILURE_SHOWN_AFTER_MS - (Date.now() - realFixAt.current));
          }
          if (reason === "denied" || reason === "insecure" || reason === "unsupported") {
            stopWatch.current?.();
            stopWatch.current = null;
            watchOnBoard.current = null;
          }
        }
      },
      undefined,
      rideWatchOptions(onBoard),
    ));
  }, [env, notify, pausedFixes]);

  // A simulated ride goes along this ride's trip, a re-route's line too (sim/simTrip.ts). Its Next step gives the fixes and
  // the time of the way there in one go: nothing is said of it but what was last said just before, and the line's place
  // there is taken afresh, as on a new line, so its next turn is said again and nothing about the way is left waiting.
  const simRide = useRef({});
  useEffect(() => sim?.follow({ of: simRide.current, model, trip, steps: plannedRoute.transit?.steps ?? [], run: plannedRoute.preset === "run" }), [sim, model, trip, plannedRoute]);
  useEffect(() => sim?.hold(docking !== null), [sim, docking]);
  useEffect(() => {
    if (!sim) return;
    sim.hooks = {
      skip: () => {
        skipping.current = true;
        onTheWay.current = null;
        announcer.current?.drop();
        announcer.current = new Announcer(() => undefined);
      },
      tick: (now) => everyTick.current(now),
      land: (atM, fix) => {
        skipping.current = false;
        setToast((t) => ({ text: "", n: t.n }));
        announcer.current?.drop();
        // The gap kept between cues starts afresh too.
        announcer.current = new Announcer(deliver);
        rideVoice.stop();
        const { walking: onWalk, atDock: byDock, walk } = tripRef.current;
        if (walk) tripRef.current.walk = { ...walk, said: {} };
        if (onwardRef.current?.walk) onwardRef.current = { ...onwardRef.current, walk: { ...onwardRef.current.walk, said: {} } };
        if (atM === null || onWalk || byDock || rideRef.current.arrived) {
          // A handoff's own words, come up just before: "Get off here" is for the place they are in now.
          const last = onTheWay.current;
          if (last && Date.now() - last.at <= STILL_SAID_MS) notify(last.text);
          return;
        }
        replanTicket.current += 1;
        setReplanning(false);
        setReplanNote("");
        statsRef.current = statsPause(statsRef.current);
        paceRef.current = { ...paceRef.current, haltS: 0, last: null };
        const fresh: RideState = { ...startState(), fix, goodFix: fix, goodAt: fix.at, progressM: atM, fromM: 0, speedMs: fix.speedMs ?? 0 };
        rideRef.current = fresh;
        setRide(fresh);
      },
    };
    // Its window has had no press of its own yet, and a browser speaks only after one: unlocked by the first.
    const unlock = () => window.speechSynthesis?.speaking || window.speechSynthesis?.pending || primeRideVoice(prefsRef.current);
    const presses = ["pointerup", "keydown"] as const;
    const off = new AbortController();
    for (const press of presses) window.addEventListener(press, () => { off.abort(); unlock(); }, { signal: off.signal });
    return () => {
      sim.hooks = null;
      off.abort();
    };
  }, [sim, deliver, notify]);

  useEffect(() => {
    ended.current = false;
    startWatch();
    void wake.hold().then(noteWake);
    headingRef.current?.focus();
    return () => {
      ended.current = true;
      stopWatch.current?.();
      stopWatch.current = null;
      void wake.letGo();
      announcer.current?.drop();
      // The voice is not stopped here: End ride says "Ride ended." as the ride goes (end, below).
    };
  }, [startWatch, wake, noteWake]);

  // The page hidden and shown again (plan section 5): the lock again, a fresh place said once; hidden
  // over HIDDEN_STOP_MS, the watch stops and Resume is offered.
  useEffect(() => {
    let timer: number | undefined;
    const onVisibility = () => {
      if (document.visibilityState === "hidden") {
        // The phone app keeps the ride going with the screen locked (lib/nativeShell.ts): no pause there. A simulated ride
        // pauses itself.
        if (ridesHidden() || sim) return;
        timer = window.setTimeout(() => {
          // Paused at the destination already: that pause, and its readings, stand.
          if (pausedRef.current) return;
          stopWatch.current?.();
          stopWatch.current = null;
          pausedRef.current = true;
          pausedHidden.current = true;
          setPausedWhy("hidden");
          setPaused(true);
          void wake.letGo();
        }, HIDDEN_STOP_MS);
      } else {
        window.clearTimeout(timer);
        if (!ridesHidden()) reopened.current = true;
        if (pausedRef.current && pausedHidden.current && carriesOnNow.current()) {
          resumeRef.current(true);
          return;
        }
        if (pausedRef.current) {
          // Back after the watch stopped: say so, once; the lock waits for Resume.
          if (!pausedSaid.current) notify(PAUSED_SAID);
          pausedSaid.current = true;
          return;
        }
        void wake.again().then(noteWake);
        // Location was blocked, and may be allowed by now.
        if (!stopWatch.current) startWatch();
        else sayWhereNext.current = true;
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [wake, notify, noteWake, sim, startWatch]);

  // A ride is never ended by arriving (the owner, 2026-11-01: battery audit): stayed within STAY_M of one place for
  // STAY_MS once arrived, the ride pauses as a long hide pauses it (the watch stopped, the screen lock let go, Resume
  // offered), in a browser and in the app. While paused, one reading every PAUSE_CHECK_MS; one good reading more than
  // PAUSE_MOVED_M away carries on as Resume does (the owner, 2026-11-01: "During a pause maybe check on a much longer
  // interval, such as every 30s rather than stopping outright"). A browser skips the readings while hidden, which the
  // pause soon makes it, so only the app promises that (rideStayPausedSaid).
  // The app's heartbeat goes on the cue sheet's timer (everyTick): the GPS sends no fix while the rider is stopped
  // (NATIVE_DISTANCE_FILTER_M), so the last real one is given again, as a beat, never as a new place.
  everyTick.current = (now: number) => {
    if (ended.current || pausedRef.current) return;
    // Its own clock: indoors no fix comes to clear it.
    const off = offAtRef.current;
    if (off?.line && !off.was.carried && now - off.stop.at >= GET_OFF_SHOWN_MS && (approach || rideRef.current.arrived)) clearOffAt();
    if (ridesHidden() && stopWatch.current) {
      const last = lastRealFix.current;
      const beat = heartbeatFix(last, last?.at ?? 0, now);
      if (beat) onFixRef.current(beat, true);
    }
    // Held near the end for a turn still ahead, and no fix since (indoors): the last one again as a fix, not a beat, to
    // arrive by (navigate.ts END_HELD_MS). Not where a bus follows: from the near curb it is not reached.
    const held = rideRef.current;
    if (lastRealFix.current && onwardParts[0]?.kind !== "transit" && held.endHeldAt !== undefined && !held.arrived && !held.off && now - held.endHeldAt >= END_HELD_MS) onFixRef.current({ ...lastRealFix.current, at: now });
    // Still at the light after a rough fix, and no fix since: no beat comes (the last fix was rough), so the weak-GPS
    // clock and the turn list's are kept here, up to STILL_MS after the last good fix (lib/gpsStill.ts).
    if (stillRef.current && stillAt.current && now - stillAt.current.at <= STILL_MS) gpsWeak.current = { goodAt: now, weak: false };
    // GPS gone near the station: in it by now, and the train is followed (lib/tripRide.ts goneIn).
    const inside = lastLegAsking.current ? null : goneIn(modelRef.current, trip, { ...tripRef.current, ride: rideRef.current }, gpsWeak.current.goodAt, now);
    if (inside) {
      // Go to the start or Join from here, unanswered, or its way still being planned: they are past it.
      if (toStartAsking.current) {
        toStartAsking.current = false;
        startAskAt.current = null;
        setStartAsk(null);
        replanTicket.current += 1;
        setReplanning(false);
      }
      rideRef.current = inside.ride;
      tripRef.current = { ...tripRef.current, ride: inside.ride, walking: false };
      setWalking(false);
      setRide(inside.ride);
      say(inside.events);
      setGps("");
      if (inside.index > 0) onwardRef.current = onwardFrom(onwardParts, inside.index, now);
      followOnward(null);
    }
    // After the line, the clock moves things on when no fix comes: the train's stops by the timetable, a walk not
    // seen to end by its planned time (lib/onward.ts).
    if ((rideRef.current.arrived || partsBefore()) && onwardRef.current !== null) followOnward(null);
    if (sim || !rideRef.current.arrived || !stayedLong(stay.current, now)) return;
    // Never paused while a walk or a train after the line is still being followed: waiting on a platform is not the end.
    // The last walk, its time long over, is, and one whose stop was missed; before it, a stop missed only for longer.
    const at = onwardRef.current;
    const missed = missedNow(at) !== null;
    const lastWalk = at?.index === onwardParts.length - 1 && onwardParts[at.index].kind === "walk";
    const overdue = missed ? lastWalk || now - stay.current!.since >= STAY_MISSED_MS : lastWalk && walkOverdue(onwardParts, at, now);
    if (!overdue && onwardActive(onwardParts, onwardRef.current ?? (onwardParts.length > 0 ? onwardStart(onwardParts, now) : null))) return;
    pauseSpot.current = stay.current?.point ?? null;
    stay.current = null;
    // In the app the watch runs on, its fixes held (PausedFixes): a new one at Resume would restart the location
    // service, which Android 14+ refuses in the background, so riding off would never resume.
    if (!ridesHidden()) {
      stopWatch.current?.();
      stopWatch.current = null;
    }
    pausedFixes.clear();
    pausedRef.current = true;
    pausedHidden.current = false;
    pausedSaid.current = true;
    setPausedWhy("arrived");
    setPaused(true);
    void wake.letGo();
    notify(rideStayPausedSaid(ridesHidden()));
  };
  const resumeRef = useRef<(auto: boolean) => void>(() => undefined);
  useEffect(() => {
    if (!paused || pausedWhy !== "arrived") return;
    let stopReading: (() => void) | null = null;
    const timer = window.setInterval(() => {
      // The app: the latest fix the running watch sent since the last check, never a new watch (PausedFixes).
      if (ridesHidden()) {
        const held = pausedFixes.take();
        if (held && pausedRef.current && !ended.current && movedFromPause(pauseSpot.current, held)) resumeRef.current(true);
        return;
      }
      // A browser's hidden tab gets no reliable location: its readings wait for the page to be in front.
      if (document.visibilityState === "hidden") return;
      stopReading?.();
      stopReading = readOnce(env, (reading) => {
        if (pausedRef.current && !ended.current && movedFromPause(pauseSpot.current, reading)) resumeRef.current(true);
      });
    }, PAUSE_CHECK_MS);
    return () => {
      window.clearInterval(timer);
      stopReading?.();
    };
  }, [paused, pausedWhy, env, pausedFixes]);

  // No signal: a failed re-plan tries again as the connection comes back. So does a rough way back found on the phone
  // (lib/offlineWayBack.ts), still ridden: the server plans it properly, wherever the rider is on it. And so does a Go
  // round that found no way (roundDue).
  useEffect(() => {
    const onOnline = () => {
      gate.online();
      const state = rideRef.current;
      // Go round's way round, still owed: asked again as the press asked it, on a fixed route too.
      if (roundOwed() && state.goodFix) {
        void replan(state.goodFix.point, undefined, true, true);
        return;
      }
      // Not on the walk to the pick-up dock: a ride line from here would leave the dock out.
      if (onRough() && !tripRef.current.walking && !state.arrived && !keepRef.current && !fixedRef.current && !restartOpen.current && !uturns.current.held && state.goodFix && state.goodFix.accuracyM <= OFF_SURE_M) {
        void replan(state.goodFix.point);
        return;
      }
      if (state.off && !keepRef.current && !fixedRef.current && !restartOpen.current && !uturns.current.held && state.goodFix && state.goodFix.accuracyM <= OFF_SURE_M && !replanHeld(replannedFrom.current, state.goodFix.point)) void replan(state.goodFix.point);
    };
    window.addEventListener("online", onOnline);
    // A route found on the phone still ridden, or a way round still owed: the planner is also checked quietly every OFFLINE_RECHECK_MS, as Go
    // checks it (lib/offlinePlan.ts), for a phone whose signal came back without it ever saying it was offline.
    // Twice as long after each time our server was there but the ride is still on it, as Go's.
    let gap = OFFLINE_RECHECK_MS;
    let timer: number | undefined;
    const due = () => !ended.current && ((onRough() && !tripRef.current.walking) || roundOwed());
    const again = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(async () => {
        if (!due()) gap = OFFLINE_RECHECK_MS;
        else if (navigator.onLine && (await plannerReachable()) && due()) {
          onOnline();
          gap = Math.min(gap * 2, OFFLINE_RECHECK_MOST_MS);
        }
        if (live) again();
      }, gap);
    };
    let live = true;
    again();
    recheckSoon.current = () => {
      window.clearTimeout(timer);
      gap = OFFLINE_RECHECK_MS;
      if (live) again();
    };
    return () => {
      live = false;
      window.removeEventListener("online", onOnline);
      window.clearTimeout(timer);
    };
  }, [gate, replan]);

  // The map's view of the ride.
  const fix = ride.fix;
  // Where the next train or bus is, while the rider waits at the boarding (NextVehicleLine).
  const [vehicle, setVehicle] = useState<VehicleMark | null>(null);
  // The stops still ahead (2026-10-24): on the map with their names, and the next one's Skip and Instead.
  const aheadKey = ride.progressM === null ? null : Math.floor(ride.progressM / 10);
  // A stop reached out of order (lingered at, lib/nearStops.ts lingerStep), or the next one come near, is not ahead any more.
  // Made next (`madeNext`), while the line ridden still goes by other stops first: those count as not next, so the Next
  // line, its distance (along the line ridden) and the leg in focus are that stop's at once, the line kept until the new
  // one comes.
  const pickAtM = madeNext && !nearStopsRef.current.has(madeNext) ? model.cues.find((c) => { const i = stopPointIndex(c); return i !== null && plan.current.points[i] === madeNext && c.atM >= (ride.progressM ?? 0); })?.atM : undefined;
  const reachedCue = (cue: Cue) => {
    const index = stopPointIndex(cue);
    const point = index === null ? undefined : plan.current.points[index];
    if (pickAtM !== undefined && point !== undefined && point !== madeNext && cue.atM < pickAtM) return true;
    return point !== undefined && nearStopsRef.current.has(point);
  };
  const stops = useMemo(
    () =>
      pickedFirst(
        stopsAhead(model, ride.progressM ?? 0, plan.current.points)
          .filter(({ point }) => !nearStopsRef.current.has(point))
          .map(({ point, number }): RideStopMark => ({ point, number, name: stopName?.(point), details: VIA_MARKS.detailsOf(point) })),
        madeNext,
      ),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [model, aheadKey, stopName, reachedCount, madeNext],
  );
  // The leg to the next stop drawn over the faded rest (lib/legFocus.ts); none with no stop ahead.
  const focusNow = ride.arrived || ride.progressM === null ? null : legFocusOf(model, ride.progressM, reachedCue);
  const legFocus = useMemo(
    () => focusNow,
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [focusNow?.fromM, focusNow?.toM],
  );
  // The plan's stops, for "Stop 2 of 5": the highest number any route of this ride has given a stop.
  const stopCount = useRef(0);
  for (const c of model.cues) if (c.kind === "stop" && (c.stop ?? 0) > stopCount.current) stopCount.current = c.stop ?? 0;
  const nextStop = ride.arrived ? null : (stops[0] ?? null);
  // The stop card (Stephen 2026-12-13: "have the stop have a border, like a button, that would pop up when pressed ...
  // From there you can close, skip, or mark done. That way a stray press won't mess with routing."): opened by the Next
  // line's button or a stop's pin (MapView), RideStopCard.tsx. Closed by Close, Escape or a tap outside with nothing
  // changed; gone with its stop (reached, a new route without it) or once arrived.
  const [cardStop, setCardStop] = useState<RideStopMark | null>(null);
  // The card as shown this render (cardStop while its stop is still ahead), set where the Next line's stop is known.
  const cardShownRef = useRef<RideStopMark | null>(null);
  // Where the focus goes back to: the button or pin that opened it (Close), else the Next line's button (Skip, Mark done:
  // the pin goes with its stop), else Where am I?, never the page.
  const cardOpener = useRef<HTMLElement | null>(null);
  const nextRef = useRef<HTMLButtonElement>(null);
  const focusDue = useRef<"opener" | "next" | null>(null);
  const onStop = useCallback((stop: RideStopMark, pin?: HTMLElement, tapped = false) => {
    // A plain tap on a pin opens nothing: it says how (rideStopPin.ts), on screen and in the polite region, not aloud.
    if (tapped) {
      showToast(STOP_PIN_HINT);
      setPolite((s) => ({ text: STOP_PIN_HINT, count: s.count + 1 }));
      return;
    }
    cardOpener.current = pin ?? null;
    setCardStop(stop);
  }, [showToast]);
  const cardWas = useRef(false);
  const nextHadFocus = useRef(false);
  useEffect(() => {
    const was = cardWas.current;
    cardWas.current = cardShownRef.current !== null;
    let due = focusDue.current;
    const lost = document.activeElement === null || document.activeElement === document.body;
    // Gone with its stop (reached, a new route) while open: not left on the page.
    if (due === null && was && !cardShownRef.current && lost) due = "next";
    // The Next line's button gone with the focus on it (the last stop marked, or a new route not yet placed): Where am I?.
    if (due === null && nextHadFocus.current && !nextRef.current && lost) due = "next";
    if (due !== null && !cardShownRef.current) {
      focusDue.current = null;
      const opener = due === "opener" && cardOpener.current?.isConnected ? cardOpener.current : null;
      (opener ?? nextRef.current ?? whereRef.current)?.focus();
    }
    nextHadFocus.current = nextRef.current !== null && document.activeElement === nextRef.current;
  });
  // The train or bus's path on the map (Stephen, 2026-11-04: "if you can show the path too"): past the line, the one
  // waited for or ridden now (the next one while walking to it), from the last stop reached to the stop to get off.
  const before = walking ? (approach?.parts ?? null) : null;
  const followed = before ?? onwardParts;
  const following = ride.arrived || before !== null;
  const pathIndex = following ? (onward?.index ?? 0) : -1;
  const pathPart = pathIndex < 0 ? null : (followed.slice(pathIndex).find((p) => p.kind === "transit") ?? null);
  const pathAt = pathPart && pathPart === followed[pathIndex] && onward?.board?.boardedAt != null ? onward.board.at : 0;
  const transitPath = useMemo<OnBoardPath | null>(() => (pathPart?.kind === "transit" ? onBoardPath(pathPart.leg, pathAt) : null), [pathPart, pathAt]);
  // Detour's places, lettered on the map as in its rows (Find food's pins, 2026-10-28): while the menu is open, and
  // after a row's Show on map until the menu next closes. They go with the list (a new search, a detour or Instead chosen).
  const detourLetters = useMemo(() => detourLettered(detourList), [detourList]);
  const lettered = detourOpen || detourPinsKept ? detourLetters : null;
  // A pin pressed opens Detour on its row, the focus on its Show on map, as a reopening after Show on map does.
  const openOnRow = useRef((index: number) => void index);
  openOnRow.current = (index: number) => {
    if (detourOpen) {
      detourRows.current?.querySelectorAll("li")[index]?.querySelector<HTMLButtonElement>("button")?.focus();
      return;
    }
    shownRow.current = index;
    openMenu("detour");
  };
  const onLettered = useCallback((index: number) => openOnRow.current(index), []);
  // The way back to the planned line, drawn from the rider (MapView), where Ride says it: moved only once its point
  // has moved WAY_BACK_STEP_M, so App is not drawn again at every fix (lib/rideViewKept.ts).
  const backShown = wayBackShown(ride.off, keepPlanned, fixedRef.current, replanNote === REPLAN_NO_SIGNAL || replanNote === NO_WAY_ROUND_SAID);
  const wayBackKept = useRef<LonLat | null>(null);
  const wayBackTo = steadyPoint(wayBackKept.current, backShown ? (wayBack(model, ride)?.point ?? null) : null);
  wayBackKept.current = wayBackTo;
  useEffect(() => {
    onView({
      route,
      other: other?.geometry.coordinates ?? null,
      rider: fix ? { point: fix.point, headingDeg: fix.headingDeg, accuracyM: fix.accuracyM } : null,
      vehicle,
      stops,
      onStop,
      lettered,
      onLettered,
      transitPath,
      wayBackTo,
      legFocus,
    });
  }, [route, other, fix, onView, vehicle, stops, onStop, lettered, onLettered, transitPath, wayBackTo, legFocus]);

  // The map along the route, kept for dead spots (lib/corridor.ts, plan section 6): fetched at Start ride
  // and again for a re-plan's new route (only the tiles the first did not cover), kept a day for the same route
  // (the owner, 2026-11-01: battery audit). Shown under the controls, not said: it changes nothing the rider must do.
  // The road network within a mile of the route (off-grid riding, the owner, 2026-11-12; lib/offlineWayBack.ts), fetched
  // with the kept map for each route ridden, kept in memory for the ride: with no signal, a failed re-plan finds the way
  // back to the line on the phone. None where it could not be fetched (no signal at the start, a map built before it).
  const offlineNet = useRef<{ route: RouteResponse; network: OfflineNetwork } | null>(null);
  // The kept fallback maps: what is near the rider and the route opened for this ride when a way back first needs it.
  const regionPacks = useRef(ridePacks());
  // Opened ahead of need, when the phone loses its signal (or starts without one) and no network was fetched, so a way
  // back does not wait on unzipping it; with one, only where a way back does not find its way on it (replan).
  useEffect(() => {
    if (!regionPacks.current.any()) return;
    const open = () => {
      if (!ended.current && !offlineNet.current) void regionPacks.current.open(rideRef.current.goodFix?.point ?? rideRef.current.fix?.point, { line: routeRef.current.geometry.coordinates as LonLat[], progressM: rideRef.current.progressM ?? 0 });
    };
    if (typeof navigator !== "undefined" && navigator.onLine === false) open();
    window.addEventListener("offline", open);
    return () => window.removeEventListener("offline", open);
  }, []);
  useEffect(() => {
    let current = true;
    if (offlineNet.current?.route !== route) {
      void fetchOfflineNetwork(route.geometry.coordinates as LonLat[], { preset, stress: dialsRef.current.stress, carrying: dialsRef.current.carrying }, undefined, undefined, () => current && !ended.current).then((network) => {
        if (current && network && !ended.current) offlineNet.current = { route, network };
      });
    }
    return () => {
      current = false;
    };
  }, [route, preset]);
  const [corridor, setCorridor] = useState<PrefetchResult | "saving" | null>(null);
  const firstCorridor = useRef(true);
  useEffect(() => {
    if (sim) return;
    let current = true;
    setCorridor("saving");
    // The ride's first route reads back what was kept for it within the day, and deletes any other route's first.
    const first = firstCorridor.current;
    firstCorridor.current = false;
    void keepCorridor(route.geometry.coordinates, first).then((result) => {
      if (current && !ended.current) setCorridor(result);
    });
    return () => {
      current = false;
    };
  }, [route, sim]);
  const handsOn = useRef(keepLastRide);
  useEffect(() => () => void (sim || endCorridor(handsOn.current ? lastRideAdopter() : undefined)), []); // eslint-disable-line react-hooks/exhaustive-deps -- at the ride's end
  // Hidden, the installed app may be closed and never reach End ride: the last ride gets the map kept
  // so far now, as End ride would hand it on (review RIDE-1).
  useEffect(() => {
    if (!handsOn.current) return;
    const onHide = () => {
      if (document.visibilityState === "hidden" && !ended.current) void copyCorridor(lastRideAdopter());
    };
    document.addEventListener("visibilitychange", onHide);
    return () => document.removeEventListener("visibilitychange", onHide);
  }, []);
  // Put away mid-ride (another app, the screen off): noted on the kept ride, so a reload soon after resumes it quietly
  // (lib/rideResume.ts resumesQuietly).
  useEffect(() => {
    if (!keepLeft) return undefined;
    const onAway = () => {
      if (document.visibilityState === "hidden" && !ended.current) seeLeftRide(Date.now(), statsRef.current);
      else if (document.visibilityState === "visible") unseeLeftRide();
    };
    document.addEventListener("visibilitychange", onAway);
    window.addEventListener("pagehide", onAway);
    return () => {
      document.removeEventListener("visibilitychange", onAway);
      window.removeEventListener("pagehide", onAway);
    };
  }, [keepLeft]);
  // Only a problem is shown (the bottom panel stays away while all is well); saved in full says nothing.
  const corridorText = corridorWorry(corridor);

  // `auto`: a paused reading found the rider riding off (above); the focus moves only if it was on Resume.
  const resume = (auto = false) => {
    const onResume = document.activeElement instanceof HTMLElement && document.activeElement.dataset.resume === "ride";
    pausedRef.current = false;
    pausedSaid.current = false;
    pauseSpot.current = null;
    stay.current = null;
    setPaused(false);
    sayWhereNext.current = true;
    pausedFixes.clear();
    // The app's watch ran on through the pause: kept, not restarted (Android 14+ refuses a new location service in the
    // background). Its next fix is the ride's again.
    if (ridesHidden() && stopWatch.current) gpsWeak.current = { goodAt: Date.now(), weak: false };
    else startWatch();
    void wake.hold().then(noteWake);
    // The Resume button goes: the focus goes to Where am I? rather than the page's top.
    if (!auto || onResume) whereRef.current?.focus();
  };
  resumeRef.current = resume;
  // The pick-up dock's bikes at the last look at it (lib/dockWatch.ts), in place of the plan's count; and, where that is
  // too few, the words for it.
  const [pickupCount, setPickupCount] = useState<number | null>(null);
  const pickupOut = useRef<string | null>(null);
  const pickupBike = trip?.shareDocks?.bike;
  const pickupLeft = pickupCount !== null && pickupBike ? `${leftWords(pickupCount, pickupBike, "pickup")}.` : null;
  const approachNow = useMemo(() => (approach?.name && pickupLeft ? { ...approach, extra: pickupLeft } : approach), [approach, pickupLeft]);
  // Still on the way to the line: the walk to it, or the walk, train or bus followed before it.
  const walkNow = useCallback(() => {
    if (!tripRef.current.walking || !approach || !approachNow) return null;
    const part = approach.parts ? onwardWhere(approach.parts, onwardRef.current) : null;
    return part ? { shown: part.shown.join("\n"), spoken: part.spoken } : approachWords(approachNow, rideRef.current.fix?.point ?? null);
  }, [approach, approachNow]);
  const askWhere = useCallback(() => {
    // Walking to the dock: the walk, from here.
    const walk = walkNow();
    // Past the line, the part followed now (Stephen, 2026-11-04: "an erroneous you have arrived when pressing the map
    // center button" on the train): the train or bus's stops and time left, or the walk's next turn.
    const where = walk ? null : rideWhere(rideRef.current.arrived, onwardParts, onwardRef.current, () => lineWhere(rideRef.current));
    const spoken = walk ? walk.spoken : where!.spoken;
    // Shown as two short lines (whereAmIShown), said whole.
    showToast(walk ? walk.shown : where!.shown.join("\n"));
    // On demand: through the chosen outputs; with neither chosen, through the polite region too, since
    // the rider asked (the answer is also on screen).
    announcer.current?.answer(spoken);
    if (prefsRef.current.output === "neither") setPolite((s) => ({ text: spoken, count: s.count + 1 }));
  }, [walkNow, showToast, lineWhere, onwardParts]);
  // Where am I? and Re-centre are one button (the owner, 2026-10-20: "We can merge the where am I and the center on map
  // button functionality"): the map follows the rider again, and the answer is said and shown.
  const findMe = useCallback(() => {
    onFollow(true);
    if (!stopWatch.current && !pausedRef.current) startWatch();
    askWhere();
  }, [askWhere, onFollow, startWatch]);
  // The Large text button (the owner, 2026-10-20), the same choice as Settings' switch. The change is said as an answer,
  // as Where am I? is, since a pressed state's change is not always read out.
  const cycleText = useCallback(() => {
    const next = textSize === "large" ? "normal" : "large";
    onTextSize(next);
    const said = next === "large" ? t("Large text on") : t("Large text off");
    showToast(said);
    announcer.current?.answer(said);
    if (prefsRef.current.output === "neither") setPolite((s) => ({ text: said, count: s.count + 1 }));
  }, [onTextSize, showToast, textSize]);
  // Ride the rest (lib/rideTrip.ts): offered near or past the stop where the transit ends, said once as it
  // shows; the press is answered as Re-plan from here's is, and a new ride replaces this one.
  const rest = trip?.rest ?? null;
  const restSaid = useRef(false);
  // Off the train, the ride after it starts by itself (restAuto, below): no "press Ride the rest" to say then.
  const lastTrain = onwardParts.map((p) => p.kind).lastIndexOf("transit");
  const restNext = !!rest && !!onRideRest && lastTrain >= 0;
  // Never with a train or bus followed still to take or to get off: a press then dropped its stop, or the way out.
  const restShown = !!rest && !!onRideRest && !walking && (restNext ? offTrain || offReady || offAside || offUnseen : restNear(rest, ride.fix?.point ?? null, ride.arrived));
  restNextRef.current = restNext;
  // The automatic start said why it could not (no route, closures held, too long): Done and the button are back.
  const [restFailed, setRestFailed] = useState(false);
  useEffect(() => {
    if (!restShown || !rest || restSaid.current || restNext) return;
    restSaid.current = true;
    notify(restReadySaid(rest));
  }, [restShown, rest, notify, restNext]);
  const restBusy = useRef(false);
  // Why the ride after the train, or the next leg, did not start: on the card till it is asked for again.
  const [planFailed, setPlanFailed] = useState<string | null>(null);
  // The request never got through: asked again as the signal returns (below), the button there meanwhile.
  const [restWaits, setRestWaits] = useState(false);
  // `again`: that second try, which says only what is new.
  const rideTheRest = (again = false, stop: FromStation | null = null) => {
    if (!onRideRest) return;
    const answer = (text: string) => {
      announcer.current?.answer(text);
      if (prefsRef.current.output === "neither") setPolite((s) => ({ text, count: s.count + 1 }));
    };
    // A press while the ride is still being found is answered, not swallowed (the 2026-12-02 review, Ride R6); the
    // request has a time limit (lib/api.ts requestRoute), so the button works again after it.
    if (restBusy.current) {
      answer(STILL_SEARCHING);
      return;
    }
    restBusy.current = true;
    if (!again) {
      if (!stop) clearOffAt();
      setPlanFailed(null);
      if (!restPlanned.current) answer(RIDE_REST_FINDING);
    }
    // The last good fix, kept after arrival (the line's goodFix stops at the drop-off), while fresh.
    void onRideRest(restFrom(tripRef.current.lastGood, Date.now()), stop).then((told) => {
      const waits = typeof told === "object" && told !== null;
      const said = waits ? told.said : told;
      restBusy.current = false;
      setRestFailed(!!said);
      setPlanFailed(said);
      setRestWaits(waits);
      if (said && !ended.current && !(again && waits)) answer(said);
    });
  };
  lastLegRef.current = () => rideTheRest();
  // "Start the next leg" (lib/tripStops.ts): one press at the stop; what went wrong is said.
  const nextLegBusy = useRef(false);
  const startNextLeg = () => {
    if (!onNextLeg) return;
    if (nextLegBusy.current) {
      answer(STILL_SEARCHING);
      return;
    }
    nextLegBusy.current = true;
    setPlanFailed(null);
    void onNextLeg(restFrom(tripRef.current.lastGood, Date.now())).then((said) => {
      nextLegBusy.current = false;
      setPlanFailed(said);
      if (said && !ended.current) answer(said);
    });
  };
  // A Rebalance Ride at its crowded dock: the docks that need bikes now, from there (lib/rebalanceDock.ts).
  const askDocks = async (at: LonLat) => {
    const planned = routeRef.current.bikeshare?.end ?? null;
    const fallback = planned ? { name: planned.name, point: [planned.lon, planned.lat] as LonLat } : null;
    const asking: DockAsk = { at, phase: "finding", choices: [], note: DOCK_FINDING, planned: fallback };
    dockingRef.current = asking;
    setDocking(asking);
    const result = await requestStations(at, "dropoff");
    if (ended.current || dockingRef.current?.at !== at) return;
    const choices = result.ok ? dockChoices(result.answer.stations, at, approach?.name ?? null) : [];
    const note = result.ok ? (choices.length ? "" : DOCK_NONE_NEEDS) : result.message;
    const listed: DockAsk = { ...asking, phase: "list", choices, note };
    dockingRef.current = listed;
    setDocking(listed);
    // Said as the list arrives, so a rider waiting at the dock knows they can choose (the v0.22.0 review): the lede
    // only, as the card puts the focus on the nearest dock's button, which says its name and room itself.
    notify(note || (choices.length ? DOCK_CHOOSE_LEDE : ""));
  };
  const askDocksRef = useRef(askDocks);
  askDocksRef.current = askDocks;
  // A dock chosen: the ride from the crowded dock to it, which ends there (the plan's own line where it is the planned one).
  const chooseDock = async (choice: Pick<DockChoice, "name" | "point">, asPlanned = false) => {
    const asking = dockingRef.current;
    if (!asking || asking.phase === "routing") return;
    const take = (found: RouteResponse | null, points: LonLat[]) => {
      if (found) {
        plan.current = { points, loop: false };
        modelRef.current = modelOf(found, points);
        setRoute(found);
        otherRef.current = null;
        setOther(null);
      }
      // A re-plan asked meanwhile (Detour, Road closed, Reroute) is for the planned dock: its answer is dropped, and
      // it no longer holds Reroute and Less traffic ("Still waiting"), as at the other places that drop one.
      replanTicket.current += 1;
      autoReplan.current = null;
      setReplanning(false);
      setReplanNote("");
      const dock = t("Dock at {place}.", { place: choice.name });
      setTrip((was) => (was ? { ...was, finish: { shown: dock, spoken: dock }, ends: dock, endsAt: choice.name, docked: choice.name } : was));
      dockChosen.current = choice.name;
      // Kept with the trip left going, so a reload rides on to this dock (lib/rideResume.ts).
      if (keepLeft) keepLeftRideDocked({ name: choice.name, route: found ?? routeRef.current, points });
      const fresh = { ...startState(), fix: rideRef.current.fix, goodFix: rideRef.current.goodFix };
      rideRef.current = fresh;
      setRide(fresh);
      // The time spent choosing is not riding.
      statsRef.current = statsPause(statsRef.current);
      dockingRef.current = null;
      setDocking(null);
      notify(dockChosenSaid(choice.name));
      // The card goes: the focus to the ride's heading, as at the start.
      headingRef.current?.focus();
    };
    if (asPlanned) return take(null, plan.current.points);
    const routing: DockAsk = { ...asking, phase: "routing", note: dockRouting(choice.name) };
    dockingRef.current = routing;
    setDocking(routing);
    const points: LonLat[] = [asking.at, choice.point];
    const result = await askRoute(points, null, false);
    if (ended.current || dockingRef.current !== routing) return;
    if (result.ok) return take(result.route, points);
    const back: DockAsk = { ...asking, phase: "list", note: DOCK_ROUTE_FAILED };
    dockingRef.current = back;
    setDocking(back);
    notify(DOCK_ROUTE_FAILED);
  };
  const end = () => {
    ended.current = true;
    stopWatch.current?.();
    stopWatch.current = null;
    announcer.current?.drop();
    rideVoice.stop();
    // Only "Ride ended." is said; the figures are on the summary (the owner, 2026-10-20: "Just put ride ended.").
    if (!sim && toVoice(prefsRef.current.output)) rideVoice.speak(RIDE_ENDED_SAID, true);
    // A Bikeshare or transit trip's riding leg is not the plan: the plan stays as it was.
    // The ride as it stands, for Keep riding (R2-6): not on a trip, whose leg is worked out again from the whole trip.
    const riding: EndedRiding | null = trip
      ? null
      : { route: routeRef.current, points: plan.current.points, loop: plan.current.loop, dials: dialsRef.current, replans: rideReplans(loopRide, blockedRef.current, dirtRidden.current, dirtClosed.current, mtbDone.current) };
    onEnd(trip && !trip.asPlanned ? null : withoutShapes(planAfterEnd(modelRef.current, rideRef.current, plan.current.points, plan.current.loop, Date.now())), statsRef.current, dockChosen.current ? { name: dockChosen.current, route: routeRef.current, points: plan.current.points } : null, riding);
  };
  // A toggle: pressed, no automatic re-plan (one in flight is voided) and the way back is said once;
  // pressed again, re-planning is back on.
  const keep = () => {
    if (keepPlanned) {
      setKeepPlanned(false);
      return;
    }
    replanTicket.current += 1;
    // Keep wins over a Road closed or End MTB press still waiting on a re-plan (End MTB still holds for
    // every later re-plan).
    closedPending.current = false;
    roundDue.current = null;
    mtbDonePending.current = false;
    suddenPending.current = false;
    setReplanning(false);
    setKeepPlanned(true);
    setReplanNote("");
    const back = backSaid(modelRef.current, rideRef.current);
    if (back) announcer.current?.answer(back);
  };
  // End ride tapped, not slid: the hint by the side buttons, and through the rider's outputs.
  const slideHint = () => {
    showToast(SLIDE_TO_END_HINT);
    announcer.current?.answer(SLIDE_TO_END_HINT);
    if (prefsRef.current.output === "neither") setPolite((s) => ({ text: SLIDE_TO_END_HINT, count: s.count + 1 }));
  };
  // Road closed (lib/roadClosed.ts): one press, no menu. The road ahead is marked closed for this ride and the ride
  // planned again round it; the standard way beside a marked closure goes too, as it may run along it.
  const roadClosed = () => {
    if (Date.now() - mtbDoneAt.current < DOUBLE_TAP_MS) return;
    const state = rideRef.current;
    const fix = state.goodFix ?? state.fix;
    const stretch = fix ? closedAhead(modelRef.current, state.progressM, state.off, fix.point, fix.headingDeg) : null;
    if (!fix || !stretch) {
      sayDetour(ROAD_CLOSED_NO_PLACE);
      return;
    }
    blockedRef.current = withClosed(blockedRef.current, stretch.line);
    // Kept with the ride's figures too, so the summary can offer to send it for review (lib/rideFeedback.ts); on the
    // phone only until the rider says Send.
    statsRef.current = withClosedStretch(statsRef.current, stretch.line);
    roundDue.current = { model: modelRef.current, untilM: stretch.untilM };
    blockedUntil.current = stretch.untilM === null ? null : { model: modelRef.current, untilM: stretch.untilM };
    otherRef.current = null;
    setOther(null);
    setKeepPlanned(false);
    sayDetour(ROAD_CLOSED_FINDING);
    if (gate.busy) {
      // The re-plan under way does not leave it out: it is voided, and the ride planned again once it settles.
      closedPending.current = true;
      replanTicket.current += 1;
      return;
    }
    gate.online();
    void replan(fix.point, undefined, true, true);
  };
  // End MTB (lib/mtbDone.ts): one press, beside Go round. The ride planned again from here off the mountain-bike
  // trails, as every re-plan after it is; a re-plan under way is voided and this one made once it settles.
  const mtbDonePress = () => {
    const state = rideRef.current;
    const fix = state.goodFix ?? state.fix;
    // No fix to plan from: nothing is set, and the button stays to press again.
    if (!fix) {
      sayDetour(MTB_DONE_NO_PLACE);
      return;
    }
    mtbDone.current = true;
    mtbDoneAt.current = Date.now();
    setMtbDonePressed(true);
    if (!trip && keepLeft) keepLeftRideReplans(rideReplans(loopRide, blockedRef.current, dirtRidden.current, dirtClosed.current, true));
    sayDetour(MTB_DONE_FINDING);
    if (gate.busy) {
      mtbDonePending.current = true;
      replanTicket.current += 1;
      return;
    }
    gate.online();
    void replan(fix.point, undefined, true);
  };
  // Walking to the dock, the answer to any press that would plan a ride from here and skip the dock: the walk again.
  const walkFirst = () => walkNow()?.spoken ?? null;
  const replanNow = () => {
    // The rider asked, so the press is answered, as Detour's is (review RIDE-5): through the rider's
    // outputs, and the polite region with neither chosen.
    const answer = (text: string) => {
      announcer.current?.answer(text);
      if (prefsRef.current.output === "neither") setPolite((s) => ({ text, count: s.count + 1 }));
    };
    const walk = walkFirst();
    if (walk) {
      answer(walk);
      return;
    }
    // A re-plan still under way (or one kept waiting after Keep the planned route) holds the gate.
    if (replanning || gate.busy) {
      answer(REPLAN_STILL_WAITING);
      return;
    }
    const here = rideRef.current.goodFix?.point ?? rideRef.current.fix?.point;
    if (!here) {
      answer(NO_FIX_YET);
      return;
    }
    setKeepPlanned(false);
    gate.online();
    answer(REPLAN_FINDING);
    void replan(here, undefined, true);
  };

  // Calmer and Flatter (lib/rideEase.ts; the owner, 2026-10-23): one step down the traffic or hills slider, then
  // planned again from here as Re-plan from here is. A step that finds no new route is undone.
  // An answer to a side button or More's press: said in full; shown in its first sentence alone (fewer words on
  // screen, the owner, 2026-10-20).
  const answer = (text: string) => {
    announcer.current?.answer(text);
    if (prefsRef.current.output === "neither") setPolite((s) => ({ text, count: s.count + 1 }));
    showToast(text.replace(/(?<=\.) .*$/, ""));
  };
  // The start's own note, after "Ride started." (read once, at Start ride).
  const startNoteRef = useRef(startNote);
  useEffect(() => {
    const text = startNoteRef.current;
    if (!text) return;
    const timer = window.setTimeout(() => answer(text), START_NOTE_MS);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, at Start ride
  }, []);
  // Broadcast (App's broadcastFromRide): the share sheet opens inside the press; a second press while one is open is
  // left alone.
  const broadcastBusy = useRef(false);
  const broadcast = async () => {
    if (!onBroadcast || broadcastBusy.current) return;
    broadcastBusy.current = true;
    try {
      const said = await onBroadcast();
      if (said && !ended.current) answer(said);
    } finally {
      broadcastBusy.current = false;
    }
  };
  const broadcastHoldId = useId();
  const broadcastHold = useHold(
    onBroadcastHold
      ? () =>
          void onBroadcastHold().then((said) => {
            if (said && !ended.current) answer(said);
          })
      : null,
  );
  // More's own presses (Less traffic, Fewer hills): the bubbles close, the map back in view, and the
  // focus goes to More.
  const fromMore = (press: () => void) => {
    setMoreOpen(false);
    setSettingsOpen(false);
    settingsButton.current?.focus();
    press();
  };
  // The graphs of the road ahead (lib/aheadGraph.ts; Stephen 2026-11-03): off by default, one bubble a graph, each on or
  // off on its own; the ones on stack on one distance axis. The choice is kept on this device.
  const [ahead, setAhead] = useState<AheadView[]>(() => readAhead());
  const aheadOffered = useMemo(() => aheadViews(route), [route]);
  const aheadShownViews = useMemo(() => aheadOffered.filter((view) => ahead.includes(view)), [aheadOffered, ahead]);
  // The graphs drawn change once More closes, not at each bubble while it stays open, so the bubbles do not move
  // under the rider's finger as the bottom panel grows (the v0.19.0 release review of "Stay open").
  const [aheadDrawn, setAheadDrawn] = useState(aheadShownViews);
  useEffect(() => {
    if (!moreOpen) setAheadDrawn(aheadShownViews);
  }, [moreOpen, aheadShownViews]);
  const toggleAhead = (view: AheadView) => {
    const on = ahead.includes(view);
    const next = on ? ahead.filter((v) => v !== view) : [...ahead, view];
    setAhead(next);
    writeAhead(next);
    answer(on ? aheadOff(view) : aheadOn(view));
  };
  // Topo lines (Stephen 2026-10-26): the same switch as Map layers' Topo lines, kept per browser. Turned on only once
  // the server is found to have the contours (lib/topoLines.ts topoArchive, asked once a ride); otherwise said why.
  const topoOn = useTopoLines();
  const topoFound = useRef(false);
  const topoBusy = useRef(false);
  // Why they did not turn on, under the switch: the toast is behind the settings popup.
  const [topoWhy, setTopoWhy] = useState("");
  const toggleTopo = async () => {
    if (topoOn) {
      setTopoLines(false);
      answer(RIDE_TOPO_OFF);
      return;
    }
    if (topoBusy.current) return;
    if (!topoFound.current) {
      topoBusy.current = true;
      const found = await topoArchive();
      topoBusy.current = false;
      if (ended.current) return;
      if (found !== "yes") {
        const why = found === "offline" ? RIDE_TOPO_OFFLINE : TOPO_LINES_ROW_UNAVAILABLE;
        setTopoWhy(why);
        answer(why);
        return;
      }
      topoFound.current = true;
    }
    setTopoWhy("");
    setTopoLines(true);
    answer(RIDE_TOPO_ON);
  };
  const ease = async (which: Ease) => {
    const was = dialsRef.current;
    const next = eased(preset, was, which);
    if (!next) {
      answer(EASE_AT_END[which]);
      return;
    }
    const walk = walkFirst();
    if (walk) {
      answer(walk);
      return;
    }
    if (replanning || gate.busy) {
      answer(REPLAN_STILL_WAITING);
      return;
    }
    const here = rideRef.current.goodFix?.point ?? rideRef.current.fix?.point;
    if (!here) {
      answer(NO_FIX_YET);
      return;
    }
    dialsRef.current = next;
    setKeepPlanned(false);
    gate.online();
    answer(easeFinding(preset, next, which));
    const press = { which, ticket: replanTicket.current + 1, before: routeRef.current, outcome: "pending" as "pending" | "found" | "rejoin" };
    easing.current = press;
    await replan(here, undefined, true);
    if (easing.current === press) easing.current = null;
    // Undone when no route came, or only the way back to the old line; kept when a newer press, Road closed or Keep
    // the planned route took over (the ticket moved on): what comes next is planned with it.
    if (press.outcome !== "found" && replanTicket.current === press.ticket && dialsRef.current === next) dialsRef.current = was;
  };

  // Water or restroom on the way (the owner, 2026-10-10: "If navigating, water sources and restrooms can be
  // detours"): the three nearest by bike from the rider's position, on the ride's own settings; Detour here
  // re-plans through the chosen one. The position is the ride's own fix; nothing new is looked up.
  const detourBusy = useRef(false);
  // Stephen 2026-10-24: "Detours should include food too and anything that a user would search for", "repair stands
  // too": Food and Repair beside them, and a search box for anything else (lib/detourSearch.ts).
  const findDetour = async (ask: DetourAsk) => {
    if (detourBusy.current) {
      sayDetour(STILL_SEARCHING);
      return;
    }
    if (!water) return;
    detourBusy.current = true;
    setDetourList(null);
    sayDetour(detourFindingSaid(ask));
    try {
      const fix = rideRef.current.goodFix ?? rideRef.current.fix;
      if (!fix) {
        sayDetour(NO_FIX_YET);
        return;
      }
      const outcome = await searchDetour(
        {
          here: fix.point,
          water,
          food,
          repair,
          campsites,
          geocode,
          request: (from, places) => requestNearest(from, places, preset, legDials({ ...dialsRef.current, loop: false }, preset, legBike)),
        },
        ask,
      );
      if (ended.current) return;
      if (outcome.found) setDetourList(outcome.found);
      sayDetour(outcome.said, outcome.shown);
    } finally {
      detourBusy.current = false;
    }
  };
  const detour = (item: Nearby) => {
    const walk = walkFirst();
    if (walk) {
      sayDetour(walk);
      return;
    }
    const here = rideRef.current.goodFix?.point ?? rideRef.current.fix?.point;
    if (!here) {
      sayDetour(NO_FIX_YET);
      return;
    }
    if (gate.busy) {
      sayDetour(DETOUR_BUSY);
      return;
    }
    setKeepPlanned(false);
    // The rider asked: not held back by the automatic re-plans' spacing.
    gate.online();
    setDetourList(null);
    setDetourOpen(false);
    // The list (and the pressed button) goes: the focus moves to Where am I?, not to the page's top.
    whereRef.current?.focus();
    sayDetour(t("Finding a way to {place}.", { place: item.place.title }));
    // The place is a stop of the new route, under its own name on the map and in the cues (2026-10-24).
    void replan(here, VIA_MARKS.named([item.place.point[0], item.place.point[1]], item.place.title));
  };
  // A row's Show on map (as Find food's, 2026-10-28): the menu closes, its list kept, and the map frames the place with
  // the rider. Following stops, as a pan by hand stops it: Where am I? brings it back, or 30 s untouched does (App's
  // idle recentre, lib/idleRecentre.ts). The focus goes to Detour, which opens the same list again.
  const showDetour = (item: Nearby, index: number) => {
    shownRow.current = index;
    setDetourPinsKept(true);
    setDetourOpen(false);
    detourButton.current?.focus();
    onFollow(false);
    onShowPlace?.(item.place.point);
    // Said as an answer and shown by the side buttons, the menu going; its own status line stays as it was.
    const said = detourShownSaid(item, index);
    showToast(said);
    announcer.current?.answer(said);
    if (prefsRef.current.output === "neither") setPolite((s) => ({ text: said, count: s.count + 1 }));
  };

  // The next stop's options (2026-10-24: "add the option to skip a stop or go to a different one"): Skip and Mark done on
  // the stop's card (2026-12-13, below), opened from the Next line or a pin, and Instead of stop N in the Detour menu. Each is the
  // rider's own ask, as Detour here is. From Detour the focus goes to Where am I?.
  const stopIndex = (stop: RideStopMark) => plan.current.points.indexOf(stop.point);
  // Restarting part way: the defaults ride on as the ride is; other picks plan again from here.
  const continueRestart = (done: ReadonlySet<number>) => {
    const stops = restart;
    restartOpen.current = false;
    restartAt.current = null;
    setRestart(null);
    if (!stops || restartUnchanged(stops, done)) return;
    const here = rideRef.current.goodFix?.point ?? rideRef.current.fix?.point;
    if (!here) {
      sayDetour(NO_FIX_YET);
      return;
    }
    if (gate.busy) {
      sayDetour(DETOUR_BUSY);
      return;
    }
    setKeepPlanned(false);
    gate.online();
    sayDetour(restartReplanSaid(stops, done));
    // Back to a stop behind: turning round is the point, as after Road closed.
    const back = stops.some((s) => s.passed && !done.has(s.index));
    void replan(here, undefined, true, back, false, undefined, done);
  };
  const changeStop = (stop: RideStopMark, place: { point: LonLat; title: string }) => {
    const walk = walkFirst();
    if (walk) {
      sayDetour(walk);
      return;
    }
    const here = rideRef.current.goodFix?.point ?? rideRef.current.fix?.point;
    const skip = stopIndex(stop);
    if (!here || skip < 0) {
      sayDetour(NO_FIX_YET);
      return;
    }
    if (gate.busy) {
      sayDetour(DETOUR_BUSY);
      return;
    }
    setKeepPlanned(false);
    gate.online();
    setDetourList(null);
    setDetourOpen(false);
    whereRef.current?.focus();
    sayDetour(insteadSaid(place.title, stop));
    void replan(here, VIA_MARKS.named([place.point[0], place.point[1]], place.title), true, false, false, skip);
  };
  // Mark done, on the stop card (Stephen 2026-12-13: "sometimes the actual location might differ a little from the point such as large areas
  // and you'll be off that point. We should be able to mark it complete."): the stop is reached where the rider is, as
  // one come near is (nearStopsRef) and at once, as one lingered at is (lingeredRef), so it is gone from Next, the leg in
  // focus, the cue card and the pins straight away and no later re-route goes back for it (markedRef: its arrival on the
  // line is not said). Nothing waits on a server (Stephen, the same day: "skip triggers a reroute and takes a while"):
  // - The next stop: the line ridden now already goes on to the following one, so Next simply moves on. Off the line,
  //   the ride's own off-route re-plan leaves the stop out. Only a re-plan already in flight, asked with the stop in it,
  //   is followed by one without it (reorderDue, on the next fix).
  // - A later stop jumps the ones before it: they stay, and a re-route puts what is left in the quickest order
  //   (jumpedRef), as after lingering, asked now (reorderDue lifts the gap since the last one) and taken when it comes,
  //   the rider riding the line they are on meanwhile; held by one in flight or no fix yet, the next fix asks it.
  // A fixed route is never re-planned: its line stays, and Next moves on to the following stop.
  // `shown`: the stop the Next line names as the rider pressed its Done (the 2026-12-13 review: exactly that one, not the
  // stops list, which is worked out every 10 m); a pin's is a later stop when it is not the first still ahead.
  // The ticket of the re-route `ask` starts (replan takes its ticket before its first await), null if it started none.
  const askedTicket = (ask: () => void): number | null => {
    const before = replanTicket.current;
    ask();
    return replanTicket.current !== before ? replanTicket.current : null;
  };
  const markDone = (stop: RideStopMark, shown = false) => {
    setCardStop(null);
    // The focus back to the Next line's button (still there for the following stop), else Where am I?, never the page.
    focusDue.current = "next";
    const jumps = shown ? (nearStopsRef.current.has(stop.point) ? null : false) : markDoneJumps(stops, stop);
    if (jumps === null) return;
    const said = markedDoneSaid(stop);
    // Undo on the note (the 2026-12-13 review: a tap by mistake while riding): what is changed here, to put back.
    const mark: DoneMark = { stop, said, order: plan.current.points.slice(), jumped: jumpedRef.current, reorder: reorderDue.current, ticket: null };
    setDoneMark(mark);
    nearStopsRef.current.add(stop.point);
    lingeredRef.current.add(stop.point);
    markedRef.current.add(stop.point);
    setReachedCount((n) => n + 1);
    // Said with where its Undo is; shown as said, the Undo beside it.
    sayDetour(`${said} ${UNDO_ON_NOTE}`, said);
    if (fixed) return;
    if (!jumps) {
      if (gate.busy) reorderDue.current = true;
      return;
    }
    jumpedRef.current = true;
    reorderDue.current = true;
    const here = rideRef.current.goodFix?.point;
    if (here && !gate.busy && !keepRef.current && !restartOpen.current) setDoneMark({ ...mark, ticket: askedTicket(() => void replan(here)) });
  };
  // Skip, on the stop card (Stephen 2026-12-13: "From there you can close, skip, or mark done"): the rider is not going
  // there. Passed over at once as Done does (Next, the leg in focus, the cues and the pins move on along the line ridden
  // now, its arrival not said). The next stop the line reaches with no spur (skipOnLine) is then exactly Mark done's:
  // the line already goes on to the following stop, so nothing is asked (Stephen, the same day: "skip triggers a
  // reroute and takes a while"); off the line, the ride's own re-plan leaves it out. Where the line detours for it, or
  // for a later stop, the stop is dropped from the route: a re-route without it is asked now in the background
  // (reorderDue lifts the gap since the last one), the stops before and after it kept in the plan's order (no stop
  // jumped, so no new order is asked), the rider riding the line they are on until it comes; held by one in flight or
  // no fix yet, the next fix asks it. A fixed route keeps its line, and Next moves on. Undo as after Done.
  const skipStop = (stop: RideStopMark, shown = false) => {
    setCardStop(null);
    focusDue.current = "next";
    const ahead = shown ? !nearStopsRef.current.has(stop.point) : markDoneJumps(stops, stop) !== null;
    if (!ahead) return;
    const said = skippedSaid(stop);
    const mark: DoneMark = { stop, said, order: plan.current.points.slice(), jumped: jumpedRef.current, reorder: reorderDue.current, ticket: null };
    setDoneMark(mark);
    nearStopsRef.current.add(stop.point);
    lingeredRef.current.add(stop.point);
    markedRef.current.add(stop.point);
    setReachedCount((n) => n + 1);
    // Said with where its Undo is; shown as said, the Undo beside it.
    sayDetour(`${said} ${UNDO_ON_NOTE}`, said);
    if (fixed) return;
    const next = shown || markDoneJumps(stops, stop) === false;
    if (next && skipOnLine(modelRef.current, stopIndex(stop), stop.point)) {
      if (gate.busy) reorderDue.current = true;
      return;
    }
    reorderDue.current = true;
    const here = rideRef.current.goodFix?.point;
    if (here && !gate.busy && !keepRef.current && !restartOpen.current) {
      setDoneMark({ ...mark, ticket: askedTicket(() => void replan(here, undefined, false, false, false, stopIndex(stop))) });
    }
  };
  // Make next, on a later stop's card (Stephen 2026-12-13: "Long pressing on the stop within the map should allow you to
  // see that and if not next, set it to next."): the rider's own pick, so no Best order. The Next line, the leg in focus
  // and the pins name it at once (madeNext), along the line ridden now, which is kept until the new one comes; a re-route
  // with it first and the other stops after it in the plan's order (orderDue) is asked now in the background, as Skip's
  // is (reorderDue lifts the gap since the last one); held by one in flight or no fix yet, the next fix asks it. Not on a
  // fixed route (its line is never planned again). Undo as after Done.
  const makeNext = (stop: RideStopMark) => {
    setCardStop(null);
    focusDue.current = "next";
    if (fixed || markDoneJumps(stops, stop) !== true) return;
    const said = madeNextSaid(stop);
    const made = madeNextOrder(plan.current.points, stop.point);
    setDoneMark({ stop, said, order: plan.current.points.slice(), jumped: jumpedRef.current, reorder: reorderDue.current, ticket: null, next: { made: madeNext, due: orderDue.current, was: shownPoint ?? null, wasStop: shownStop, order: made } });
    orderDue.current = made;
    setMadeNext(stop.point);
    jumpedRef.current = false;
    reorderDue.current = true;
    sayDetour(`${said} ${UNDO_ON_NOTE}`, said);
    const here = rideRef.current.goodFix?.point;
    if (here && !gate.busy && !keepRef.current && !restartOpen.current) void replan(here);
  };
  // Undo, on the "Marked … done." note while it shows (SAID_311_MS, 8 s, held while focused): the stop is ahead again,
  // unreached, its arrival cued. A re-route asked without it and still under way is dropped; one already taken (Done's
  // own reorder, or off the line) is followed by one with it back, in the plan's order (withStopBack). Nothing else
  // changes on screen: Next, the pins and the leg in focus simply have it again.
  const [doneMark, setDoneMark] = useState<DoneMark | null>(null);
  useEffect(() => {
    if (doneMark && !toast.text.startsWith(doneMark.said)) setDoneMark(null);
  }, [toast, doneMark]);
  const undoDone = () => {
    const mark = doneMark;
    if (!mark) return;
    setDoneMark(null);
    setToast((t) => ({ text: "", n: t.n }));
    focusDue.current = "next";
    if (mark.next) {
      // Make next undone: the Next line as it was at once; a re-route asked for it and still under way is dropped, and
      // one already taken is followed by one in the plan's order then. Another under way (asked before Make next, or
      // not in its order: off the line, say) is left to come, and the plan's order is asked after it.
      setMadeNext(mark.next.made);
      // Said, as Done's and Skip's Undo say the stop back: the stop that was next is next again.
      if (mark.next.wasStop) sayDetour(madeNextSaid(mark.next.wasStop));
      orderDue.current = mark.next.due;
      jumpedRef.current = mark.jumped;
      reorderDue.current = mark.reorder;
      if (gate.busy && askedOrder.current?.ticket === replanTicket.current && askedOrder.current.order === mark.next.order) {
        replanTicket.current += 1;
        autoReplan.current = null;
        setReplanning(false);
        setReplanNote("");
      }
      if (followsOrder(plan.current.points, mark.order, plan.current.loop)) return;
      // Its route already taken: the stop that was next is named again at once, the line kept until the plan's order comes.
      setMadeNext(mark.next.was ?? mark.next.made);
      orderDue.current = mark.order;
      reorderDue.current = true;
      const here = rideRef.current.goodFix?.point;
      if (here && !gate.busy && !keepRef.current && !restartOpen.current) void replan(here);
      return;
    }
    const point = mark.stop.point;
    nearStopsRef.current.delete(point);
    lingeredRef.current.delete(point);
    markedRef.current.delete(point);
    setReachedCount((n) => n - 1);
    sayDetour(stopBackSaid(mark.stop));
    if (fixed) return;
    jumpedRef.current = mark.jumped;
    reorderDue.current = mark.reorder;
    // Only the re-route Done or Skip asked, if it is still the latest: an off-route re-plan asked since is left to come.
    if (undoDropsReplan(gate.busy, mark.ticket, replanTicket.current)) {
      replanTicket.current += 1;
      autoReplan.current = null;
      setReplanning(false);
      setReplanNote("");
    }
    // The line ridden still goes there: nothing to ask.
    if (plan.current.points.includes(point)) return;
    const back = { point, order: mark.order };
    const here = rideRef.current.goodFix?.point;
    if (here && !gate.busy && !keepRef.current && !restartOpen.current) void replan(here, undefined, false, false, false, undefined, undefined, back);
    else restoreDue.current = back;
  };

  // The dock button's two ways (lib/rideDock.ts): the closest dock, or the one that adds least; the pick is a
  // detour stop, as Detour here's is. The menu closes and the focus goes back to the dock button.
  // `told`: the drop-off dock full (lib/dockWatch.ts) and its news, said before the outcome, with the menu and the focus left as they
  // are; the bike leg then ends at the dock found (endAtDock).
  const dockBusy = useRef(false);
  const rideToDock = async (way: DockWay, told?: { dock: { at: LonLat; name: string }; said: string }) => {
    const lead = told?.said ?? "";
    // Pressed at the drop-off: that one has no room, whatever its count says.
    const here0 = rideRef.current.arrived ? trip?.shareDocks?.dropoff : null;
    const full = told ?? (here0 ? { dock: here0, said: "" } : undefined);
    if (!lead) {
      setDockOpen(false);
      dockButton.current?.focus();
    }
    const say = (text: string) => sayDetour(lead ? `${lead} ${text}` : text);
    // At the pick-up dock, the bike still to take: never "ride to" the dock the rider stands at.
    const walk = walkFirst() ?? (tripRef.current.atDock ? (pickupOut.current ?? approach?.reached) : null);
    if (walk) {
      say(walk);
      return;
    }
    if (dockBusy.current) {
      say(STILL_SEARCHING);
      return;
    }
    const here = rideRef.current.goodFix?.point ?? rideRef.current.fix?.point;
    if (!here) {
      say(NO_FIX_YET);
      return;
    }
    if (gate.busy) {
      say(DETOUR_BUSY);
      return;
    }
    dockBusy.current = true;
    // The full dock's news waits for the dock found, so the words left on screen say why the ride goes there.
    if (!lead) sayDetour(dockFinding(way));
    try {
      const model = modelRef.current;
      const left = toGo(model, rideRef.current.progressM ?? 0);
      const end = model.coordinates[model.coordinates.length - 1] as LonLat;
      const outcome = await findDock(
        {
          here,
          end,
          remainingM: left.end.metres,
          docks: fetchDocks,
          request: (from, places) => requestNearest(from, places, preset, legDials({ ...dialsRef.current, loop: false }, preset, legBike)),
          // A slot for each of the party (lib/dials.ts).
          room: partyOf(dialsRef.current),
          full: full?.dock,
          broken: brokenDocks.current,
        },
        way,
      );
      if (ended.current) return;
      // The drop-off full: the bike leg ends at the new dock, the walk on from there (below); else a stop, as the button's.
      if (full && outcome.ok && (await endAtDock(here, outcome.dock.place))) {
        // Mid-ride, the screen has the full dock and the new one's name and distance only; the whole is said.
        sayDetour(`${lead} ${outcome.said}`.trim(), `${lead} ${dockShown(outcome.dock)}`.trim());
        return;
      }
      if (ended.current) return;
      // Past the line's end there is no ride to put a stop on.
      if (here0 && outcome.ok) {
        say(DOCK_UNAVAILABLE);
        return;
      }
      say(outcome.said);
      if (!outcome.ok) return;
      setKeepPlanned(false);
      gate.online();
      chosenDock.current = { point: outcome.dock.place.point, name: outcome.dock.place.title };
      void replan(here, outcome.dock.place.point);
    } finally {
      dockBusy.current = false;
    }
  };
  // The dock's own buttons (RideDockActions.tsx; Stephen, 2026-12-25), at the pick-up and at the drop-off.
  // Not working: at the drop-off, the closest dock with room, as the dock button finds; at the pick-up, the trip planned
  // again from here to the next closest with a bike (App.tsx newPickup).
  const brokenDocks = useRef<WatchedDock[]>([]);
  const swapping = useRef(false);
  const dockNotWorking = async () => {
    const { pickup, dropoff, bike } = trip?.shareDocks ?? {};
    if (rideRef.current.arrived) {
      if (dropoff && !dockBusy.current) brokenDocks.current.push(dropoff);
      await rideToDock("closest");
      return;
    }
    const here = dockHere();
    if (!pickup || !bike || !here) return;
    if (swapping.current) {
      sayDetour(STILL_SEARCHING);
      return;
    }
    swapping.current = true;
    sayDetour(NEXT_DOCK_FINDING);
    const open = () => !ended.current && dockLegRef.current === "pickup";
    try {
      const path = watchPath(pickup);
      const id = dockSeen[dockKey("pickup", pickup)]?.id ?? findWatched(pickup, (path ? await fetchDocks(path) : null)?.docks ?? [])?.id;
      const changed = !!id && !!onNewPickup && (await onNewPickup(here, pickup, bike, open, 0, id));
      if (!changed && open()) sayDetour(NEXT_DOCK_NONE);
    } catch {
      if (open()) sayDetour(NEXT_DOCK_NONE);
    } finally {
      swapping.current = false;
    }
  };
  // Got the bike: the turns from here at once, not once the rider's pace shows it (tripStep `atDock`). Optional: riding off does the same.
  const gotBike = () => {
    const before = partsBefore();
    tripRef.current = { ...tripRef.current, walking: false, atDock: false, left: null, pace: null };
    setWalking(false);
    if (before) leaveBefore(before, Date.now());
    setAtDock(false);
    setUndockAt(Date.now());
    whereRef.current?.focus();
    // Said, not shown: the card has it. Still on the walk, the next fix says its turn.
    if (rideRef.current.progressM === null) return;
    const { spoken } = lineWhere(rideRef.current);
    announcer.current?.answer(spoken);
    if (prefsRef.current.output === "neither") setPolite((s) => ({ text: spoken, count: s.count + 1 }));
  };
  // The planned drop-off full (lib/dockWatch.ts): the line from here ends at `place`, and the walk after the dock is
  // planned again from it (a Walk answer), so the rider docks there and walks on, never riding on to the full dock.
  // Taken as Rebalance Ride's chosen dock is (chooseDock). False where either answer cannot be had: nothing changed.
  const endAtDock = async (here: LonLat, place: { point: LonLat; title: string }): Promise<boolean> => {
    const was = trip?.shareDocks?.dropoff;
    if (!trip || !was) return false;
    const dock = { at: place.point, name: place.title };
    const on = walkOnTo(trip, was);
    const points: LonLat[] = [here, place.point];
    const walksOn = haversineM(place.point, on.at) > DOCKED_M;
    const shut = blockedRef.current;
    const asking = Promise.all([
      askRoute(points, rideRef.current.goodFix?.headingDeg ?? null, false),
      walksOn ? askWalkOn(place.point, on.at, dialsRef.current) : null,
    ]);
    let [asked, walkRoute]: Awaited<typeof asking> | [typeof OUT, typeof OUT] = await answerOrOut(asking).then((both) => (both === OUT ? [OUT, OUT] : both), () => [OUT, OUT]);
    // Our server out of reach: both found on the phone.
    const isOut = (r: typeof asked | null) => r === OUT || (r !== null && !r.ok && plannerOut(r.error));
    const out = isOut(asked) || isOut(walkRoute);
    const onPhone = out ? await dockedOffline(here, place.point, walksOn ? on.at : null, preset, trip.shareDocks!.bike).finally(releaseOfflinePack) : null;
    // The phone's router knows no closed roads: its way is not taken along one.
    const shutRoads = [...blockedRef.current, ...suddenClosed.current];
    const phone = onPhone && closedUntil(modelOf(onPhone.route, points), shutRoads, 0, Infinity) === -Infinity ? onPhone : null;
    // Nothing on the phone: a slow answer is still waited for (App.tsx newPickup does the same).
    if (!phone && asked === OUT) [asked, walkRoute] = await asking.catch(() => [OUT, OUT] as [typeof OUT, typeof OUT]);
    const found = phone ?? (asked !== OUT && asked.ok ? asked : null);
    if (ended.current) return false;
    // A road marked closed while this was asked: asked again round it, from where the rider is now.
    if (blockedRef.current !== shut) return endAtDock(rideRef.current.goodFix?.point ?? here, place);
    if (!found) return false;
    const walk = phone ? phone.walk && walkOnOf(phone.walk, on.to) : walkRoute && walkRoute !== OUT && walkRoute.ok ? walkOnFrom(walkRoute.route, on.to) : null;
    if (walksOn && !walk) return false;
    // A re-plan under way is for the full dock: its answer is dropped (the ticket), as chooseDock drops one.
    replanTicket.current += 1;
    autoReplan.current = null;
    setReplanning(false);
    setReplanNote("");
    setKeepPlanned(false);
    gate.online();
    plan.current = { points, loop: false };
    replannedFrom.current = here;
    modelRef.current = modelOf(found.route, points);
    setRoute(found.route);
    offlineRoute.current = phone ? found.route : null;
    if (phone) recheckSoon.current();
    otherRef.current = null;
    setOther(null);
    onStandard.current = false;
    setTrip((now) => (now ? tripDockedAt(now, was, dock, walk, !!now.sharePlan) : now));
    // Arrived at the full dock already: its walk is not the one to follow now.
    onwardRef.current = null;
    setOnward(null);
    stay.current = null;
    leaving.current = null;
    if (keepLeft) keepLeftRidePast(null);
    if (keepLeft) keepLeftRideBike({ dock: { to: dock, route: found.route, points, walk } });
    const fresh = { ...startState(), fix: rideRef.current.fix, goodFix: rideRef.current.goodFix };
    rideRef.current = fresh;
    setRide(fresh);
    return true;
  };

  // Keys while the focus is in Ride mode (outside a text field): W or C where am I (and re-centre), T the text size. Only there
  // (WCAG 2.1.4), so speech input or a stray key elsewhere on the page fires neither.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.repeat) return;
      const target = event.target as HTMLElement | null;
      if (!target || !sectionRef.current?.contains(target)) return;
      // End ride's slide is a range: W and C still work there, as they did on its button.
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName) && (target as HTMLInputElement).type !== "range";
      if (target.isContentEditable || typing) return;
      if (event.key === "w" || event.key === "W" || event.key === "c" || event.key === "C") {
        event.preventDefault();
        findMe();
      } else if (event.key === "t" || event.key === "T") {
        event.preventDefault();
        cycleText();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [findMe, cycleText]);

  const dockCard = atDock && approach && ride.fix && haversineM(ride.fix.point, approach.at) <= OFF_DOCK_M ? (trip?.shareDocks?.pickup?.name ?? approach.name) : null;
  const progress = ride.progressM;
  const cue = progress === null ? null : nextAction(model, progress, markedCue, ride);
  // A hard move at a rated junction (3 or more): the card takes a border in the move's stress colour.
  const ratedCue = cue?.kind === "turn" && (cue.ratedLevel ?? 0) >= 3 ? (cue.ratedLevel as number) : null;
  // The time to go at the rider's own pace against the plan's (lib/arrival.ts), and the clock it ends at.
  const lineTogo = progress === null ? null : atPace(toGo(model, progress, reachedCue), paceFactor(paceRef.current));
  // A bikeshare plan ends past its drop-off dock; one the rider chose instead has no walk planned (`docked`).
  const togo = lineTogo && trip?.sharePlan && !trip.docked ? withWalkOn(lineTogo, onwardParts) : lineTogo;
  // The stop the Next line names, as its Done marks it (the 2026-12-13 review): this render's, never the stops list's.
  const shownPoint = togo?.stop?.point == null ? undefined : plan.current.points[togo.stop.point];
  const shownStop: RideStopMark | null = !ride.arrived && togo?.stop && shownPoint ? { point: shownPoint, number: togo.stop.number, name: stopName?.(shownPoint), details: VIA_MARKS.detailsOf(shownPoint) } : null;
  // The stop card, while its stop is still ahead (the Next line's, or one of the stops list's) and not once arrived.
  const cardShown = ride.arrived || cardStop === null ? null : cardStop.point === shownPoint ? cardStop : (stops.find((s) => s.point === cardStop.point) ?? null);
  cardShownRef.current = cardShown;
  // Coming up on the next stop (the owner, 2026-12-13: "when coming up on a stop, show the full description"): within a
  // turn's first-cue distance (ADVANCE_MIN_M, about 500 ft) its details open under the Next line, whole, never a pop-up
  // over the map. Once open they stay open until Next moves on (reached, marked done, skipped, another made next): a
  // fix jittering back out past that distance would else open and close a box of a third of the screen, and the polite
  // region would read it again each time (PR #1710 review).
  const approachOpenFor = useRef<LonLat | null>(null);
  const approachWithin = Boolean(togo?.stop && togo.stop.metres <= ADVANCE_MIN_M);
  const approachKept = shownPoint !== undefined && approachOpenFor.current === shownPoint;
  if (!approachKept) approachOpenFor.current = approachWithin && shownPoint ? shownPoint : null;
  const approachDetails = shownStop?.details !== undefined && (approachWithin || approachKept) ? shownStop.details : null;
  // Said once per stop (the v0.41.0 review): the screen reader hears the stop and its details in the polite region, as
  // a note is (the box below is no live region, so it is not read again); the voice says the stop and the details'
  // first line only, so a long list does not hold up the next turn's cue; the rest is on the screen.
  const approachSaid = useRef<LonLat | null>(null);
  useEffect(() => {
    if (approachDetails === null || !shownPoint || approachSaid.current === shownPoint) return;
    approachSaid.current = shownPoint;
    const output = prefsRef.current.output;
    const name = nextStopShown(togo?.stop?.number ?? 0, shownStop?.name, stopCount.current);
    if (toScreenReader(output) || output === "neither") setPolite((s) => ({ text: `${name}. ${approachDetails}`, count: s.count + 1 }));
    if (speaksAloud(output, pageOutOfSight())) rideVoice.speak(`${name}. ${firstLine(approachDetails)}`, false);
  });
  // A tick every 30 s keeps the clock times current while no fix comes (paused, in a tunnel); a fix renders sooner.
  const [, setClockTick] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => setClockTick((n) => n + 1), 30_000);
    return () => window.clearInterval(timer);
  }, []);
  const clockMs = Date.now();
  // The to-go words as shown, for the large text's fit: a minute's change can lengthen them ("9:59" to "10:00").
  const togoWords = [togo?.stop, togo?.end]
    .map((t) => (t && t.seconds !== null ? `${formatDuration(t.seconds)}${arrivalClock(clockMs, t.seconds)}`.length : 0))
    .join(",");
  // A run of signalized crossings has a card of its own (lib/navigate.ts signalsCard); any other cue is split at its first comma.
  // Units switched during the ride (lib/units.ts switchUnitsInRide): the screen figured again at once, and the
  // server's words in the cue, turned at arrival, turned round now.
  const unitsNow = useSyncExternalStore(subscribeUnits, units);
  const cueWords = cue?.card ?? cueParts(cue ? (cue.rideText ?? cue.text) : "");
  // An end or stop whose side is known: the arrow beside the line that says it (lib/navigate.ts endCard, stopCardParts).
  const cueSide = cue?.card?.side ?? null;
  // A closure told with the turn (navigate.ts closureAt): the turn leads, the closure on its small line.
  const closureHere = cue ? closureAt(model, cue) : null;
  const cueShown = { ...cueWords, head: unitsFirst(cueWords.head), rest: unitsFirst(cueWords.rest) };
  if (closureHere) cueShown.rest ||= shortStreets(closureHere.text);
  // "Walk your bike" by the turn, and till the walk's end in place of what follows the turn (lib/rideCues.ts walkBeside).
  const walkHere = cue && progress !== null && !ride.off && cueSide?.on !== "rest" ? walkBeside(model, progress, cue) : null;
  if (walkHere?.inside) cueShown.rest = walkHere.text;
  else if (walkHere) cueShown.rest ||= walkHere.text;
  // A rider's snow or ice report on the route ahead (lib/iceAhead.ts): said once as a road hazard is, on the small line
  // where the turn leaves it free. Not in a simulated ride, as the weather is not.
  const iceAhead = useIceAhead({ model, ride, level: prefs.verbosity, on: !sim && !paused && !ride.arrived && !walking, onFoot: !!trip?.onFoot }, (said, shown, again) => {
    announcer.current?.say(said, false, false, again, undefined, true);
    showToast(shown);
  });
  if (iceAhead) cueShown.rest ||= iceAhead;
  const steep = progress !== null && !ride.off ? steepBeside(model, progress, ADVANCE_MIN_M) : null;
  if (steep) cueShown.rest ||= steep;
  // A detour row's place ahead on the route or behind the rider, where the rider is on it (detourRowShown). Where each
  // place falls along the route is worked out once a list (or route), not each fix; only the rider's side of it moves.
  const detourAlong = useMemo(() => (detourList?.items ?? []).map((item) => snap(model, item.place.point)?.alongM ?? null), [detourList, model]);
  const detourSide = (index: number): "ahead" | "behind" | null => {
    const along = detourAlong[index] ?? null;
    if (progress === null || ride.off || along === null) return null;
    return along >= progress ? "ahead" : "behind";
  };
  // Arrived at a rack: the others within 1,000 ft, nearest first, for a full one. One button: Show on map pins the
  // first, then Next rack the one after (round again at the end); the line says how far and which way from the rider.
  const [arrivalRacks, setArrivalRacks] = useState<RackNear[] | null>(null);
  const [rackShown, setRackShown] = useState(-1);
  useEffect(() => {
    setArrivalRacks(null);
    setRackShown(-1);
    // Not at a station or a dock with a train or a walk still to follow: the bike is not parked there.
    if (!ride.arrived || plan.current.loop || !racks || !!trip?.rest || onwardParts.some((p) => p.kind === "transit")) return;
    const end = plan.current.points[plan.current.points.length - 1];
    let live = true;
    void racks().then((all) => {
      if (!live || !all || !end) return;
      const others = racksOnArrival(end, all);
      if (others.length > 0) setArrivalRacks(others);
    });
    return () => {
      live = false;
    };
  }, [ride.arrived]); // eslint-disable-line react-hooks/exhaustive-deps -- once per arrival
  const onShowRackRef = useRef(onShowRack);
  onShowRackRef.current = onShowRack;
  useEffect(() => () => onShowRackRef.current?.(null), []);
  useEffect(() => {
    if (!ride.arrived) onShowRackRef.current?.(null);
  }, [ride.arrived]);
  const rackNow = arrivalRacks ? arrivalRacks[Math.max(rackShown, 0)] : null;
  const rackFrom = ride.fix?.point ?? plan.current.points[plan.current.points.length - 1];
  const showNextRack = () => {
    if (!arrivalRacks) return;
    const next = rackShown < 0 ? 0 : (rackShown + 1) % arrivalRacks.length;
    setRackShown(next);
    // Said as well as shown: the line under Arrived changes with no other sign (the release review).
    const at = rackPoint(arrivalRacks[next].rack);
    if (rackFrom) notify(rideNextRackLine(haversineM(rackFrom, at), compassWord(rackFrom, at)));
    onShowRackRef.current?.(arrivalRacks[next]);
    onShowPlace?.(rackPoint(arrivalRacks[next].rack));
  };
  // The destination's name for "Arrived: ..." (a loop's end is its start: none).
  // The walk to the line's next turn, and after the line, the part followed now (lib/onward.ts).
  const approachTurn = walking && approach?.walk ? walkTurnLine(approach.walk, tripRef.current.walk ?? null) : null;
  const partIndex = onward?.index ?? 0;
  const onwardIndex = before ? 0 : partIndex;
  const onwardDone = onwardParts.length > 0 && onwardIndex >= onwardParts.length;
  const onwardPart = following ? (followed[partIndex] ?? null) : null;
  const onTransit = onwardPart?.kind === "transit";
  // The live trains where the rider boards, as its card reads them (the same answers), and on board with no fix, those where
  // they get off (lib/liveRide.ts). Nothing is asked while the page is hidden, but in the app, whose ride goes on;
  // nor paused, nor on the wrong train, whose stop its answers are not of. Resumed, or back on the right one, they are asked for at once.
  const trainPart = !sim && (ride.arrived || before) && liveStop(onwardPart ?? undefined, null, 0) && !paused && !(onward && onAnother(followed, onward, null)) ? onwardPart : null;
  useEffect(() => {
    if (trainPart?.kind !== "transit") return;
    const { leg } = trainPart;
    let gone = false;
    let offAt = 0;
    const read = () => {
      const stop = liveStop(trainPart, onwardRef.current, Date.now());
      const askedAt = Date.now();
      if (!stop || (document.visibilityState === "hidden" && !ridesHidden()) || (stop === "off" && askedAt - offAt < LIVE_RIDE_MS - 1_000)) return;
      if (stop === "off") offAt = askedAt;
      void requestStationTimes(leg.stops[stop === "off" ? leg.stops.length - 1 : 0].point).then((times) => {
        const due = trainsDue(leg, times, askedAt);
        const state = onwardRef.current;
        if (gone || !due || !state?.board || (partsBefore() ?? onwardParts)[state.index] !== trainPart) return;
        onwardRef.current = { ...state, board: withTrains(leg, state.board, stop, due, Date.now()) };
      });
    };
    read();
    const timer = window.setInterval(read, TIMES_TTL_MS + 1_000);
    return () => {
      gone = true;
      window.clearInterval(timer);
    };
  }, [trainPart]); // eslint-disable-line react-hooks/exhaustive-deps -- the train followed
  // Where the GPS is expected to be weak (lib/stationQuiet.ts gpsQuietHere): on transit, and in a station on the way to or
  // from it (Stephen, 2026-11-08: "It keeps mentioning weak GPS signal but that's expected underground").
  const gpsQuiet = gpsQuietHere(
    followed,
    onward,
    { arrived: ride.arrived, end: model.coordinates[model.coordinates.length - 1] ?? null, before: before !== null, goodAt: tripRef.current.lastGood?.at },
    tripRef.current.lastGood?.point ?? null,
  );
  gpsQuietRef.current = gpsQuiet;
  // A weak-GPS note from before the station goes as it is entered (no fix may come underground to clear it); up top
  // again, the weak-GPS clock starts afresh, so a walk with poor fixes after it is told so once, as any walk is.
  useEffect(() => {
    if (gpsQuiet) setGps("");
    else gpsWeak.current = { goodAt: Date.now(), weak: false };
  }, [gpsQuiet]);
  // Boarding, the watch goes low power; at "Next stop", high accuracy again, so the GPS is warm for the walk or ride
  // after (the new watch starts before the old one stops). The phone app keeps its one watch: its native watcher takes
  // no accuracy option, and Android 14+ refuses a new location service with the screen locked. A paused or ended ride
  // has none.
  const lowPower = lowPowerOnBoard(onTransit, onward?.board);
  lowPowerRef.current = lowPower;
  useEffect(() => {
    if (ridesHidden() || pausedRef.current || !stopWatch.current) return;
    if (watchOnBoard.current === null || watchOnBoard.current === lowPower) return;
    startWatch();
  }, [lowPower, startWatch]);
  // "Get off here", first on the card till the rider is off (`offTrain`: with only a ride after it, by the fixes since).
  // A stop missed takes its place, till the rider is back at it or off.
  const missedHere = following ? missedNow(onward) : null;
  // Off a bus or ferry with a ride after it, for as long as they may still be on it (`now` 0: whatever the time).
  const mayRide = onwardDone && restNext && !isRailPart(onwardParts[lastTrain]) && !offUnseen && (offReady || !offAside);
  const getOffNow = !following || (onwardDone && offTrain) ? null : missedHere ? [missedSaid(missedHere)] : gettingOff(followed, onward, mayRide ? 0 : Date.now());
  const getOff = getOffNow ?? offAt;
  const onwardWalkLine = onwardPart?.kind === "walk" ? walkTurnLine(onwardPart.model, onward?.walk ?? null) : null;
  // On a train or bus after the dock: off the bike however fast it goes.
  if (arrived && !before && !offBike && followed.slice(0, partIndex + 1).some((p, i) => p.kind === "transit" && (i < partIndex || onward?.board?.boardedAt != null))) setOffBike(true);
  // Past the line's end words: a later part, or the walk on from the dock once the rider has left it.
  const walkingOn = partIndex > 0 || (shareBike && !before && offBike);
  // Off a train, the exit to take until the walk is under way (EXIT_SHOWN_M along it, or no place on it yet).
  const onwardExit = onwardPart?.kind === "walk" ? exitOf(followed, partIndex) : null;
  const exitShown = !!onwardExit && ((onward?.walk?.progressM ?? null) === null || (onward?.walk?.progressM ?? 0) < EXIT_SHOWN_M);
  // The trip goes on past the line's end (Stephen, 2026-11-03: "the ride just ends when you reach the station. It
  // should start the transit phase"): the walk or the train after it, then the ride after the transit, which starts by
  // itself (Ride the rest, below). Till then the ride is not over: End ride stays a slide, and no Done.
  // A transit trip's only: a plain ride's walk on from where it ends (walkInTrip) is the end of the ride, as before.
  const goesOnPast = !!rest || onwardParts.some((p) => p.kind === "transit");
  const tripGoesOn = ride.arrived && goesOnPast && ((onwardParts.length > 0 && !onwardDone) || (onwardDone && restNext && !restFailed));
  // Over: not carried on by itself any more, here or once the page is reloaded (lib/carryOn.ts), its station forgotten.
  const over = ride.arrived && !tripGoesOn && !restNext;
  tripOver.current = over;
  useEffect(() => {
    if (over && keepLeft) keepLeftRideStation(null);
  }, [over, keepLeft]);
  const atMidStop = midStop && ride.arrived && !before && (onwardParts.length === 0 || onwardDone);
  // Nothing left to ride or walk: Done in place of End ride's slide. (A plain ride's walk on from its end is past it.)
  const allDone = ride.arrived && !tripGoesOn && !atMidStop && !rest && (onwardParts.length === 0 || onwardDone || !!trip?.asPlanned);
  // A Rebalance Ride ends as the rider docks (Stephen, 2026-11-07: "When you dock, the ride ends, and you get a ride end
  // screen"): arrived at the dock, the summary comes up by itself, with Do another trip and Keep riding should it be early.
  useEffect(() => {
    if (ride.arrived && !tripGoesOn && rebalance && !ended.current) end();
  }, [ride.arrived]); // eslint-disable-line react-hooks/exhaustive-deps -- once, on arriving
  // Off the train (and any walk after it) with a ride still to go: Ride the rest starts by itself, once (Stephen,
  // 2026-11-03: "It should let you switch between modes"). Its button stays for a second try (closures said, no route).
  const restAuto = useRef(false);
  // Off it by a fresh fix at the stop or past it (restAutoReady): never on the timetable's clock alone, under ground.
  // The last good fix (a coarse one under ground is no sign of being up at the stop).
  // And never on a moving train: the fixes since the stop was reached say the rider is off it (lib/offTrain.ts).
  // (Begun at the last station, any fresh fix will do: that train is behind the rider wherever they go.)
  const lastGood = tripRef.current.lastGood ?? null;
  const restReady = !!rest && (lastLeg ? restFrom(lastGood, Date.now()) !== null : offTrain && restAutoReady(rest, lastGood, Date.now()));
  // Pressed by hand (a bus not seen to halt), it is asked again as well.
  const restAgain = restReady || (!!rest && offAside && restAutoReady(rest, lastGood, Date.now()));
  useEffect(() => {
    // Only after a train followed stop by stop: walks timed out back to back are no sign the rider is off it.
    if (!onwardDone || !restNext || !restReady || restAuto.current || ended.current) return;
    restAuto.current = true;
    const last = onwardParts[lastTrain];
    const words = last?.kind === "transit" && !isRailPart(last) && !offUnseen ? gettingOff(followed, onward, 0) : null;
    const stop = words && last?.kind === "transit" ? { point: last.leg.stops[last.leg.stops.length - 1].point, at: Date.now(), getOff: words, name: last.leg.stops[last.leg.stops.length - 1].name, brief: rest?.brief } : null;
    if (stop) offAtRef.current = { stop, line: null, was: OFF_AT_START };
    setOffAt(words);
    rideTheRest(false, stop);
  }, [onwardDone, restReady]); // eslint-disable-line react-hooks/exhaustive-deps -- once, off the train and above ground
  // Maybe off it: that ride planned, ready to start (`offReady`). At a bus's speed again it is let go. After the start
  // above, which asks whether it was planned.
  const readyNow = onwardDone && restNext && offReady;
  useEffect(() => {
    restPlanned.current = false;
    if (!readyNow || !onRestReady) return;
    let gone = false;
    void onRestReady(restFrom(tripRef.current.lastGood, Date.now())).then((planned) => {
      if (gone || !planned) return;
      restPlanned.current = true;
      const turns = cueSheet(rideModel(planned.route), 0);
      setNextTurn(turns.length > 1 ? turns[0].shown : null);
    });
    return () => {
      gone = true;
      setNextTurn(null);
    };
  }, [readyNow]); // eslint-disable-line react-hooks/exhaustive-deps -- once each time they may be off
  // Its request never got through (no signal in the station): asked again once the signal is back, by the browser's own
  // word or by a quiet check of the planner every OFFLINE_RECHECK_MS, and a fix says where from.
  const [signalBack, setSignalBack] = useState(false);
  useEffect(() => {
    setSignalBack(false);
    if (!restWaits) return;
    const onOnline = () => setSignalBack(true);
    window.addEventListener("online", onOnline);
    const timer = window.setInterval(() => {
      if (navigator.onLine) void plannerReachable().then((back) => back && setSignalBack(true));
    }, OFFLINE_RECHECK_MS);
    return () => {
      window.removeEventListener("online", onOnline);
      window.clearInterval(timer);
    };
  }, [restWaits]);
  useEffect(() => {
    // From where the rider is, so not before a fresh fix there.
    if (!restWaits || !signalBack || !restAgain || !(onwardDone || lastLeg) || restBusy.current || ended.current) return;
    setSignalBack(false);
    rideTheRest(true, offAtRef.current?.stop);
  }, [restWaits, signalBack, restAgain, lastLeg]); // eslint-disable-line react-hooks/exhaustive-deps -- once for each return of the signal
  // The last train's stop behind and no good fix since: after long enough to be up on the street, the button.
  const trainBehind = restNext && !before && onwardIndex > lastTrain;
  useEffect(() => {
    if (!trainBehind || offUnseen) return;
    const since = Date.now();
    const waitMs = isRailPart(onwardParts[lastTrain]) ? STATION_QUIET_MS : REST_WAIT_SAID_MS;
    const timer = window.setInterval(() => {
      if (Date.now() - Math.max(since, tripRef.current.lastGood?.at ?? 0) >= waitMs) setOffUnseen(true);
    }, 5000);
    return () => window.clearInterval(timer);
  }, [trainBehind, offUnseen, onwardParts, lastTrain]);
  // The button shows and the ride does not start by itself there: "press Ride the rest", once.
  const restPress = trainBehind && onwardDone && restShown && !restReady && !offReady;
  useEffect(() => {
    if (!restPress || !rest || restAuto.current || restSaid.current || ended.current) return;
    restSaid.current = true;
    const at = restFrom(tripRef.current.lastGood, Date.now());
    notify(restReadySaid(rest, !!at && !!rest.alight && haversineM(at, rest.alight) <= REST_NEAR_M));
  }, [restPress, rest, notify]);
  // Still to board the first transit after the line (its departure and where its next train is are shown till then).
  const firstTransit = onwardParts.findIndex((p) => p.kind === "transit");
  const lineBoard = before ? null : onward?.board;
  const toBoard = firstTransit < 0 || onwardIndex < firstTransit || (onwardIndex === firstTransit && (lineBoard?.boardedAt ?? null) === null);
  // The transit trip checked till its first boarding (lib/tripCheck.ts); a share bike's only on the walk to its dock;
  // at the boarding stop, only till its planned departure is near (BOARDING_MS: the rider may be boarding).
  const tripCheckOpen = !!onTripCheck && firstTransit >= 0 && toBoard && (!trip?.shareBike || walking);
  const firstTransitPart = firstTransit >= 0 ? onwardParts[firstTransit] : null;
  // The boarding card while a train or bus is still to board: the first (a walk to it shows its turn below the card),
  // then, after a change, the one waited for now.
  const nextTransit = followed.findIndex((p) => p.kind === "transit");
  const waited = partIndex <= nextTransit ? followed[nextTransit] : onwardPart;
  const boardingPart = following && waited?.kind === "transit" && !(waited === onwardPart && onward?.board?.boardedAt != null) ? waited : null;
  const boardingLeg = boardingPart?.leg ?? null;
  // The plan's timed departure, only where it is this boarding's (a later MARC's is not the Metro's next train).
  const firstRidden = onwardParts.find((p) => p.kind === "transit");
  const timedFirst = !following && !walking && trip?.departure && firstRidden?.kind === "transit" && firstRidden.step === trip.departure.step ? trip.departure : null;
  // Gone by, it is the one after, never the one that left.
  const firstLeft = !!timedFirst && !stillAhead(Date.parse(timedFirst.departs_at), stationNow(Date.now()));
  const timedFirstAt = !timedFirst ? null : firstLeft ? (timedFirst.next_at ?? null) : timedFirst.departs_at;
  const boardingDeparture = trip?.departure && boardingPart?.step === trip.departure.step ? trip.departure : null;
  // Counted down there, and from the line's end on where it is a later train's.
  const departureAhead = trip?.departure && !before && toBoard && firstTransitPart?.kind === "transit" && trip.departure.step > (firstTransitPart.step ?? Infinity) ? trip.departure : null;
  const timed = boardingDeparture ?? departureAhead;
  const boardingNote = (before ? trip?.approach?.lock : trip?.boardingNote) ?? null;
  // The way into the station, while the plan has the rider still on it.
  const into = onwardPart?.kind === "transit" && onwardPart.into && Date.now() - (onward?.since ?? Date.now()) < onwardPart.into.seconds * 1000 ? onwardPart.into.text : null;
  const seenHere = Date.now() - (tripRef.current.lastGood?.at ?? 0) < STALE_MS;
  const boardingSince = onwardIndex === firstTransit ? (lineBoard?.since ?? null) : null;
  const tripCheckGate = useRef({ open: tripCheckOpen, boardingSince, waitS: firstTransitPart?.kind === "transit" ? firstTransitPart.leg.waitS : 0 });
  tripCheckGate.current = { open: tripCheckOpen && !lastLeg, boardingSince, waitS: firstTransitPart?.kind === "transit" ? firstTransitPart.leg.waitS : 0 };
  const onTripCheckRef = useRef(onTripCheck);
  onTripCheckRef.current = onTripCheck;
  const tripChecking = !!onTripCheck;
  useEffect(() => {
    if (!tripChecking) return;
    let busy = false;
    const open = () => {
      const gate = tripCheckGate.current;
      if (!gate.open || ended.current || pausedRef.current) return false;
      return gate.boardingSince === null || Date.now() < gate.boardingSince + gate.waitS * 1000 - BOARDING_MS;
    };
    const timer = setInterval(() => {
      const check = onTripCheckRef.current;
      if (busy || !check || !open()) return;
      const here = restFrom(tripRef.current.lastGood, Date.now());
      if (!here) return;
      busy = true;
      void check(here, open)
        .then((said) => {
          // Shown as well as said (the release review's S2): a rider on "on screen only", or who cannot hear it.
          if (said && open()) {
            notify(said);
            showToast(said);
          }
        })
        .catch(() => {})
        .finally(() => {
          busy = false;
        });
    }, TRIP_CHECK_MS);
    return () => clearInterval(timer);
  }, [tripChecking, notify, showToast]);
  // The share bike's planned docks watched with live counts (lib/dockWatch.ts, Stephen 2026-12-12): the pick-up on the
  // walk to it, the drop-off while riding to it; each told of once. Not once the rider has chosen a dock themselves.
  const shareDocks = trip?.shareDocks ?? null;
  // Not while a train to the pick-up is still to come or being ridden: from its exit on.
  const dockLeg = before?.slice(partIndex).some((p) => p.kind === "transit") ? null : watchedLeg(shareDocks, walking || atDock, ride.arrived);
  const dockLegRef = useRef(dockLeg);
  dockLegRef.current = dockLeg;
  const toldDocks = useRef(new Set<string>());
  const askedAtDock = useRef(false);
  // Each planned dock as the feed last had it (its id, its system), by its key.
  const [dockSeen, setDockSeen] = useState<Record<string, DockInfo>>({});
  const dockWatchRef = useRef({ rideToDock, onNewPickup });
  dockWatchRef.current = { rideToDock, onNewPickup };
  // The pick-up is looked at at once, with a first place for the rider, again near it and at it: the minute's looks
  // alone miss a short walk. At it the phone may send no fix for minutes: the last one stands. The drop-off, on the way in.
  const pickupAt = dockLeg === "pickup" ? shareDocks?.pickup?.at : null;
  const dockHere = () => (tripRef.current.atDock ? (tripRef.current.lastGood?.point ?? null) : restFrom(tripRef.current.lastGood, Date.now()));
  const goodAt = pickupAt ? dockHere() : null;
  const nearPickup = !!dockCard || (dockLeg === "pickup" && walking && !!goodAt && !!pickupAt && haversineM(goodAt, pickupAt) <= NEAR_DOCK_M);
  // Got the bike from START_M on, where the line's turns can start; from further off there would be none to give.
  const canTakeBike = nearPickup && (!!dockCard || (!!goodAt && !!pickupAt && haversineM(goodAt, pickupAt) <= START_M));
  // The dock whose buttons show (RideDockActions.tsx).
  const actionDock = nearPickup ? shareDocks?.pickup : ride.arrived && dockStays ? shareDocks?.dropoff : null;
  const dockActionsShown = !!actionDock;
  // The buttons go by themselves, riding or walking off: a focus one held goes to Where am I?
  useEffect(() => {
    if (dockActionsShown) return;
    const active = document.activeElement;
    if (!active || active === document.body || !active.isConnected) whereRef.current?.focus({ preventScroll: true });
  }, [dockActionsShown, canTakeBike]);
  const nearDropoff = dockLeg === "dropoff" && ride.progressM !== null && !ride.off && model.lengthM - ride.progressM <= DROPOFF_NEAR_M;
  const dockLook = nearDropoff ? 4 : !pickupAt || !goodAt ? 0 : atDock ? 3 : haversineM(goodAt, pickupAt) > NEAR_DOCK_M ? 1 : 2;
  useEffect(() => {
    if (!dockLeg || !shareDocks || shareDocks.uncounted) return;
    const dock = shareDocks[dockLeg];
    if (!dock) return;
    let busy = false;
    const on = () => !ended.current && !pausedRef.current && dockLegRef.current === dockLeg && (dockLeg === "pickup" || !chosenDock.current);
    let missed = false;
    const look = () => {
      // A browser's hidden tab has no fixes and tells nobody: looked at once it is seen again. The phone app rides on hidden.
      missed = document.visibilityState === "hidden" && !ridesHidden();
      if (missed) return;
      // Still climbing out of the station: looked at once there is a fix to plan again from.
      if (busy || !on() || (dockLeg === "pickup" && !dockHere())) return;
      // At the dock, one already told of is asked about once more, its words not said again. Once only: from then on the
      // count falls as the riders take their own bikes.
      const there = tripRef.current.atDock === true;
      if (there && askedAtDock.current) return;
      busy = true;
      const again = there && toldDocks.current.delete(dockKey(dockLeg, dock));
      if (there) askedAtDock.current = true;
      const counted = (n: number) => {
        if (!on()) return;
        setPickupCount(n);
        pickupOut.current = n < partyOf(dialsRef.current) ? pickupOutSaid(dock.name, shareDocks.bike, n) : null;
      };
      // Short for the party too: fewer bikes or slots than riders (lib/dials.ts partyOf).
      void dockRunOut(dockLeg, dock, shareDocks.bike, toldDocks.current, fetchDocks, partyOf(dialsRef.current), dockLeg === "pickup" ? counted : undefined, (found) => setDockSeen((was) => ({ ...was, [dockKey(dockLeg, dock)]: found })))
        .then(async (left) => {
          if (left === null || !on()) return;
          if (dockLeg === "dropoff") {
            await dockWatchRef.current.rideToDock("closest", { dock, said: dropoffFullSaid(dock.name, left) });
            return;
          }
          const said = pickupOutSaid(dock.name, shareDocks.bike, left);
          const here = dockHere();
          const ask = dockWatchRef.current.onNewPickup;
          // A new start found: the new ride says it. Otherwise said and shown here, as the trip check's news is.
          if (here && ask && (await ask(here, dock, shareDocks.bike, on, left))) return;
          if (!on() || again) return;
          notify(said);
          showToast(said);
        })
        .catch(() => {})
        .finally(() => {
          busy = false;
        });
    };
    if (dockLook > 0) look();
    const timer = window.setInterval(look, DOCK_WATCH_MS);
    const onSeen = () => {
      if (missed) look();
    };
    document.addEventListener("visibilitychange", onSeen);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onSeen);
    };
  }, [dockLeg, shareDocks, dockLook, notify, showToast]);
  const destinationName = ride.arrived && !plan.current.loop ? (stopName?.(plan.current.points[plan.current.points.length - 1]) ?? null) : null;
  // At a stop on the way, never "Arrived" alone: the trip goes on from it.
  const arrivedHere = atMidStop && !destinationName ? t("You have reached your stop.") : arrivedShown(destinationName);
  // A trip with stops ends at the next of them: its name (null: none known), for what the times are to.
  const stopAhead = onNextLeg ? (stopName?.(plan.current.points[plan.current.points.length - 1]) ?? null) : undefined;
  // What the line's end is, where the trip goes on from there: the station, the dock, the stop.
  // With the walk on from the drop-off dock counted in, it is the trip's end.
  const lineEnd = (togo === lineTogo ? trip?.endsAt : null) ?? stopAhead ?? null;
  // The distance's metric in brackets a size smaller, so the line stays one line with large text.
  // A re-route's U-turn is now: no distance (it is at the line's start, behind the rider). One further along has its distance.
  // No distance on a U-turn at the start or a turn that seems ridden past: both are behind the rider.
  const distanceWords = cue && progress !== null && !isStartUTurn(cue) && ride.missed === undefined && cue.atM > progress ? formatDistance(cue.atM - progress + (ride.toStartM ?? 0)) : "";
  const metricAt = distanceWords.indexOf(" (");
  const distanceShown = metricAt < 0 ? { us: distanceWords, metric: "" } : { us: distanceWords.slice(0, metricAt), metric: distanceWords.slice(metricAt + 1) };
  // Large: the turn's arrow and words as big as the card has room for (the owner, 2026-10-20: "take up as much
  // screen as possible"), set as --cue-fit on the card. Worked out when the turn, the size or the screen changes, not each
  // fix, with a little room left for the distance's words to grow; the small print stays 16 pt or more (styles.css).
  const cardRef = useRef<HTMLDivElement>(null);
  const fitKey = `${unitsNow}|${textSize}|${cueShown.head}|${cueShown.rest}|${distanceWords.length}|${ride.off}|${ride.arrived}|${cueSheetOn}|${togoWords}`;
  useLayoutEffect(() => {
    const card = cardRef.current;
    if (!card) return;
    if (textSize === "normal") {
      card.style.removeProperty("--cue-fit");
      card.style.removeProperty("--cue-fit-d");
      // The instruction keeps its two-line slot, so the card and the map do not jump between turns (the UI review,
      // 2026-10-28): a long street shrinks to fit it, never under 20 px; longer still, its second line ends in "…".
      const line = card.querySelector<HTMLElement>(".cue-next .cue-text");
      const shown = line?.querySelector<HTMLElement>("[aria-hidden]");
      if (!line || !shown) return;
      const shrink = () => {
        line.style.removeProperty("font-size");
        if (shown.scrollHeight <= shown.clientHeight + 1) return;
        for (let px = Math.floor(parseFloat(getComputedStyle(line).fontSize)) - 1; px >= CUE_TEXT_MIN_PX; px -= 1) {
          line.style.fontSize = `${px}px`;
          // Clamped to two lines (styles.css): it fits once nothing is cut.
          if (shown.scrollHeight <= shown.clientHeight + 1) return;
        }
      };
      shrink();
      let stopped = false;
      void document.fonts?.ready.then(() => {
        if (!stopped) shrink();
      });
      return () => {
        stopped = true;
      };
    }
    // Large text sizes the instruction itself (--cue-fit): normal text's fitted size goes.
    card.querySelector<HTMLElement>(".cue-next .cue-text")?.style.removeProperty("font-size");
    // Two scales: the distance line's (and the arrow's), as big as its one line fits across and at most half the card
    // under the top row, whatever the cue says (the owner, 2026-10-20: "When there are multiple options the arrow and
    // distance shrink, which are the most important parts"); then the instruction's, as big as the card's height allows
    // under it. Where even the smallest words do not fit, To the end gives way (kept for screen readers).
    const set = (name: string, k: number) => card.style.setProperty(name, String(k));
    const inside = (selector: string) => {
      const right = card.getBoundingClientRect().right;
      return [...card.querySelectorAll<HTMLElement>(selector)].every((e) => e.scrollWidth <= e.clientWidth + 1 && e.getBoundingClientRect().right <= right + 1);
    };
    const fitsAll = () => card.scrollHeight <= card.clientHeight + 1 && card.scrollWidth <= card.clientWidth + 1;
    const largest = (ok: (k: number) => boolean) => {
      let lo = 0.5;
      let hi = 4;
      for (let i = 0; i < 9; i += 1) {
        const mid = (lo + hi) / 2;
        if (ok(mid)) lo = mid;
        else hi = mid;
      }
      return Math.floor(lo * 0.94 * 100) / 100;
    };
    const words = () =>
      set(
        "--cue-fit",
        largest((k) => {
          set("--cue-fit", k);
          return inside(".cue-text, .cue-more, .cue-then") && fitsAll();
        }),
      );
    const fit = () => {
      card.classList.remove("cue-crowded");
      set("--cue-fit", 0.5);
      const box = card.getBoundingClientRect();
      const top = [...card.querySelectorAll<HTMLElement>(":scope > .ride-top, :scope > .ride-light-below")].reduce((m, e) => Math.max(m, e.getBoundingClientRect().bottom), box.top);
      const below = box.bottom - top;
      const tall = () => [...card.querySelectorAll<HTMLElement>(".cue-shape, .cue-distance")].every((e) => e.getBoundingClientRect().height <= below / 2);
      const distance = largest((k) => {
        set("--cue-fit-d", k);
        return inside(".cue-distance") && tall();
      });
      set("--cue-fit-d", distance);
      words();
      if (fitsAll()) return;
      card.classList.add("cue-crowded");
      words();
      // Last, rather than cut the street or a button under the turn: a smaller arrow and distance.
      if (fitsAll()) return;
      const smaller = largest((k) => {
        set("--cue-fit-d", k);
        return fitsAll();
      });
      set("--cue-fit-d", Math.min(distance, smaller));
    };
    fit();
    // Fitted again, once a frame at most, when the screen or the top row changes size, when a line comes or goes in the
    // card (off route's re-plan line, a departure's timer, the light times), and once the label face has loaded.
    let frame = 0;
    const again = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(fit);
    };
    let stopped = false;
    void document.fonts?.ready.then(() => {
      if (!stopped) again();
    });
    const mutations = typeof MutationObserver === "undefined" ? null : new MutationObserver(again);
    mutations?.observe(card, { childList: true, subtree: true });
    const section = sectionRef.current;
    const top = card.querySelector(".ride-top");
    const sizes = new Map<Element, string>();
    const resized = typeof ResizeObserver === "undefined" ? null : new ResizeObserver((entries) => {
      let changed = false;
      for (const entry of entries) {
        const size = `${Math.round(entry.contentRect.width)}x${Math.round(entry.contentRect.height)}`;
        if (sizes.has(entry.target) && sizes.get(entry.target) !== size) changed = true;
        sizes.set(entry.target, size);
      }
      if (changed) again();
    });
    if (section) resized?.observe(section);
    if (top) resized?.observe(top);
    return () => {
      stopped = true;
      cancelAnimationFrame(frame);
      mutations?.disconnect();
      resized?.disconnect();
    };
  }, [fitKey]); // eslint-disable-line react-hooks/exhaustive-deps
  // The light times for the corner, worked out once a minute and every tenth of a mile or so.
  const minute = Math.floor(Date.now() / 60_000);
  const lightStep = progress === null ? null : Math.round(progress / 160);
  const togoS = lineTogo?.end.seconds ?? null;
  // End ride's name: End walk on foot, End run on a Run (2026-11-02).
  const endName = trip?.onFoot ? (plannedRoute.preset === "run" ? END_RUN_NAME : END_WALK_NAME) : END_RIDE_NAME;
  const light = useMemo(
    () => (lightStep === null || ride.arrived ? null : rideLightCorner(model, lightStep * 160, togoS, minute * 60_000)),
    [model, lightStep, togoS === null ? null : Math.round(togoS / 60), ride.arrived, minute], // eslint-disable-line react-hooks/exhaustive-deps
  );
  // Weather along the line still to ride (lib/weather.ts, Stephen 2026-10-24): checked at the start and every 5
  // minutes; a new NWS alert, or rain coming (first forecast, within 15 minutes, or turning heavy), said through the
  // rider's outputs and shown in the bottom panel until dismissed. Nothing asks and nothing waits.
  // Checked from the rider's place on the line, the last one known while off it; the first check waits for one.
  const weatherProgress = useRef(progress);
  if (progress !== null) weatherProgress.current = progress;
  const weatherReady = progress !== null || weatherProgress.current !== null;
  const weather = useWeather(
    ride.arrived || !weatherReady ? null : `ride:${model.lengthM}:${model.coordinates.length}`,
    () => {
      const from = weatherProgress.current;
      return from === null || !model.paceMs ? null : weatherPoints(model.coordinates, from, model.paceMs);
    },
    RIDE_WEATHER_MS,
    // The app speaks a warning with the screen locked, so it checks hidden too; a browser's hidden tab waits (the
    // owner, 2026-11-01: battery audit).
    ridesHidden(),
  );
  // The ride weather sheet, from More's Weather bubble only (Stephen 2026-12-03: "Don't have it as a popup in ride,
  // people can tell it's hot"): the rest of the ride from the rider's place, asked as it opens.
  const [weatherSheetOpen, setWeatherSheetOpen] = useState(false);
  const [weatherSheetFrom, setWeatherSheetFrom] = useState(0);
  const weatherSheetPoints = useMemo(() => (weatherSheetOpen && model.paceMs ? linePoints(model.coordinates, model.paceMs, weatherSheetFrom) : []), [weatherSheetOpen, weatherSheetFrom, model.coordinates, model.paceMs]);
  const weatherSheetShore = useMemo(() => (weatherSheetOpen ? shorePoints(model.coordinates, weatherSheetFrom) : []), [weatherSheetOpen, weatherSheetFrom, model.coordinates]);
  const weatherSheetHours = useRideHours(
    // The line in the key too: after a reroute the answer's cells are for the new points.
    weatherSheetOpen ? `ride-sheet:${model.coordinates.length}:${model.coordinates[0]?.join(",")}:${model.coordinates[model.coordinates.length - 1]?.join(",")}:${Math.round(weatherSheetFrom)}` : null, () => weatherSheetPoints, () => weatherSheetShore);
  const closeWeatherSheet = useCallback(() => setWeatherSheetOpen(false), []);
  // A group alert (groupAlert): to the outputs as an urgent weather warning goes, but said after the sentence being said
  // (a jog's next turn's way), so no cue is cut off, and none waiting in the throttle is dropped; the polite region
  // with neither chosen.
  const groupAlertSeen = useRef(groupAlert?.n ?? 0);
  useEffect(() => {
    if (!groupAlert || groupAlert.n <= groupAlertSeen.current) return;
    groupAlertSeen.current = groupAlert.n;
    deliver({ text: groupAlert.text, urgent: true, after: true });
    if (prefsRef.current.output === "neither") setPolite((p) => ({ text: groupAlert.text, count: p.count + 1 }));
  }, [groupAlert, deliver]);
  const weatherSaid = useRef(nothingSaid());
  const [weatherDismissed, setWeatherDismissed] = useState(NOTHING_DISMISSED);
  useEffect(() => {
    if (!weather || sim) return;
    // New alerts, a thunderstorm or gale coming (Stephen 2026-12-04: "For thunder, there's a need for immediate
    // action", "Gales too"), and rain coming.
    for (const { text, urgent } of weatherNews(weather, weatherSaid.current, Date.now())) {
      if (urgent) deliver({ text, urgent: true });
      else announcer.current?.note(text);
      if (prefsRef.current.output === "neither") setPolite((p) => ({ text, count: p.count + 1 }));
    }
  }, [weather, deliver, sim]);
  // Shown until dismissed; again only for an alert not dismissed or rain at a new stage.
  // Not in a simulated ride, whose map it would cover all the way; More's Weather has it.
  const weatherShown = sim ? null : weatherToShow(weather, weatherDismissed);
  // Sudden closures ahead (lib/closureWatch.ts; Stephen 2026-11-12, "treated like tornadoes"): each minute the ride asks
  // whether the closures in force changed, and checks the line still to ride only when they did. One within 10 miles
  // along the route is said urgently and asked about (SuddenClosureDialog); one further is said quietly, and asked about
  // once it is within 10 miles. A bicycle's ride only: on foot, the planner does not route round most closures.
  const watchState = useRef(newWatchState(knownClosures && [...knownClosures, ...(dials.closureBypass ?? [])]));
  // A closure asked about and not answered: said once more just before it.
  const remindOf = useRef<string | null>(null);
  const [watched, setWatched] = useState<Watched[] | null>(null);
  const [suddenAsk, setSuddenAsk] = useState<SuddenAsk | null>(null);
  const watchOn = !ride.arrived && !trip?.onFoot;
  useEffect(() => {
    if (!watchOn) return;
    let live = true;
    let stamp: string | null = null;
    let busy = false;
    setWatched(null);
    const run = async () => {
      // The app speaks with the screen locked, so it checks hidden too; a browser's hidden tab waits, as the weather does.
      if (busy || (document.visibilityState === "hidden" && !ridesHidden())) return;
      busy = true;
      try {
        const now = await closuresStamp(window.location.origin);
        if (!live || now === null || now === stamp) return;
        const current = modelRef.current;
        const at = rideRef.current.progressM ?? weatherProgress.current ?? 0;
        const from = lineFromIndex(current.along, at);
        const found = await checkClosures(window.location.origin, current.coordinates.slice(from), fetch, { nowOnly: true });
        if (!live || !found || modelRef.current !== current) return;
        stamp = now;
        setWatched(watchedOf(found.closures, current.along[from] ?? 0, (atM) => wayRidden(stretchAt(current, atM))));
      } finally {
        busy = false;
      }
    };
    void run();
    const timer = window.setInterval(() => void run(), WATCH_MS);
    // Back in front: asked at once, not up to a minute later.
    const shown = () => {
      if (document.visibilityState === "visible") void run();
    };
    document.addEventListener("visibilitychange", shown);
    return () => {
      live = false;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", shown);
    };
  }, [watchOn, model]);
  const watchAt = progress === null ? null : Math.floor(progress / 100);
  useEffect(() => {
    if (watched === null || watchAt === null || suddenAsk) return;
    const at = rideRef.current.progressM ?? watchAt * 100;
    for (const step of watchStep(watchState.current, watched, at)) {
      const said = closedAheadSaid(spokenDistance(step.aheadM), step.closure.name);
      if (step.kind === "note") {
        announcer.current?.note(said);
        showToast(closedAheadSaid(formatDistance(step.aheadM), step.closure.name));
        if (prefsRef.current.output === "neither") setPolite((p) => ({ text: said, count: p.count + 1 }));
      } else {
        // The voice only: a screen reader hears the dialog itself as the focus moves into it, named by the closure
        // (the v0.26.0 accessibility review: an alert as well said it twice).
        if (speaksAloud(prefsRef.current.output, pageOutOfSight())) rideVoice.speak(said, true);
        // Only a good fix now: an old one could already be RESTART_AUTO_M away, closing it unheard (none: the next good one).
        const fix = rideRef.current.fix;
        const at = fix && fix.accuracyM <= POOR_FIX_M ? fix.point : null;
        setSuddenAsk({ ...step.closure, distance: formatDistance(step.aheadM), at });
      }
    }
  }, [watched, watchAt, suddenAsk, showToast]);
  useEffect(() => {
    const closure = watched?.find((c) => c.id === remindOf.current);
    if (!closure || progress === null || closure.atM - progress > REMIND_M) return;
    remindOf.current = null;
    if (progress >= closure.atM) return;
    const said = closedAheadSaid(spokenDistance(closure.atM - progress), closure.name);
    announcer.current?.note(said);
    showToast(closedAheadSaid(formatDistance(closure.atM - progress), closure.name));
    if (prefsRef.current.output === "neither") setPolite((p) => ({ text: said, count: p.count + 1 }));
  }, [watched, progress, suddenAsk, showToast]);
  // The lock screen's live turn card in the phone app (lib/turnCard.ts): its words change as the distance counts down
  // (and with the units); the notice skips an update that changes nothing. Off route, or asked about a closure just
  // ahead, it says so in place of a turn that no longer counts down. Arrived, it goes (a walk after the line has its own
  // cues), but for a train or bus to wait for or ride (below); End ride clears it with the watch.
  const estNow = ride.estM;
  const offNote = ride.off ? OFF_ROUTE_KEPT_SAID : null;
  const askNote = suddenAsk ? closedAheadSaid(suddenAsk.distance, suddenAsk.name) : null;
  // On transit (lib/transitCard.ts transitTurnCard): waiting, the boarding card's "Next train" row (onNext) or a later
  // boarding's planned departure, on the walk to it too; on board, the time and stops to the stop to get off. Kept
  // current by the minute while shown.
  const [boardingShown, setBoardingShown] = useState<BoardingNext | null>(null);
  const transitShown = following && (onwardPart?.kind === "transit" || !!boardingLeg);
  const [cardClock, setCardClock] = useState(() => Date.now());
  useEffect(() => {
    if (!transitShown) return;
    setCardClock(Date.now());
    const timer = window.setInterval(() => setCardClock(Date.now()), 15_000);
    return () => window.clearInterval(timer);
  }, [transitShown]);
  // A turn that seems ridden past stays on it, as on the ride's own card, not the turn after.
  const missedAt = ride.missed === undefined ? null : (model.cues.find((c) => c.index === ride.missed)?.atM ?? 0) - 2;
  const getOffLine = getOff?.join(" ") ?? null;
  const offPart = getOffNow ? followed[missedHere?.index ?? partIndex - 1] : null;
  const getOffArrow = !getOffNow || (offPart?.kind === "transit" && offPart.leg.bus) ? ("bus" as const) : ("train" as const);
  const cardNow = useMemo(() => {
    if (getOffLine) return { ...noteCard(getOffLine), arrow: getOffArrow };
    if (arrived || onwardPart) return transitTurnCard(followed, onward, boardingLeg ? { leg: boardingLeg, next: boardingShown } : null, cardClock, before ? model.lengthM : (trip?.rest?.metres ?? null));
    const note = offNote ?? askNote;
    // Just off the train, not placed on the ride's line yet: the station still (lib/transitCard.ts stationCard).
    if (!note && progress === null && fromStation?.name) return stationCard(fromStation.name, { kind: "ride", metres: model.lengthM });
    // Weak GPS: the card counts down from where the ride is reckoned to be (estimateStep), as the voice does.
    return note ? noteCard(note) : turnCard(model, missedAt ?? (progress !== null && ride.toStartM !== undefined ? progress - ride.toStartM : cardAtM(model, progress, estNow)));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- unitsNow: the card's distance follows the units
  }, [model, progress, estNow, missedAt, ride.toStartM, arrived, unitsNow, offNote, askNote, followed, onwardPart, onward, boardingLeg, boardingShown, cardClock, trip, before, fromStation, getOffLine, getOffArrow]);
  useEffect(() => {
    showTurnCard(cardNow);
  }, [cardNow]);
  // The app's corner window (RidePip.tsx): the same card alone; arrived, the finish flag and the arrival's words.
  const inCorner = useCornerWindow();
  // Left unanswered while the rider rides on, it closes as Keep going (as Start first does, RESTART_AUTO_M): past the
  // closure, or that far from where it was asked (the v0.26.0 accessibility review).
  const fixNow = ride.goodFix ?? ride.fix;
  useEffect(() => {
    if (!suddenAsk) return;
    if (!suddenAsk.at && fixNow && fixNow.accuracyM <= POOR_FIX_M) {
      setSuddenAsk({ ...suddenAsk, at: fixNow.point });
      return;
    }
    const passed = progress !== null && progress >= suddenAsk.toM;
    const rode = !!(fixNow && suddenAsk.at && fixNow.accuracyM <= POOR_FIX_M && haversineM(fixNow.point, suddenAsk.at) >= RESTART_AUTO_M);
    if (rode && !passed) remindOf.current = suddenAsk.id;
    if (passed || rode) setSuddenAsk(null);
  }, [suddenAsk, progress, fixNow]);
  const suddenReroute = () => {
    const ask = suddenAsk;
    setSuddenAsk(null);
    const fix = rideRef.current.goodFix ?? rideRef.current.fix;
    if (!fix) {
      sayDetour(NO_FIX_YET);
      return;
    }
    // The route planned before the closure is not put back at the start (startReached).
    beforeStart.current = null;
    setKeepPlanned(false);
    sayDetour(ROAD_CLOSED_FINDING);
    // With no signal: the phone's own way back keeps off it, and the way round is asked again as the signal returns.
    if (ask) {
      const line = modelRef.current;
      const { atM, toM } = ask;
      suddenClosed.current = [...suddenClosed.current, [pointAt(line, atM), ...line.coordinates.filter((_, i) => line.along[i] > atM && line.along[i] < toM), pointAt(line, toM)]];
      roundDue.current = { model: line, untilM: toM };
    }
    if (gate.busy) {
      // The re-plan under way was asked before the closure was known: voided, and the ride planned again once it settles.
      suddenPending.current = true;
      replanTicket.current += 1;
      return;
    }
    gate.online();
    void replan(fix.point, undefined, true);
  };
  // "Ride mode" is for screen readers only and the buttons fill the row (the owner, 2026-10-20: "People know it's
  // ride mode anyway"). Near dawn or dusk the light times take the corner while they fit beside the buttons on one
  // line, measured, as a phone's own text size can be larger than the page knows; else they go just under the row.
  const topRef = useRef<HTMLDivElement>(null);
  const mtbDoneShown = !walking && !ride.arrived && !mtbDonePressed && !trip && !fixedRef.current && mtbTrailAhead(route, ride.off ? null : ride.progressM);
  const [cornerFits, setCornerFits] = useState(true);
  // The buttons share one line, their words on two lines inside each where need be (the owner, 2026-10-31:
  // "end ride and go around should share a line"), and smaller where a single word is wider than the room it would
  // have; one goes under the other only where even half size does not fit, so no word is ever cut.
  const [stacked, setStacked] = useState(false);
  // Each button's words on one line, made up to a fifth smaller to fit (measured below).
  const [oneLine, setOneLine] = useState(false);
  const lightKey = light ? light.shown.join("|") : "";
  useLayoutEffect(() => {
    const top = topRef.current;
    const heading = headingRef.current;
    const actions = top?.querySelector<HTMLElement>(".ride-top-actions");
    if (!top || !heading || !actions) return;
    const check = () => {
      // Measured as laid out untight (the buttons not stretched), put back before anything is drawn.
      const tight = top.classList.contains("ride-corner-tight");
      const stack = top.classList.contains("ride-top-stack");
      if (tight) top.classList.remove("ride-corner-tight");
      if (stack) top.classList.remove("ride-top-stack");
      const line = top.classList.contains("ride-top-oneline");
      if (line) top.classList.remove("ride-top-oneline");
      top.style.removeProperty("--ride-top-fit");
      const row = getComputedStyle(top);
      const room = top.clientWidth - parseFloat(row.paddingLeft) - parseFloat(row.paddingRight);
      const buttons = [...actions.children] as HTMLElement[];
      const between = parseFloat(getComputedStyle(actions).columnGap) || 0;
      const need =
        heading.scrollWidth + (parseFloat(row.columnGap) || 0) + buttons.reduce((sum, b) => sum + b.offsetWidth, 0) + between * Math.max(0, buttons.length - 1);
      // Then tight, on one line: wider than the row only where a word does not fit in its button. There the words are
      // made smaller, a step at a time, until they fit (the owner, 2026-10-31: "Reduce the font size in that case.
      // Unlike the turns, people would read what that says and know what it means beforehand"); they go one above
      // the other only where even the smallest does not fit.
      top.classList.add("ride-corner-tight");
      // First each button's words on one line, a little smaller where need be (Stephen 2026-11-30: the top panel ran
      // over so many lines he could not see the map): at most a fifth smaller, else on two lines at full size as before.
      const over = () => actions.scrollWidth > actions.clientWidth + 1;
      // Smaller a step at a time, down to `least`, while the buttons are wider than the row.
      const shrink = (least: number) => {
        for (let fit = 1; over() && fit > least + 0.001; ) {
          fit = Math.max(least, Math.round((fit - TOP_FIT_STEP) * 100) / 100);
          top.style.setProperty("--ride-top-fit", String(fit));
        }
      };
      top.classList.add("ride-top-oneline");
      shrink(TOP_ONE_LINE_MIN);
      const oneLineFits = !over();
      if (!oneLineFits) {
        top.classList.remove("ride-top-oneline");
        top.style.removeProperty("--ride-top-fit");
        shrink(TOP_FIT_MIN);
      }
      const overflows = over();
      // Stacked, each has the whole row: its words at full size again.
      if (overflows) top.style.removeProperty("--ride-top-fit");
      if (!tight) top.classList.remove("ride-corner-tight");
      if (stack) top.classList.add("ride-top-stack");
      if (line) top.classList.add("ride-top-oneline");
      else top.classList.remove("ride-top-oneline");
      setCornerFits(need <= room);
      setStacked(overflows);
      setOneLine(oneLineFits);
    };
    check();
    if (typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(check);
    watch.observe(top);
    for (const button of actions.children) watch.observe(button);
    return () => watch.disconnect();
  }, [lightKey, ride.arrived, walking, textSize, mtbDoneShown]);
  // The riders and Alert chips sit just under the card, never over the turn's arrow and distance (as in Roam; the card's
  // height changes with the turn, the text size and the lines in it).
  useEffect(() => {
    const card = cardRef.current;
    const app = card?.closest<HTMLElement>(".app");
    if (!card || !app || typeof ResizeObserver === "undefined") return;
    const place = () => app.style.setProperty("--ride-card-bottom", `${Math.round(card.getBoundingClientRect().bottom - app.getBoundingClientRect().top)}px`);
    const watch = new ResizeObserver(place);
    watch.observe(card);
    place();
    return () => {
      watch.disconnect();
      app.style.removeProperty("--ride-card-bottom");
    };
  }, []);
  const back = ride.off ? wayBack(model, ride) : null;
  const shape = arrowFor(cue);
  const show311 = !sim && ride311Shown({ off: ride.off, progressM: progress });
  const place311 = show311 && progress !== null ? reportPlace(model, progress, trailMiles) : null;
  // Where a snow or ice report is for. Shown once there is one.
  // On the route, the place on it (as 311 logs), so a poor fix never files it on the next street; off it, a good fix only.
  winterAt.current = place311?.point ?? ride.goodFix?.point ?? null;
  const winterShown = winter && winterAt.current !== null;
  // A re-plan's outcome back on the route ("New route found.") shows by the side buttons for a few seconds; off
  // the route it stays in the bottom panel with Re-plan from here. Said either way (replan's tell).
  const offNow = ride.off;
  // After the "Marked … done." note, still showing, the outcome follows it on the same note, its Undo kept.
  useEffect(() => {
    if (!replanNote || offNow) return;
    showToast(doneMark && toast.text.startsWith(doneMark.said) ? `${doneMark.said} ${replanNote}` : replanNote);
    setReplanNote("");
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the note shown as the outcome comes, not again as it changes
  }, [replanNote, offNow, showToast]);
  const notesShown = !!((gps && ride.fix) || paused || wakeNote || (ride.off && replanNote) || corridorText || weatherShown);
  // The graph of the road ahead, at the top of the bottom panel while on the route and riding it.
  const aheadWanted = aheadDrawn.length > 0 && !ride.off && !ride.arrived;
  // Room for at least one graph beside the side buttons (aheadMaxPx below): without it none is drawn and the panel
  // stays as it was, the bubbles still pressed for a larger screen, and the rider is told (the review of #928).
  const [aheadFits, setAheadFits] = useState(true);
  const aheadAt = aheadWanted && aheadFits ? ride.progressM : null;
  // The other riders along the road ahead, whenever the graphs are on (v0.22.0): the sentence kept for a screen
  // reader when no graph fits names them too, not only a drawn graph.
  const ridersAt = aheadWanted ? ride.progressM : null;
  const ridersAlong = useMemo(
    () =>
      ridersAt === null
        ? []
        : riderDots.flatMap((dot) => {
            const on = snap(model, dot, ridersAt - RIDERS_REACH_M, ridersAt + RIDERS_REACH_M, 15, ridersAt);
            return on && on.offM <= RIDER_OFF_ROUTE_M ? [on.alongM] : [];
          }),
    // Snapped again as the dots move, the route changes, or you move on 200 m (so a loop's other pass is not taken); not each fix.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [riderDots, model, ridersAt === null ? null : Math.round(ridersAt / 200)],
  );
  const aheadShown = aheadAt !== null;
  const restOffered = restShown || lastLeg || restFailed;
  const sheetShown = notesShown || restOffered || aheadShown || !!sim;
  // The map's scales and credits sit at the bottom of the screen in a ride (the owner, 2026-10-17: "on the bottom
  // of the page in a ride"), just above the bottom panel while it shows (styles.css --ride-sheet-h).
  const sheetRef = useRef<HTMLDivElement>(null);
  const sheetHeight = useRef(onSheetHeight);
  sheetHeight.current = onSheetHeight;
  useLayoutEffect(() => {
    const root = document.documentElement;
    const sheet = sheetRef.current;
    const set = () => {
      const px = sheet ? Math.round(sheet.getBoundingClientRect().height) : 0;
      root.style.setProperty("--ride-sheet-h", `${px}px`);
      sheetHeight.current?.(px);
    };
    set();
    if (!sheet || typeof ResizeObserver === "undefined") return () => root.style.removeProperty("--ride-sheet-h");
    const observer = new ResizeObserver(set);
    observer.observe(sheet);
    return () => {
      observer.disconnect();
      root.style.removeProperty("--ride-sheet-h");
    };
  }, [sheetShown]);
  // The most height the graphs may take, so the side buttons, as 44 px pills at least, keep their room between the cue
  // card and the bottom panel (the v0.19.0 release review: with two graphs on at 360x640 the buttons rose over the
  // card's arrival time). The map's band and the graphs together are the room; the buttons' least height comes off it.
  const middleRef = useRef<HTMLDivElement>(null);
  const [aheadMaxPx, setAheadMaxPx] = useState<number | null>(null);
  const sheetChrome = useRef(SHEET_CHROME_PX);
  const measureAhead = useRef<(() => void) | null>(null);
  useLayoutEffect(() => {
    const middle = middleRef.current;
    const rail = railRef.current;
    const sheet = sheetRef.current;
    if (!aheadWanted || !middle || !rail || typeof ResizeObserver === "undefined") {
      setAheadMaxPx(null);
      setAheadFits(true);
      return;
    }
    const measure = () => {
      const figure = sheet?.querySelector<HTMLElement>(".ride-ahead") ?? null;
      // Drawn: a figure with its picture (one with its sentence alone takes no room).
      const shown = !!figure && !!figure.querySelector("svg");
      const buttons = [...rail.children].filter((child) => (child as HTMLElement).offsetHeight > 2).length;
      const clear = parseFloat(rail.style.paddingTop) || 0;
      if (sheet) {
        const box = getComputedStyle(sheet);
        sheetChrome.current = Math.round(parseFloat(box.paddingTop) + parseFloat(box.paddingBottom) + parseFloat(box.borderTopWidth)) || SHEET_CHROME_PX;
      }
      // The map's band and the panel together, less the panel's padding and edge, the graph's margin and the buttons'
      // least room: the same whether the panel and the graph show or not, so the answer does not flip as they come
      // and go (the review of #928). The few px a graph may be drawn over it (AheadGraph GRACE_PX) come off too, never
      // off the buttons' 44 px.
      const sheetH = sheet ? sheet.offsetHeight : 0;
      const room = Math.floor(middle.clientHeight + sheetH - sheetChrome.current - AHEAD_MARGIN_PX - railLeastPx(buttons + railMoved) - RAIL_INSET_PX - clear - AHEAD_HYSTERESIS_PX);
      // Whether a graph can show on this screen is told from that room alone; a note in the panel (a weak GPS fix,
      // the weather) only takes its height from the graphs while it shows, quietly.
      const graph = shown ? figure.getBoundingClientRect().height + AHEAD_MARGIN_PX : 0;
      const notes = sheet ? Math.max(0, sheetH - sheetChrome.current - graph) : 0;
      const wide = shown ? figure.clientWidth : Math.min(AHEAD_MAX_W, middle.clientWidth - SHEET_SIDES_PX);
      // A few px each way before the answer changes, so a card a line taller for one fix does not flip it.
      const least = aheadLeastPx(wide, textSize === "large", aheadDrawn.includes("stress"));
      setAheadFits((was) => (was ? room >= least - AHEAD_HYSTERESIS_PX : room >= least + AHEAD_HYSTERESIS_PX));
      // Never below 0, and no floor: the buttons' 44 px come first. Up to 2 px more is the same: the graph's own
      // rounding does not start another round.
      const px = Math.max(0, room - notes);
      setAheadMaxPx((was) => (was !== null && px >= was && px - was <= 2 ? was : px));
    };
    measure();
    measureAhead.current = measure;
    const watch = new ResizeObserver(measure);
    watch.observe(middle);
    if (sheet) watch.observe(sheet);
    const buttons = new MutationObserver(measure);
    buttons.observe(rail, { childList: true, attributes: true, attributeFilter: ["style"] });
    return () => {
      measureAhead.current = null;
      watch.disconnect();
      buttons.disconnect();
    };
  }, [aheadWanted, sheetShown, textSize, aheadDrawn, railMoved]);
  // Measured again before it is painted when a note comes into the panel or goes (a weak GPS fix under trees), or the
  // rest button or the panel itself: the graphs' room changes at once, not a frame later from the ResizeObserver,
  // which drew them in three steps (the review of #928). Keyed on each note itself (a second note, or one swapped for
  // another, counts too) and 311 coming or going, not at every fix (v0.22.0); a note's text growing a line is left to
  // the ResizeObserver.
  useLayoutEffect(() => {
    measureAhead.current?.();
  }, [gps, !!ride.fix, paused, wakeNote, ride.off && replanNote, corridorText, weatherShown, restOffered, sheetShown, show311]); // eslint-disable-line react-hooks/exhaustive-deps
  // No room for a graph, or for some of them: said once a ride for each set of graphs (lib/aheadGraph.ts
  // aheadNoRoom), never again at each fix (the review of #928).
  const noRoomSaid = useRef(new Set<string>());
  const sayNoRoom = (views: readonly AheadView[]) => {
    const key = views.join(",");
    if (!key || noRoomSaid.current.has(key)) return;
    noRoomSaid.current.add(key);
    answer(aheadNoRoom(views));
  };
  useEffect(() => {
    if (aheadWanted && !aheadFits) sayNoRoom(aheadDrawn);
  }, [aheadWanted, aheadFits, aheadDrawn]); // eslint-disable-line react-hooks/exhaustive-deps

  // Off route, back on, or out of DC: the off-route buttons or the 311 block go, and a focus that was in
  // the one that went goes to Where am I?, so W and C keep working (review a11y-3; lib/rideFocus.ts). A
  // removed element fires no focusout, so the last focusin says where the focus was. The 311 menu closes
  // with its block.
  const block311 = useRef<HTMLDivElement>(null);
  const blockOff = useRef<HTMLDivElement>(null);
  const focusWasIn = useRef<RideBlock | null>(null);
  useEffect(() => {
    const onFocusIn = (event: globalThis.FocusEvent) => {
      focusWasIn.current = blockOf(event.target, { "311": block311.current, off: blockOff.current });
    };
    document.addEventListener("focusin", onFocusIn);
    return () => document.removeEventListener("focusin", onFocusIn);
  }, []);
  // End MTB goes as it is pressed, and once the last trail is behind: a focus it held goes to Where am I?
  // (release review, 2026-11-09: it fell to the page), as the dock button's does at the end.
  useEffect(() => {
    if (mtbDoneShown) return;
    const active = document.activeElement;
    if (!active || active === document.body || !active.isConnected) whereRef.current?.focus({ preventScroll: true });
  }, [mtbDoneShown]);
  const shownBefore = useRef({ off: ride.off, show311 });
  useEffect(() => {
    const before = shownBefore.current;
    const now = { off: ride.off, show311 };
    shownBefore.current = now;
    if (before.off === now.off && before.show311 === now.show311) return;
    if (!show311) setMenu311(false);
    const active = document.activeElement;
    const focusLost = !active || active === document.body || !active.isConnected;
    if (rescueRideFocus({ focusWasIn: focusWasIn.current, before, now, focusLost })) {
      focusWasIn.current = null;
      whereRef.current?.focus({ preventScroll: true });
    }
  }, [ride.off, show311]);

  // Share live: in the rail while on, else in More, where a press closes More as its other press-once bubbles do.
  // Moving it remounts it: a focus it held goes to More, not the page.
  useEffect(() => {
    if (document.activeElement === document.body || document.activeElement === null) settingsButton.current?.focus();
  }, [liveInRail]);
  const broadcastName = `${broadcasting ? t("{name}: on. Share the link again", { name: RIDE_BROADCAST_NAME }) : passingOn ? t("{name}: pass on the link to this ride", { name: RIDE_BROADCAST_NAME }) : t("{name}: share a link others follow you with", { name: RIDE_BROADCAST_NAME })}${riders === null ? "" : `. ${countText(riders)}`}`;
  const broadcastButton = (
    <button
      type="button"
      className={`ride-round broadcast-hold${sharingLive ? " ride-round-on" : ""}`}
      onClick={liveInRail ? () => void broadcast() : () => fromMore(() => void broadcast())}
      {...broadcastHold}
      aria-describedby={onBroadcastHold ? broadcastHoldId : undefined}
      aria-label={broadcastName}
      title={RIDE_BROADCAST_NAME}
    >
      <Icon name="broadcast" size={riders === null ? 24 : 20} />
      {riders !== null && (
        <span className="ride-round-count" aria-hidden="true">
          <Icon name="user" size={12} />
          {riders}
        </span>
      )}
      <span className="ride-word" aria-hidden="true">{railWord("Share live")}</span>
    </button>
  );
  return (
    <section ref={sectionRef} className={`ride${textSize === "large" ? " ride-large" : ""}`} aria-labelledby="ride-heading">
      {inCorner ? <RidePip card={cardNow ?? (arrived ? { ...noteCard(midStop ? t("You have reached your stop.") : t(ARRIVED_SAID)), arrow: "end" } : null)} /> : null}
      <LiveRegion said={polite} urgent={false} />
      <LiveRegion said={assertive} urgent />
      <div ref={cardRef} className="cue-card">
        {/* End ride (v0.7.0, "Go riding fixes" item 6): always in view, at the top of the card, which stays at
            every size and in Large text; one slide ends the ride (a tap once arrived), and the page shows the ride's summary
            with Done and Undo (RideSummaryCard). The ride's settings open just under the row, from the side buttons' More. */}
        <div ref={topRef} className={`${light && cornerFits ? "ride-top" : "ride-top ride-corner-tight"}${stacked ? " ride-top-stack" : ""}${oneLine ? " ride-top-oneline" : ""}`}>
          {/* The heading, "Ride mode", for screen readers; near dawn or dusk the light times shown in the corner
              (the owner, 2026-10-19) where they fit beside the buttons, else just under the row. */}
          <h2 id="ride-heading" ref={headingRef} tabIndex={-1} className={light ? "ride-heading ride-light" : "ride-heading"}>
            {light ? (
              <>
                <span className="visually-hidden">{sim ? t("Simulated ride") : t("Ride mode")}</span>
                <span className="ride-light-lines" aria-hidden="true">
                  {light.shown.map((line) => (
                    <span key={line}>{line}</span>
                  ))}
                </span>
              </>
            ) : (
              // The focus starts here, so a simulated ride is said to be one as it opens.
              sim ? t("Simulated ride") : t("Ride mode")
            )}
          </h2>
          {light && <p className="visually-hidden">{light.said}</p>}
          <div className="ride-top-actions">
            {/* End ride first, then Road closed (the owner, 2026-10-19: "switch end ride and road closed"). Until the
                rider has arrived, End ride is slid, not tapped. */}
            {/* Once arrived, a filled Done (the UI review, 2026-10-28): the ride is over, so it reads as the next step,
                not a warning; its name says it ends the ride. */}
            {/* At a stop with a leg to come, "Start the next leg" is the next step: ending stays a slide. */}
            {allDone ? (
              <button type="button" className="primary ride-end ride-done" onClick={end}>
                <Icon name="check" size={22} />
                {RIDE_DONE_TEXT}
                <span className="visually-hidden">: {endName}</span>
              </button>
            ) : (
              <SlideToEnd onEnd={end} onTap={slideHint} name={endName} />
            )}
            {/* Road closed (v0.8.2; in the top row since v0.9.0, the owner, 2026-10-18: "a button you'd want to hit
                on the fly"): one press while riding, no menu. */}
            {!walking && !ride.arrived && (
              <button type="button" className="secondary ride-road-closed" onClick={roadClosed} aria-label={ROAD_CLOSED_NAME} title={ROAD_CLOSED_NAME}>
                <Icon name="barrier" size={22} />
                {/* Always its words, at every size (the owner, 2026-10-20: "make everything have the big button"). */}
                <span className="ride-top-label">{ROAD_CLOSED_TEXT}</span>
              </button>
            )}
            {/* End MTB (lib/mtbDone.ts), while a mountain-bike trail is ahead and until pressed (Stephen, 2026-12-25:
                "on the side, of the top part"). */}
            {mtbDoneShown && (
              <button type="button" className="secondary ride-mtb-done" onClick={mtbDonePress} aria-label={MTB_DONE_NAME} title={MTB_DONE_NAME}>
                {MTB_DONE_TEXT}
              </button>
            )}
          </div>
        </div>
        {/* Off the route, Reroute and Keep going just under End ride and Go round, as big as they are (the owner,
            2026-10-28: "move the reroute and keep going buttons to the top and make them look like the rest"). */}
        {(ride.off || ride.unsure || quietAway) && (
          <div className="ride-off-actions" ref={blockOff}>
            <button type="button" className="secondary ride-off-button" onClick={replanNow} aria-disabled={replanning}>
              <Icon name="routes" size={22} />
              {t("Reroute")}
              <span className="visually-hidden">{t(": plan again from here")}</span>
            </button>
            {/* A fixed route is always kept: no Keep going to press. Unsure on rough fixes, nothing is left to keep. */}
            {!fixedRef.current && ride.off && (
              <button type="button" className="secondary ride-off-button" onClick={keep} aria-pressed={keepPlanned}>
                <Icon name="play" size={22} />
                {t("Keep going")}
                <span className="visually-hidden">{t(": keep the planned route")}</span>
              </button>
            )}
          </div>
        )}
        {/* Where the corner has no room, the light times just under the top row, so they stay in view. */}
        {light && !cornerFits && (
          <p className="ride-light-below" aria-hidden="true">
            {/* Each event whole on its line: a long language breaks between them, never inside "6:37 AM (52 min)". */}
            {light.shown.map((line, i) => (
              <Fragment key={line}>
                {i > 0 && " "}
                <span className="ride-light-event">
                  {line}
                  {i < light.shown.length - 1 && " ·"}
                </span>
              </Fragment>
            ))}
          </p>
        )}
        {getOff && !docking && (
          <p className="cue-text ride-get-off">
            {getOff.map((line) => (
              <span key={line}>{line} </span>
            ))}
          </p>
        )}
        {planFailed && !docking && <p className="cue-then ride-plan-failed">{planFailed}</p>}
        {docking ? (
          <RebalanceDockCard ask={docking} onChoose={(choice) => void chooseDock(choice)} onPlanned={() => docking.planned && void chooseDock(docking.planned, true)} onRetry={() => void askDocks(docking.at)} />
        ) : ride.arrived || (before && onwardPart) ? (
          <>
            {/* "Arrived: Union Station" (the UI review, 2026-10-28); Done, in the top row, opens the summary. */}
            {/* After the line (2026-11-02): a walk's next turn, or the train's stops once on board, in place of the boarding words. */}
            {onwardPart?.kind === "transit" && onward?.board?.boardedAt != null ? (
              <OnBoardCard leg={onwardPart.leg} state={onward.board} stop={stopAhead} />
            ) : (
              <>
                {/* What to do before boarding comes first: the dock (or the lock) till the rider walks on from it, then the walk. */}
                {boardingLeg && partIndex === 0 && !(walkingOn && onwardPart?.kind === "walk") && boardingNote && <p className="cue-then boarding-note">{boardingNote}</p>}
                {!boardingLeg && !(onwardPart?.kind === "walk" && walkingOn) && (
                  <>
                    {/* Off the train, the way out of the station to the ride. */}
                    {onwardDone && tripGoesOn && wayOut && !missedHere && <p className="cue-text">{wayOut}</p>}
                    {/* Everything after the line done: the ride still to go, planned or not yet; else arrived, never the line's end words again.
                        With the walk's turn shown under it, the dock alone. Not from a stop missed. */}
                    {!(onwardDone && missedHere) && <p className="cue-text">{onwardDone ? (rest ? rest.text : arrivedHere) : ((onwardWalkLine ? trip?.ends : null) ?? trip?.finish?.shown ?? arrivedHere)}</p>}
                    {onwardDone && nextTurn && !missedHere && <p className="cue-then">{nextTurn}</p>}
                  </>
                )}
                {/* Off a train, the exit first; then the walk's turns, each with its arrow as a ride's. */}
                {exitShown && !missedHere && <p className="cue-text">{onwardExit}</p>}
                {onwardWalkLine && !missedHere && onwardPart?.kind === "walk" && <WalkTurnCard model={onwardPart.model} state={onward?.walk ?? null} weak={!!gps} />}
                {/* Past its last turn (or with none), where the walk goes and how far; not from a stop missed. */}
                {!before && !missedHere && (walkingOn || boardingLeg) && !onwardWalkLine && onward && onwardPart?.kind === "walk" && <p className="cue-text">{walkLeft(followed, onward)}</p>}
                {/* Where the walk goes, under its turn. */}
                {(before || onwardWalkLine) && !missedHere && onwardPart?.kind === "walk" && onwardPart.said && <p className="cue-then">{[onwardPart.said, before && dockLeg === "pickup" && pickupLeft].filter(Boolean).join(" ")}</p>}
                {/* Then the first train or bus still to board: its line, way, stop to get off and next departure as rows. */}
                {boardingLeg && <BoardingCard leg={boardingLeg} departure={boardingDeparture} into={into} onWay={onwardPart?.kind === "walk"} onNext={setBoardingShown} />}
                {/* Its rule for a bike, else only heard: under the train and its time, never in their place. */}
                {prefs.output === "neither" && onwardPart?.kind === "transit" && onwardPart.rule && <p className="cue-then">{onwardPart.rule}</p>}
                {/* The boarding's departure, its countdown and milestones as in the trip's panel (said through the ride's outputs). */}
                {/* This boarding's are only said: the card has its time. */}
                {timed && <DepartureTimer departure={timed} announce={notify} riding waiting={seenHere} noticeOnly={!!boardingDeparture} />}
                {/* Where the next Metro train or Metrobus is while waiting there (v0.9.0), its mark on the map. */}
                <NextVehicleLine ask={boardingPart?.ask ?? null} waiting={!!boardingPart} announce={notify} onMark={setVehicle} />
              </>
            )}
            {/* At a stop, the trip to it done (lib/tripStops.ts): the next leg, one press. */}
            {/* Never beside the ride after a train, still to go to the stop. */}
            {atMidStop && (
              <div className="ride-next-leg">
                <button type="button" className="primary" onClick={startNextLeg}>
                  {NEXT_LEG}
                </button>
              </div>
            )}
            {/* A full rack: the next one, how far and which way, and one button to see it (lib/bikeParking.ts). */}
            {rackNow && rackFrom && (
              <div className="ride-next-rack">
                <p className="cue-then">
                  {rideNextRackLine(haversineM(rackFrom, rackPoint(rackNow.rack)), compassWord(rackFrom, rackPoint(rackNow.rack)))}
                </p>
                <button type="button" className="secondary" onClick={showNextRack}>
                  {rackShown < 0 ? t("Show on map") : NEXT_RACK_TEXT}
                </button>
              </div>
            )}
          </>
        ) : walking && approach ? (
          approachTurn && approach.walk ? (
            <>
              {/* The walk turn by turn (2026-11-02): its next turn first, where it goes under it. */}
              <WalkTurnCard model={approach.walk} state={tripRef.current.walk ?? null} weak={!!gps} />
              <p className="cue-then">{approachWords(approachNow ?? approach, ride.fix?.point ?? null).shown}</p>
            </>
          ) : (
            <p className="cue-text">{approachWords(approachNow ?? approach, ride.fix?.point ?? null).shown}</p>
          )
        ) : ride.off ? (
          <div className="cue-off">
            <CueShape shape="warn" />
            <div>
              <p className="cue-text">{t("Off the planned route.")}</p>
              {replanning && <p className="cue-then">{t("Finding a new way from here…")}</p>}
              {backShown && back && (
                <p className="cue-then">
                  {wrongWay(ride) ? TURN_BACK : t("The planned route is {distance} to the {direction}.", { distance: formatDistance(back.metres), direction: back.direction })}
                </p>
              )}
            </div>
          </div>
        ) : cueSheetOn ? (
          // GPS weak for long (cueSheetShown): the turns ahead from the last good place, in order, the
          // next first; a list a screen reader reads as one, with no control of its own.
          <div className="cue-sheet">
            <p id={cueSheetId} className="cue-then">
              {t("Turns after your last good GPS:")}
            </p>
            <ol className="cue-sheet-list" aria-labelledby={cueSheetId}>
              {/* Three short rows on screen (distance · turn · street, the UI review 2026-10-28); each row's whole
                  sentence, and the rows after them, for screen readers. */}
              {cueSheet(model, progress ?? 0).map((row, i) => (
                <li
                  key={row.index}
                  className={i === 0 ? "cue-sheet-next" : i >= CUE_SHEET_SHOWN ? "visually-hidden" : undefined}
                  aria-current={i === 0 ? "step" : undefined}
                >
                  <span aria-hidden="true">{withBlaze(unitsFirst(row.shown), model.cues[row.index]?.street, model.cues[row.index]?.blaze, shortStreets)}</span>
                  <span className="visually-hidden">
                    {row.distance}: {unitsFirst(row.text)}
                    {blazeName(model.cues[row.index]?.blaze) && ` ${blazeName(model.cues[row.index]?.blaze)}.`}
                  </span>
                </li>
              ))}
            </ol>
          </div>
        ) : dockCard ? (
          // At the share bike's dock (mockup B): the bike to take, until the rider is off with it or walks on.
          <div className="cue-next cue-dock">
            <Icon name="bikeshare" className="cue-shape" />
            <div>
              {pickupOut.current ? (
                <p className="cue-text cue-text-side">{pickupOut.current}</p>
              ) : (
                <>
                  <p className="cue-distance">{t("Take a bike")}</p>
                  <p className="cue-text cue-text-side">
                    <span dir="auto">{dockCard}</span>
                  </p>
                  <p className="cue-more cue-more-side">{pickupLeft ?? ((approach?.name && approach.extra) || (trip?.shareDocks?.bike === "ebike" ? t("E-bike") : t("Classic bike")))}</p>
                </>
              )}
            </div>
          </div>
        ) : cue && progress !== null ? (
          <div className={ratedCue ? "cue-next cue-next-rated" : "cue-next"} style={ratedCue ? ({ "--cue-rated": ratedDotFill(ratedCue) } as CSSProperties) : undefined}>
            <CueShape shape={shape} junction={cue.junction} exit={cue.exit?.number} jog={cue.cross ? null : jogArrowPath(cue)} icon={stopIconOf(cue)} />
            <div>
              {/* Greyed while GPS is weak or lost (any GPS note): the distance is from an old fix, not where the rider is. */}
              <p className={gps ? "cue-distance cue-distance-weak" : "cue-distance"}>
                {/* Fewer words, larger type (the owner, 2026-10-20); "In" stays for screen readers. */}
                {distanceShown.us && <span className="visually-hidden">{t("In")} </span>}
                {/* dir="auto": the figure and its metric twin keep their order on a right-to-left page. */}
                <span dir="auto">
                  {distanceShown.us}
                  {distanceShown.metric && <span className="cue-distance-metric"> {distanceShown.metric}</span>}
                </span>
              </p>
              {/* The instruction large, the rest in small print, street words shortened; the whole sentence for screen readers. */}
              <p className={cueSide?.on === "head" ? "cue-text cue-text-side" : "cue-text"}>
                <span aria-hidden="true">
                  {cueSide?.on === "head" ? <SideWords side={cueSide.to} words={withoutFullStop(cueShown.head)} street={cue.street} blaze={cue.blaze} /> : withBlaze(withoutFullStop(cueShown.head), cue.street, cue.blaze, shortStreets)}
                </span>
                <span className="visually-hidden">{unitsFirst(cue.card?.said ?? cue.rideText ?? cue.text)}</span>
                {closureHere && <span className="visually-hidden"> {closureHere.text}</span>}
                {walkHere && <span className="visually-hidden"> {walkHere.text}</span>}
                {iceAhead && <span className="visually-hidden"> {iceAhead}</span>}
                {steep && <span className="visually-hidden"> {steep}</span>}
                {/* The blaze painted beside the trail's name (BlazeChip.tsx), named: the line above is shown only. */}
                {cue.blaze && blazeName(cue.blaze) && <span className="visually-hidden"> {blazeName(cue.blaze)}.</span>}
                {/* The border's colour in words: the level the raters gave this move. */}
                {ratedCue && <span className="visually-hidden"> {ratedLevelText(ratedCue)}.</span>}
              </p>
              {/* At most one short line, always there (empty too), so the card keeps its height between turns. */}
              <p className={cueSide?.on === "rest" ? "cue-more cue-more-side" : "cue-more"} aria-hidden="true">
                {cueSide?.on === "rest" ? <SideWords side={cueSide.to} words={cueShown.rest} street={cue.street} blaze={cue.blaze} /> : cueShown.rest}
              </p>
              {(cue.citation ?? closureHere?.citation) && <p className="cue-citation">{cue.citation ?? closureHere?.citation}</p>}
            </div>
          </div>
        ) : (
          <>
            <p className="cue-text">{gps || t("Finding your place on the route.")}</p>
            <IosLocationHelp notice={gps} />
          </>
        )}
        {/* A share bike's dock (Stephen, 2026-12-25: "in the top white space, so the map still shows"): from near the
            pick-up until off with the bike, and from the drop-off until walked off. */}
        {actionDock && (
          <RideDockActions
            dock={dockSeen[dockKey(nearPickup ? "pickup" : "dropoff", actionDock)]}
            system={shareDocks?.operator}
            onNotWorking={!nearPickup || onNewPickup ? () => void dockNotWorking() : undefined}
            onGotBike={canTakeBike ? gotBike : undefined}
          />
        )}
        {/* Choosing where to dock, the line drawn is only the plan's guess: no distance to its end. */}
        {/* One unit shown, the rider's first, so each row stays one line (Stephen 2026-11-30: the top panel ran over
            so many lines he could not see the map); both said, and the next turn above shows both. */}
        {offlineRoute.current !== null && offlineRoute.current === route && !ride.arrived && <p className="ride-fallback">{FALLBACK_MODE}</p>}
        {togo && !ride.arrived && !docking && (
          <div className="ride-togo">
            {togo.stop && shownStop && (
              // The next stop as a button (Stephen 2026-12-13: "have the stop have a border, like a button, that would pop
              // up when pressed"): it opens the stop's card (RideStopCard.tsx), where Skip and Mark done are, so a stray
              // press changes nothing. The line's own height: the border is drawn inside it.
              <button
                type="button"
                ref={nextRef}
                className="ride-togo-next"
                aria-label={nextStopButtonName(shownStop.name ?? stopOfCount(togo.stop.number, stopCount.current), formatDistanceOneUnit(togo.stop.metres), shownStop.details !== undefined)}
                aria-describedby={togo.stop.seconds !== null ? `${settingsId}-next-time` : undefined}
                onClick={(event) => {
                  cardOpener.current = event.currentTarget;
                  setCardStop(shownStop);
                }}
              >
                {/* The next stop by name (Stephen: "The next point should be named"), else its number of the plan's. */}
                <span className="ride-togo-name" dir="auto">
                  {nextStopShown(togo.stop.number, shownStop.name, stopCount.current)}
                  {/* A stop with details (a shopping list, an interval set; 2026-12-13): a small note mark only, the words on its card. */}
                  {shownStop.details !== undefined && (
                    <svg className="ride-togo-details" viewBox="0 0 16 16" width="13" height="13" aria-hidden="true">
                      <path d="M3 1.5h7l3 3v10H3z M10 1.5v3h3 M5.5 7.5h5 M5.5 10h5 M5.5 12.5h3" />
                    </svg>
                  )}
                </span>
                <span className="ride-togo-figures" dir="auto">
                  {formatDistanceOneUnit(togo.stop.metres)}
                  {togo.stop.seconds !== null && (
                    <span id={`${settingsId}-next-time`}>
                      <TimeToGo seconds={togo.stop.seconds} nowMs={clockMs} zone={zoneAt(shownStop.point)} />
                    </span>
                  )}
                </span>
              </button>
            )}
            {/* The details as the stop comes up, to read at leisure; not a live region (said once, above). Empty, not shown. */}
            <div className="ride-togo-ahead" dir="auto" {...(approachDetails && { role: "region", "aria-label": STOP_DETAILS_REGION, tabIndex: 0 })}>
              {approachDetails}
            </div>
            {togo.stop && !shownStop && (
              <p className="ride-togo-next ride-togo-plain" dir="auto">
                <span className="ride-togo-name">{nextStopShown(togo.stop.number, undefined, stopCount.current)}</span>
                <span className="ride-togo-figures">
                  <span aria-hidden="true">{formatDistanceOneUnit(togo.stop.metres)}</span>
                  <span className="visually-hidden">{formatDistance(togo.stop.metres)}</span>
                </span>
              </p>
            )}
            {/* On the way to the first station or stop, the train or bus the plan is for, and that none follows it soon. */}
            {timedFirst && (
              <p className="ride-togo-next ride-togo-plain">
                <span className="ride-togo-figures">
                  {vehicleName(timedFirst.vehicle)} {clockOf(timedFirstAt ?? timedFirst.departs_at)}
                </span>
                {!timedFirstAt && <span>{t("May have left")}</span>}
                {!firstLeft && !timedFirst.next_at && timedFirst.source !== "live" && <span>{t("No later one within the hour.")}</span>}
              </p>
            )}
            {/* At the bike's dock, its buttons come first: how far the ride goes is there once off. */}
            {!dockCard && (
              <dl>
                <div className={lineEnd ? "ride-togo-end ride-togo-named" : "ride-togo-end"}>
                  <dt>{lineEnd ? t("To {place}", { place: lineEnd }) : stopAhead === null ? t("Next stop") : t("To the end")}</dt>
                  <dd dir="auto">
                    <span aria-hidden="true">{formatDistanceOneUnit(togo.end.metres)}</span>
                    <span className="visually-hidden">{formatDistance(togo.end.metres)}</span>
                    {togo.end.seconds !== null && <TimeToGo seconds={togo.end.seconds} nowMs={clockMs} />}
                  </dd>
                </div>
              </dl>
            )}
          </div>
        )}
      </div>

      {/* The side buttons (the owner, 2026-10-17: "put these as circle icons on the side"), over the map on the
          right at thumb height; each menu opens beside them. An answer the rider asked for shows to their left. */}
      <div ref={middleRef} className={winterShown ? "ride-middle ride-has-winter" : "ride-middle"}>
        {/* A minimalist compass (the owner, 2026-10-17), turned with the map; a press switches north-up and track-up
            ("maybe clicking on it changes to north up"), the one control for it. */}
        <button type="button" className="ride-compass" aria-pressed={!headingUp} aria-label={t("North up")} title={t("North up")} onClick={() => onHeadingUp(!headingUp)}>
          <svg viewBox="0 0 40 40" width="40" height="40" aria-hidden="true">
            <path d="M20 5 L25 20 L20 17 L15 20 Z" className="ride-compass-north" />
            <path d="M20 35 L15 20 L20 23 L25 20 Z" className="ride-compass-south" />
          </svg>
        </button>
        {winterShown && (
          <div
            className="ride-winter"
            onKeyDown={(event) => {
              if (event.key === "Escape" && menuWinter) {
                event.preventDefault();
                closeWinter();
              }
            }}
          >
            <button
              type="button"
              ref={buttonWinter}
              className="ride-winter-button"
              aria-label={RIDE_WINTER_NAME}
              title={RIDE_WINTER_NAME}
              aria-expanded={menuWinter}
              aria-controls={menuWinterId}
              data-idle-close
              onClick={() => openMenu(menuWinter ? null : "winter")}
            >
              <Snowflake />
            </button>
            <RideWinterMenu id={menuWinterId} open={menuWinter} near={winterNear} headingRef={menuWinterHeading} onPick={pickWinter} onClose={closeWinter} />
          </div>
        )}
        {toast.text && !detourOpen && !dockOpen && !menu311 && !menuWinter && !moreOpen && (
          <div className="ride-toast" {...toastTimer.hold}>
            {/* Shown, not a live region: it is said through the rider's own outputs. */}
            <p key={toast.n}>{toast.text}</p>
            {/* Undo after Done or a pin's Mark done, on its note only, in its line (the room the same). */}
            {doneMark && toast.text.startsWith(doneMark.said) && (
              <button type="button" className="secondary ride-toast-undo" onClick={undoDone}>
                {t("Undo")}
              </button>
            )}
          </div>
        )}
        {/* Each button's word under it, or beside its icon where the map is short (lib/railFit.ts); its name unchanged. */}
        <div ref={railRef} className={`ride-rail ride-rail-${railFit}${iconsOnly ? " ride-rail-icons" : ""}`} role="group" aria-label={t("Ride buttons")}>
          {/* See everyone (lib/seeEveryone.ts): there while any other rider's dot is on the map, above Where am I? so the
              rail below it never moves as riders come and go (the rail is anchored at its foot). */}
          <SeeEveryoneButton everyone={everyone} />
          {/* Where am I? with Re-centre in it (the owner, 2026-10-20): highlighted when the map stopped following. */}
          <button
            type="button"
            ref={whereRef}
            className={`ride-round${follow || everyone?.on ? "" : " ride-round-alert"}`}
            onClick={findMe}
            aria-keyshortcuts="W C"
            aria-label={follow || everyone?.on ? t("Where am I?") : t("Where am I? The map stopped following you")}
            title={t("Where am I?")}
          >
            <Icon name="locate" size={24} />
            <span className="ride-word" aria-hidden="true">{railWord("Locate")}</span>
          </button>
          {/* Broadcast (Stephen 2026-10-24: "Let people broadcast from a ride"): here only while the ride is shared live. */}
          {liveInRail && broadcastButton}
          {onBroadcast && onBroadcastHold && (
            <span id={broadcastHoldId} className="visually-hidden">
              {BROADCAST_HOLD_HINT}
            </span>
          )}
          {water && (
            <div
              className="ride-pop ride-detour"
              onKeyDown={(event) => {
                if (event.key === "Escape" && detourOpen) {
                  event.preventDefault();
                  setDetourOpen(false);
                  detourButton.current?.focus();
                }
              }}
            >
              <button
                type="button"
                ref={detourButton}
                className="ride-round"
                aria-label={detourButtonName(DETOUR_SUMMARY, fixed ? null : nextStop)}
                title={t("Detour")}
                aria-expanded={detourOpen}
                aria-controls={detourId}
                data-idle-close
                onClick={() => openMenu(detourOpen ? null : "detour")}
              >
                <Icon name="detour" size={24} />
                <span className="ride-word" aria-hidden="true">{railWord("Detour")}</span>
              </button>
              <div id={detourId} className="ride-menu" role="group" aria-labelledby={`${detourId}-heading`} hidden={!detourOpen}>
                <div className="ride-menu-head">
                  <h3 id={`${detourId}-heading`} ref={detourHeading} tabIndex={-1}>
                    {t("Detour")}
                  </h3>
                  <button
                    type="button"
                    className="secondary ride-menu-close"
                    onClick={() => {
                      setDetourOpen(false);
                      detourButton.current?.focus();
                    }}
                  >
                    {t("Close")}
                  </button>
                </div>
                {detourKind === null ? (
                  <div className="actions nearest-kinds" ref={detourKinds}>
                    {DETOUR_CHOICES.map(({ kind, label, icon }) => (
                      <button
                        key={kind}
                        type="button"
                        className="secondary"
                        onClick={() => {
                          pickedFocus.current = "change";
                          setDetourKind(kind);
                          void findDetour({ kind });
                        }}
                      >
                        <Icon name={icon} size={24} />
                        {label}
                      </button>
                    ))}
                    {/* The owner, 2026-11-05: a road-closed Go round inside Detour too, for a rider who pressed
                        Detour at a closure (street signs read "ROAD CLOSED / DETOUR"); the top-row button stays. */}
                    {!walking && !ride.arrived && (
                      <button
                        type="button"
                        className="secondary detour-road-closed"
                        aria-label={ROAD_CLOSED_NAME}
                        onClick={() => {
                          setDetourOpen(false);
                          // Closed before roadClosed() speaks, so its words come as a toast, not into the hidden menu;
                          // the pressed button goes with the menu, so the focus moves to Where am I?.
                          detourOpenRef.current = false;
                          whereRef.current?.focus();
                          roadClosed();
                        }}
                      >
                        <Icon name="barrier" size={24} />
                        {ROAD_CLOSED_TEXT}
                      </button>
                    )}
                  </div>
                ) : (
                  <p className="detour-picked">
                    <strong>{DETOUR_CHOICES.find((c) => c.kind === detourKind)?.label}</strong>{" "}
                    <button
                      type="button"
                      ref={detourChange}
                      className="link"
                      aria-label={t("Change what to find")}
                      onClick={() => {
                        pickedFocus.current = "kinds";
                        setDetourKind(null);
                      }}
                    >
                      {t("Change")}
                    </button>
                  </p>
                )}
                <form
                  className="detour-search"
                  role="search"
                  onSubmit={(event) => {
                    event.preventDefault();
                    // The focus moves to Find, so a phone's keyboard goes and does not cover the list that comes.
                    event.currentTarget.querySelector<HTMLButtonElement>("button[type=submit]")?.focus();
                    void findDetour({ query: detourQuery });
                  }}
                >
                  <label htmlFor={`${detourId}-search`}>{DETOUR_SEARCH_LABEL}</label>
                  <span className="detour-search-row">
                    <input
                      id={`${detourId}-search`}
                      type="search"
                      enterKeyHint="search"
                      autoComplete="off"
                      placeholder={DETOUR_SEARCH_HINT}
                      value={detourQuery}
                      onChange={(event) => setDetourQuery(event.target.value)}
                    />
                    <button type="submit" className="secondary">
                      <Icon name="search" size={20} />
                      {DETOUR_SEARCH_BUTTON}
                    </button>
                  </span>
                </form>
                {/* Shown, not a live region: what it says is said through the ride's own outputs (sayDetour). */}
                <p className="hint nearest-status">{detourStatus}</p>
                {detourList && detourList.items.length > 0 && (
                  <div className="nearest-list">
                    <h4 id={`${settingsId}-detour`}>{detourList.heading}</h4>
                    <ol role="list" aria-labelledby={`${settingsId}-detour`} ref={detourRows}>
                      {detourList.items.map((item, i) => (
                        <li key={item.place.id}>
                          {/* Short on screen (the map pin's letter, the name, how far, ahead or behind), the whole line for screen readers. */}
                          <span aria-hidden="true">
                            <strong>{placeLetter(i)}.</strong> {detourRowShown(item, detourSide(i))}
                            {/* A campsite's are what a tired rider chooses by. */}
                            {detourList.kind === "camp" && (
                              <>
                                <br />
                                {item.place.details.join(" ")}
                              </>
                            )}
                          </span>
                          <span className="visually-hidden">{nearbyText(item)}</span>
                          <span className="actions">
                            <button type="button" className="secondary" aria-label={detourShowName(item, i)} onClick={() => showDetour(item, i)}>
                              {t("Show on map")}
                            </button>
                            <button
                              type="button"
                              className="secondary"
                              aria-label={t("Detour here: {place}", { place: item.place.title })}
                              onClick={() => detour(item)}
                            >
                              {t("Detour here")}
                            </button>
                            {nextStop && !fixed && (
                              <button
                                type="button"
                                className="secondary"
                                aria-label={insteadName(item.place.title, nextStop)}
                                onClick={() => changeStop(nextStop, item.place)}
                              >
                                {insteadLabel(nextStop)}
                              </button>
                            )}
                          </span>
                        </li>
                      ))}
                    </ol>
                    {(detourList.kind === "water" || detourList.kind === "restroom") && <p className="hint">{WATER_CAUTION}</p>}
                  </div>
                )}
                {/* Said once by screen readers; no longer shown under every list (the UI review, 2026-10-28). */}
                <p className="visually-hidden">{DETOUR_HELP}</p>
              </div>
            </div>
          )}
          {/* A share bike only (lib/rideDock.ts): its own detour, to a dock, with the rough time undocked on it. */}
          {dockStays && (
            <div
              className="ride-pop ride-dock"
              onKeyDown={(event) => {
                if (event.key === "Escape" && dockOpen) {
                  event.preventDefault();
                  setDockOpen(false);
                  dockButton.current?.focus();
                }
              }}
            >
              <button
                type="button"
                ref={dockButton}
                className="ride-round ride-dock-button"
                aria-label={docked ? `${DOCK_NAME}. ${DOCKED_SHOWN}.` : dockButtonName(undockAt === null ? null : undockedMinutes(undockAt, now))}
                title={DOCK_NAME}
                aria-expanded={dockOpen}
                aria-controls={dockId}
                data-idle-close
                onClick={() => openMenu(dockOpen ? null : "dock")}
              >
                <Icon name="bikeshare" size={20} />
                {undockAt !== null && <span aria-hidden="true">{docked ? DOCKED_SHOWN : undockedShown(undockedMinutes(undockAt, now))}</span>}
                <span className="ride-word" aria-hidden="true">{t("Dock")}</span>
              </button>
              <div id={dockId} className="ride-menu" role="group" aria-labelledby={`${dockId}-heading`} hidden={!dockOpen}>
                <div className="ride-menu-head">
                  <h3 id={`${dockId}-heading`} ref={dockHeading} tabIndex={-1}>
                    {DOCK_NAME}
                  </h3>
                  <button
                    type="button"
                    className="secondary ride-menu-close"
                    onClick={() => {
                      setDockOpen(false);
                      dockButton.current?.focus();
                    }}
                  >
                    {t("Close")}
                  </button>
                </div>
                {undockAt !== null && (
                  <p className="hint">{docked ? t("Docked at {dock}.", { dock: docked }) : t("Undocked about {time}.", { time: undockedShown(undockedMinutes(undockAt, now)) })}</p>
                )}
                <ul className="ride-menu-choices" role="list">
                  {/* At the end no ride is left for a stop to add to. */}
                  {(arrived ? DOCK_WAYS.filter((w) => w.way === "closest") : DOCK_WAYS).map(({ way, label, hint }) => (
                    <li key={way}>
                      <button type="button" className="ride-menu-choice" onClick={() => void rideToDock(way)}>
                        <strong>{label}</strong>
                        <span>{hint}</span>
                      </button>
                    </li>
                  ))}
                  {undockAt !== null && (
                    <li>
                      <button
                        type="button"
                        className="secondary ride-menu-restart"
                        onClick={() => {
                          restartTime();
                          setDockOpen(false);
                          dockButton.current?.focus();
                          sayDetour(TIME_RESTARTED);
                        }}
                      >
                        {RESTART_TIME}
                      </button>
                    </li>
                  )}
                </ul>
              </div>
            </div>
          )}
          {/* The 311 button (lib/ride311.ts): anywhere on the route; its menu beside the buttons. */}
          {show311 && (
            <div className="ride-311" ref={block311} onKeyDown={(event) => {
              if (event.key === "Escape" && menu311) {
                event.preventDefault();
                close311();
              }
            }}>
              <button
                type="button"
                ref={button311}
                className="ride-311-button"
                aria-label={RIDE_311_NAME}
                aria-expanded={menu311}
                aria-controls={menu311Id}
                data-idle-close
                onClick={() => openMenu(menu311 ? null : "311")}
              >
                <Icon name="flag" size={18} />
                <span aria-hidden="true">{RIDE_311_TEXT}</span>
              </button>
              <Ride311Menu
                id={menu311Id}
                open={menu311}
                place={place311}
                headingRef={menu311Heading}
                onPick={pick311}
                onClose={close311}
              />
              {said311Shown && (
                <div className="ride-311-said" {...said311Timer.hold}>
                  {/* Shown, not a live region: it is said through the rider's own outputs (tell311). */}
                  <p>{said311}</p>
                </div>
              )}
            </div>
          )}
          {/* More, at the end of the side buttons (a gear for the settings since v0.9.0, the owner, 2026-10-18: "Move
              settings to a gear icon in the rack"; More since 2026-10-24). It opens a row of bubbles to its left
              (Stephen 2026-10-26): the route's changes, each one press, a new route from here (not on a route everyone
              shares, `fixed`, nor once arrived), the symbols alone on screen (2026-10-23: "Symbol should be clear"), and
              Settings, opening the ride's settings as a popup (2026-11-03). */}
          <div
            className="ride-pop ride-more"
            onKeyDown={(event) => {
              // Escape in the bubbles closes them, back to More.
              if (event.key === "Escape" && moreOpen) {
                event.preventDefault();
                setMoreOpen(false);
                setSettingsOpen(false);
                settingsButton.current?.focus();
              }
            }}
          >
            <button
              type="button"
              ref={settingsButton}
              className={`ride-round ride-settings-button${liveOnMore ? " ride-round-on" : ""}`}
              aria-label={liveOnMore ? `${RIDE_MORE_NAME}. ${broadcastName}` : RIDE_MORE_NAME}
              title={RIDE_SETTINGS_TEXT}
              aria-expanded={moreOpen}
              aria-controls={`${settingsId}-more`}
              data-idle-close
              onClick={toggleMore}
            >
              <Icon name={liveOnMore && !iconsOnly ? "broadcast" : "more"} size={24} />
              <span className="ride-word" aria-hidden="true">{RIDE_SETTINGS_TEXT}</span>
            </button>
            <div id={`${settingsId}-more`} className="ride-more-bubbles" role="group" aria-label={RIDE_MORE_NAME} hidden={!moreOpen}>
              {/* Large text on and off (the owner, 2026-10-20), shown pressed while on. */}
              <button
                type="button"
                className="ride-round ride-text-size"
                onClick={() => fromMore(cycleText)}
                aria-keyshortcuts="T"
                aria-pressed={textSize === "large"}
                aria-label={RIDE_TEXT_BUTTON}
                title={RIDE_TEXT_BUTTON}
              >
                <Icon name="textsize" size={24} />
                <span className="ride-word" aria-hidden="true">{t("Text")}</span>
              </button>
              {onBroadcast && !ride.arrived && !liveInRail && broadcastButton}
              {!fixed &&
                !ride.arrived &&
                (["calmer", "flatter"] as const).map((which) => (
                  <button
                    key={which}
                    type="button"
                    className={`ride-round ride-ease ride-${which}`}
                    onClick={() => fromMore(() => void ease(which))}
                    aria-label={EASE_NAME[which]}
                    title={EASE_SHOWN[which]}
                  >
                    <Icon name={which === "calmer" ? "traffic-down" : "hills-down"} size={26} />
                    <span className="ride-word" aria-hidden="true">{EASE_WORD[which]}</span>
                  </button>
                ))}
              {onRiders && riders !== null && (
                <button type="button" className="ride-round ride-riders-bubble" onClick={() => fromMore(onRiders)} aria-label={`${RIDERS_NAME}: ${countText(riders)}`} title={RIDERS_NAME}>
                  <Icon name="user" size={22} />
                  <span aria-hidden="true">{riders}</span>
                  <span className="ride-word" aria-hidden="true">{RIDERS_NAME}</span>
                </button>
              )}
              {aheadOffered.map((view) => (
                <button
                  key={view}
                  type="button"
                  className={`ride-round ride-ahead-bubble ride-ahead-${view}-bubble`}
                  // More stays open after a graph is turned on or off, so several can be set in one go (Stephen
                  // 2026-11-03, the v0.19.0 release review's item 11: "Stay open"); the focus stays on the bubble.
                  onClick={() => toggleAhead(view)}
                  aria-label={AHEAD_NAME[view]}
                  aria-pressed={aheadShownViews.includes(view)}
                  title={AHEAD_NAME[view]}
                >
                  <Icon name={AHEAD_ICON[view]} size={24} />
                  <span className="ride-word" aria-hidden="true">{AHEAD_WORD[view]}</span>
                </button>
              ))}
              <button
                type="button"
                className="ride-round ride-weather-bubble"
                aria-haspopup="dialog"
                aria-label={t("Ride weather")}
                title={t("Ride weather")}
                onClick={() =>
                  fromMore(() => {
                    setWeatherSheetFrom(weatherProgress.current ?? 0);
                    setWeatherSheetOpen(true);
                  })
                }
              >
                <Icon name="weather" size={24} />
                <span className="ride-word" aria-hidden="true">{t("Weather")}</span>
              </button>
              <button
                type="button"
                ref={settingsBubble}
                className="ride-round ride-settings-bubble"
                aria-label={RIDE_SETTINGS_TITLE}
                title={RIDE_SETTINGS_TITLE}
                aria-haspopup="dialog"
                aria-controls={`${settingsId}-settings`}
                onClick={() => {
                  setTopoWhy("");
                  setSettingsOpen(true);
                }}
              >
                <Icon name="gear" size={24} />
                <span className="ride-word" aria-hidden="true">{t("Settings")}</span>
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* The bottom panel, only when it has something to say or ask (the owner: "Remove that bottom part when
          routing by default"): the notes, off route, Ride the rest, and the full 311 report once asked for. */}
      {/* No room for any graph on this screen (Large text, a short phone): the graphs' sentence still for screen
          readers, visually hidden (the review of #928; about/using.html says so). */}
      {aheadWanted && !aheadFits && ride.progressM !== null && (
        <AheadGraph views={aheadDrawn} route={route} cues={model.cues} youM={ride.progressM} lengthM={model.lengthM} ridersAlong={ridersAlong} large={textSize === "large"} stopIcon={stopIconOf} maxPx={0} />
      )}
      {sheetShown && (
        <div ref={sheetRef} className="ride-controls">
          {aheadAt !== null && <AheadGraph views={aheadDrawn} route={route} cues={model.cues} youM={aheadAt} lengthM={model.lengthM} ridersAlong={ridersAlong} large={textSize === "large"} maxPx={aheadMaxPx} onNoRoom={sayNoRoom} stopIcon={stopIconOf} />}
          {notesShown && (
            <div className="ride-notes">
              {gps && ride.fix && <p className="hint">{gps}</p>}
              {ride.fix && <IosLocationHelp notice={gps} />}
              {corridorText && <p className="hint ride-corridor">{corridorText}</p>}
              {weatherShown && <WeatherLines report={weatherShown} riding now={Date.now()} onDismiss={() => { setWeatherDismissed((d) => dismissWeather(weatherShown, d)); headingRef.current?.focus({ preventScroll: true }); }} />}
              <ScreenSleepNote note={wakeNote} kind={phone} />
              {/* The Android app's battery saver may stop the ride: one line, at the first Start ride only. */}
              <BatteryNote onDone={() => headingRef.current?.focus({ preventScroll: true })} />
              {ride.off && replanNote && <p className="hint">{replanNote}</p>}
              {paused && (
                <p className="notice">
                  {pausedWhy === "arrived" ? rideStayPausedSaid(ridesHidden()) : PAUSED_SAID}{" "}
                  <button type="button" data-resume="ride" onClick={() => resume()}>
                    {t("Resume")}
                  </button>
                </p>
              )}
            </div>
          )}
          {restOffered && (
            <div className="actions ride-rest">
              <button type="button" onClick={() => rideTheRest()}>
                {RIDE_REST}
              </button>
            </div>
          )}
          {sim?.bar(ride.arrived && !tripGoesOn && !atMidStop && !restNext && (onwardParts.length === 0 || onwardDone))}
        </div>
      )}
      <dialog
        ref={settingsPanel}
        id={`${settingsId}-settings`}
        className="ask-dialog ride-settings-dialog"
        aria-labelledby={`${settingsId}-settings-title`}
        data-idle-close
        onClose={settingsClosed}
        // A tap on the dim map around it closes it, as Done does (its contents fill it, so a tap within never does).
        onClick={(event) => {
          if (event.target === event.currentTarget) event.currentTarget.close();
        }}
      >
        <div className="ride-settings-body">
          {settingsOpen && <PopupLiveRegions polite={polite} assertive={assertive} />}
          <h2 ref={settingsTitle} id={`${settingsId}-settings-title`} tabIndex={-1}>
            {RIDE_SETTINGS_TITLE}
          </h2>
          {/* Colors with High contrast beside it, then Units, first (Stephen 2026-11-03: "Put high contrast with colors.
              Colors and units first"), as in Settings > Display ("People should also be able to switch to metric or
              dark modes from these settings"; High contrast: "Could be useful in extremely bright conditions"). Each
              shows at once, the ride carrying on (Units with no reload: "Change should happen immediately"). */}
          <ThemeSetting idBase={`${settingsId}-display`} />
          <ContrastRow idBase={`${settingsId}-contrast`} />
          <UnitsSetting idBase={`${settingsId}-display`} saveNow={saveSettingsNow} inRide />
          {/* Topo lines (Stephen 2026-10-26: "allow topo lines to be toggled on and off during a ride"). */}
          <div className="ride-topo">
            <button type="button" role="switch" className="switch" aria-checked={topoOn} aria-labelledby={`${settingsId}-topo`} onClick={() => void toggleTopo()}>
              <span id={`${settingsId}-topo`} className="switch-label">{TOPO_LINES_LABEL}</span>
              <span className="switch-state" aria-hidden="true">{topoOn ? t("On") : t("Off")}</span>
            </button>
            {topoWhy && !topoOn && <p className="hint">{topoWhy}</p>}
          </div>
          {/* The cues' two pickers, what each level says behind its (i): the whole popup fits a phone without scrolling.
              No heading switch: the compass button on the map turns the map (Stephen 2026-11-03: "Turn the map to my
              heading is already established with the compass"). */}
          <RideSettingsFields prefs={prefs} onChange={onPrefs} idBase={settingsId} compact />
          {/* One line in view (the UI review, 2026-10-28), the whole of it under About Ride mode. */}
          <p className="hint">{RIDE_SAFETY_SHORT}</p>
          <details className="ride-safety-more">
            <summary>{t("About Ride mode")}</summary>
            <ul className="hint setting-info-list">
              {RIDE_SAFETY.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </details>
          <div className="closure-choices">
            <button type="button" className="primary" onClick={() => settingsPanel.current?.close()}>
              {t("Done")}
            </button>
          </div>
        </div>
      </dialog>
      <WeatherSheet
        open={weatherSheetOpen}
        riding
        hours={weatherSheetHours.hours}
        failed={weatherSheetHours.failed}
        points={weatherSheetPoints}
        paceMs={model.paceMs ?? 0}
        alerts={weather?.alerts ?? NO_ALERTS}
        alertsUnchecked={!weather || weather.unchecked.includes("alerts")}
        onClose={closeWeatherSheet}
      >
        <PopupLiveRegions polite={polite} assertive={assertive} />
      </WeatherSheet>
      <RideStopCard
        stop={cardShown}
        next={cardShown !== null && cardShown.point === shownPoint}
        rider={ride.fix?.point ?? null}
        line={model.coordinates}
        onClose={() => {
          focusDue.current = "opener";
          setCardStop(null);
        }}
        onSkip={(stop) => skipStop(stop, stop.point === shownPoint)}
        onDone={(stop) => markDone(stop, stop.point === shownPoint)}
        onMakeNext={fixed ? undefined : makeNext}
      >
        {/* The modal makes the ride's own regions inert: its cues go on being heard from in here, as in Ride settings. */}
        {cardShown && <PopupLiveRegions polite={polite} assertive={assertive} />}
      </RideStopCard>
      <RestartStopsDialog stops={restart} onContinue={continueRestart} />
      <StartFirstDialog open={startAsk !== null} aboard={startAsk?.aboard ?? null} start={startToRide} onChoose={(answer) => (answer === "aboard" ? alreadyAboard() : chooseStart(answer === "start"))} />
      <SuddenClosureDialog ask={suddenAsk} onReroute={suddenReroute} onKeep={() => setSuddenAsk(null)}>
        {/* The modal makes the ride's own regions inert: its cues go on being heard from in here, as in Ride settings. */}
        {suddenAsk && <PopupLiveRegions polite={polite} assertive={assertive} />}
      </SuddenClosureDialog>
      {gpsMark && <GpsMark point={ride.fix?.point ?? null} stale={!!gps} />}
    </section>
  );
}
