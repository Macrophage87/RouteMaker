import { cloneElement, useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type MouseEvent, type ReactElement } from "react";
// Parts loaded on first use, and in the background once the map has drawn (app/later.tsx): `later(...)` below, a dialog's kept mounted by <Once>.
import { Once, later, usePreloadLater } from "./app/later.tsx";
import type { Map as MapLibreMap } from "maplibre-gl";
import { type Frame, type LineEdit, type StressAvailability } from "./MapView.tsx";
import { LiveMap, LiveRiderPoint, type LiveRider } from "./app/LiveMap.tsx";
import { liveValue } from "./lib/liveValue.ts";
import { BikeLoopPicker } from "./BikeLoopPicker.tsx";
import { FINISH_NAME, shapePoints, showsBikeLoop } from "./lib/bikeLoop.ts";
import { rideViewKept } from "./lib/rideViewKept.ts";
// The road's panel (a tap, long press or I on the map): loaded on first use, with its LTS editor and 311 log (the
// first-load budget, v0.39.0).
const RoadInfoDialog = later(() => import("./RoadInfoDialog.tsx").then((m) => m.RoadInfoDialog));
import { GoSpotDialog, type SpotRequest } from "./GoSpotDialog.tsx";
import { routeSpotAt, routeSpotToleranceM } from "./lib/routeSpot.ts";
import { MapTools } from "./MapTools.tsx";
// The rings, on first use (the first-load budget); the sheet itself, below, opens at once.
const ReachSheet = later(() => import("./ReachSheet.tsx").then((m) => m.ReachSheet));
import { REACH_DEFAULT, reachFromHash, type ReachView } from "./lib/reach.ts";
import { t, tEs } from "./lib/i18n.ts";
import { APP_VERSION, versionShort } from "./lib/appVersion.ts";
import { ACCESS_LABEL, ACCESS_MODE_CLASS, accessModeParts, accessModeToggle, browserStore, readAccessMode, writeAccessMode } from "./lib/accessMode.ts";
import { placeAtSpot, requestAfterClose, type InfoRequest, type TrailRider } from "./lib/roadInfo.ts";
import { stationNearSpot } from "./lib/stationLinks.ts";
import { reorder } from "./lib/pointMover.ts";
import { canDragLine, dropStillValid, insertIntoRide, legEnds, legPoints } from "./lib/lineEdit.ts";
import { EditHistory, isRedoKey, isUndoKey, typesText } from "./lib/editHistory.ts";
import { LONGEST_M, askTwice, cancelRoute, newPlanId, requestNeighbours, requestRoute, routeErrorShown, routeRequestBody, unanswered, waitingSaid, type NeighbourOption, type NeighboursResult, type RouteResponse, type RouteResult } from "./lib/api.ts";
import { choiceColour, choiceFeatures, choicesShownFor } from "./lib/routeChoice.ts";
import { useChooseThenStart } from "./lib/chooseThenStart.ts";
import { routeRegionSaid, typedPlaces, useCalmerLater, useCalmerOffer } from "./lib/calmerLater.ts";
import { displacedBy, keptNeighbours, neighbourDials, neighbourKinds, neighboursSaid, offersNeighbours, rideDials, withNeighbours } from "./lib/neighbours.ts";
import { betterRouteSaid, EarlyStart, FULL_PLAN_FAILED, replannedSaid, takesRefined } from "./lib/progressive.ts";
import { usePlanStep } from "./lib/planProgress.ts";
import {
  RAIL_STATUS_MS,
  RAIL_TAP_FRESH_MS,
  closedReason,
  matchAlerts,
  withMetroClosed,
  matchClosures,
  railCheckTimed,
  railTapAsks,
  requestClosures,
  routeUsesTransit,
  type RailStatus,
} from "./lib/railClosures.ts";
import { onSharedTick } from "./lib/sharedTick.ts";
import { syncWidestZoom } from "./lib/widestZoom.ts";
import { COVERAGE_BBOX, MAX_BOUNDS_PAD, MAX_POINTS, addPoint, coverageEnvelope, haversineM, holdLinked, insideCoverage, knownOutside, setCoverageRings, settleCoverage, type LonLat } from "./lib/geo.ts";
import { formatDistance, unitsFirstDeep } from "./lib/format.ts";
import { chooseUnits, switchUnitsInRide, units, unitsReloadOwed } from "./lib/units.ts";
import { RETURN_PARAM as GARMIN_RETURN_PARAM, garminReturnFrom, readGarmin, withoutReturn } from "./lib/garminLink.ts";
import { RETURN_PARAM as WAHOO_RETURN_PARAM, readWahoo, wahooReturnFrom } from "./lib/wahooLink.ts";
import { endsOnFoot, partsOf, presetNamesRide, presetSaid, rideIdOf, runs, twoPointsOnly, usesBikeshare, type PresetId, type RideId } from "./lib/presets.ts";
import { RUN_PACE_EVENT, paceKmh, paceOf, readRunPace } from "./lib/runPace.ts";
import { AT_ZOOM, atFromHash, decodePlan, encodePlan, hashAction } from "./lib/planHash.ts";
import { DC_CENTRE, keepAreas, moveMap, readLastSpot, restoreAreas, writeLastSpot } from "./lib/openingView.ts";
import { OUT, PATIENCE_MS, answerOrOut, plannerOut } from "./lib/plannerOut.ts";
import { MAX_WAITS, REPLACE_PATIENCE_S, RouteScheduler, type SchedulerState } from "./lib/routeScheduler.ts";
import { confirmedUpTo, sendsConfirmation, spanKm } from "./lib/longRide.ts";
import { forgetPlan, isPlainClick, planToOpen, rememberPlanForSignIn, tabSession } from "./lib/signIn.ts";
import { rememberTripForSignIn, tripToOpen } from "./lib/tripSignIn.ts";
import { STILL_PLANNING_AFTER_MS, announceRoute, stillPlanningSaid } from "./lib/summary.ts";
import { focusesPlanButton, opensSheet, sheetOrder, type SheetSection } from "./lib/sheet.ts";
import { neutralPaletteSearch, mtbMinZoom, mtbTrailsOn, setAccessibility, setMtbTrails, setRoutableMtb, storedMtbTrails } from "./stressStyle.js";
import { setTopoLines, storedTopoLines, topoAvailable, topoLinesOn, useTopoLines } from "./lib/topoLines.ts";
import { isMtb, mtbChosen, mtbLevelOf } from "./lib/mtbMode.ts";
import { choose as chooseRideType, isCustom } from "./lib/rideTypeDialog.ts";
import {
  NOVICE_TRANSIT_CHOICES,
  noviceOfferShown,
  noviceHopOf,
  noviceTransitDials,
  noviceTransitSaid,
  noviceTripOf,
  noviceTripPoints,
  type NoviceTrip,
} from "./lib/noviceOffer.ts";
import {
  CANCELLED_SAID,
  PLANNING_SAID,
  RESET_NOTHING,
  RESET_SAID,
  CLEARED_SAID,
  GO_CLEARED_SAID,
  CLEAR_FOCUS_WAIT_MS,
  changeSummary,
  legChanges,
  elapsedText,
  planChanged,
  writeOut,
  type RouteOnScreen,
  planSentences,
  CLEAR_LABEL,
  ROUTING_LABEL,
  planningSaid,
  routeButton,
  type DrawnPlan,
  OLD_FIGURES,
  STILL_PLANNING,
  notWrittenOut,
} from "./lib/planFirst.ts";
import { KEPT_SAID, STOPPED_SAID, USED_KEPT_SAID, compareRows, sameRoute } from "./lib/compareRoutes.ts";
import { PlanPanel } from "./app/PlanPanel.tsx";
import { CARD_POINTS_ID, RideCard } from "./app/RideCard.tsx";
import { cardTitle, type CardPart } from "./lib/rideCard.ts";
import { useHighStressLanes, useMtbTrails } from "./useStressStyle.ts";
import { useStressStyle } from "./useStressStyle.ts";
import { ANNOUNCE_SETTLE_MS } from "./lib/settle.ts";
import { skipToPlanner, SKIP_LINK_TEXT, SKIP_TO_RIDE_TEXT } from "./lib/skipLink.ts";
import { BetaChip, betaReportUrl, isBetaBuild } from "./lib/betaBanner.ts";
import { MtbMapKey } from "./lib/stressLegend.ts";
import { useHideBusyClimbs, useTrailClimbs } from "./lib/climbsLegend.ts";
import { announceHow, candidateRoute, candidateRows, routesOf, withoutCorridors } from "./lib/candidates.ts";
import { canReverse, LOOP_ENDED_BY_SEARCH, loopStops, loopView, loopWay, loopWays, withLoopWay, planStartDials, plansFromStart, reversedPoints, withLoop } from "./lib/loop.ts";
import { FINDING_ORDER_SAID, STILL_FINDING_ORDER_SAID, applyAnswer, bestOrderOffered, requestStopOrder } from "./lib/stopOrder.ts";
import {
  VIA_MARKS,
  drawnLegs,
  MANUAL_LABEL,
  MANUAL_OFF_SAID,
  MANUAL_ON_SAID,
  MANUAL_LOOP_OFF,
  MANUAL_TITLE,
  DRAWN_SAID,
  VIA_POINT_NAME,
  addStopWhereShortest,
  isMiddle,
  kindSaid,
  kindSwitchedSaid,
  cleanStopName,
  namePoints,
  namingSaid,
  middleCountSaid,
  stopAddedSaid,
  stopsOnly,
  withVias,
  viaIndices,
  importedKinds,
  markerLabels,
  type RideStopMark,
} from "./lib/pointKinds.ts";
import type { StopLabel } from "./lib/stopLabels.ts";
import { MANUAL_BADGE, planLegEdit } from "./lib/planLegs.ts";
import { insertedSaid, loopChangeSaid,reversedSaid, reverseUnavailableHint, stationSaid } from "./lib/pointText.ts";
import { avoidNearSpot, shownRoute } from "./lib/avoidJunctions.ts";
import { shownNear } from "./lib/junctionSuggest.ts";
import { CHECKING_CLOSURES, CLOSURE_SLOW_MS, START_NOTE_MS, RIDE_ENDED_FROM_HERE_NOTE, RIDE_ENDED_NO_FIX_NOTE, RIDE_ENDED_SAID, RIDE_NEEDS_SIGNAL, primeRideVoice, startRideGesture, voiceTurnedOn, type EndedPlan, type EndedRiding, type RideView } from "./rideStart.ts";
import { rideCodeWaiter } from "./lib/rideCodeWait.ts";
import { Icon } from "./Icon.tsx";
import type { RebalanceDocked } from "./lib/rebalanceDock.ts";
import { REBALANCE_ENDS_AT_DOCK, REBALANCE_NEXT_SAID, readDay, recordTrip, restoreDay, tripOf, type RebalanceDay } from "./lib/rebalanceDay.ts";
import type { RideStats } from "./lib/rideStats.ts";
import { readHeadingUp, readRidePrefs, readRideText, writeHeadingUp, writeRidePrefs, writeRideText, type RidePrefs, type RideTextSize } from "./lib/rideOutput.ts";
import { activePins, chosenSaid, hasStationLists, withStations, type NearbyStation, type Pins, type StationAction } from "./lib/stations.ts";
import { bikeshareOf } from "./lib/bikeshare.ts";
import { carries, easyMtbOn, fitTrailLevel, hillsWords, offersParty, partyOf, plainPreset, rideStart, seeksClimbs, stressMax, stressWords, trailsAreOff, type Bike, type Dials, type Ending } from "./lib/dials.ts";
import { PartySize } from "./PartySize.tsx";
import { WeightStore, defaultSplit, withWeight, type StoredWeight } from "./lib/weight.ts";
import { keepSpeed, ownSpeedMph, readSpeeds, savedWords, speedFor, speedInUse, withSpeed, type TripSpeed } from "./lib/ridingSpeed.ts";
import { stationEdit, stationMoves, stationPlaceLabel, stationPlaceName, type RailVisibility, type Station, type StationRole } from "./lib/railStations.ts";
import { legFrom, lonLatKey, quickerWayIn, wayInChecks, wayInKey, wayInPlaces, wayInSaid, type WayInMove } from "./lib/stationWayIn.ts";
import { RAIL_STATIONS, WMATA_SLUGS, stationEntranceForPlace } from "./lib/railData.ts";
import { federalShown, type FederalData } from "./lib/federalLand.ts";
import { FEDERAL_POINTS_NONE, type FederalStatus } from "./lib/federalLegend.ts";
import { federalAreaAt, federalRouteLines, pointAreas, stopWarningShort } from "./lib/federalStops.ts";
import { addCoverageMask, centredIn, coverageRings, fetchCoverage, watchForCapacity, watchForFacilities, watchCentre, watchZoom } from "./lib/mapGlue.ts";
import { STILL_RIDING_SAID, forgetStaleRideEntry, holdBackDuringRide } from "./lib/rideBack.ts";
import { RIDE_PANEL_OPEN, closeIdlePanels, watchIdleRecentre } from "./lib/idleRecentre.ts";
import { afterHistoryStep } from "./lib/rideFocus.ts";
import { isMassRide, massBandsChangeSaid, massBandsSaid } from "./lib/massCapacity.ts";
import { movePoint, planEdits, travelSaid, type Snapshot as PlanSnapshot } from "./lib/planEdits.ts";
import { mapWhen } from "./lib/rideTime.ts";
import { registerStressProtocol } from "./lib/stressProtocol.ts";
import { corridorStress } from "./lib/corridorStore.ts";
import { mapDrawn } from "./lib/mapDrawn.ts";
import { OPENING_ZOOM, refreshStressTiles } from "./lib/mapStyle.ts";
import * as maplibregl from "maplibre-gl";
import {
  FINDING_LOCATION,
  LOCATE_MESSAGES,
  LOCATION_OUTSIDE,
  browserEnv,
  atHome,
  linkLocationNote,
  locate,
  locateSupport,
  maxPointsNotice,
  REBALANCE_START_ONLY,
  locateGate,
  movedFromHere,
  placeFix,
  type Fix,
  type LocateResult,
} from "./lib/geolocation.ts";
import { usePlaceNames } from "./usePlaceNames.ts";
import { MAX_DETOUR_SEARCH, coordinatesText, fetchPlaces, nameSender, pickIntoPlan, placeFromSearch, reverseUrl, searchBiasPoint, searchUrl, startBiasPoint, type Place, type ViewBounds, type PlaceChoice } from "./lib/geocode.ts";
import { HOME_CLEARED, HOME_PICK_CANCELLED, HOME_PICK_LINE, homeAtSpot, homeFromPlace, homeSetSaid, nameWithoutHome } from "./lib/homeSet.ts";
import {
  FAVORITES_FULL,
  FAVORITES_NOT_LOADED,
  FAVORITES_NOT_SAVED,
  favoriteFromPlace,
  favoriteMovedSaid,
  favoriteRemovedSaid,
  favoriteSavedSaid,
  favoritesSaver,
  fetchFavoritePlaces,
  keepFavoritesCopy,
  othersOf,
  samePoint,
  saveFavoritePlaces,
  withFavorite,
  withFavoriteMoved,
  withoutFavorite,
  withWork,
  type FavoritePlace,
} from "./lib/favoritePlaces.ts";
import { BottomBar, SheetFrame } from "./Sidebar.tsx";
import {
  copyText,
  COPY_LINK_DONE,
  COPY_LINK_FAILED,
  PLANNER_TITLE,
  focusOnViewChange,
  linkToCopy,
  noticeSaidElsewhere,
  sayInPopup,
  selectionCopy,
  type BarItem,
  type PanelView,
  type ViewCause,
} from "./lib/sidebar.ts";
import { BROADCAST_COPIED, BROADCAST_COPY_FAILED, BROADCAST_RIDE_COPY_FAILED, SHARE_FAILED, canShareLink, copyShareNavigator, sheetOrCopyNavigator, pickShareNavigator, shareContent, shareLink, shareSaidFor, withGpxFile, type ShareNavigator } from "./lib/share.ts";
import type { ImportedPlan } from "./lib/gpxPlan.ts";
import { loadWaterRestrooms, readWaterPrefs, saveWaterPrefs, waterAlongRoute, waterTitle, waterVisible, type WaterAlong, type WaterPoint, type WaterPrefs, type WaterStatus } from "./lib/waterRestrooms.ts";
import waterRestroomsUrl from "./amenity-data/water-restrooms.json?url";
// `no-inline`: a small file would be inlined as a data: URL, which the edge's connect-src refuses.
import beachesUrl from "./beach-data/beaches.json?url&no-inline";
import tidesUrl from "./tide-data/tides.json?url&no-inline";
import { beachAlongRoute, beachNote, loadBeaches, type BeachData } from "./lib/beaches.ts";
import { loadTides, lowTidesOn, nearestStation, type TideData } from "./lib/tides.ts";
import { climbShown, climbsAlongRoute, climbsKept, readClimbsFrom, readClimbsOn, saveClimbsFrom, saveClimbsOn, type Climb, type ClimbCategory } from "./lib/climbs.ts";
import { climbEndName, climbEnds, climbNearSpot, rideClimbEdit } from "./lib/climbCard.ts";
import { useClimbs } from "./app/useClimbs.ts";
import {
  FOOD_NOT_LOADED,
  FOOD_PAGE,
  NO_FOOD_DATA,
  foodFoundSaid,
  foodMoreSaid,
  routeForDetour,
  type RouteForDetour,
  type Bounds,
  type FoodPlace,
  type FoodResult,
  type FoodScope,
} from "./lib/food.ts";
import { FoodFinder, foodRowsShown } from "./lib/foodFinder.ts";
import { GROCERY_HEADING, GROCERY_LOOKING, GROCERY_QUERY, GROCERY_UNAVAILABLE, groceryFoundSaid, groceryResults, isGroceryQuery, type GroceryFrom } from "./lib/grocery.ts";
import { findFood, foodNear, foodWithin, type FoodFound } from "./app/foodData.ts";
// places.json is a few bytes until scripts/build_places.py fills it. `no-inline`: an
// inlined data: URL is refused by the edge's connect-src 'self'. Its own hashed file under
// /assets/, which the service worker precaches (sw/swCore.mjs: not a LAZY_ASSET).
import placesUrl from "./amenity-data/places.json?url&no-inline";
import campsitesUrl from "./amenity-data/campsites.json?url&no-inline";
// trail-miles.json too, until scripts/build_trail_miles.py fills it; precached (not LAZY_ASSET), as a ride's
// 311 report and "Where am I?" read it in a dead spot.
import trailMilesUrl from "./amenity-data/trail-miles.json?url&no-inline";
import { loadTrailMiles, MILE_MIN_ZOOM, type TrailMiles } from "./lib/trailMiles.ts";
import { TrailMilesOverlay } from "./app/trailMilesOverlay.ts";
import { loadRepair, nearestRepair, repairFoundSaid, repairTitle, REPAIR_NO_ORIGIN, REPAIR_UNAVAILABLE, type RepairNearby, type RepairPlace } from "./lib/repair.ts";
import { loadPlaces, placesSaid, placesToSee, readPlacesLayer, savePlacesLayer, sightsForGo, PLACES_NONE, PLACES_PAGE, PLACES_UNAVAILABLE, type PlaceFilter, type SightPlace, type SightResult } from "./lib/places.ts";
import { CAMPSITES_UNAVAILABLE, readCampsitesLayer, saveCampsitesLayer } from "./lib/campsitesPref.ts";
import { FoodOverlay, PlacesSheet, RepairSheet, RepairStandsOverlay } from "./app/PlacesSheets.tsx";
import type { Crossing, FerryActionFor } from "./lib/ferries.ts";
import { BoundaryStones, Ferries, GhostBikes, ghostRowsNear, PlanetWalk, TimeZones, Wilderness } from "./app/wildernessNear.ts";
import { closeStopCard, openStopCard, setStopCardFrame } from "./app/mapOverlay.ts";
import { ADD_AS_STOP, ADD_TO_ROUTE, ROUTE_HERE, type StopActionFor, type StopCardWords } from "./lib/stopCard.ts";
import { setTrip } from "./lib/zones.ts";
import { foodWords, nearbyWords, repairWords, sightWords } from "./lib/stopWords.ts";
import { foodSpotPlaces, metroSpotPlaces, rackSpotRows, repairSpotPlaces, sightSpotPlaces, SPOT_NEAR_M, spotFarLine, spotNearby, waterSpotPlaces, type SpotRow } from "./lib/spotNearby.ts";
import { useSpotPins } from "./app/spotPins.ts";
import { RacksOverlay, useRackPins } from "./app/rackOverlay.ts";
import { RACK_AT_M, endAtRackSaid, endAtRackText, endWasPicked, nextRack, nextRackText, parksBike, pickedAfterMove, pickedAfterPick, rackAt, rackRunAfter, rackWords, type RackRun, loadBikeParking, rackOffer, rackPlaceName, rackPoint, racksNear, rideToRackText, type BikeRack, type RackNear } from "./lib/bikeParking.ts";
import bikeParkingUrl from "./amenity-data/bike-parking.json?url&no-inline";
import { useSeeEveryone } from "./app/useSeeEveryone.ts";
import { ScenicOverlay } from "./app/ScenicOverlay.tsx";
import { IntervalsOverlay, useIntervals } from "./app/IntervalsOverlay.tsx";
import { SurveyOverlay, useSurveySpots } from "./app/SurveyOverlay.tsx";
// The Campsites layer: loaded the first time its switch is on.
const PlacesOverlay = later(() => import("./app/PlacesOverlay.ts").then((m) => m.PlacesOverlay));
const CampsitesOverlay = later(() => import("./app/CampsitesOverlay.ts").then((m) => m.CampsitesOverlay));
// The same file for a ride's or Roam's Detour, with the layer off too: each fetches it as it opens.
const loadCampsitesToRide = () => import("./lib/campsites.ts").then((m) => m.loadCampsitePlaces(campsitesUrl)).catch(() => null);
// A survey spot's card: loaded when a spot first opens (the first-load budget), then kept mounted by <Once>.
const SurveyCard = later(() => import("./SurveyCard.tsx").then((m) => m.SurveyCard));
import { loadSurveyMine, spotsNear, spotsPassed, readSurveyLayer, saveSurveyLayer, surveyCountText, surveyRun, surveyRunNext, surveyRunProgress, SURVEY_SIGN_IN, SURVEY_UNAVAILABLE, type SurveyMine, type SurveyRun, type SurveySpot } from "./lib/surveySpots.ts";
import { intervalsAtLeast, intervalsStatusText, readIntervalsLayer, readIntervalsMinutes, saveIntervalsLayer, saveIntervalsMinutes, type IntervalsMinutes } from "./lib/intervals.ts";
import { readScenicLayer, saveScenicLayer, scenicShown, scenicStatus } from "./lib/scenicLayer.ts";
import {
  findingSaid,
  requestNearest,
  searchNearest,
  NEAREST_STALE,
  NO_FIX_YET,
  STILL_SEARCHING,
  type Found,
  type Nearby,
  type NearestFrom,
  type NearestKind,
} from "./lib/nearest.ts";
import { AppStatusBar, useAppStatus, useServerStatusLine } from "./InstallableApp.tsx";
import { OFFLINE_LAST_ROUTE, OFFLINE_SAID, offlineLine } from "./lib/appWorker.ts";
import { installedApp } from "./lib/installedApp.ts";
import { keepLastRide, keepRoute, keptAnswerFor, keptRoutesSquares, sweepKept } from "./lib/offlineKeep.ts";
import type { RouteMemory } from "./lib/routeMemory.ts";
import { askedKey, savedOpening, standingIn, type StandIn } from "./lib/standIn.ts";
// Go and Plan's "Fallback map is out of date": loaded only when a kept map is (the first-load budget).
const RegionPackNotice = later(() => import("./RegionPackNotice.tsx").then((m) => m.RegionPackNotice));
const RouteMapOffer = later(() => import("./RouteMapOffer.tsx").then((m) => m.RouteMapOffer));
import { KEEPING_SAID, keepOffered, keepSaid, keptPlanKey, offlineRouteNotice, routeTitle, type KeptRoute } from "./lib/offlineRoutes.ts";
import { anyKept, askPersist } from "./lib/offlineRouteStore.ts";
// My routes: nothing of it shows until its button is pressed, so loaded after the first screen (the first-load budget).
const YourRoutes = later(() => import("./YourRoutes.tsx").then((m) => m.YourRoutes));
import { asKept, namesToKeep, rideAfterImport, type Ride } from "./lib/gpxEdit.ts";
import { followLine } from "./lib/gpxMatch.ts";
import { fetchHazards, type HazardCollection } from "./lib/massHazards.ts";
import { visibleCentreOffset } from "./lib/visibleCentre.ts";
import { NARROW, useLongerThan, useMinute, useNarrow, useSettled } from "./app/hooks.ts";
import { useHere } from "./app/useHere.ts";
import { leaveNowArriveMs } from "./lib/arrival.ts";
import { routeLightMarks, sameLightMarks, type LightMark } from "./lib/lightTimes.ts";
import { fitStart, offersStartTime, startMs } from "./lib/startTime.ts";
import { LoopWays, PlanTips, PointsSection, RideSection } from "./app/Planner.tsx";
import { characterKey, dialogShown, keyFreeAt, planKeyFor, planKeySaid, pointRowAt, readPlanKeys, stepPoint, writePlanKeys, type PlanKey } from "./lib/planKeys.ts";
import { ElevationChart, RouteSection, SheetTime, startWords, type Status } from "./app/RoutePanel.tsx";
import { REPORTS_WHERE, openCount, outstandingSaid, report311Log } from "./lib/report311Log.ts";
import { EditRouteSheet, FoodChips, FoodSheet, GpxSheet, RoutesSheet, LayersSheet, NearestSheet, RideSheet, RideTypeButton, SettingsSheet, SuggestSheet } from "./app/PopupSheets.tsx";
import type { SheetNav } from "./app/Sheets.tsx";
import { FallbackNote, GoAddStop, GoRouteCard, GoSheet, GoTopBar, LocateButton, ModeSwitch, PlanMapChips, SheetHandle, type GoSheetSize } from "./app/Go.tsx";
import { useSharedLaunch } from "./app/sharedLaunch.ts";
import { NearestFinder } from "./lib/nearestFinder.ts";
// Bikeshare's stations, in a fold of their own: on first use (the first-load budget).
const NearbyStations = later(() => import("./NearbyStations.tsx").then((m) => m.NearbyStations));
import { Fold } from "./Sidebar.tsx";
import { BACK_LABEL, POPUP_VIEWS, ROUTE_FOLD_GROUP, SHEET_TITLES, backFrom, openOnto, type Opened } from "./lib/sidebar.ts";
import { announceLevel, readAnnounceChoice, saysExtra, writeAnnounceChoice, type AnnounceChoice, type AnnounceLevel } from "./lib/announceLevel.ts";
import { letterKeyIndex, letterPlaces, placeLetter, type LetteredPlace } from "./lib/letteredPlaces.ts";
import { detourShownSaid, frameAround, rideOpenPadding } from "./lib/showOnMap.ts";
import { FIRST_ANSWER_PINS, endingLapses, keepOptions, keepsFirst, optionName, optionPins, optionReplaySaid, optionSaid, optionsKey, pickedOption, replayFor, replaysFirst, sentPlanKey, stationlessUnavailable, type FirstAnswer, type KeptOptions } from "./lib/bikeshareOptions.ts";
import { GO_LOCATION_OFF, goStartSaid, GO_START_UNAVAILABLE, ROAM_LOCATION_OFF, goStartNone, GO_PICK_LOOK_MS, goHereStart, goRough, goRoughAgain, goRoughTriesAfter, GO_ROUGH_AGAIN_MS, GO_ROUGH_TRIES, GO_FOLLOW_MS, goFollowTo, goBackInViewLooks, goOutsideLooksAgain, goWarmDue, goPickStart, goDestinationLocating, goDestinationNeedsStart, goPickAction, goPlaceName, goStartLine, YOUR_LOCATION, goTapRoutedSaid, goTapSetsEnd, goPressLocatingSaid, goPressNeedsStartSaid, goDestinationNeedsStartBecause, goPressNeedsStartBecause, GO_PRESS_LOCATING_SAY_MS, hasPlanLink, laterMyGoApplies, mapEditsLocked, modeSaid, openingMode, readLastReview, readTabMode, reopenReview, shouldAskGoStart, switchModes, writeLastReview, writeTabMode, type AppMode, type GoStart } from "./lib/appMode.ts";
// The phone's planner for no signal (lib/offlinePlan.ts) and the kept fallback maps (lib/regionPack.ts) load when
// first needed, so they stay out of the first load's size budget; `offlineLib` is the planner once it is in.
type OfflinePlanLib = typeof import("./lib/offlinePlan.ts");
let offlineLib: OfflinePlanLib | null = null;
const loadOfflinePlan = () => import("./lib/offlinePlan.ts").then((m) => (offlineLib = m));
setKeptDocks((path) => loadOfflinePlan().then((m) => m.keptDocks(path)));

// The last few routes, for Undo: loaded with the first route there is to remember (the first-load budget).
let memory: RouteMemory | undefined;
const loadMemory = () => import("./lib/routeMemory.ts").then((m) => (memory ??= new m.RouteMemory()));

// Ride mode, its graphs and its detours: loaded on first use, and once the map has drawn. What App needs at Start (the
// voice's unlock inside the press, the start and end sentences) is in rideStart.ts. A Start or Resume before the code
// is in waits for it (beginRide, resumeLeft), so a ride never shows without its screen.
const RideMode = later(() => import("./RideMode.tsx").then((m) => m.RideMode));
// From Ride mode's own code, so a ride that ends with no signal has its summary already.
const RideSummaryCard = later(() => import("./RideMode.tsx").then((m) => m.RideSummaryCard));
/** A simulated ride as the ride screen starts it (lib/simWindow.ts): kept nowhere. */
const simStart = ({ ride }: SimRide) => {
  const leg = rideLegOf(ride.route, ride.points, ride.loop);
  const whole = leg.trip ? { points: ride.points, loop: ride.loop, preset: ride.route.preset as PresetId, wholeTrip: true } : null;
  return { ...ride, ...leg, whole, n: 1 };
};
// A stop's read-only card in Go and an opened link (Stephen 2026-12-13), Ride's own card on first use.
const StopCard = later(() => import("./RideStopCard.tsx").then((m) => m.ViewStopCard));
const ReviewMode = later(() => import("./ReviewMode.tsx").then((m) => m.ReviewMode));
import type { ListKey } from "./lib/review.ts";
import { MY_GO_NOT_SAVED, MY_GO_SAVED, MY_GO_SAVED_DEVICE, fetchMyGo, forgetAccountCopies, readStartMyGo, saveAccountCopy, saveDeviceMyGo, saveMyGo, type Home, type MyGo } from "./lib/myGo.ts";
import { optionChosenSaid, transitOf, withTransitOption, type TransitPick } from "./lib/transit.ts";
import { nativeBridge, nativeShareNavigator, rideGeoEnv } from "./lib/nativeShell.ts";
import { AVOID_STAIRS_EVENT, readAvoidStairs } from "./lib/avoidStairs.ts";
import { firstTripOf, maxPointsFor, nextLegPoints, stopsAsTrips, stopsLeftOf, type StopsLeft } from "./lib/tripStops.ts";
import { leftRideBike } from "./lib/rideResume.ts";
import { backOnBike, movedPickup, nextDockSaid, pickupChangedSaid, type LeftBike, type WatchedDock } from "./lib/dockWatch.ts";
import { TRIP_GONE_SAID, checkedTripOf, lateSaid, switchSaid, switchTo, tripChecked, tripVerdict, type CheckedTrip } from "./lib/tripCheck.ts";
import { REST_ANYWAY_MS, REST_EARLY_MS, REST_READY_MS, RIDE_REST_FINDING, fixedRide, keepsLine, legDials, restClosedSaid, restRequest, rideLegOf, rideNowDials, shareBikeOf, rideTripOf, rideable as rideableRoute, walksLine, type RestAnswer, type RideTrip } from "./lib/rideTrip.ts";
import { FALLBACK_MODE, FALLBACK_OFF, rideTooLong } from "./lib/navigate.ts";
import { installState } from "./lib/installOffer.ts";
import { fetchMe, NO_ME, type Me } from "./lib/stressEditor.ts";
import { reloadFavorites, useFavoriteRides } from "./lib/favoriteRides.ts";
import { parseRidePlaces, setRidePlaces, setRideSpot } from "./lib/ridePlaces.ts";
import { layersKept, layersSignedOut, maps, readView, reloadLayers, rideLayers, viewAtLoad, type Layers } from "./lib/mapViews.ts";
import { useMapViews } from "./app/useMapViews.ts";
import { goRide, matchingOwn, ownNow, ownSetup, reloadOwn, setGoOwn, setGoRide, useOwnRideTypes, type OwnRideType } from "./lib/ownRideTypes.ts";
import { takesGoDefault, type GoDefault } from "./lib/rideTypeCards.ts";
import { ACCOUNT_SETTINGS_USED, applyToDevice, deviceSettings, fetchSettings, planFromSetting, retryUntil, sameSettings, saveSettings, saveUnitsUnsynced, SAVE_SETTLE_MS, setUnitsPending, signInLate, unitsPending, type SettingsDoc } from "./lib/accountSettings.ts";
import { HOME_KEPT, HOME_MOVED, answerHomeOffer, deviceHome, homeOffer, type HomeOffer } from "./lib/homeMove.ts";
import { FULL_HEADING, OPENED_FIXED_SAID, OPENED_SAID, SAVED_SAID, SAVE_FAILED, UNCHANGED_SAID, UPDATE_ROUTE, VERSION_SAID, defaultRouteName, differenceLine, differsTooMuch, directionsLine, gpxSave, afterDelete, afterRename, planSave, saveAsVersion, saveRoute, savedAnswer, savedLine, tooFarToPlan, versionOf, withTodaysDirections, withoutOldClosures, type OpenSaved, type RoomProposal, type SaveBody, type SavedRoute, type SavedSummary } from "./lib/savedRoutes.ts";
import { DRAFT_UNREACHABLE, draftLeft, saveDraft, type OpenDraft } from "./lib/drafts.ts";
import { checkClosures, closedStretches, closureLead, reroutedSaid, spliceDetours, type Closure, type CheckFor } from "./lib/closureCheck.ts";
import type { Planner, WorstStretch } from "./lib/worstStretches.ts";

import { NO_ALERTS, ROUTE_WEATHER_MS, weatherPoints } from "./lib/weather.ts";
import { countUse } from "./lib/usage.ts";
import { useWeather } from "./useWeather.ts";
import { WeatherLines } from "./WeatherLines.tsx";
import { useRideHours } from "./useRideHours.ts";
import { keepRideMaps, useRideMaps } from "./useRideMaps.ts";
import { WeatherLead } from "./WeatherLead.tsx";
import { areaOf, fileNeedsIce, ICE_FIRST_WAIT_MS, iceFirstLine, soonOrNull, iceLevelFor, savedNeedsIce, type IceMode, type WinterHeld } from "./lib/winterRoute.ts";
import { iceOffDials, iceOffRestores, iceUndoHolds, type IceUndo } from "./lib/iceUndo.ts";
import { downloadText, trackGpx, verbatimDownload, verbatimFileName } from "./lib/gpxVerbatim.ts";
import { readGpx } from "./lib/gpxImport.ts";
import { GPX_SAID_OPENED, GPX_SAID_ROUTE, GPX_SAID_TRACK, downloadCourse, downloadGpx, routeGpxFile, sendCourseToGarmin, sendCourseToWahoo, type FileFormat, type Said } from "./GpxPanel.tsx";
import type { DeviceProfileId } from "./lib/deviceProfiles.ts";
import { LEAD_PARAM, RIDE_PARAM, SHARED_GONE, SHARED_INPUTS_ONLY, SHARED_TOO_LONG, SHARED_OPENED, SHARED_PATH, SHARED_REVOKED, SHARED_REVOKED_ERROR, SHARED_EXPIRED_ERROR, SHARED_UNREAD_ERROR, SHARE_KEEP_DEFAULT, SHARE_RIDE_WAIT, BROADCAST_NO_LEAD, BROADCAST_RIDE_FAILED, BROADCAST_RIDE_NO_LEAD, BROADCAST_SHARE_FAILED, asRideLink, leadKeyFrom, gpxShareFile, keepFields, newSharedId, previewImageOk, readShared, rideLinkFrom, sharedBody, sharedIdFrom, storeShared, withSharedId, type ShareKeep, type SharedRoute } from "./lib/sharedRoutes.ts";
import { ClosureDialog, type ClosureAsk } from "./ClosureDialog.tsx";
import { StartOnComputerDialog } from "./StartOnComputerDialog.tsx";
import { FullAccountDialog } from "./FullAccountDialog.tsx";
import { SameRideDialog } from "./SameRideDialog.tsx";
const BroadcastQrDialog = later(() => import("./BroadcastQrDialog.tsx").then((m) => m.BroadcastQrDialog));
import { BroadcastJoinDialog, type JoinAsk } from "./BroadcastJoinDialog.tsx";
import { joinActions, joinKey, joinLine, joinShown, joinTitle, keepJoinShown, showJoin, type JoinAction } from "./lib/broadcastJoin.ts";
import { canSendToGarmin, handGpx } from "./lib/sendToGarmin.ts";
import { leftCarriesOn } from "./lib/carryOn.ts";
import type { FromStation } from "./lib/stationQuiet.ts";
import { ResumeRideDialog } from "./ResumeRideDialog.tsx";
import type { OnwardState } from "./lib/onward.ts";
import { forgetLeftRide, keepLeftRide, keepLeftRideStation, keepLeftRideLeads, leftRide, leftRidePast, resumedBroadcast, resumesQuietly, type RideReplans } from "./lib/rideResume.ts";
import { NoteDialog, noteSaid, noteTooLongSaid, notesFullSaid, type NoteAsk } from "./NoteDialog.tsx";
import { KIND_ICON, MAX_NOTES, PAGE_NOTES, noteIcon, notesFit, type NoteIcon, type NoteKind, type RouteNote } from "./lib/routeNotes.ts";
import { StopNameDialog, type StopNameAsk } from "./StopNameDialog.tsx";
import { editStop } from "./lib/stopEdit.ts";
import { LOAD_ROUTE, keptChoice, withFollow, withGpxChoice, type GpxChoice } from "./lib/loadRoute.ts";
import { SIMULATE_RIDE, askBeforeStart, looksLikePhone, rememberStartAnyway, simulatesRides } from "./lib/startOnComputer.ts";
import { openSimWindow, simNow, type SimRide } from "./lib/simWindow.ts";
import type { ShareCardSource } from "./ShareCardDialog.tsx";
import { EMBED_LAYERS, embedPressed } from "./lib/embedCode.ts";
const WeatherSheet = later(() => import("./WeatherSheet.tsx").then((m) => m.WeatherSheet));
// The ice and snow card (2026-12-06): on the few days it shows, so loaded then (the first-load budget).
const IceCard = later(() => import("./IceCard.tsx").then((m) => m.IceCard));
// Asked before a long plan starts (the owner, 2027-01-01), with its weather check.
const loadIceFirst = () => import("./IceFirstDialog.tsx");
const IceFirstDialog = later(() => loadIceFirst().then((m) => m.IceFirstDialog));
const WinterMarks = later(() => import("./app/WinterMarks.ts").then((m) => m.WinterMarks));
// Load route's popup: nothing of it shows until its button is pressed, so loaded then (the first-load budget).
const LoadRouteDialog = later(() => import("./LoadRouteDialog.tsx").then((m) => m.LoadRouteDialog));
/** Plan's card for a trip over 124 mi, planned on the server while the page may be closed (lib/longTrips.ts). */
const LongTripCard = later(() => import("./app/LongTripCard.tsx").then((m) => m.LongTripCard));
const StartRoutes = later(() => import("./app/StartRoutes.tsx").then((m) => m.StartRoutes));
const ShareCardDialog = later(() => import("./ShareCardDialog.tsx").then((m) => m.ShareCardDialog));
// Check a route (Plan, an opened file only): loaded on first use, its module with it.
const CheckRoute = later(() => import("./CheckRoute.tsx").then((m) => m.CheckRoute));
// The stretch picked on Plan's chart (ChartStretch.tsx, Plan experience item 5): loaded on first use too.
const ChartStretch = later(() => import("./ChartStretch.tsx").then((m) => m.ChartStretch));
import { usableProfile } from "./lib/profileChart.ts";
import { bypassFor, bypassPlanKey, bypassSaid, toggleBypass, type Bypass } from "./lib/closureMap.ts";
import { BARRIER_PRESETS, NO_BARRIERS, barrierAvoidFor, barrierAvoidPoints, barrierAvoidSaid, toggleBarrierAvoid, type BarrierAvoid } from "./lib/barriers.ts";
import { permitsShown, readPermitsLayer, savePermitsLayer } from "./lib/permitLayer.ts";
// Plan's "?" sheet of its keys.
const PlanKeysDialog = later(() => import("./PlanKeysDialog.tsx").then((m) => m.PlanKeysDialog));
const RideGroup = later(() => import("./RideGroup.tsx").then((m) => m.RideGroup));
const RoamMode = later(() => import("./RoamMode.tsx").then((m) => m.RoamMode));
import { RideGuard } from "./RideGuard.tsx";
import { OPEN_LINK_ASK, leaveWay, watchOpenLinks } from "./lib/rideLinks.ts";
import { BACK_TO_ROAM, ROAM_BROADCAST_NOT_READY, ROAM_BROADCAST_ON, ROAM_BROADCAST_TEXT, ROAM_BROADCAST_TITLE, ROAM_ENDED, ROAM_STARTED, STILL_ROAMING_SAID, roamLink, roamLinkFrom, type RoamMap } from "./lib/roam.ts";
import { BikeshareDocksOverlay, type DocksReport } from "./BikeshareDocks.tsx";
import { KNOWN_OPERATORS, docksOn, docksStatus, mergeOperators, operatorsToAsk, readOperatorChoices, saveOperatorChoices, type OperatorInfo, setKeptDocks } from "./lib/bikeshareDocks.ts";
import { SaveRoute } from "./SaveRoute.tsx";
import { language, planLanguageAttributes } from "./lib/i18n.ts";
import { PlanEnglish } from "./lib/planScope.ts";
import { feedbackDetails } from "./lib/feedback.ts";
import { mapDataDay } from "./lib/dataAge.ts";
import { FerryCheck } from "./FerryCheck.tsx";
import { setAtvTrailsReady } from "./lib/atvTrails.ts";
import { FeedbackBox } from "./FeedbackBox.tsx";
import { findShell } from "./lib/nativeShell.ts";
import { project as projectOnRoute, SAME_RIDE_EDITED_LEAD, editedFromNext, wasRideSent, BROADCAST_FOLLOWING, BROADCAST_NO_KEY, consentFor, followsWithoutKey, asksSameRide, forgetAnsweredHere, isOwnSecret, isRideLink, isRideLinkType, markOwnSecret, markRideSent, newRide, planSecrets, presetSecret, rideLeadFor, ridePlanKey, rideSecretOf, leadConsent, leaderKey, newToken, opensIntoRide, rideOf, sharedAfterRide, type PlanSecrets, type RideLinkType } from "./lib/rideGroup.ts";
import { newRideSecret, secretFrom, withSecret, withoutSecret } from "./lib/rideSeal.ts";

/** Check a route's calmer way round a stretch: the route alone, no routes to choose from (review speed-5). */
const planCalmer: Planner = (ends, ridePreset, calmDials) => requestRoute(ends, ridePreset, { dials: calmDials, routeOnly: true });


// Before the map adds the stress source (MapView, after its first probe).
// With Ride mode's kept tiles behind the network, for dead spots (lib/corridorStore.ts).
registerStressProtocol(maplibregl, undefined, corridorStress);

/**
 * One entry of the undo history: the points as they were, and, for an edit
 * that also changed the ride type or the opened file (a GPX import, or Clear
 * of an imported plan), those too, so undo takes the whole edit back.
 */
type Snapshot = PlanSnapshot<LonLat[], Ride>;

/** The plan the drawn route answers, for Plan mode's Reset, its change summary and its per-leg details (v0.7.0). */
type Drawn = DrawnPlan<Ride> & { route: RouteResponse; loop: boolean; pins: Pins; transitPick: TransitPick | null };

/** What the scheduler's request after a route answers: Go's neighbours, or a saved route's quiet requests alone. */
type AfterAnswer = NeighboursResult | { ok: true; savedOnly: true };
const SAVED_ONLY: AfterAnswer = { ok: true, savedOnly: true };

interface Plan {
  points: LonLat[];
  preset: PresetId;
  confirmLong: boolean;
  dials: Dials;
  /** The ride as the rider set it, and its dials' key (App's routeKey): what Plan mode's Reset goes back to. */
  ride?: Ride;
  dialsKey?: string;
  /** Plan mode's Route button asked for it (v0.7.0): its answer says what changed. */
  pressed?: boolean;
  /** The stations and the transit option chosen with it: Reset puts them back too. */
  pins?: Pins;
  transitPick?: TransitPick | null;
  /** Go (v0.7.0, "Faster routing"): the first good route at once, then its full plan (lib/progressive.ts). */
  quick?: boolean;
  /** The rider's choice on the ice card as this was asked: `dials.ice` is that choice at the weather's level. */
  iceMode?: IceMode;
  /** The route planned for this very request a little while ago (lib/routeMemory.ts), shown instead of planning again. */
  kept?: RouteResponse;
}
/** The route on the screen, or left, standing in for its plan, with the ice card's choice it was asked with. */
type Routed = StandIn<RouteResponse> & { iceMode?: IceMode };

// The plan's fragment as opened: the address's, or the one kept over a sign-in or a visit to another page.
const OPENED_HASH = planToOpen(tabSession(), window.location.hash);
const initialPlan = decodePlan(OPENED_HASH);
// The link's via points (v0.7.0, lib/pointKinds.ts): an older link has none, so every point is a stop.
VIA_MARKS.markAt(initialPlan.points, initialPlan.vias);
// And its legs drawn in Plan's manual mode (v0.9.1); an older link has none.
VIA_MARKS.markDrawn(initialPlan.points, initialPlan.drawn);
// And its stops' own names (2026-10-24); an older link has none.
VIA_MARKS.nameAt(initialPlan.points, initialPlan.names);
// And their icons (2026-11-10).
VIA_MARKS.iconAt(initialPlan.points, initialPlan.icons);
// And their details (2026-12-13).
VIA_MARKS.detailsAt(initialPlan.points, initialPlan.details);
// And its start or end asked for exactly where it is (`ex`, 2026-12-14); an older link has none.
VIA_MARKS.markExact(initialPlan.points, initialPlan.exact);

// Go or Plan (lib/appMode.ts; the owner's choices 1 and 2 of 2026-10-11): the tab's own view, else Plan for a
// link with a plan in it on a wide screen, else by screen size: Plan on a computer, Go on a phone.
const START_MY_GO = readStartMyGo();
/** A Go sheet's way back: to the map and the Go sheet, not a planner it does not show. */
const GO_CLOSE_LABEL = t("Close");
/** Go's early start (v0.7.0, "Faster routing" step 4) asks only for trips up to this straight-line length (25 mi). */
const GO_EARLY_MAX_KM = 40;
/** The top search result is asked for early once it has stayed the top this long, not while the rider types on past it. */
const GO_EARLY_SETTLE_MS = 400;
/** A fresh location this far (about 80 ft) from the last one lists the places near you again from it. */
const MOVED_M = 25;
const PLAN_LINK = hasPlanLink(window.location.hash) || initialPlan.points.length > 0;
const OPENING = openingMode({ tab: readTabMode(), planLink: PLAN_LINK, wide: !window.matchMedia(NARROW).matches });
// Go with nothing linked starts on My Go's ride type (the rider's saved settings, used as they are), or one of the
// rider's own ride types (lib/ownRideTypes.ts), made Go's from the ride type list: its ride type and every slider.
function goStartsWith(ride: PresetId | null): { preset: PresetId; dials: Dials } | null {
  const { list, goOwn, goEbike } = ownNow();
  const own = list.find((o) => o.id === goOwn);
  // Its own ride type, even where My Go's ride is another (it was saved again on another base since).
  if (own) return ownSetup(own);
  if (!ride) return null;
  const id = goRide(ride, goEbike);
  return { preset: partsOf(id).preset, dials: rideStart(id) };
}
const GO_START = OPENING.mode === "go" && !PLAN_LINK ? goStartsWith(START_MY_GO.myGo.ride) : null;
// A spot link (`#at=lon,lat`, a rider suggestion's Discord post): the map opens there.
const OPEN_AT = atFromHash(window.location.hash);
// Without a spot in the link, the map opens near the rider's last location (lib/openingView.ts), with last visit's
// areas, so it neither opens on DC nor holds the spot outside its pan limits.
restoreAreas();
holdLinked(OPEN_AT ? [OPEN_AT, ...initialPlan.points] : initialPlan.points);
const OPEN_NEAR = OPEN_AT ? null : readLastSpot();
// A shared route's link (v0.7.0, "share the identical route"; lib/sharedRoutes.ts): the exact line it names is
// read before the link's first plan is answered, so the line opens unchanged rather than planned again.
// A link opened at its preview path (`/s/<id>`) or sent on from it (`/?route=<id>`) names the id there; the address
// then becomes the page's own, so a link copied later is the plan's, not the old shared one.
const SHARED_ID = sharedIdFrom(window.location.hash, window.location.search, window.location.pathname);
// Shared as a ride (Share ride; lib/sharedRoutes.ts RIDE_PARAM), not only as a route.
const SHARED_RIDE = SHARED_ID !== null && rideLinkFrom(window.location.hash, window.location.search);
// A ride link's leader (Share ride or Broadcast, 2026-10-22): the key that names the sharer's dot, followed on the map.
const SHARED_LEAD = SHARED_RIDE ? leadKeyFrom(window.location.hash, window.location.search) : null;
// The ride's secret a link shared as a ride carries (lib/rideSeal.ts): its dots, alerts and path are sealed end to end.
const SHARED_SECRET = SHARED_RIDE ? secretFrom(window.location.hash) : null;
// That link itself, as opened (before the address becomes the page's own): those following pass it on, by Broadcast or
// its QR code, so all who open it follow the same leader (Stephen 2026-10-26: "allow participants to share that same code").
const SHARED_LINK = SHARED_RIDE && SHARED_LEAD ? passedOnLink(window.location) : null;
if (SHARED_ID && (window.location.pathname.startsWith(SHARED_PATH) || new URLSearchParams(window.location.search).has("route"))) {
  const query = new URLSearchParams(window.location.search);
  query.delete("route");
  window.history.replaceState(window.history.state, "", `/${query.size ? `?${query}` : ""}${window.location.hash}`);
}
// Back from Garmin's consent page (lib/garminLink.ts): read once and taken off the address, so Settings opens and
// says what happened, and a reload says nothing.
const GARMIN_RETURNED = garminReturnFrom(window.location.search);
if (new URLSearchParams(window.location.search).has(GARMIN_RETURN_PARAM)) {
  window.history.replaceState(window.history.state, "", `${window.location.pathname}${withoutReturn(window.location.search)}${window.location.hash}`);
}
// Back from Wahoo's consent page (lib/wahooLink.ts), likewise.
const WAHOO_RETURNED = wahooReturnFrom(window.location.search);
if (new URLSearchParams(window.location.search).has(WAHOO_RETURN_PARAM)) {
  window.history.replaceState(window.history.state, "", `${window.location.pathname}${withoutReturn(window.location.search, WAHOO_RETURN_PARAM)}${window.location.hash}`);
}
// A broadcast from Roam (Stephen 2026-10-22): the link names a ride with no route and its leader; one who opens it
// follows the leader's dot, read once here (the plan's own fragment is written over it later).
const ROAM_FOLLOW = roamLinkFrom(window.location.hash);
// A Group Ride plan link's secret (lib/rideSeal.ts), read once here likewise: not a broadcast's.
// From the plan as opened, so one kept over a sign-in keeps its secret too.
const PLAN_SECRET = SHARED_RIDE || ROAM_FOLLOW ? null : secretFrom(OPENED_HASH);
// Whether the page made that secret itself on this device (before a reload, in another tab, a sign-in or a visit to another page), not a link.
const PLAN_SECRET_OWN = PLAN_SECRET === null || isOwnSecret(PLAN_SECRET);
/** The opened link to pass on: its path, the query's own parameters (the line, ride and leader), and its fragment;
 * nothing a messaging app added on the way (its tracking parameters). */
function passedOnLink(at: Pick<Location, "origin" | "pathname" | "search" | "hash">): string {
  const from = new URLSearchParams(at.search);
  const kept = new URLSearchParams();
  for (const name of ["route", RIDE_PARAM, LEAD_PARAM]) {
    const value = from.get(name);
    if (value !== null) kept.set(name, value);
  }
  return `${at.origin}${at.pathname}${kept.size ? `?${kept}` : ""}${at.hash}`;
}
/** A ride's leader: the sharer's token, the key the link names its dot by, and the ride's secret (lib/rideSeal.ts). */
type Lead = { token: string; key: string; secret: string };
let sharedArrived: () => void = () => {};
// Its owner turned the link off: the plan it carries is not planned (the first plan after the wait, and that plan
// again on Try again); the page says so plainly (SHARED_REVOKED).
let sharedRevoked = false;
let revokedPlan: string | null = null;
const SHARED_WAIT: Promise<void> | null = SHARED_ID
  ? new Promise<void>((resolve) => {
      sharedArrived = resolve;
    })
  : null;

/** The points notice for a point outside the map, from a click, a station, or the rider's location. */
/** During a ride the map takes no edits and shows no plan pins (plan Q2: the plan stays as started). */
const NO_POINTS: LonLat[] = [];
/** A loop's plan lines: none drawn by hand (the API plans every leg of a loop). */
const NO_LEGS: number[] = [];
const ignore = () => undefined;

// In the page's language (the language is read once at load: lib/i18n.ts), as Go shows it.
const OUTSIDE_NOTICE = t("That point is outside the area this map covers.");

/** The focus to a part of the points, or with them folded (Plan on a phone) to the ride card's row that opens them. */
const focusPoint = (part: HTMLElement | null | undefined) => (part?.closest("#points-body[hidden]") ? document.getElementById(CARD_POINTS_ID) : part)?.focus();

/** A plan the phone, or a kept route, stands in for: its request, asked again and stopped. */
type StoodInFor = { ask: () => Promise<RouteResult>; body: string; stop?: () => void };

export function App() {
  // The parts loaded on first use start arriving once the map has drawn (app/later.tsx).
  usePreloadLater();
  // The road's panel is asked for at once, not when idle, and stays mounted from then on (closed), as it was before it
  // was split out: a tap or long press then opens it straight away (the first-load budget keeps it out of App, v0.39.0).
  // The route's chart too, so it is in before a route is.
  useEffect(() => {
    void RoadInfoDialog.load().catch(() => undefined);
    void ElevationChart.load().catch(() => undefined);
  }, []);
  const [points, setPoints] = useState<LonLat[]>(initialPlan.points);
  const [preset, setPreset] = useState<PresetId>(GO_START?.preset ?? initialPlan.preset);
  const [dials, setDials] = useState<Dials>(() => GO_START?.dials ?? initialPlan.dials);
  const rideInUse = rideIdOf(preset, dials);
  // Go or Plan (lib/appMode.ts), and why it opened so (a later account My Go may still move it).
  const [mode, setModeState] = useState<AppMode>(OPENING.mode);
  const modeSwitched = useRef(false);
  // The view now, for callbacks kept across renders (a map tap: lib/appMode.ts goTapSetsEnd).
  const modeRef = useRef(mode);
  modeRef.current = mode;
  // The rider's own My Go (lib/myGo.ts): the account's when signed in, this device's when not.
  const [myGo, setMyGo] = useState<MyGo>(START_MY_GO.myGo);
  // Signed in: the account's favorite places (lib/favoritePlaces.ts), read after sign-in; never kept on the device.
  // Null until read: nothing is saved before then, as a save is the whole list and would replace the account's.
  const [favoritePlaces, setFavoritePlaces] = useState<FavoritePlace[] | null>(null);
  const favoritePlacesRef = useRef(favoritePlaces);
  favoritePlacesRef.current = favoritePlaces;
  const favoritesLoading = useRef(false);
  // Saves one at a time, each with the list as it is then (lib/favoritePlaces.ts favoritesSaver).
  const favoritesSaving = useRef<ReturnType<typeof favoritesSaver> | null>(null);
  favoritesSaving.current ??= favoritesSaver(
    (places) => saveFavoritePlaces(window.location.origin, places),
    () => favoritePlacesRef.current,
    (places) => {
      favoritePlacesRef.current = places;
      setFavoritePlaces(places);
    },
    () => announce(FAVORITES_NOT_SAVED),
  );
  const [myGoSaid, setMyGoSaid] = useState("");
  // Go's Home sheet, "Pick on the map": the next tap on the map is Home (lib/homeSet.ts).
  const [homePick, setHomePick] = useState(false);
  const homePickRef = useRef(homePick);
  homePickRef.current = homePick;
  // /api/me's flags: signed in (My Go to the account, the Home chip) and an instance admin (Review).
  const [me, setMe] = useState<Me>(NO_ME);
  // The account's places, kept on this device too while signed in, for a search with no signal (lib/offlineSearch.ts).
  useEffect(() => {
    if (favoritePlaces !== null && me.signed_in) keepFavoritesCopy(favoritePlaces);
  }, [favoritePlaces, me.signed_in]);
  // Review, the third view (lib/appMode.ts switchModes): an instance admin's, or a closures reviewer's.
  // Review (the third mode) is an instance admin's alone: a closures reviewer who is not one marks closures in the road
  // panel, as before, and never sees the mode.
  const canReview = me.can_change_lts;
  // The list Review shows: Suggest's Review button opens the riders' suggestions.
  const [reviewList, setReviewList] = useState<ListKey | undefined>(undefined);
  // Go's sheet on a phone: its smallest (peek: the map gets the screen), half, or all of it.
  const [goSheet, setGoSheet] = useState<"peek" | "half" | "full">("half");
  // The rider and bike weight (OWNER-DECISIONS 313-318): kept apart from `dials`, which
  // the link carries, and added only to the request (planDials).
  const weightStore = useRef<WeightStore | null>(null);
  if (weightStore.current === null) weightStore.current = new WeightStore();
  const [weight, setWeight] = useState<StoredWeight | null>(() => weightStore.current?.load() ?? null);
  // The rider's riding speed for this ride type (lib/ridingSpeed.ts): like the weight, added only to the request.
  const [ridingSpeeds, setRidingSpeeds] = useState(() => readSpeeds());
  // Moved on the slider: this trip's, until the plan is cleared, another is opened or it is made the default.
  const [tripSpeed, setTripSpeed] = useState<TripSpeed | null>(null);
  const ridingSpeed = speedInUse(ridingSpeeds, tripSpeed, rideInUse);
  // The stations the rider chose from the nearest-stations lists (OWNER-DECISIONS 466a), each
  // forgotten when its point moves; added to the request only, never to the link.
  const [stationPins, setStationPins] = useState<Pins>({});
  const stationChoice = useMemo(() => activePins(preset, points, stationPins), [preset, points, stationPins]);
  // Mass Ride's ride size (PLAN items 128, 139) redraws the corker load and is sent too: the route choice prices
  // roads too narrow for it (core.routing choose_by_capacity), so moving it plans again. `routeDials` leaves it out
  // for what does not depend on it (the nearest places).
  const { rideSize, ...routeDials } = dials;
  const routeKey = JSON.stringify(dials);
  // The transit option the rider chose from the list (lib/transit.ts), for this trip only: a new
  // start or end, or another ride type, starts from the quickest again. Request only, never the link.
  const [transitPick, setTransitPick] = useState<TransitPick | null>(null);
  const trip = optionsKey(points, preset);
  // Novice and Nervous's busy stretch to hop past (v0.11.0), set when its transit offer is taken: for that trip only
  // (a new start or end, or another ride type, drops it). Request only, never the link.
  const [noviceHopPick, setNoviceHopPick] = useState<{ trip: string; hop: [LonLat, LonLat] } | null>(null);
  // "Route through anyway" (v0.7.0, lib/closureMap.ts): the closures the rider chose to route through, for this plan
  // (its start and end) only; request only, never the link. Undo takes one back out.
  const [closureBypass, setClosureBypass] = useState<Bypass | null>(null);
  const bypassPlan = bypassPlanKey(points);
  const bypassIds = bypassFor(closureBypass, bypassPlan);
  const bypassKey = bypassIds.join(",");
  // "Go around" on a Cargo or Tandem barrier's mark (lib/barriers.ts): the barriers this plan (its start and end) goes
  // around; request only, never the link. Undo takes one back out.
  const [barrierAvoid, setBarrierAvoid] = useState<BarrierAvoid | null>(null);
  const barrierAvoided = barrierAvoidFor(barrierAvoid, bypassPlan);
  const barrierAvoidKey = barrierAvoided.map((item) => `${item.lon},${item.lat}`).join(";");
  // Go routes round only the closures known to be on, not DDOT's permits, which say a road may be closed (v0.9.1,
  // lib/dials.ts closuresNow); Plan keeps them, for planning a later ride. Start ride and a ride's re-plans set it too.
  const goNow = mode === "go";
  // Possible ice or snow (lib/winterRoute.ts; the owner, 2026-12-06): how likely the ride's weather last read it, held
  // for the area the plan starts in, and the rider's choice on the card (off for this visit). Request only, never the
  // link: the plan is asked with the level, which prices steep descents and bridges.
  const [winterHeld, setWinterHeld] = useState<WinterHeld | null>(null);
  const [iceMode, setIceMode] = useState<IceMode>("full");
  const iceLevel = iceLevelFor(winterHeld, iceMode, points[0], Date.now());
  // Plan asks before a long plan starts (IceFirstDialog.tsx): "checking" the weather, then the question.
  const [iceFirst, setIceFirst] = useState<"checking" | { why: string[]; choose: (mode: IceMode) => void } | null>(null);
  const iceCheck = useRef<object | null>(null);
  const endIceFirst = () => {
    iceCheck.current = null;
    setIceFirst(null);
  };
  // The plan (its points) whose ice was settled before it started: never planned again for its route's own weather, only
  // for a choice on the ice card (iceChosen).
  const iceSettled = useRef(new WeakSet<LonLat[]>());
  const iceChosen = useRef(false);
  // The check is for a plan whose settings changed meanwhile (the account's, arriving): it starts over with them.
  const iceRedo = useRef(false);
  // The area and start time the rider has answered for this visit: not asked again while the level is held.
  const iceAnswered = useRef("");
  const planDials = useMemo(() => {
    const base = withTransitOption(withStations(withSpeed(withWeight(dials, weight), ridingSpeed), stationChoice), preset, transitPick, trip);
    const made = noviceHopPick?.trip === trip && base.noviceLegs ? { ...base, noviceHop: noviceHopPick.hop } : base;
    // Go always plans from now (the owner, 2026-11-13: a start time is Plan's only), as do the docks' ride types.
    const timed = made.startAt && (goNow || !offersStartTime(preset)) ? { ...made, startAt: undefined } : made;
    const now = goNow ? { ...timed, closuresNow: true } : timed;
    const iced = iceLevel ? { ...now, ice: iceLevel } : now;
    const bypassed = bypassIds.length ? { ...iced, closureBypass: bypassIds } : iced;
    return barrierAvoided.length && BARRIER_PRESETS.has(preset) ? { ...bypassed, barrierAvoid: barrierAvoidPoints(barrierAvoided) } : bypassed;
    // eslint-disable-next-line react-hooks/exhaustive-deps -- keyed on the ids' text, not the array
  }, [routeKey, weight, ridingSpeed, stationChoice, preset, transitPick, trip, bypassKey, barrierAvoidKey, goNow, noviceHopPick, iceLevel]);
  // Everything the request is made from, as a key (v0.7.0): in Plan a station or a transit option chosen, a
  // weight or a slider moved, all mark the plan changed until Route or Update route.
  // The key leaves closuresNow out: switching between Go and Plan keeps the route (changeMode), not marked changed.
  // Avoid stairs (Settings, and Walk's own ride settings; lib/avoidStairs.ts) is sent with the ride types that walk on
  // their own, so turning it plans them again.
  const [avoidStairs, setAvoidStairs] = useState(() => readAvoidStairs());
  useEffect(() => {
    const changed = (event: Event) => setAvoidStairs((event as CustomEvent<boolean>).detail === true);
    window.addEventListener(AVOID_STAIRS_EVENT, changed);
    return () => window.removeEventListener(AVOID_STAIRS_EVENT, changed);
  }, []);
  // The fallback maps kept on this phone (lib/regionPack.ts), downloaded again in the background when the map is
  // rebuilt, with no control to press (the owner, 2026-12-14: "Then we need a way to refresh our backup").
  // A kept fallback map out of date and not updated by itself (on mobile data, or an iPhone): Go and Plan ask.
  const [packOutOfDate, setPackOutOfDate] = useState(false);
  useEffect(() => {
    // A simulated ride's clock runs ahead: a download under way in the planner's own window would look given up.
    if (simNow()) return;
    let live = true;
    let stop: (() => void) | undefined;
    let stopOffer: (() => void) | undefined;
    void import("./lib/regionPack.ts").then(
      (m) => {
        if (!live) return;
        stop = m.watchPackUpdates(window, keptRoutesSquares);
        const read = () => setPackOutOfDate(m.packOffer() !== null);
        stopOffer = m.onPackOffer(read);
        read();
      },
      () => {}, // not loaded (offline with no service worker): the next opening checks again
    );
    return () => {
      live = false;
      stop?.();
      stopOffer?.();
    };
  }, []);
  // Run's pace (lib/runPace.ts), kept on this device and sent with Run alone: changing it plans the run again.
  const [runPace, setRunPace] = useState(() => readRunPace());
  useEffect(() => {
    const changed = (event: Event) => setRunPace(paceOf((event as CustomEvent<number>).detail) ?? readRunPace());
    window.addEventListener(RUN_PACE_EVENT, changed);
    return () => window.removeEventListener(RUN_PACE_EVENT, changed);
  }, []);
  const planKey = useMemo(() => {
    // Nor the ice level, which the weather sets and the card's control turns: neither marks Plan's route changed.
    const { closuresNow: _now, ice: _ice, ...keyed } = planDials;
    const run = runs(preset);
    return JSON.stringify({ ...keyed, stairs: (twoPointsOnly(preset) || run) && avoidStairs, ...(run ? { pace: runPace } : {}) });
  }, [planDials, preset, avoidStairs, runPace]);
  // The dials as they are, for Go's early start (v0.7.0, "Faster routing" step 4), which asks before the tap.
  const planDialsNow = useRef(planDials);
  planDialsNow.current = planDials;
  // "Make it a loop" chosen (OWNER-DECISIONS 374): the first point is the start and finish, every later one a stop.
  const loopVias = loopStops(preset, dials.loop);
  // Plan starts as a loop (lib/loop.ts planStartDials): on coming into Plan with no points (opening in it too), and
  // Clear and an empty plan's ride type do the same in their own edits (clearAll, choosePreset). Go has no loop
  // before a destination, so coming into Go with no points takes it off. Only on the change of view, so an Undo or a
  // removal that empties the plan never turns it back on unseen.
  useEffect(() => {
    if (points.length > 0) return;
    if (mode === "plan") setDials((now) => planStartDials(preset, now));
    else if (mode === "go") setDials((now) => (now.loop ? withLoop(now, false) : now));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- on the change of view only
  }, [mode]);
  // Go always plans from now (the owner, 2026-11-13): coming into Go drops Plan's start time, so its Ride settings
  // line never says a time it is not planning for. In Plan, a start that has come and gone falls back to Now.
  const startClock = useMinute(Boolean(dials.startAt));
  useEffect(() => {
    if (!dials.startAt) return;
    if (mode === "go" || fitStart(dials.startAt, startClock) === undefined) setDials((now) => ({ ...now, startAt: undefined }));
  }, [mode, dials.startAt, startClock]);
  // Plan's manual mode (v0.9.1, Stephen 2026-10-19: "a 'manual mode' where you can just route directly"): while
  // on, each point tapped on the map is joined to the one before by a straight line, not a route. Not on a two-point
  // ride type, and not with a loop, where the API plans every leg (core/routing.py `_drawn`): the switch is offered on
  // a loop too, now that Plan starts as one, and turning it on there turns the loop off.
  const [manualOn, setManualOn] = useState(false);
  // Manual mode turned the loop off (P10): its badge says "Loop off." until manual mode goes off.
  const [manualLoopOff, setManualLoopOff] = useState(false);
  const manualOffered = mode === "plan" && !twoPointsOnly(preset);
  const manual = manualOn && manualOffered && !loopVias;
  // The legs drawn by hand, for the map's dashed lines (lib/planLegs.ts).
  const planDrawn = useMemo(() => drawnLegs(points), [points]);
  const manualRef = useRef(manual);
  manualRef.current = manual;
  // Off whenever it is not offered (Go, a two-point ride type) or the loop goes on, so it never comes back on unseen.
  useEffect(() => {
    if (!manualOffered || loopVias) setManualOn(false);
  }, [manualOffered, loopVias]);
  // What the planner answered, and which of its routes to choose from is shown
  // (OWNER-DECISIONS 265): 0 is the answer, the others its candidates.
  const [answer, setAnswer] = useState<RouteResponse | null>(null);
  // The server's sentences in the rider's units order (metric mode, lib/units.ts), once, as the answer arrives.
  const setRoute = useCallback((next: RouteResponse | null) => setAnswer(next === null ? null : unitsFirstDeep(next)), []);
  const [choice, setChoice] = useState(0);
  // Whether the rider chose the route shown (it is then said as chosen, not as planned: the a11y review's N4).
  const [chosen, setChosen] = useState(false);
  // The way round an Avoid-rated junction shown in place of the planned route (OWNER-DECISIONS 335).
  const [aroundAvoid, setAroundAvoid] = useState(false);
  useEffect(() => {
    setChoice(0);
    setChosen(false);
    setAroundAvoid(false);
  }, [answer]);
  const choose = useCallback((index: number) => {
    setChoice(index);
    setChosen(true);
    setAroundAvoid(false);
  }, []);
  // Go's More direct and Calmer (lib/neighbours.ts): asked for once the route shown is final, kept with the answer they
  // are for, and offered after its own routes to choose from, in place of its last ones where the choice is full. The
  // answer itself never changes for them, so its route is not said again and the choice is not reset when they come.
  // `keepRouter`: the routes to choose from the rider had already chosen among when they came, which stay in place.
  const [neighbours, setNeighbours] = useState<{
    answer: RouteResponse;
    preset: PresetId;
    dials: Dials;
    options: NeighbourOption[];
    keepRouter: number;
    /** Asked for in Go, where its two option Starts are buttons of their own and leave the routes chip its rows (S2). */
    go: boolean;
  } | null>(null);
  const kept = useMemo(
    () =>
      neighbours && answer && neighbours.answer === answer
        ? keptNeighbours(answer, neighbours.options, neighbours.preset, neighbours.dials, neighbours.keepRouter, neighbours.go)
        : [],
    [neighbours, answer],
  );
  const neighboursGo = neighbours?.go === true;
  // Go takes the one route found, without the later look's other calm corridors that Plan lists (Stephen, 2026-12-22).
  const goAnswer = useMemo(() => (mode === "go" && answer ? withoutCorridors(answer) : answer), [mode, answer]);
  const picked = useMemo(() => withNeighbours(goAnswer, kept, neighboursGo), [goAnswer, kept, neighboursGo]);
  // A corridor chosen in Plan is not among Go's routes: Go shows the route found.
  useEffect(() => {
    if (goAnswer !== answer && choice >= routesOf(picked).length) setChoice(0);
  }, [goAnswer, answer, choice, picked]);
  // The rider's own route stays the same object when the options come, so nothing keyed on it (the map's fit, its
  // sentence) runs again for them.
  const route = choice === 0 ? shownRoute(answer, 0, aroundAvoid) : shownRoute(picked, choice, aroundAvoid);
  const [routedPoints, setRoutedPoints] = useState<LonLat[]>([]);
  // Whether that route was planned as a loop the rider chose, recorded with its
  // points: during a replan the toggle may already say otherwise, and the GPX
  // names the route shown, not the one asked for (OWNER-DECISIONS 374).
  const [routedLoop, setRoutedLoop] = useState(false);
  const [status, setStatus] = useState<Status>({ kind: "idle" });
  // The id of the plan last sent, by which Plan asks which step it is on (lib/planProgress.ts).
  const [planSent, setPlanSent] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // A plan asked for offline while a route was on screen (P11): the route stayed; it is asked for again once online.
  const [offlineKept, setOfflineKept] = useState(false);
  const [stress, setStress] = useState<StressAvailability>("checking");
  // The map view (lib/mapViews.ts; the owner, 2026-12-26) and the layers the page opens with.
  const bikeshareRide = usesBikeshare(preset) || preset === "bikeshare-transit";
  const [viewStart] = useState(() => {
    const now: Layers = {
      stress: true, water: readWaterPrefs().on, metro: true, marc: true, docks: Object.values(readOperatorChoices(KNOWN_OPERATORS, undefined, false)).includes(true),
      places: readPlacesLayer(), campsites: readCampsitesLayer(), mtb: mtbTrailsOn(), climbs: readClimbsOn(), intervals: readIntervalsLayer(), topo: topoLinesOn(),
      survey: readSurveyLayer(), scenic: readScenicLayer(), permits: readPermitsLayer(),
    };
    const untouched = storedTopoLines() === null && storedMtbTrails() === null && !climbsKept();
    const start = viewAtLoad(readView(), maps.now(), now, preset, untouched, rideLayers.now());
    const layers: Layers = { ...now, ...start.layers };
    setMtbTrails(layers.mtb, { remember: false });
    setTopoLines(layers.topo, { remember: false });
    return { ...start, layers };
  });
  const [stressVisible, setStressVisible] = useState(viewStart.layers.stress);
  const palette = useStressStyle();
  const showHighLanes = useHighStressLanes();
  const showMtbTrails = useMtbTrails();
  // Topo lines (lib/topoLines.ts; 454): the switch's state is shared with the map; whether the server
  // has the archive is asked once, the first time the layer is on.
  const showTopoLines = useTopoLines();
  const [topoReady, setTopoReady] = useState(true);
  const topoAsked = useRef(false);
  useEffect(() => {
    if (!showTopoLines || topoAsked.current) return;
    topoAsked.current = true;
    void topoAvailable().then(setTopoReady);
  }, [showTopoLines]);
  const [rail, setRail] = useState<RailVisibility>({ metro: viewStart.layers.metro, marc: viewStart.layers.marc });
  // The transit layer's stops drawn now (lib/transitStops.ts, once MapView loads it): the road panel's nearby station.
  const transitStops = useRef<() => readonly Station[]>(() => []);
  // The rail stations with no service all day (railClosures.ts): struck through and greyed on the
  // map, and "closed" in their cards and lists; with WMATA's live closures and its badges (a station an
  // alert names, an elevator out). Asked every few minutes while the page is in view, since WMATA's
  // change within the day, and as soon as it is back in view.
  // The timed check goes on the page's shared 5-minute boundaries (lib/sharedTick.ts) with the weather and closures,
  // and rests during a ride or Roam that rides no train or bus (railTimed, set below once the ride is known); a tap on
  // a station still asks (railFresh, MapView's railStatusNow) (the owner, 2026-11-01: battery audit).
  const [railStatus, setRailStatus] = useState<RailStatus>({ stations: [], alerts: [] });
  const railTimed = useRef(true);
  const railFresh = useRef<(maxAgeMs: number) => Promise<RailStatus | null>>(async () => null);
  useEffect(() => {
    const controller = new AbortController();
    let asking: Promise<RailStatus | null> | null = null;
    let askedAt = 0;
    let latest: RailStatus | null = null;
    const ask = (): Promise<RailStatus | null> => {
      asking ??= requestClosures({ signal: controller.signal }).then((status) => {
        asking = null;
        if (controller.signal.aborted) return null;
        // Only an answer counts: a failure is asked again at the next check, the last answer kept.
        if (status === null) return latest;
        askedAt = Date.now();
        latest = status;
        setRailStatus(status);
        return status;
      });
      return asking;
    };
    const check = () => {
      if (document.visibilityState === "hidden" || !railTimed.current || Date.now() - askedAt < RAIL_STATUS_MS - 1000) return;
      void ask();
    };
    railFresh.current = (maxAgeMs) => (railTapAsks(askedAt, Date.now(), maxAgeMs) ? ask() : Promise.resolve(latest));
    check();
    const offTick = onSharedTick(() => {
      // The boundary itself: asked whatever the last answer's age, so the radio wakes once with the others.
      askedAt = Math.min(askedAt, Date.now() - RAIL_STATUS_MS);
      check();
    });
    document.addEventListener("visibilitychange", check);
    return () => {
      controller.abort();
      offTick();
      document.removeEventListener("visibilitychange", check);
    };
  }, []);
  // A station's card asks for the status as it opens, in a ride too, if the last answer is a minute old (the owner,
  // 2026-11-01: "Rail status should remain if someone clicks on the metro or rail station"): answers the card's
  // closed words from it, since the card is drawn before React has the new status.
  const railNow = useRef(rail);
  railNow.current = rail;
  const railStatusNow = useCallback(async (): Promise<((station: Station) => string | null) | null> => {
    const status = await railFresh.current(RAIL_TAP_FRESH_MS);
    if (!status) return null;
    const closures = matchClosures(RAIL_STATIONS, status.stations);
    return (station) => closedReason(station, railNow.current, closures);
  }, []);
  const railClosures = useMemo(() => matchClosures(RAIL_STATIONS, railStatus.stations), [railStatus]);
  const railBadges = useMemo(() => matchAlerts(RAIL_STATIONS, railStatus.alerts), [railStatus]);
  const railClosedReason = useCallback((station: Station) => closedReason(station, rail, railClosures), [rail, railClosures]);
  const railBadgesOf = useCallback(
    (station: Station) => withMetroClosed(railBadges.get(station.id) ?? null, station, rail, railClosures),
    [railBadges, rail, railClosures],
  );
  // The Mass Ride map's federal-land shading (lib/federalLand.ts): the rider's
  // own switch, on by default, and whether its data has arrived.
  const [federalOn, setFederalOn] = useState(true);
  const [federalStatus, setFederalStatus] = useState<FederalStatus>("loading");
  const [federalData, setFederalData] = useState<FederalData | null>(null);
  // Public water and restrooms (lib/waterRestrooms.ts): on by default for every ride type, its
  // switches kept on this device; the data is fetched the first time it is shown.
  const [waterPrefs, setWaterPrefsState] = useState<WaterPrefs>(() => ({ ...readWaterPrefs(), on: viewStart.layers.water }));
  const changeWaterPrefs = (next: WaterPrefs) => {
    setWaterPrefsState(next);
    // A filter changed keeps the rider's own on or off, which a view does not set (app/useMapViews.ts).
    saveWaterPrefs(next.on === waterPrefs.on ? { ...next, on: readWaterPrefs().on } : next);
  };
  const [waterStatus, setWaterStatus] = useState<WaterStatus>("loading");
  const [waterData, setWaterData] = useState<WaterPoint[] | null>(null);
  // The beaches and their tide-line paths (lib/beaches.ts), on a map with Southwest Florida.
  const [beachData, setBeachData] = useState<BeachData | null>(null);
  // One load at a time, shared by the layer and the nearest-water search (which loads it with the layer
  // off too); a load that failed is forgotten, so the next asks again.
  const waterLoad = useRef<Promise<WaterPoint[] | null> | null>(null);
  const ensureWater = useCallback(() => {
    if (!waterLoad.current) {
      setWaterStatus("loading");
      waterLoad.current = loadWaterRestrooms(waterRestroomsUrl).then((data) => {
        if (!data) waterLoad.current = null;
        setWaterData(data);
        setWaterStatus(data ? "ready" : "unavailable");
        return data;
      });
    }
    return waterLoad.current;
  }, []);
  const waterOn = waterPrefs.on;
  useEffect(() => {
    if (waterOn) void ensureWater();
  }, [waterOn, ensureWater]);
  // v0.7.0: repair stands and bike shops (the same file; the stands are drawn with the water layer's switch),
  // and the places to see (their own layer, off by default, kept on this device). Each loaded when first needed;
  // a load that failed is asked again next time.
  const [repairData, setRepairData] = useState<RepairPlace[] | "unavailable" | null>(null);
  // One load at a time, shared by the layer, Go's Repair list and a ride's Detour (which waits on it).
  const repairLoad = useRef<Promise<RepairPlace[] | null> | null>(null);
  const ensureRepair = useCallback(() => {
    if (!repairLoad.current) {
      repairLoad.current = loadRepair(waterRestroomsUrl).then((data) => {
        if (!data) repairLoad.current = null;
        setRepairData(data ?? "unavailable");
        return data;
      });
    }
    return repairLoad.current;
  }, []);
  useEffect(() => {
    if (waterOn) void ensureRepair();
  }, [waterOn, ensureRepair]);
  // Bike racks (lib/bikeParking.ts; Stephen, 2026-11-01): DDOT's in DC, BCDOT's in Baltimore, OpenStreetMap's elsewhere. Drawn with the
  // water layer's switch, and offered by Go near a tapped spot and a route's end. Loaded when first needed.
  const [racksData, setRacksData] = useState<BikeRack[] | "unavailable" | null>(null);
  const racksLoad = useRef<Promise<BikeRack[] | null> | null>(null);
  const ensureRacks = useCallback(() => {
    if (!racksLoad.current) {
      racksLoad.current = loadBikeParking(bikeParkingUrl).then((data) => {
        if (!data) racksLoad.current = null;
        setRacksData(data ?? "unavailable");
        return data;
      });
    }
    return racksLoad.current;
  }, []);
  useEffect(() => {
    if (waterOn) void ensureRacks();
  }, [waterOn, ensureRacks]);
  const racks = Array.isArray(racksData) ? racksData : null;
  // Bikeshare docks and free e-bikes (v0.7.0; BikeshareDocks.tsx): shown while the bikeshare section's switch
  // in Layers is on. It is on by default in the bikeshare ride types and off in the others (the owner, 2026-10-17),
  // each choice kept on this device apart.
  const [docksOperators, setDocksOperators] = useState<OperatorInfo[]>(() => [...KNOWN_OPERATORS]);
  const [docksChoicesByRide, setDocksChoicesByRide] = useState(() => ({
    bikeshare: readOperatorChoices(KNOWN_OPERATORS, undefined, true),
    other: docksOn(readOperatorChoices(KNOWN_OPERATORS, undefined, false), KNOWN_OPERATORS, viewStart.layers.docks),
  }));
  const docksChoices = bikeshareRide ? docksChoicesByRide.bikeshare : docksChoicesByRide.other;
  const [docksReport, setDocksReport] = useState<DocksReport>({ answer: null, asked: false, zoom: 0 });
  const changeDocksChoices = (next: Record<string, boolean>) => {
    setDocksChoicesByRide((all) => (bikeshareRide ? { ...all, bikeshare: next } : { ...all, other: next }));
    saveOperatorChoices(next, undefined, bikeshareRide);
  };
  const onDocksReport = useCallback((report: DocksReport) => {
    setDocksReport(report);
    if (report.answer) setDocksOperators((known) => mergeOperators(known, report.answer!.operators));
  }, []);
  const docksAsk = useMemo(() => operatorsToAsk(docksChoices, docksOperators), [docksChoices, docksOperators]);
  const docksActive = docksAsk.length > 0;
  const [placesOn, setPlacesOnState] = useState(viewStart.layers.places);
  const changePlacesOn = (on: boolean) => {
    setPlacesOnState(on);
    savePlacesLayer(on);
  };
  // Campsites (lib/campsites.ts; the owner, 2026-12-23): one switch in Layers, off by default, kept on this device, and
  // shown in a ride and Roam too; its code and its file are fetched the first time it is on (app/CampsitesOverlay.ts).
  const [campsitesOn, setCampsitesOnState] = useState(viewStart.layers.campsites);
  const [campsitesMissing, setCampsitesMissing] = useState(false);
  const changeCampsitesOn = (on: boolean) => {
    setCampsitesOnState(on);
    saveCampsitesLayer(on);
  };
  const [placesData, setPlacesData] = useState<SightPlace[] | "unavailable" | null>(null);
  const placesLoad = useRef(false);
  const ensurePlaces = useCallback(() => {
    if (placesLoad.current) return;
    placesLoad.current = true;
    void loadPlaces(placesUrl).then((data) => {
      if (!data) placesLoad.current = false;
      setPlacesData(data ?? "unavailable");
    });
  }, []);
  // The Scenic layer (v0.8.0; lib/scenicLayer.ts): one switch in Plan's Layers, off by default, kept on this
  // device. Its covered bridges and viewpoints are Places to see's file, fetched the first time it is shown.
  const [scenicOn, setScenicOnState] = useState(viewStart.layers.scenic);
  // DC permits (v0.9.1; lib/permitLayer.ts): one switch in Plan's Layers, off by default, kept on this device. A permit
  // is never routed round; on, Plan's map draws the ones near the route, dashed.
  const [permitsOn, setPermitsOnState] = useState(viewStart.layers.permits);
  const changePermitsOn = (on: boolean) => {
    setPermitsOnState(on);
    savePermitsLayer(on);
  };
  const changeScenicOn = (on: boolean) => {
    setScenicOnState(on);
    saveScenicLayer(on);
  };
  // The Intervals layer (lib/intervals.ts; the owner, 2026-11-16): one switch in Go's and Plan's Layers, off by default, kept
  // on this device; its file is fetched the first time it is shown.
  const [intervalsOn, setIntervalsOnState] = useState(viewStart.layers.intervals);
  const changeIntervalsOn = (on: boolean) => {
    setIntervalsOnState(on);
    saveIntervalsLayer(on);
  };
  // Its "At least" minutes (the owner, 2026-11-17: "a 3', 5', 8', etc interval stretch"), kept on this device.
  // Survey spots (lib/surveySpots.ts; the owner, 2026-11-25): one switch in Layers, off by default, kept on this device.
  const [surveyOn, setSurveyOnState] = useState(viewStart.layers.survey);
  const changeSurveyOn = (on: boolean) => {
    setSurveyOnState(on);
    saveSurveyLayer(on);
  };
  // The spot whose card is open, the spots still to answer after a ride (one card after another), and the rider's count.
  const [surveyOpen, setSurveyOpen] = useState<SurveyRun>(() => surveyRun([]));
  const [surveyMine, setSurveyMine] = useState<SurveyMine | null>(null);
  const [intervalsMinutes, setIntervalsMinutesState] = useState<IntervalsMinutes>(() => readIntervalsMinutes());
  const changeIntervalsMinutes = (minutes: IntervalsMinutes) => {
    setIntervalsMinutesState(minutes);
    saveIntervalsMinutes(minutes);
  };
  useEffect(() => {
    if (placesOn || scenicOn) ensurePlaces();
  }, [placesOn, scenicOn, ensurePlaces]);
  const [placesFilter, setPlacesFilter] = useState<PlaceFilter>("all");
  const [placesCount, setPlacesCount] = useState(PLACES_PAGE);
  // Bumped by each Repair, Sights or Places to see press, so the list is from where the rider is then.
  const [placesAsked, setPlacesAsked] = useState(0);
  // The Climbs layer (lib/climbs.ts; 454): off until turned on, kept on this device; the data is
  // app/useClimbs.ts's.
  const [climbsOn, setClimbsOnState] = useState(viewStart.layers.climbs);
  const changeClimbsOn = (on: boolean) => {
    setClimbsOnState(on);
    saveClimbsOn(on);
  };
  // "Show climbs from" (the owner, 2026-10-12): the smallest category shown, kept on this device as the switch is.
  const [climbsFrom, setClimbsFromState] = useState<ClimbCategory>(() => readClimbsFrom());
  // "Hide climbs on busy roads" (the owner, 2026-10-19), kept in lib/climbs.ts for the map, the list and the panel.
  const hidingBusyClimbs = useHideBusyClimbs();
  const trailClimbsShown = useTrailClimbs();
  const changeClimbsFrom = (from: ClimbCategory) => {
    setClimbsFromState(from);
    saveClimbsFrom(from);
  };
  const views = useMapViews(
    viewStart,
    {
      stress: stressVisible, water: waterOn, metro: rail.metro, marc: rail.marc, docks: Object.values(docksChoicesByRide.other).includes(true), places: placesOn, campsites: campsitesOn,
      mtb: showMtbTrails, climbs: climbsOn, intervals: intervalsOn, topo: showTopoLines, survey: surveyOn, scenic: scenicOn, permits: permitsOn,
    },
    preset,
    bikeshareRide,
    (next, remember) => {
      const { stress: stressOn = stressVisible, water = waterOn, metro = rail.metro, marc = rail.marc, docks, mtb, topo, climbs } = next;
      setStressVisible(stressOn);
      setRail({ metro, marc });
      setWaterPrefsState((prefs) => ({ ...prefs, on: water }));
      if (docks !== undefined) setDocksChoicesByRide((all) => ({ ...all, other: docksOn(all.other, docksOperators, docks) }));
      setPlacesOnState((was) => next.places ?? was);
      setCampsitesOnState((was) => next.campsites ?? was);
      setIntervalsOnState((was) => next.intervals ?? was);
      setSurveyOnState((was) => next.survey ?? was);
      setScenicOnState((was) => next.scenic ?? was);
      setPermitsOnState((was) => next.permits ?? was);
      // The trails are not in the account; the three that are, written only where they change what is kept.
      if (mtb !== undefined) setMtbTrails(mtb, { remember });
      if (topo !== undefined) setTopoLines(topo, { remember: remember && (storedTopoLines() === true) !== topo });
      if (climbs !== undefined) setClimbsOnState(climbs);
      if (remember && climbs !== undefined && readClimbsOn() !== climbs) saveClimbsOn(climbs);
      if (remember && readWaterPrefs().on !== water) saveWaterPrefs({ ...waterPrefs, on: water });
    },
  );
  // Whether the grey coverage mask is on the map, and whether the stress tiles
  // carry bike-facility data; each legend line is shown only when it is true.
  const [coverageShown, setCoverageShown] = useState(false);
  // The live map's build day, from the same coverage answer, for Settings' About line (lib/dataAge.ts).
  const [mapDay, setMapDay] = useState<string | null>(null);
  // The map has loaded (onReady): what waits on the map, such as Reach's rings from a shared link, is drawn then.
  const [mapReady, setMapReady] = useState(false);
  const [facilitiesShown, setFacilitiesShown] = useState<ReadonlySet<string>>(new Set());
  // The stress tiles carry the Mass Ride capacity (a table built before the column does not): the Mass Ride
  // map, legend and panel are then about riders per minute, and otherwise as they were (OWNER-DECISIONS 325, 387).
  const [capacityTiles, setCapacityTiles] = useState(false);
  const massMap = isMassRide(preset) && capacityTiles;
  // The Intervals layer draws in Go and Plan (the owner, 2026-11-18: yes to Go, for a training ride out now), off the Mass Ride map.
  const intervalsShown = intervalsOn && !massMap;
  // The approved rider-marked hazards (FOLLOWUP-MASSRIDE-MAP part 3; lib/massHazards.ts): asked for when
  // the Mass Ride map shows, and again after an admin approves one; never shown on another ride type (325).
  const [hazards, setHazards] = useState<HazardCollection | null>(null);
  const [hazardsAsked, setHazardsAsked] = useState(0);
  useEffect(() => {
    if (!massMap) return;
    let live = true;
    // After an approval (hazardsAsked > 0) past the browser's cache, so the admin sees the rail now.
    void fetchHazards(window.location.origin, fetch, hazardsAsked > 0).then((found) => {
      if (live) setHazards(found);
    });
    return () => {
      live = false;
    };
  }, [massMap, hazardsAsked]);
  const massHazards = massMap ? hazards : null;
  const [zoom, setZoom] = useState<number | null>(null);
  const [panelOpen, setPanelOpen] = useState(true);
  // Plan's sheet on a phone, while open (P10): half or full; closed is its peek.
  const [planSize, setPlanSize] = useState<"half" | "full">("half");
  // Which view the panel body shows: the planner, or one of the bottom bar's sheets (Map layers, GPX,
  // Settings). The planner stays in the page, hidden,
  // so nothing it holds is lost (OWNER-DECISIONS 312).
  const [view, setView] = useState<PanelView>("planner");
  // Reach's From/To, how several points combine and Calm streets (ReachSheet.tsx); a link with `reach=` opens Reach.
  const [reachView, setReachView] = useState<ReachView>(() => reachFromHash(OPENED_HASH) ?? REACH_DEFAULT);
  // Plan's ride card on a phone (app/RideCard.tsx): the part open in place; Route, Clear and a link fold it.
  const [cardOpen, setCardOpen] = useState<CardPart | null>(null);
  const barButtons = useRef<Partial<Record<BarItem["id"], HTMLButtonElement | null>>>({});
  // The way back through the sheets (lib/sidebar.ts openOnto, backFrom): each step is the view that was
  // showing and what opened the next sheet (a bar button, a map chip, Go's Menu).
  const opened = useRef<Opened<HTMLElement>[]>([]);
  // Where Back from the top sheet gives the focus: what opened it.
  const backTo = useRef<HTMLElement | null>(null);
  const prevView = useRef<PanelView>("planner");
  // Why the view last changed (lib/sidebar.ts focusOnViewChange): a bar button, Back, or an error or
  // the long-ride question bringing the planner back.
  const viewCause = useRef<ViewCause>("bar");
  const errorRef = useRef<HTMLDivElement>(null);
  const pointsSearchRef = useRef<HTMLDivElement>(null);
  // Where Plan's phone sheet was scrolled to as a sheet opened over it, for its Close, and the plan and route it showed.
  const plannerScroll = useRef<{ body: number; panel: number; points: readonly LonLat[]; route: RouteResponse | null } | null>(null);
  const plannerHeadingRef = useRef<HTMLHeadingElement>(null);
  const settingsHeadingRef = useRef<HTMLHeadingElement>(null);
  // Share (owner, 2026-10-10; lib/share.ts): on the page only where there is a share sheet, the browser's or the phone
  // app's (Android's WebView has none: lib/nativeShell.ts nativeShareNavigator).
  const [shareNav] = useState(() => pickShareNavigator(navigator, nativeShareNavigator()));
  const [canShare] = useState(() => canShareLink(shareNav, window.location.href));
  // Broadcast is on the page everywhere (Stephen 2026-10-26: "I don't seem to be able to broadcast rides"; in the app
  // it was hidden): with no share sheet, its link is copied instead (lib/share.ts copyShareNavigator).
  // Where the sheet fails, Share live copies its link instead (lib/share.ts sheetOrCopyNavigator): `sheetCopied` says so.
  const sheetCopied = useRef(false);
  const broadcastNav = useMemo<ShareNavigator | undefined>(() => {
    const copy = (text: string) => copyText(text, navigator.clipboard, selectionCopy);
    return canShare && shareNav ? sheetOrCopyNavigator(shareNav, copy, (copied) => (sheetCopied.current = copied)) : copyShareNavigator(copy);
  }, [canShare, shareNav]);
  // Share route and Share ride, in Save & load and after Save (Stephen 2026-11-22: "It's not intuitive to copy a link when
  // no share sheet"): the sheet where there is one, the link copied where there is none or it fails (`routeCopied` says
  // so), as Share live's; where the copy fails too, the link is shown in a box to copy (LinkBox.tsx).
  const routeCopied = useRef(false);
  const routeNav = useMemo<ShareNavigator | undefined>(() => {
    const copy = (text: string) => copyText(text, navigator.clipboard, selectionCopy);
    return canShare && shareNav ? sheetOrCopyNavigator(shareNav, copy, (copied) => (routeCopied.current = copied)) : copyShareNavigator(copy);
  }, [canShare, shareNav]);
  // What Share live says once its link went: `sheet` after the sheet, the copy's line where the link was copied.
  const broadcastSaid = (sheet: string) => (canShare && !sheetCopied.current ? sheet : BROADCAST_COPIED);
  // The span, in km, the rider has said yes to planning (longRide.ts).
  const [confirmedKm, setConfirmedKm] = useState<number | null>(null);
  const [crosshair, setCrosshair] = useState({ button: false, canvas: false });
  // The road panel's spot (OWNER-DECISIONS 441a), or null while it is closed.
  const [roadInfo, setRoadInfo] = useState<InfoRequest | null>(null);
  const closeRoadInfo = useCallback(
    (closed: InfoRequest | null) => setRoadInfo((current) => requestAfterClose(current, closed)),
    [],
  );
  // Go's card for a tapped spot (GoSpotDialog.tsx; Stephen, 2026-10-28: "show the address and what's near"), or null.
  const [goSpot, setGoSpot] = useState<SpotRequest | null>(null);
  const closeGoSpot = useCallback(() => {
    setGoSpot(null);
    // A nearby place's card opened from it goes with it, as its pins do.
    closeStopCard();
  }, []);
  // The map is where the focus goes when the road panel's opener cannot take it back (a long press).
  const mapFocus = useCallback(() => mapRef.current?.getCanvas() ?? null, []);
  // Map tools (OWNER-DECISIONS 450) shows the crosshair while it is open.
  // Accessibility mode (OWNER-DECISIONS 455; lib/accessMode.ts): off unless turned on, kept on this device.
  // Map tools is on the page only while it is on.
  const [accessMode, setAccessMode] = useState(() => readAccessMode());
  const accessModeNow = useRef(accessMode);
  accessModeNow.current = accessMode;
  const toolsToggleRef = useRef<HTMLButtonElement>(null);
  const focusToolsNext = useRef(false);
  const focusAtPress = useRef<Element | null>(null);
  const toolsCrosshair = useCallback((on: boolean) => setCrosshair((c) => (c.button === on ? c : { ...c, button: on })), []);
  // The junction a click on the route summary's list names; `nonce` makes a second
  // click on the same one open its card again.
  const [junctionFocus, setJunctionFocus] = useState<{ index: number; nonce: number } | null>(null);
  // The point on the route the elevation chart is reading (OWNER-DECISIONS 322), or null: in its own store, read by the
  // map alone (app/LiveMap.tsx), so a scrub re-renders the map, not App.
  const [scrubPoint] = useState(() => liveValue<LonLat | null>(null));
  const setScrubPoint = scrubPoint.set;
  // Bumped to put the markers back where the points are, without changing
  // the points (which would plan the same route again).
  const [markerReset, setMarkerReset] = useState(0);
  // Undo and redo (editHistory.ts), and whether each has anything to give
  // back, which is what their buttons need to know.
  const history = useRef(new EditHistory<Snapshot>());
  const [can, setCan] = useState({ undo: false, redo: false });
  // What an edit on the map did, for a screen reader: the map itself says
  // nothing. The count makes the same sentence twice a new announcement.
  const [said, setSaid] = useState({ text: "", count: 0 });
  // "Use my location" (OWNER-DECISIONS 395). The fix's accuracy and the flag that a point came from the
  // location are kept in memory only: never in storage, the link, a GPX file or a log. The point itself is
  // in the plan like any clicked point, so it is in the address bar and the link at full precision, by
  // design (and in this tab's sessionStorage for a sign-in round trip only: lib/signIn.ts). Whether a
  // point came from the location is whether its object is in `fromHere` (linkLocationNote); a drag of
  // such a point adds the moved one too (movedFromHere), so the note stays.
  // The point alone, rounded to about 1 km, is kept on this device for where the map opens next time (useHere).
  const [here, setHere] = useHere();
  // For Go's look-up again after a rough fix (goRoughAgain), which reads the fix's accuracy outside a render.
  const hereRef = useRef(here);
  hereRef.current = here;
  // Every point that came from a look-up, or a drag of one, for the link note (the start may be an earlier
  // one than `here`). Not capped: a few points of memory, and a cap could drop a start still in the plan.
  const [fromHere, setFromHere] = useState<LonLat[]>([]);
  // For the route scheduler, made once: whether a plan's points are all picked places (lib/calmerLater.ts typedPlaces).
  const fromHereRef = useRef(fromHere);
  fromHereRef.current = fromHere;
  // Announcements, Brief or Full (Settings > Display): the rider's choice, kept on this device.
  const [announceChoice, setAnnounceChoice] = useState<AnnounceChoice>(() => readAnnounceChoice());
  // Go's start (the owner, 2026-10-11): the rider's location, asked for once when Go opens, never in Plan.
  const [goStart, setGoStart] = useState<GoStart>({ kind: "idle" });
  const goStartRef = useRef(goStart);
  goStartRef.current = goStart;
  const goStartAsked = useRef(false);
  // A destination picked in Go before it has a start (the location still being found, or not available): kept
  // and routed once the start comes, from the location or the start box (lib/appMode.ts goPickAction).
  // `pressed`: set by a press on the map (said "Destination set" with what it waits for); `said`: that was said already.
  const goPending = useRef<{ dest: LonLat; name: string; vias?: LonLat[]; pressed?: boolean; said?: boolean } | null>(null);
  // Set when a Go destination found Use my location's gate busy: the look-up under way answers for it (settleGoWaiting).
  const goAwaiting = useRef(false);
  // A Go destination just picked (v0.7.0, "Faster routing" step 4): its route is asked for at once, not after the
  // debounce that folds a burst of edits into one request.
  const goPickedNow = useRef(false);
  // Go: a place picked (Where to?, Ride here) moves the focus to the route's heading as its points are set (v0.14.0 end
  // review: Where to? folds away under a route, and the focus fell to the page).
  const goFocusRoute = useRef(false);
  // One deliberate press (Plan's Route, Try again, a transit option picked; routing audit S26): its route is asked
  // for at once too. Read and cleared at the top of the route effect, so it never carries over to a later edit (a
  // slider or a pin drag keeps the debounce).
  const sendNow = useRef(false);
  // Whether the route on screen stands in for the planner's: the phone's own, or one kept.
  const [stoodIn, setStoodIn] = useState(false);
  // Nothing waits any more: the destination routed, or dropped (leaving Go).
  const clearGoPending = () => {
    goPending.current = null;
    goAwaiting.current = false;
  };
  // Leaving Go (the switch): Plan does not route a destination Go was keeping
  // for a start, and its notice ("To <spot>: finding your location…") goes with it.
  const leaveGo = () => {
    if (goPending.current) setNotice(null);
    clearGoPending();
  };
  const [locating, setLocating] = useState(false);
  // One look-up at a time, set before the await, so a second call in the same tick is refused too.
  const gate = useRef(locateGate()).current;
  // The 150 ms re-set of a look-up's notice; a map edit in that window cancels it (the correctness review's N2).
  const locateNoticeTimer = useRef<number | undefined>(undefined);
  const cancelLocateNotice = () => window.clearTimeout(locateNoticeTimer.current);
  const geoEnv = useMemo(() => browserEnv(), []);
  const locateReady = locateSupport(geoEnv);
  // The GPX file opened last (GpxPanel), until the plan is cleared.
  const [imported, setImported] = useState<ImportedPlan | null>(null);
  // Whether GpxPanel is fitting the plan to that file's track, round by round: the route is said once it ends.
  const [gpxFitting, setGpxFitting] = useState(false);
  // The ride type, the sliders and the opened file as they are now, for the
  // undo history (kept current at once by applyRide, like pointsRef).
  const rideRef = useRef<Ride>({ preset, dials, imported });
  rideRef.current = { preset, dials, imported };
  // A Metro station on foot (presets.ts, endsOnFoot; Stephen 2026-10-19) is reached by its entrance nearest where the
  // rider comes from: as an end or a stop, the plan's start, else Go's location; as a start, the rider walks out
  // toward the next point, else the destination Go is waiting to route to. The search's station results go there too.
  const walkFrom = (role: StationRole = "end"): LonLat | null =>
    role === "start"
      ? (pointsRef.current[1] ?? goPending.current?.dest ?? null)
      : (pointsRef.current[0] ?? (goStartRef.current.kind === "here" ? goStartRef.current.point : null));
  const entranceForPlace = (place: Parameters<typeof stationEntranceForPlace>[0], role: StationRole = "end") =>
    stationEntranceForPlace(place, endsOnFoot(rideRef.current.preset), walkFrom(role));
  const narrow = useNarrow();
  // Ride mode (WEB-NAV-plan.md; RideMode.tsx): whether a ride is on, the Start ride question, the ride's
  // own route and the rider for the map (in memory only: never the link, storage or a log), the camera.
  // A ride's re-plans live here, not in `points`, so the address bar keeps the plan as started (plan Q2).
  const [ridePrefs, setRidePrefs] = useState<RidePrefs>(() => readRidePrefs());
  // A simulated ride (lib/simWindow.ts): the whole of its window from the first render, or, where the browser opened no
  // window, in place of the planner till it ends.
  const [sim, setSimRide] = useState(simNow);
  const [riding, setRiding] = useState(sim !== null);
  // A ride's page opens again with no signal: the service worker's install no longer waits for the map.
  useEffect(() => {
    if (riding) mapDrawn();
  }, [riding]);
  // The ride's position watch, owned here rather than by Ride mode, which each new leg builds afresh: in the phone app a
  // new leg takes over the last leg's watcher (lib/nativeShell.ts keepForNext), as Android 14+ refuses a new location
  // service with the screen locked.
  const [rideEnv] = useState(() => rideGeoEnv());
  // A Group or Mass Ride alert while riding or roaming (RideGroup's onAlert), for Ride mode or Roam to say through the
  // rider's outputs; `n` counts them, so the same words sent twice are said twice.
  const [groupAlert, setGroupAlert] = useState<{ text: string; n: number } | null>(null);
  const onGroupAlert = useCallback((text: string) => setGroupAlert((a) => ({ text, n: (a?.n ?? 0) + 1 })), []);
  // Roam (RoamMode.tsx, lib/roam.ts; the owner, 2026-10-22): a ride with no destination, from Go's Roam button. The
  // rider for the map, in memory only, as a ride's is, in its own store (app/LiveMap.tsx: a GPS fix re-renders the map,
  // not App). A detour from it is an ordinary ride (`rideStart.roam`), and ending that ride comes back here.
  const [roaming, setRoaming] = useState(false);
  const [roamRider] = useState(() => liveValue<LiveRider>(null));
  const setRoamRider = roamRider.set;
  // Roam's Nearby places, lettered on the map as its rows (as a ride's Detour, RideView.lettered).
  const [roamLettered, setRoamLettered] = useState<{ places: LetteredPlace[]; pick: (index: number) => void } | null>(null);
  const onBike = riding || roaming;
  // A link the phone app hands over (lib/rideLinks.ts): opened at once, or during a ride or Roam only once the rider says so.
  const onBikeNow = useRef(onBike);
  onBikeNow.current = onBike;
  // A link the rider said yes to leaving the ride for: the ride is not kept to resume, and the link is opened by a real
  // load, even where only its fragment differs (lib/rideLinks.ts leaveWay): a fragment change alone would not end it.
  const leaveForLink = useCallback((url: string) => {
    forgetLeftRide();
    if (leaveWay(url, window.location.href) === "assign") {
      window.location.assign(url);
      return;
    }
    window.history.replaceState(null, "", url);
    window.location.reload();
  }, []);
  useEffect(() => watchOpenLinks(window, () => onBikeNow.current, (question) => window.confirm(question), (url) => (onBikeNow.current ? leaveForLink(url) : window.location.assign(url))), [leaveForLink]);
  // How many are on the ride's broadcast (RideGroup's count), shown in Ride mode's Broadcast; More > Riders opens its panel.
  const [rideRiders, setRideRiders] = useState<number | null>(null);
  // Which ended ride (its n) the rider made its ride type Go's default from, on the summary card.
  const [goDefaultSetAfter, setGoDefaultSetAfter] = useState<number | null>(null);
  const [ridersAsk, setRidersAsk] = useState(0);
  // What the ride started from, captured at Start ride: the ride never follows the planner's own route,
  // which a failed or changed plan could take away mid-ride.
  // On a Bikeshare or transit plan, the points, loop and ride type are the riding leg's (lib/rideTrip.ts
  // rideLegOf), with what is said around it (`trip`); `n` counts the rides, so Ride the rest starts afresh.
  const [rideStart, setRideStart] = useState<{
    route: RouteResponse;
    points: LonLat[];
    loop: boolean;
    dials: Dials;
    preset: PresetId;
    trip: RideTrip | null;
    /** Resumed soon after the page was put away (lib/rideResume.ts resumesQuietly). */
    quiet?: boolean;
    /** Kept riding to a Rebalance Ride's chosen dock: the plan it came from (its walk and dock figures). */
    planned?: RouteResponse;
    /** A trip resumed past its line: the walk or train it was following (lib/rideResume.ts LeftRide.past). */
    past?: OnwardState | null;
    /** Resumed or kept riding on a trip's share bike: when it was undocked (lib/rideResume.ts LeftRide.bike). */
    undockedAt?: number | null;
    /** A trip's whole points, loop and ride type, as kept for Resume (lib/rideResume.ts LeftRide.wholeTrip); null otherwise. */
    whole?: { points: LonLat[]; loop: boolean; preset: PresetId; wholeTrip?: boolean } | null;
    /** The route everyone shares: never re-planned on its own during the ride (RideMode `fixed`). */
    fixed: boolean;
    /** A detour from Roam: ending it goes back to roaming, with no summary. */
    roam?: boolean;
    /** Kept on this device to resume if the page closes (lib/rideResume.ts). */
    kept?: boolean;
    /** Following someone else's broadcast: its link, passed on by Share live, also once resumed (LeftRide.passOn). */
    passOn?: string | null;
    /** Following someone else's broadcast at all: one without its key offers no Share live (LeftRide.follows). */
    follows?: boolean;
    /** Leading a broadcast of the rider's own: its link, kept so a resumed or undone ride leads it again (LeftRide.leads). */
    leads?: string | null;
    /** Said once the ride screen is up: Broadcast's link copied, where there was no share sheet. */
    note?: string;
    /** Started from Start ride: away from the start at the first fix, the start is the first stop (RideMode startFirst). */
    startFirst?: boolean;
    /** The closures shown at Start (RideMode knownClosures); null: the first ones found in the ride are taken as known. */
    knownClosures?: readonly string[] | null;
    /** Resumed or kept riding: what the ride's re-plans had learnt (lib/rideResume.ts RideReplans). */
    replans?: RideReplans | null;
    /** A ride after a train: the station it came from (lib/stationQuiet.ts). */
    station?: FromStation | null;
    n: number;
  } | null>(() => sim && simStart(sim));
  // The timed rail check rests while on a bike unless the ride rides a train or bus (the owner, 2026-11-01: battery
  // audit); off the bike again, a status older than its 5 minutes is asked at once.
  const railTimedNow = railCheckTimed(onBike, riding && routeUsesTransit(rideStart?.route));
  railTimed.current = railTimedNow;
  useEffect(() => {
    if (railTimedNow) void railFresh.current(RAIL_STATUS_MS);
  }, [railTimedNow]);
  // What the next ride screen says once it is up (rideStart.note); a ride started any other way says nothing.
  const rideNote = useRef("");
  // What the ride shows on the map (RideMode onView). The rider's position, a GPS fix about once a second, goes to its own
  // store, read by the map and the ride group alone (app/LiveMap.tsx); App re-renders only when the rest changes
  // (lib/rideViewKept.ts), not on every fix (fe-perf-1).
  const [rideView, setRideViewState] = useState<RideView | null>(null);
  const [rideRider] = useState(() => liveValue<LiveRider>(null));
  const setRideView = useCallback(
    (view: RideView | null) => {
      rideRider.set(view?.rider ?? null);
      setRideViewState((was) => (rideViewKept(was, view) ? was : view));
    },
    [rideRider],
  );
  const [follow, setFollow] = useState(true);
  // A screen left alone 30 s with no panel open goes back to the ride's own view (lib/idleRecentre.ts, the owner,
  // 2026-10-24): `movedByHand` marks a pan, pinch or turn since, and `followReset` takes the zoom back too.
  const followNow = useRef(follow);
  followNow.current = follow;
  const movedByHand = useRef(false);
  // See everyone is on (below): the map frames the riders by choice, so a screen left alone keeps that view.
  const seeAllNow = useRef(false);
  const [followReset, setFollowReset] = useState(0);
  // The ride's bottom panel's height (RideMode onSheetHeight), for the follow camera (MapView ridePanelH): in its own
  // store, read by the map alone (app/LiveMap.tsx), so a note coming or going in the panel does not draw App again.
  const [ridePanel] = useState(() => liveValue(0));
  // Track-up by default in a ride (v0.7.0, "Go riding fixes" item 1); the ride settings' switch is the
  // option, kept on this device. Turning the map never moves the keyboard focus.
  const [headingUp, setHeadingUpState] = useState(() => readHeadingUp());
  const setHeadingUp = useCallback((on: boolean) => {
    writeHeadingUp(on);
    setHeadingUpState(on);
  }, []);
  // The ride's text size, kept on this device: in Settings, and on the ride's own Large text button (the owner, 2026-10-20:
  // "It actually should have it's own button"). Large replaced Big text.
  const [rideText, setRideTextState] = useState<RideTextSize>(() => readRideText());
  const setRideText = useCallback((size: RideTextSize) => {
    writeRideText(size);
    setRideTextState(size);
  }, []);
  const startRideRef = useRef<HTMLButtonElement>(null);
  // The Start ride button pressed (under the figures or in Directions): where the focus goes back to.
  const rideOpener = useRef<HTMLElement | null>(null);
  const ridePrefsNow = useRef(ridePrefs);
  ridePrefsNow.current = ridePrefs;
  const ridingNow = useRef(riding);
  ridingNow.current = riding;
  // Trail mile markers (lib/trailMiles.ts; OWNER-DECISIONS 465): fetched once the map is at the trail zooms,
  // a ride starts or the road panel opens, and kept; a load that failed is asked again next time. No switch.
  const [trailMiles, setTrailMiles] = useState<TrailMiles | null>(null);
  const milesLoad = useRef(false);
  const milesWanted = riding || roadInfo !== null || (zoom !== null && zoom >= MILE_MIN_ZOOM);
  useEffect(() => {
    if (!milesWanted || milesLoad.current) return;
    milesLoad.current = true;
    void loadTrailMiles(trailMilesUrl).then((data) => {
      if (!data) milesLoad.current = false;
      setTrailMiles(data);
    });
  }, [milesWanted]);
  const changeRidePrefs = useCallback((next: RidePrefs) => {
    // Voice turned on mid-ride: unlocked in this change's own gesture, as Start does (review RIDE-9).
    // Before a ride, Start unlocks it; nothing is said then.
    if (ridingNow.current) voiceTurnedOn(ridePrefsNow.current, next);
    writeRidePrefs(next);
    setRidePrefs(next);
  }, []);
  const mapRef = useRef<MapLibreMap | null>(null);
  // Where the map's centre is drawn while the crosshair shows (review UI-2): after a padded move it
  // is not the middle of the map, and Map tools' actions use the centre.
  const crosshairShown = crosshair.button || crosshair.canvas;
  const [crosshairAt, setCrosshairAt] = useState<{ x: number; y: number } | null>(null);
  useEffect(() => {
    const map = mapRef.current;
    if (!crosshairShown || !map) return;
    return watchCentre(map, setCrosshairAt);
  }, [crosshairShown, mapReady]);
  const panelRef = useRef<HTMLElement>(null);
  const panelBodyRef = useRef<HTMLDivElement>(null);
  const removeRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const planButtonRef = useRef<HTMLButtonElement>(null);
  const routeHeadingRef = useRef<HTMLHeadingElement>(null);
  const pointsHeadingRef = useRef<HTMLHeadingElement>(null);
  const focusAfterRemove = useRef<number | null>(null);
  const writtenHash = useRef<string>("");
  const { gate: geoGate, namer } = usePlaceNames(points);
  // A ride's Detour search box (lib/detourSearch.ts): through the page's one gate, ahead of names, as Where to?'s.
  const detourGeocode = useCallback(
    (query: string, near: LonLat | undefined) => geoGate.run(() => fetchPlaces(searchUrl(query, near, MAX_DETOUR_SEARCH)), true),
    [geoGate],
  );
  // A ride's stop names (2026-10-24): one function for the ride, so its stops on the map are worked out only as it moves.
  // A stop renamed in place (its pair unchanged): the link is written again for it.
  const [namesVersion, setNamesVersion] = useState(0);
  // The route's notes (lib/routeNotes.ts; Stephen 2026-11-10): the link's at first. Kept where the link, a save, the
  // exports and Ride read them (PAGE_NOTES), as the stops' names are read from VIA_MARKS.
  const [notes, setNotesShown] = useState<readonly RouteNote[]>(initialPlan.notes);
  PAGE_NOTES.list = sim?.notes ?? notes;
  const setNotes = useCallback((next: readonly RouteNote[]) => {
    PAGE_NOTES.list = next;
    setNotesShown(next);
  }, []);
  const [noteAsk, setNoteAsk] = useState<(NoteAsk & { at?: LonLat }) | null>(null);
  // The notes and the trip's speed a Clear or an opened file put away, with the points they went with, for Undo.
  const notesCleared = useRef<{ points: readonly LonLat[]; notes: readonly RouteNote[]; speed: TripSpeed | null } | null>(null);
  useEffect(() => simNow()?.names.forEach(({ point, name, label }) => namer.remember(point, name, label)), [namer]);
  const rideStopName = useCallback((point: LonLat) => namer.name(point)?.name, [namer]);
  // A route's own name (a save, a shared line, a GPX file) never carries the Home's label (review privacy-2).
  const fileNamed = nameWithoutHome((point) => namer.name(point)?.name, myGo.home?.point ?? null);

  // A trip over 124 mi (app/LongTripCard.tsx): the plan the planner called so (`body`, its request; `pressed`: by Route,
  // not a link opened), or one opened from Load route, for the points it was shown with; `id`: the trip started for it.
  const [long, setLong] = useState<{ points: LonLat[]; preset: PresetId; planKey: string; body: string | null; pressed: boolean; id: string | null; names?: readonly string[] } | null>(null);
  // Whether its ways are on the map (app/LongWaysOverlay.ts), in place of the straight line between its ends.
  const [longWays, setLongWays] = useState<LonLat[][] | null>(null);
  const longFitted = useRef<string | null>(null);
  // Whether the server plans such trips (GET /api/me): without it nothing of them is here.
  const longTripsOn = useRef(false);
  const routePressed = useRef<LonLat[] | null>(null);
  // One scheduler for the page: one request in flight, the latest plan only,
  // Retry-After waited out (routeScheduler.ts); Go's full plan, replaced, is cancelled (routing audit S7).
  const scheduler = useRef<RouteScheduler<Plan, AfterAnswer> | null>(null);
  // A route kept for offline (WEB-NAV-plan.md section 8, P3) answers when the planner cannot be reached
  // and the plan is one the rider kept; the planner's notice says so, and the next real answer clears it.
  const keptShown = useRef<KeptRoute<RouteResponse> | null>(null);
  // A saved route reopened (v0.7.0, saved routes): its line as saved answers its plan, unchanged, until the
  // plan changes or the rider presses Update route.
  // `once`: Plan's Use kept route (lib/compareRoutes.ts), which answers its own plan once, then goes, so a later change
  // its key does not cover (a station, the riding speed) is planned afresh.
  // Matched by the request the plan makes (lib/standIn.ts), so any change it carries plans again.
  const savedShown = useRef<StandIn<RouteResponse> | null>(null);
  // A fixed saved route's line while an edit of it is planned, so Undo brings that very line back. Only while the route
  // is still the fixed one (fixedLine): not once Update route, the ice card or another route has let its line go.
  const fixedStand = useRef<StandIn<RouteResponse> | null>(null);
  // The route on screen with the plan it answers: a ride type or ice level changed since with no signal is not in it.
  const routedStand = useRef<Routed | null>(null);
  // The route a clear took away, for its Undo with no signal: answers its own plan, until any plan is answered. An ice
  // level that moved by itself (the weather's reading, its hold run out) still brings it back, as it was on the screen;
  // the rider's own Full, Reduced or Off since does not.
  const leftStand = useRef<Routed | null>(null);
  // The plan the planner is too busy for: since when, and how many times it has said so.
  const busyPlan = useRef<{ plan: Plan; since: number; times: number } | null>(null);
  // The plan the phone (or a kept route) stood in for: asked again quietly (`ask`; healthz answering does not say that
  // routing works), its request still under way stopped by `stop` once it is not wanted.
  const phoneAsk = useRef<StoodInFor | null>(null);
  // The planner's answer to that plan, come late or asked for quietly: used, not asked for once more.
  const lateAnswer = useRef<{ body: string; result: RouteResult } | null>(null);
  const planEditedNow = useRef(false);
  const takeLate = (stood: StoodInFor | null, result: RouteResult) => {
    // Only for the plan it answers, still stood in for, and not edited since in Plan.
    if (!stood || phoneAsk.current !== stood || planEditedNow.current || shownNow.current.riding) return;
    lateAnswer.current = { body: stood.body, result };
    sendNow.current = true;
    setRouteAsk((n) => n + 1);
  };
  // Set while that route is the answer given (send, then onResult).
  const leftBack = useRef<Routed | null>(null);
  // A saved route's quiet requests (today's directions, today's map; App's openSaved), for the scheduler's `after` once
  // its line answers the plan opened (`key`).
  const savedFollow = useRef<{ key: string; run: () => Promise<void> } | null>(null);
  const keptNotice = useRef<string | null>(null);
  // The plan the route on screen answers, as a kept route's key (keptPlanKey): set with the route, so a
  // keep during a re-plan in flight files the route shown under its own plan, never the next one's.
  const routedKey = useRef<string | null>(null);
  // Go's Bikeshare options: the answer that listed them, and a free e-bike's option asking for it again
  // (lib/bikeshareOptions.ts replaysFirst: that option has no station id to re-plan with).
  const firstAnswer = useRef<FirstAnswer<RouteResponse> | null>(null);
  const replayAsked = useRef<string | null>(null);
  // Go's first route, then a better one (v0.7.0, "Faster routing"; lib/progressive.ts): what the full plan reads when
  // it comes (the route shown, and whether the rider has pressed Start), and the route sentence held while a full
  // plan replaces its first route, so the swap is said once, by its own line.
  const shownNow = useRef<{ answer: RouteResponse | null; riding: boolean; choice: number; route?: RouteResponse | null }>({
    answer: null,
    riding: false,
    choice: 0,
  });
  shownNow.current = { answer, riding, choice, route };
  // Go's route before the rider changed its ride settings or ride type (P3): the final plan that follows is compared
  // with it, in the toast ("Re-planned: flatter, 3 min less."), and Go's own "Found a quicker route" is not said for
  // it. The ride type's name where it changed; the first route of a run of changes is kept; a minute and it lapses.
  const replanFrom = useRef<{ route: RouteResponse; preset: PresetId; ride: string | null; at: number } | null>(null);
  const REPLAN_LAPSES_MS = 60_000;
  const replanned = (plan: Plan, route: RouteResponse): boolean => {
    const from = replanFrom.current;
    if (!from || modeRef.current !== "go") return false;
    if (Date.now() - from.at > REPLAN_LAPSES_MS || plan.preset !== from.preset) {
      replanFrom.current = null;
      return false;
    }
    if (route.provisional) return true;
    replanFrom.current = null;
    const line = replannedSaid(from.route, route, from.ride);
    setNoticeSaying(line.shown, line.said);
    return true;
  };
  const routeSaidNow = useRef("");
  const [refinedHeld, setRefinedHeld] = useState<{ route: RouteResponse; said: string } | null>(null);
  // Go's early start (step 4): a request made before the tap, kept for the tap that makes the same request.
  const earlyStart = useRef<EarlyStart | null>(null);
  if (earlyStart.current === null) {
    earlyStart.current = new EarlyStart({ allowed: () => modeRef.current === "go" && !shownNow.current.riding && !scheduler.current?.busy() });
  }
  // Go's options (lib/neighbours.ts): the request after a final route, where one is offered.
  const neighboursAfter = (plan: Plan, final: RouteResult): (() => Promise<NeighboursResult>) | null => {
    const now = shownNow.current;
    if (!final.ok || final.route.provisional || final.route.offline || now.riding) return null;
    // Nor for a plan with legs drawn in Plan's manual mode: the rider drew that way on purpose.
    if (!offersNeighbours(plan.preset) || plan.confirmLong || drawnLegs(plan.points).length) return null;
    // A trip past the planner's limit (lib/longTrips.ts), finished or saved: the planner would refuse these too.
    if (longTripsOn.current && plan.points.slice(1).reduce((sum, point, i) => sum + haversineM(plan.points[i], point), 0) > LONGEST_M) return null;
    const kinds = neighbourKinds(final.route, modeRef.current === "go");
    if (!kinds) return null;
    // Bikeshare keeps the plan's own docks: only the ride between them changes.
    const dials = neighbourDials(plan.preset, plan.dials, final.route);
    if (!dials) return null;
    return () => requestNeighbours(plan.points, plan.preset, { dials, kinds, vias: viaIndices(plan.points, VIA_MARKS.isVia) });
  };
  // A check that could not be asked with no signal, asked again once it is back.
  const uncheckedKept = useRef<(() => void) | null>(null);
  // A route shown again from the page's memory: a closure on it since is said beside it with Update route, the route
  // left as it is and every edit free. The line alone is checked (no routing); Start ride checks again.
  const checkRemembered = (plan: Plan, route: RouteResponse) => {
    // Asked about already, and ridden anyway.
    if (closureLetGo.current === lineKey(route.geometry.coordinates)) return;
    const key = routedKey.current ?? "";
    const shownBefore = new Set(route.work_zones?.closures?.filter((c) => c.effect === "on_route" || c.effect === "may_still_apply").map((c) => c.id));
    const { when, startAt, closureBypass: bypass, closuresNow } = plan.dials;
    void checkClosures(window.location.origin, route.geometry.coordinates, fetch, { when, startAt, bypass, nowOnly: !!closuresNow }).then((found) => {
      if (drawnRef.current?.route !== route || shownNow.current.riding) return;
      if (!found) uncheckedKept.current = () => checkRemembered(plan, route);
      else if (found.closures.some((c) => !shownBefore.has(c.id))) {
        memory?.forget(route);
        setSavedNote({ key, closed: true, on: route });
        announce(closureLead("open"));
      }
    });
  };
  // What a plan asks, as sent.
  const askedOf = (plan: Plan) => {
    // An opened file not edited since follows its line exactly (core/follow.py), whatever the ride type.
    const follow = followLine(importBase.current, plan.points, plan.dials.loop);
    // Its manual mode (Plan's "Follow the file exactly"): rules or not, as for a road closed for a parade. Plan
    // only, where the switch is: Go keeps to the rules.
    const followExact = follow !== undefined && importBase.current?.exact === true && modeRef.current === "plan";
    return {
      confirmLong: plan.confirmLong,
      dials: plan.dials,
      vias: viaIndices(plan.points, VIA_MARKS.isVia),
      straight: drawnLegs(plan.points),
      quick: plan.quick,
      follow,
      followExact,
    };
  };
  // The plan's place in the page's memory: its request, whole. None for a followed file, whose closures are spliced.
  const memoryKey = (plan: Plan): string | null => {
    const asked = askedOf(plan);
    return asked.follow || shownNow.current.riding ? null : routeRequestBody(plan.points, plan.preset, { ...asked, quick: false });
  };
  const remember = (key: string | null, plan: Plan, result: RouteResult): RouteResult => {
    if (key && result.ok && !shownNow.current.riding) void loadMemory().then((m) => m.keep(key, plan.preset, result.route), () => {});
    return result;
  };
  if (scheduler.current === null) {
    // Whether the later look may keep five minutes: every point picked this visit, none the rider's location or Home.
    const placesTyped = (points: LonLat[], follows: boolean) =>
      typedPlaces(points, { isPicked: VIA_MARKS.isPicked, located: fromHereRef.current, home: myGoRef.current.home?.point ?? null, follows });
    scheduler.current = new RouteScheduler<Plan, AfterAnswer>({
      // `planId`: this request's own id, so Cancel stops it on the server too (the 2026-12-02 review, PL-03).
      send: async (plan, replaces, planId, queuedS) => {
        setPlanSent(planId ?? null);
        // A shared route's link: its line first (openSaved sets savedShown), then this plan.
        if (SHARED_WAIT) await SHARED_WAIT;
        if (sharedRevoked && (revokedPlan ??= sentPlanKey(plan.points, plan.preset, plan.dials)) === sentPlanKey(plan.points, plan.preset, plan.dials))
          return { ok: false, error: SHARED_REVOKED_ERROR };
        const planVias = viaIndices(plan.points, VIA_MARKS.isVia);
        leftBack.current = null;
        const standing = (stand: StandIn<RouteResponse> | null, anyLevel = false) =>
          !anyLevel && stand?.ice !== undefined && stand.ice !== (plan.dials.ice ?? null) ? null : standingIn(stand, keptPlanKey(plan.points, plan.preset, plan.dials, planVias), askedKey(plan.points, plan.preset, plan.dials, planVias, drawnLegs(plan.points)), plan.dials.startAt);
        const fixed = fixedStand.current?.answer.geometry.coordinates === fixedLine.current ? fixedStand.current : null;
        const saved = standing(savedShown.current) ?? standing(fixed);
        if (saved) {
          fixedStand.current = null;
          keptShown.current = null;
          savedShown.current = saved.once ? null : saved;
          return { ok: true, route: saved.answer };
        }
        // Opened, or saved as fixed just now. The same plan asked again (Reroute round a closure) is to be planned afresh.
        const on = shownNow.current.route;
        const was = savedShown.current ?? (on && routedStand.current && { ...routedStand.current, answer: on });
        if (was && was.answer.geometry.coordinates === fixedLine.current && !standing(was)) fixedStand.current = was;
        savedShown.current = null;
        const replay = replayFor(firstAnswer.current, replayAsked.current, sentPlanKey(plan.points, plan.preset, plan.dials));
        replayAsked.current = null;
        if (replay) {
          keptShown.current = null;
          return { ok: true, route: replay };
        }
        const sending = askedOf(plan);
        const { follow, followExact } = sending;
        const asked = { ...sending, typedPlaces: placesTyped(plan.points, follow !== undefined) };
        const key = memoryKey(plan);
        // Go's plans are ridden right away (Stephen, 2026-12-22: "Go uses live locations, while Plan does not"): never
        // told to wait their turn behind shorter trips.
        const go = modeRef.current === "go";
        // Asked for already, before the tap (Go's early start): that request's answer, not a second request.
        const body = routeRequestBody(plan.points, plan.preset, asked);
        const late = lateAnswer.current?.body === body ? lateAnswer.current.result : null;
        lateAnswer.current = null;
        phoneAsk.current?.stop?.();
        phoneAsk.current = null;
        if (plan.kept) {
          keptShown.current = null;
          return { ok: true, route: plan.kept };
        }
        const early = late ? null : (earlyStart.current?.take(body) ?? null);
        // That request is the one running for this plan: Cancel stops it by its own id.
        if (early && planId) scheduler.current?.adopt(planId, early.planId);
        // A plan replacing Go's full plan names it, so the API lets it wait for that plan's slot (routing audit S7).
        const asking: Promise<RouteResult> = late
          ? Promise.resolve(late)
          : early
          ? early.answer.catch(() => {
              // The early request failed: the fallback runs under this plan's own id again, so Cancel stops it.
              if (planId) scheduler.current?.adopt(early.planId, planId);
              return requestRoute(plan.points, plan.preset, { ...asked, replaces, planId, queuedS, go });
            })
          : requestRoute(plan.points, plan.preset, { ...asked, replaces, planId, queuedS, go });
        // Slow, and our server out of reach (OUT): the phone stands in where it can, else the request is waited for.
        const result = await answerOrOut(asking);
        if (result !== OUT) remember(key, plan, result);
        // The API could not follow this file (core/follow.py): its fitting rounds are planned, not traced again.
        if (follow && result !== OUT && result.ok && !result.route.follows_file && importBase.current) importBase.current.unfollowed = true;
        keptShown.current = null;
        // A kept route is keyed by the plan alone, not the manual mode: none stands in for one followed exactly.
        if (result !== OUT && (result.ok || !plannerOut(result.error) || followExact)) return result;
        if (followExact) return asking;
        // Busy, and said when to ask again: waited out first (routeScheduler.ts), and the phone stands in only after that.
        if (result !== OUT && !result.ok && result.error.retryAfterS !== undefined) {
          const now = Date.now();
          const was = busyPlan.current?.plan === plan ? busyPlan.current : { plan, since: now, times: 0 };
          busyPlan.current = { ...was, times: was.times + 1 };
          // The slot of the plan it replaces is waited out as long as the scheduler does.
          if (replaces ? now - was.since < REPLACE_PATIENCE_S * 1000 : was.times < MAX_WAITS && now + result.error.retryAfterS * 1000 - was.since <= PATIENCE_MS) return result;
        }
        // Nothing to stand in: the request's own answer.
        const own = () => (result === OUT ? asking : result);
        const stood: StoodInFor = {
          ask: () => {
            stood.stop?.();
            const quiet = newPlanId();
            stood.stop = () => cancelRoute(quiet);
            return requestRoute(plan.points, plan.preset, { ...asked, planId: quiet, go }).finally(() => (stood.stop = undefined));
          },
          body,
        };
        // On a crowded network the request may still get through: a good answer, however late, is the one used.
        const good: { answer?: RouteResult } = {};
        if (result === OUT) {
          const id = early?.planId ?? planId;
          const stop = id ? () => cancelRoute(id) : undefined;
          stood.stop = stop;
          void asking.then(
            (answer) => {
              if (stood.stop === stop) stood.stop = undefined;
              if (!answer.ok) return;
              good.answer = answer;
              takeLate(stood, answer);
            },
            () => {},
          );
        }
        const standIn = (route: RouteResponse): RouteResult => {
          if (good.answer) return good.answer;
          phoneAsk.current = stood;
          return { ok: true, route };
        };
        const left = leftStand.current;
        if (left && standing(left, left.iceMode === plan.iceMode)) {
          leftBack.current = left;
          return standIn(left.answer);
        }
        const kept = await keptAnswerFor<RouteResponse>(keptPlanKey(plan.points, plan.preset, plan.dials, viaIndices(plan.points, VIA_MARKS.isVia))).catch(() => undefined);
        if (!kept) {
          // Go with no signal, or the planner out (lib/offlinePlan.ts; Stephen, 2026-12-03 and 2026-12-28): the phone plans it
          // over the fallback map kept that holds it, said as "Fallback mode". Never while the planner answers; a kept route wins.
          if (modeRef.current !== "go" || shownNow.current.riding) return own();
          const phone = await loadOfflinePlan().then((m) => m.planOffline(plan.points, plan.preset, plan.dials), () => null);
          if (!phone) {
            offlineLib?.releaseOfflinePack();
            // A transit trip is not planned on the phone: said at once, and a late or quiet answer still replaces it.
            const said = offlineLib?.transitSaid(plan.preset, plan.points);
            if (!said || good.answer) return good.answer ?? own();
            phoneAsk.current = stood;
            return { ok: false, error: { kind: "router-down", status: 0, title: FALLBACK_MODE, message: said } };
          }
          return standIn(phone);
        }
        const stand = standIn(kept.answer);
        if (!good.answer) keptShown.current = kept;
        return stand;
      },
      onState: (state: SchedulerState) => {
        // A plan asked for and not sent yet has no step: never the last plan's.
        if (state.kind === "pending") setPlanSent(null);
        if (state.kind === "in-flight" || state.kind === "pending") setStatus({ kind: "loading" });
        else if (state.kind === "waiting") setStatus(state);
      },
      onResult: (plan: Plan, result: RouteResult) => {
        if (result.ok) {
          if (usesBikeshare(plan.preset) && keepsFirst(bikeshareOf(result.route)))
            firstAnswer.current = { key: sentPlanKey(plan.points, plan.preset, plan.dials), trip: optionsKey(plan.points, plan.preset), route: result.route };
          // Plan mode (v0.7.0, lib/planFirst.ts): the plan this route is drawn for, for Reset and for what the
          // next update changes; an update pressed for keeps the old line as a dashed ghost, with a summary.
          const before = drawnRef.current;
          const drawnNow: Drawn = {
            points: plan.points,
            ride: plan.ride ?? rideRef.current,
            dialsKey: plan.dialsKey ?? "",
            route: result.route,
            loop: loopStops(plan.preset, plan.dials.loop),
            pins: plan.pins ?? {},
            transitPick: plan.transitPick ?? null,
          };
          drawnRef.current = drawnNow;
          setDrawn(drawnNow);
          if (plan.pressed && before) {
            setGhost(before.route.geometry.coordinates);
            setChangeLine(changeSummary(before.route, result.route));
            // The per-leg details behind the summary's tap (inverted pyramid).
            setChangeDetails(legChanges(before, drawnNow, VIA_MARKS.isVia, (p) => namer.name(p)?.name));
          }
          setRoute(result.route);
          setRoutedPoints(plan.points);
          setRoutedLoop(loopStops(plan.preset, plan.dials.loop));
          replanned(plan, result.route);
          const vias = viaIndices(plan.points, VIA_MARKS.isVia);
          routedKey.current = keptPlanKey(plan.points, plan.preset, plan.dials, vias);
          routedStand.current = { key: routedKey.current, answer: result.route, asked: askedKey(plan.points, plan.preset, plan.dials, vias, drawnLegs(plan.points)), ice: plan.dials.ice ?? null, iceMode: plan.iceMode };
          // Brought back at another ice level than the plan's: planned once the connection is back, as any change is.
          const left = leftBack.current;
          leftBack.current = null;
          if (left) routedStand.current = { ...routedStand.current, ice: left.ice };
          leftStand.current = null;
          setStatus({ kind: "ok" });
          setOfflineKept(left !== null && left.ice !== (plan.dials.ice ?? null));
          // The planner answered: the kept fallback map is let go (a phone with a signal never holds one).
          if (!result.route.offline) offlineLib?.releaseOfflinePack();
          const kept = keptShown.current;
          const was = keptNotice.current;
          keptNotice.current = kept ? offlineRouteNotice(kept) : result.route.offline ? (offlineLib?.FALLBACK_ROUTE_NOTICE ?? null) : null;
          if (keptNotice.current) setNotice(keptNotice.current);
          else if (was) setNotice((n) => (n === was ? (was === offlineLib?.FALLBACK_ROUTE_NOTICE ? FALLBACK_OFF : null) : n));
          setStoodIn(kept !== null || result.route.offline === true);
          uncheckedKept.current = null;
          if (plan.kept === result.route) checkRemembered(plan, result.route);
        } else if (result.error.kind === "confirm-long") {
          setRoute(null);
          setStatus({ kind: "confirm", error: result.error });
        } else if (result.error.kind === "network" && !navigator.onLine && shownNow.current.answer && !shownNow.current.riding) {
          // Offline with a route on screen (P11): a change the planner cannot hear (another ride type) keeps the
          // working route, said as the last one (offlineLine), and is planned once the connection is back.
          setStatus({ kind: "ok" });
          setOfflineKept(true);
        } else {
          setRoute(null);
          if (result.error.kind === "very-long") {
            const asked = { ...askedOf(plan), quick: false };
            setLong({ points: plan.points, preset: plan.preset, planKey: plan.dialsKey ?? "", body: routeRequestBody(plan.points, plan.preset, asked), pressed: modeRef.current === "plan" && routePressed.current === plan.points, id: null });
          }
          setStatus({ kind: "error", error: result.error });
          const was = keptNotice.current;
          keptNotice.current = null;
          if (was) setNotice((n) => (n === was ? null : n));
        }
      },
      // Go's first route (v0.7.0, "Faster routing"): its full plan is asked for once it is shown.
      // Sent with an id, so a plan asked for meanwhile cancels it rather than waiting for it (routing audit S7, option
      // B; the owner, 2026-10-27).
      refine: (plan: Plan, shown: RouteResult, planId: string) =>
        shown.ok && shown.route.provisional
          ? () => {
              const key = memoryKey(plan);
              const { follow, ...asked } = askedOf(plan);
              // Only Go asks for a first route (`quick`), so this full plan is Go's.
              return requestRoute(plan.points, plan.preset, { ...asked, quick: false, planId, go: true, typedPlaces: placesTyped(plan.points, follow !== undefined) }).then((result) => remember(key, plan, result));
            }
          : null,
      cancel: (planId: string) => cancelRoute(planId),
      // The full plan replaces the first route before Start only, and is said once where it is another route; the
      // focus stays where it is, and the route's own sentence is not said again.
      onRefined: (plan: Plan, result: RouteResult) => {
        const now = shownNow.current;
        if (!result.ok || !takesRefined(now.answer, now.riding) || !now.answer) return;
        // A first route not yet said (it stood less than a moment) is not held: the full plan's sentence is the one said.
        const heard = routeSaidNow.current;
        // After a change of settings, what the change did (P3), not what the full plan did to Go's first route.
        const line = replanned(plan, result.route) ? null : heard ? betterRouteSaid(now.answer, result.route) : null;
        if (heard) setRefinedHeld({ route: result.route, said: heard });
        showInPlace(result.route);
        routedKey.current = keptPlanKey(plan.points, plan.preset, plan.dials, viaIndices(plan.points, VIA_MARKS.isVia));
        if (line) setNoticeSaying(line, line);
      },
      onRefineFailed: () => {
        const now = shownNow.current;
        if (takesRefined(now.answer, now.riding)) setNoticeSaying(FULL_PLAN_FAILED, FULL_PLAN_FAILED);
      },
      // Go's More direct and Calmer (lib/neighbours.ts), once the route shown is final: one request for both, at the
      // lowest priority, so nothing waits for it (a re-plan, Start or a ride's re-route goes at once). Not once Start is
      // pressed or a ride is on, not for a long ride, and not on a ride type that offers neither.
      // Plan asks for the named options alone, Fewer turns and All paved (the backlog's "fewer turns" item, 2026-11-12),
      // where the route has the turns or the unpaved riding for one to be worth asking (lib/neighbours.ts neighbourKinds):
      // Plan's traffic slider is its More direct and Calmer.
      after: (plan: Plan, final: RouteResult) => {
        const neighbours = neighboursAfter(plan, final);
        // A saved route just opened: its quiet requests first (openSaved), then the neighbours, one at a time.
        const saved = savedFollow.current;
        if (!saved || saved.key !== keptPlanKey(plan.points, plan.preset, plan.dials, viaIndices(plan.points, VIA_MARKS.isVia))) return neighbours;
        savedFollow.current = null;
        return async () => {
          await saved.run();
          return neighbours ? neighbours() : SAVED_ONLY;
        };
      },
      onAfter: (plan: Plan, result: AfterAnswer) => {
        const now = shownNow.current;
        if ("savedOnly" in result || !result.ok || !now.answer || now.answer.provisional || now.riding) return;
        const answer = now.answer;
        // Only the answer's own routes count as kept in place; options already shown for this answer keep their rows.
        setNeighbours((before) => ({
          answer,
          preset: plan.preset,
          dials: plan.dials,
          options: result.options,
          keepRouter:
            before && before.answer === answer ? before.keepRouter : Math.min(now.choice, answer.candidates?.length ?? 0),
          go: modeRef.current === "go",
        }));
      },
    });
  }

  // An old link's palette value (`cvd`, `blended`) is renamed in the address bar to its
  // neutral name, once, so copying the address does not pass it on (321; S4).
  useEffect(() => {
    const search = neutralPaletteSearch(window.location.search);
    if (search !== null) window.history.replaceState(null, "", `${window.location.pathname}${search}${window.location.hash}`);
  }, []);

  // A Group or Mass Ride's secret (lib/rideSeal.ts; Stephen 2026-10-29, Mass Ride too: "Mass rides should be encrypted
  // too."): its link carries it, so the ride is sealed end to end. Every page has one (Stephen 2026-10-29: "All rides
  // should have a key."): a page started afresh makes one; a page opened from a link has the link's, or, from a link
  // without one (an older link), makes its own, a new ride of the rider who opened it. Moving from Group to Mass Ride
  // or back makes a new one: they are different rides.
  // The page itself is opening a plan of the rider's own (a saved or kept route), told apart from a link pasted in.
  const ownHashOpen = useRef(false);
  const [groupSecret, setGroupSecret] = useState<string>(() => PLAN_SECRET ?? newRideSecret());
  // Whether this page made the secret (not one from a link opened here): made again when a ride ends. One the page made
  // on this device is still its own after a reload, in another tab, a sign-in or a visit to another page (lib/rideGroup.ts isOwnSecret).
  const groupSecretOwn = useRef(PLAN_SECRET_OWN);
  // The page's own secret for each plan (lib/rideGroup.ts planSecrets): each plan is its own ride.
  const ownSecrets = useRef<PlanSecrets | null>(null);
  ownSecrets.current ??= planSecrets();
  // The points the secret in force is for.
  const secretPlan = useRef(points);
  // The sent secret of the plan this one was changed from, until asked "Same ride or a new one?" (sameRideFirst).
  const editedFrom = useRef<string | null>(null);
  const presetBefore = useRef(preset);
  useEffect(() => {
    const was = presetBefore.current;
    presetBefore.current = preset;
    // Another ride type is another ride: nothing carried over to ask about.
    if (was !== preset) editedFrom.current = null;
    setGroupSecret((s) => {
      const next = presetSecret(was, preset, s, groupSecretOwn.current);
      groupSecretOwn.current = next.own;
      return next.secret;
    });
  }, [preset]);
  // Another plan of the page's own is another ride (2026-11-05): its own secret, the one it had if it was planned
  // before, else a new one. Clear starts afresh, even from a link's plan. A ride keeps its secret while it goes.
  useEffect(() => {
    if (secretPlan.current === points) return;
    secretPlan.current = points;
    if (riding) return;
    const empty = points.length === 0;
    if (empty) groupSecretOwn.current = true;
    if (empty) editedFrom.current = null;
    if (groupSecretOwn.current) {
      const next = ownSecrets.current!.secretFor(ridePlanKey(preset, points), empty);
      // A plan whose link went out, changed: the next link or Start ride asks "Same ride or a new one?" (the owner,
      // 2026-11-06), Same ride keeping the link that went out. Back to a plan whose own link went out, nothing is asked.
      editedFrom.current = editedFromNext(editedFrom.current, groupSecret, next, empty, (secret) => wasRideSent(secret));
      setGroupSecret(next);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- a change of points only; a change of type is above.
  }, [points]);
  // The page's own secret is kept for its plan, and marked as its own on this device.
  useEffect(() => {
    if (!groupSecretOwn.current) return;
    ownSecrets.current!.keep(ridePlanKey(preset, secretPlan.current), groupSecret);
    markOwnSecret(groupSecret);
  }, [groupSecret, preset]);
  // Keep the link in step with the plan, without adding history entries. Exactly encodePlan's
  // fragment, which never holds the weight (313); Copy link builds the same one (linkToCopy).
  useEffect(() => {
    const hash = withSecret(encodePlan(points, preset, dials, viaIndices(points, VIA_MARKS.isVia), undefined, undefined, "q", notes), isRideLinkType(preset) ? groupSecret : null);
    writtenHash.current = hash;
    window.history.replaceState(null, "", hash);
    // A link waiting in a box to be copied (LinkBox.tsx) was the link before this change (the correctness review's N4).
    setShareBox("");
  }, [points, preset, dials, namesVersion, notes, groupSecret]);

  // A link pasted into this tab, or the back button, changes the fragment
  // without a reload: open the plan it names. Read as a typed message (lib/planHash.ts hashLink; the 2026-12-02
  // review, PL-05 and Ride R5): `#at=` moves the map and nothing else; a fragment with no plan in it changes nothing;
  // and on the bike (a ride or Roam) no link changes the plan, the ride type or the ride's secret under the ride: the
  // rider is asked, as for the phone app's links (lib/rideLinks.ts), and a yes opens it by a real load, ending the
  // ride; otherwise the page's own fragment is put back.
  useEffect(() => {
    const putBack = () => window.history.replaceState(null, "", `${window.location.pathname}${window.location.search}${writtenHash.current}`);
    const onHash = () => {
      if (window.location.hash === writtenHash.current) return;
      // A Roam broadcast's link opened in this tab: follow its leader; the plan stays as it is.
      const follow = roamLinkFrom(window.location.hash);
      if (follow) {
        setRoamBroadcast((b) => (b?.leading ? b : { ...follow, leading: false }));
        return;
      }
      // The page's own opens (a saved or kept route, ownHashOpen) are the rider's choice already: not asked again.
      const link = hashAction(window.location.hash, onBikeNow.current && !ownHashOpen.current);
      if (link.do === "move") {
        putBack();
        mapRef.current?.jumpTo({ center: link.point, zoom: AT_ZOOM });
        return;
      }
      if (link.do === "keep") {
        putBack();
        return;
      }
      if (link.do === "ask") {
        if (window.confirm(OPEN_LINK_ASK)) leaveForLink(window.location.href);
        else putBack();
        return;
      }
      const plan = link.plan;
      // A link from outside: its secret. One of the rider's own (a saved or kept route), or a link without a secret (an
      // older one), is a new ride of theirs: a new secret.
      const own = ownHashOpen.current;
      ownHashOpen.current = false;
      const linked = own ? null : secretFrom(window.location.hash);
      groupSecretOwn.current = linked === null;
      setGroupSecret(linked ?? newRideSecret());
      ownSecrets.current!.forget();
      editedFrom.current = null;
      if (!own) forgetOpenRoute();
      setConfirmedKm(null);
      // Another plan: undo does not reach back into the one before it.
      history.current.clear();
      setCan({ undo: false, redo: false });
      rideRef.current = { preset: plan.preset, dials: plan.dials, imported: null };
      setImported(null);
      // Another plan's route opens with the ride card folded, as a first route does.
      setCardOpen(null);
      // A plan opened from a link opens drawn, in Plan as in Go (v0.7.0), and is not compared with the last one.
      forgetDrawn();
      setRouteAsk((n) => n + 1);
      setPoints(VIA_MARKS.detailsAt(VIA_MARKS.iconAt(VIA_MARKS.nameAt(VIA_MARKS.markDrawn(VIA_MARKS.markAt(plan.points, plan.vias), plan.drawn), plan.names), plan.icons), plan.details));
      // And its start or end asked for exactly where it is (`ex`, 2026-12-14), on the same pairs, before they are drawn.
      VIA_MARKS.markExact(plan.points, plan.exact);
      // Its points stay where they are, at a station too.
      plan.points.forEach((point) => wayInKept.current.add(lonLatKey(point)));
      // And its notes (2026-11-10); an older link has none.
      setNotes(plan.notes);
      // The link's ride type comes with its own secret, or none: not a change of type that makes one.
      presetBefore.current = plan.preset;
      setPreset(plan.preset);
      setDials(plan.dials);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, [leaveForLink]);

  // The browser's Back button can restore this page from its back/forward cache with no new load,
  // so `planToOpen` never reads the plan kept for the stress page or the sign-in link. That Back
  // undid the trip the copy was kept for: drop it, so it cannot bring back a plan the rider
  // clears next (the correctness re-check's C8).
  useEffect(() => {
    const onShow = (e: PageTransitionEvent) => {
      if (e.persisted) forgetPlan(tabSession());
    };
    window.addEventListener("pageshow", onShow);
    return () => window.removeEventListener("pageshow", onShow);
  }, []);

  // Plan mode: write the plan first, then route (v0.7.0, lib/planFirst.ts). Go routes whenever the plan changes;
  // Plan routes on its Route button, except a plan opened from a link, a kept route or a file (it opens drawn),
  // the stations or a transit option chosen for the route shown (they re-plan it at once), and Undo back to the
  // drawn plan after a Clear (it is drawn again).
  const planFirst = mode === "plan" && !riding;
  const [routeAsk, setRouteAsk] = useState(initialPlan.points.length >= 2 || plansFromStart(initialPlan.preset, initialPlan.points, initialPlan.dials) ? 1 : 0);
  const routedAsk = useRef(0);
  const asked = useRef<{ points: LonLat[]; preset: PresetId; routeKey: string; planKey: string; confirmedKm: number | null; ice?: string } | null>(null);
  const drawnRef = useRef<Drawn | null>(null);
  const [drawn, setDrawn] = useState<Drawn | null>(null);
  // The server's later look for a calmer route (lib/calmerLater.ts; the owner, 2026-12-19): asked while the route sheet
  // shows a final route and no ride has started; Use it takes the route it found in place of the answer, as the full
  // plan takes Go's first route's place (onRefined).
  // A route shown in the place of the one drawn for the same plan (the full plan's, the later look's).
  const showInPlace = (next: RouteResponse) => {
    drawnRef.current = drawnRef.current ? { ...drawnRef.current, route: next } : drawnRef.current;
    if (drawnRef.current) setDrawn(drawnRef.current);
    setRoute(next);
  };
  const calmerFound = useCalmerLater(answer, !riding && !!answer && !answer.provisional);
  // The plan differs from the one the route shown was drawn for: the line greys, and the button reads Update route.
  const planEdited = planFirst && planChanged(drawn, points, preset, planKey);
  // The same for the ride type and settings alone, not the points: what Ride settings' Done plans on a phone.
  const settingsEdited = planEdited && drawn !== null && planChanged({ ...drawn, points }, points, preset, planKey);
  const [changeDetails, setChangeDetails] = useState<string[]>([]);
  const [ghost, setGhost] = useState<LonLat[] | null>(null);
  const [changeLine, setChangeLine] = useState<string | null>(null);
  // Plan's "Keep to compare" (lib/compareRoutes.ts; the backlog's "choose between routes in Plan", 2026-11-13): the
  // plan and the route the rider kept, its dials as sent (for the planner's stand-in answer when the rider goes back).
  // Lasts until Stop comparing or Clear; a change of plan keeps it, which is the point.
  const [compareKept, setCompareKept] = useState<{ drawn: Drawn; dials: Dials; route: RouteResponse } | null>(null);
  // Go's ends picked or pressed (goTo), and the racks moved to from them (Stephen, 2026-11-01: the rack offer only for
  // a destination just picked or pressed, not every route opened from a link, a save or Plan). Kept through undo;
  // another plan opened (forgetDrawn) starts the list again.
  const [pickedEnds, setPickedEnds] = useState<LonLat[]>([]);
  /** Another plan opened (a link, a file): no Reset back to the last one, and no summary against it. */
  const forgetDrawn = () => {
    // A route kept to compare is for this plan: another plan opened is another trip.
    setCompareKept(null);
    setPickedEnds([]);
    drawnRef.current = null;
    setDrawn(null);
    setGhost(null);
    setChangeLine(null);
    setChangeDetails([]);
  };

  // The plan changed, or Plan left, while the ice check or its question was up: neither is for this plan.
  const dropIceFirst = () => {
    if (!iceCheck.current) return;
    asked.current = null;
    endIceFirst();
  };
  useEffect(() => {
    const on = asked.current;
    if (iceCheck.current && planFirst && on?.points === points && on.preset === preset) iceRedo.current = true;
    else dropIceFirst();
  }, [points, preset, planKey, mode]);
  // Route when the plan changes (Go) or the Route button is pressed (Plan).
  useEffect(() => {
    const now = sendNow.current;
    sendNow.current = false;
    // A Run loop from its start alone, at its target distance (lib/presets.ts runs, core/run_plan.py target_loop), and a
    // Rebalance Ride, which has no destination (lib/loop.ts plansFromStart).
    if (points.length < 2 && !plansFromStart(preset, points, planDials)) {
      scheduler.current?.clear();
      setRoute(null);
      setStatus({ kind: "idle" });
      // The next route opens with the ride card folded.
      setCardOpen(null);
      asked.current = null;
      return;
    }
    const pressed = routeAsk !== routedAsk.current || iceRedo.current;
    iceRedo.current = false;
    routedAsk.current = routeAsk;
    const last = asked.current;
    const samePlan = last !== null && last.points === points && last.preset === preset && last.routeKey === routeKey;
    const sameAsk = samePlan && last.planKey === planKey && last.confirmedKm === confirmedKm;
    if (!pressed && sameAsk && last.ice === planDials.ice) return;
    // In Plan every change waits for Route, the stations and a transit option too (they are part of planKey).
    const backToDrawn = answer === null && drawnRef.current !== null && !planChanged(drawnRef.current, points, preset, planKey);
    // But not the ice level alone (lib/winterRoute.ts): the route drawn is planned again for it, in Plan as in Go, so
    // the card never says "adjusted" over a route that is not.
    const forIce = sameAsk;
    if (planFirst && !pressed && !backToDrawn && !forIce) return;
    const chosen = iceChosen.current;
    iceChosen.current = false;
    // Being checked or asked about; or settled before the plan started, where the ice card offers the change (savedIceAsk).
    if (!pressed && (iceCheck.current || (forIce && !chosen && iceSettled.current.has(points)))) return;
    asked.current = { points, preset, routeKey, planKey, confirmedKm, ice: planDials.ice };
    const planOf = (dials: Dials, asMode: IceMode): Plan => ({
      points,
      preset,
      dials,
      confirmLong: sendsConfirmation(points, confirmedKm),
      ride: rideRef.current,
      dialsKey: planKey,
      pressed: pressed && planFirst,
      pins: stationPins,
      transitPick,
      iceMode: asMode,
      // Go shows the first good route at once and swaps in the full plan before Start (v0.7.0, "Faster routing");
      // Plan keeps the full search on its Route button.
      quick: mode === "go" && !riding,
    });
    const send = (dials: Dials, asMode: IceMode, kept?: Plan["kept"]) =>
      scheduler.current?.request({ ...planOf(dials, asMode), kept }, { now: now || (goPickedNow.current && mode === "go"), kept: !!kept });
    // Back to a plan planned a little while ago: its route, at once. The same plan asked for again is planned afresh.
    const kept = pressed && sameAsk ? undefined : memory?.find(memoryKey(planOf(planDials, iceMode)));
    const line = planFirst && (pressed || !forIce) ? iceFirstLine(points, loopStops(preset, planDials.loop)) : null;
    const first = line !== null && icePriced();
    if (pressed || !forIce) iceSettled.current[first ? "add" : "delete"](points);
    if (first && !iceKnown()) {
      const check = (iceCheck.current = {});
      setIceFirst("checking");
      const ride = String(startsMs ?? "now");
      // A shared route's own line first (openSaved), which asks nothing here.
      void Promise.resolve(SHARED_WAIT)
        .then(() => (iceCheck.current === check && !sharedRevoked ? soonOrNull(loadIceFirst().then((m) => m.winterAhead(line, startsMs)), ICE_FIRST_WAIT_MS) : null))
        .then((found) => {
        if (iceCheck.current !== check) return;
        if (!found) {
          iceCheck.current = null;
          setIceFirst(null);
          return send(planDials, iceMode, kept);
        }
        const choose = (to: IceMode) => {
          const held: WinterHeld = { level: found.level, at: Date.now(), area: areaOf(points[0]), ride };
          const ice = iceLevelFor(held, to, points[0], held.at);
          iceCheck.current = null;
          iceAnswered.current = `${held.area} ${ride}`;
          // Noted as asked, so the effect plans nothing again when planDials catches up.
          if (asked.current) asked.current = { ...asked.current, ice };
          setWinterHeld(held);
          setIceMode(to);
          setIceFirst(null);
          send({ ...planDials, ice }, to, ice === planDials.ice ? kept : undefined);
        };
        setIceFirst({ why: found.why, choose });
      });
    } else {
      endIceFirst();
      send(planDials, iceMode, kept);
    }
    goPickedNow.current = false;
    // planKey: Avoid stairs too (2026-11-02), which planDials does not carry.
    // eslint-disable-next-line react-hooks/exhaustive-deps -- keyed as before, plus planKey
  }, [points, preset, planDials, planKey, confirmedKm, routeAsk, planFirst]);

  // The long-ride question and every error are in the sheet; on a phone whose
  // sheet is hidden they would otherwise be invisible, so the sheet opens
  // (sheet.ts), for each new one.
  useEffect(() => {
    if (opensSheet(status.kind)) {
      setPanelOpen(true);
      // The question and the errors are in the planner, not in a bar sheet; if a sheet was open, the
      // focus goes to the error or the question, not back to the bar button.
      viewCause.current = status.kind === "confirm" ? "confirm" : "error";
      setView("planner");
    }
    // Go (P11): an error answering a place just picked takes the focus from Where to?, which would otherwise sit
    // empty and focused under it, as if the trip were gone (the trip stays shown under the error).
    if (status.kind === "error" && modeRef.current === "go" && document.activeElement?.closest(".go-search")) errorRef.current?.focus();
  }, [status]);

  // Where the focus goes when the view changes (lib/sidebar.ts focusOnViewChange, where every
  // transition is tested): a sheet's heading, the bar button that
  // opened it on the way back, or the error or the long-ride question that brought the planner back.
  useEffect(() => {
    const was = prevView.current;
    prevView.current = view;
    // P3: Go's Ride sheet closed after a change of ride type or settings shows Go's sheet from its totals, where the
    // change shows (it stayed scrolled down to the chips, Mass Ride's time off-screen); the focus goes back as ever.
    // Edit route the same, after a change of its points (its X was half cut off).
    const rideKey = JSON.stringify([preset, dials, points]);
    const changes = (v: PanelView) => v === "ride" || v === "points";
    if (changes(view) && !changes(was)) rideAtSheet.current = rideKey;
    const toTotals = changes(was) && !changes(view) && modeRef.current === "go" && rideAtSheet.current !== rideKey;
    const target = focusOnViewChange({ was, view, cause: viewCause.current });
    if (target === null) return;
    if (target.kind === "opener") {
      const opener = backTo.current;
      const back = view === "planner" ? plannerScroll.current : null;
      // Another plan or route since (a GPX file opened from Save & load): the place in the old one means nothing.
      const toTop = toTotals || (back !== null && (back.points !== points || back.route !== shown));
      const preventScroll = toTotals || back !== null;
      if (opener?.isConnected && opener.offsetParent !== null) opener.focus({ preventScroll });
      else plannerHeadingRef.current?.focus({ preventScroll });
      if (toTop) scrollPanelToTop();
      else if (back) {
        panelBodyRef.current?.scrollTo?.({ top: back.body });
        panelRef.current?.scrollTo?.({ top: back.panel });
      }
    } else if (target.kind === "error") errorRef.current?.focus();
    else if (target.kind === "plan") planButtonRef.current?.focus();
    else if (target.kind === "planner") {
      // The Plan button (OWNER-DECISIONS 392): the planner's heading, at the top of the panel.
      plannerHeadingRef.current?.focus();
      panelBodyRef.current?.scrollTo?.({ top: 0 });
    }
    else {
      const heading = document.getElementById(`sheet-${target.view}-title`);
      heading?.focus();
      heading?.scrollIntoView?.({ block: "start" });
      // Go's climb figure opens the Ride sheet at the Hills slider (P3): its settings opened, the slider focused.
      if (target.view === "ride" && hillsOnOpen.current) {
        hillsOnOpen.current = false;
        askSettings("hills");
      }
    }
  }, [view]);

  // The long-ride question takes the focus when it comes, so a keyboard rider lands on it (once the
  // sheet is open: a hidden button cannot take it). Not again on the way back from a bar sheet while
  // it is pending: Back goes to the bar button (the correctness review's N8); a question that came
  // while a sheet was open takes the focus through the effect above.
  const focusPlan = focusesPlanButton(status.kind, panelOpen);
  const viewNow = useRef(view);
  viewNow.current = view;
  // The ride type and settings as Go's Ride sheet opened (P3, the view effect), and whether it opens at Hills.
  const rideAtSheet = useRef<string | null>(null);
  const hillsOnOpen = useRef(false);
  // Go's ride settings asked for: the popup's Settings, or the climb figure at the Hills slider (lib/sidebarParts.ts).
  const [settingsAsk, setSettingsAsk] = useState<{ n: number; dial?: string }>({ n: 0 });
  const askSettings = (dial?: string) => setSettingsAsk(({ n }) => ({ n: n + 1, dial }));
  const goSheetNow = useRef(goSheet);
  goSheetNow.current = goSheet;
  const myGoRef = useRef(myGo);
  myGoRef.current = myGo;
  const meRef = useRef(me);
  meRef.current = me;
  // After the view's own focus (above): a Go place picked leaves the focus on the route's heading when it would
  // otherwise be lost (on the page, a hidden box, or the planner's hidden heading); anything else focused stays.
  useEffect(() => {
    if (!goFocusRoute.current) return;
    goFocusRoute.current = false;
    const active = document.activeElement;
    const lost = !(active instanceof HTMLElement) || active === document.body || active === plannerHeadingRef.current || active.getClientRects().length === 0;
    if (lost) routeHeadingRef.current?.focus({ preventScroll: true });
  }, [points]);
  useEffect(() => {
    if (focusPlan && viewNow.current === "planner") planButtonRef.current?.focus();
  }, [focusPlan]);

  // After Remove, the focus goes to the next Remove button, or (none left) to the search; after Clear
  // (index -1), to the search, Go's Where to? in Go, once the cleared route no longer hides it.
  useEffect(() => {
    const index = focusAfterRemove.current;
    if (index === null) return;
    const target = index < 0 ? null : removeRefs.current[Math.min(index, points.length - 1)];
    const search = pointsSearchRef.current ?? panelRef.current?.querySelector(".go-search") ?? null;
    const input = search?.querySelector<HTMLElement>("input");
    if (index < 0 && (!input || input.closest("[hidden]"))) return;
    focusAfterRemove.current = null;
    focusPoint(target ?? input);
  }, [points, route, status]);

  // The latest points, for handlers the map holds on to between renders.
  const pointsRef = useRef(points);
  pointsRef.current = points;

  // Said again in a popup open on a phone (Sidebar.tsx SheetFrame), where the page behind it, this region too, is inert.
  const announce = useCallback((text: string) => {
    setSaid((s) => ({ text, count: s.count + 1 }));
    sayInPopup(text);
  }, []);
  // Offered on the answer's own route, as planned only: not an option chosen, nor the way round an Avoid junction.
  // "Calmer route found." is said once (useCalmerOffer); Use it shows the route in place and, as the full plan's swap
  // does (refinedHeld), the route region says one line, "Calmer route shown.", not the whole new route.
  const takeCalmer = useCalmerOffer(calmerFound, choice === 0 && !aroundAvoid, announce, (next, said) => {
    if (shownNow.current.riding) return;
    setRefinedHeld({ route: next, said });
    showInPlace(next);
  });
  // Extra narration (lib/announceLevel.ts): said only at Full; Brief, Go's default, keeps to the essentials.
  const announceLevelNow = useRef<AnnounceLevel>("full");
  const announceExtra = useCallback((text: string) => {
    if (saysExtra(announceLevelNow.current)) announce(text);
  }, [announce]);

  // My Go (lib/myGo.ts; the owner's choice 2): signed in it is the account's (GET /api/me/go, read once
  // the page knows it is signed in), and an account's ride may still set Go's ride type while the view is
  // only the screen's guess; signed out, the device's. A save goes to the account only once it has been read,
  // so a Home is never overwritten by a save made before the page knew it.
  const accountMyGoRead = useRef(false);
  const rideTouched = useRef(false);
  const myGoSaidTimer = useRef<number | undefined>(undefined);
  const sayMyGo = (text: string) => {
    window.clearTimeout(myGoSaidTimer.current);
    setMyGoSaid("");
    myGoSaidTimer.current = window.setTimeout(() => setMyGoSaid(text), 150);
  };
  const saveMyGoNow = (next: MyGo, speak = true, onSaved?: (saved: boolean) => void) => {
    setMyGo(next);
    if (meRef.current.signed_in) {
      if (!accountMyGoRead.current) {
        onSaved?.(false);
        return;
      }
      saveAccountCopy(next);
      void saveMyGo(window.location.origin, next).then((saved) => {
        if (saved) setMyGo(saved);
        if (speak) sayMyGo(saved ? MY_GO_SAVED : MY_GO_NOT_SAVED);
        onSaved?.(saved !== null);
      });
    } else {
      // Signed in but with no signal (the account's copy is still kept): the copy, never the device's own My Go,
      // so the account's Home is not left on the phone after a sign-out.
      if (readStartMyGo().account) saveAccountCopy(next);
      else saveDeviceMyGo(next);
      if (speak) sayMyGo(MY_GO_SAVED_DEVICE);
      onSaved?.(true);
    }
  };
  // Home alone (lib/homeSet.ts): from the Home sheet's search, the map, or Settings. Said at once, politely, through
  // the page's region ("Home set to <name>."); the focus stays where it is. Signed in, a save the account refused
  // is said after it; signed out, it is kept on this device.
  const setHome = (home: Home | null) => {
    announce(home ? homeSetSaid(home) : HOME_CLEARED);
    saveMyGoNow({ ...myGoRef.current, home }, false, (saved) => {
      if (!saved) announce(MY_GO_NOT_SAVED);
    });
  };
  // Favorite places (lib/favoritePlaces.ts): read once signed in, and again when Favorites opens if that failed.
  const loadFavorites = () => {
    if (favoritePlacesRef.current !== null || favoritesLoading.current) return;
    favoritesLoading.current = true;
    void fetchFavoritePlaces(window.location.origin).then((places) => {
      favoritesLoading.current = false;
      if (!places || favoritePlacesRef.current !== null) return;
      favoritesSaving.current?.loaded(places);
      favoritePlacesRef.current = places;
      setFavoritePlaces(places);
    });
  };
  // The whole list saved at once, shown and said at once; a save refused, with nothing changed since, puts back the
  // list the account last confirmed and says so. Before the list is read there is nothing to save to.
  const keepFavorites = (change: (places: FavoritePlace[]) => FavoritePlace[] | null, said: string): boolean => {
    const now = favoritePlacesRef.current;
    if (now === null) {
      announce(FAVORITES_NOT_LOADED);
      loadFavorites();
      return false;
    }
    const next = change(now);
    if (next === null) {
      announce(FAVORITES_FULL);
      return false;
    }
    favoritePlacesRef.current = next;
    setFavoritePlaces(next);
    announce(said);
    void favoritesSaving.current?.changed();
    return true;
  };
  const addFavorite = (place: FavoritePlace) => keepFavorites((places) => (place.work ? withWork(places, place) : withFavorite(places, place)), favoriteSavedSaid(place));
  const removeFavorite = (place: FavoritePlace) => keepFavorites((places) => withoutFavorite(places, place), favoriteRemovedSaid(place));
  // Edit's Move up and Move down (Stephen 2026-10-30: "order favorites"): said as the popout row it is now in, Home and
  // Work's two rows counted. False when it did not move (already at an end, or the list changed under the press).
  const moveFavorite = (place: FavoritePlace, by: -1 | 1): boolean => {
    const others = othersOf(favoritePlacesRef.current ?? []);
    const row = others.findIndex((p) => samePoint(p.point, place.point)) + by;
    if (row < 0 || row >= others.length) return false;
    return keepFavorites((places) => withFavoriteMoved(places, place, by), favoriteMovedSaid(place, row + 3, others.length + 2));
  };
  // Saved settings (v0.7.0): the account's win on sign-in; an empty account takes this device's.
  const lastSettings = useRef<SettingsDoc | null>(null);
  // The favorite ride types are saved with the rest (lib/favoriteRides.ts); a star pressed is a change.
  const favoriteRides = useFavoriteRides();
  const ownRides = useOwnRideTypes();
  const [settingsSynced, setSettingsSynced] = useState(false);
  const [homeAsk, setHomeAsk] = useState<HomeOffer | null>(null);
  // This device's settings when the page first asked for the account's: a read that comes later (retryUntil) keeps
  // what was changed here since (lib/accountSettings.ts signInLate).
  const settingsAtLoad = useRef<SettingsDoc | null>(null);
  if (settingsAtLoad.current === null) settingsAtLoad.current = deviceSettings({ preset, dials }, undefined, weightStore.current?.setting());
  // The account's My Go, or which of the rider's own Go starts on, read after the page opened: Go's ride type follows.
  const startGoOn = (ride: PresetId | null) => {
    if (!laterMyGoApplies(OPENING.by, modeSwitched.current) || OPENING.mode !== "go" || PLAN_LINK || rideTouched.current || pointsRef.current.length > 0) return;
    const start = goStartsWith(ride);
    if (!start) return;
    setPreset(start.preset);
    setDials(start.dials);
  };
  // True once the account's settings were read (whether this page then took them or not); false to try again
  // (retryUntil: a few times, then on the next focus or back online).
  const syncSettingsOnSignIn = async (origin: string, live: () => boolean): Promise<boolean> => {
    const deviceNow = () => deviceSettings({ preset: rideRef.current.preset, dials: rideRef.current.dials }, undefined, weightStore.current?.setting());
    const account = await fetchSettings(origin);
    if (!live()) return true;
    if (account === undefined) return false;
    const device = deviceNow();
    // Saved layers the account never answered for (a page closed at once, a failed save) are changes too, whenever made.
    const mapsWere = maps.pending();
    const ridesWere = rideLayers.pending();
    if (mapsWere && settingsAtLoad.current) settingsAtLoad.current.maps = mapsWere;
    if (ridesWere && settingsAtLoad.current) settingsAtLoad.current.rideLayers = ridesWere;
    const step = signInLate(account, device, settingsAtLoad.current ?? device, unitsPending());
    // A pending Units choice is done with once the account holds it. A save that fails keeps it pending, and leaves
    // the account's copy as the last saved, so the next change here sends the whole of it again (the auto-save).
    const keep = (saved: boolean) => {
      if (saved) setUnitsPending(false);
      else lastSettings.current = account;
    };
    if (!step.save) setUnitsPending(false);
    const save = (doc: SettingsDoc) => void saveSettings(origin, doc).then((saved) => {
      keep(saved);
      if (saved) layersKept(doc);
    });
    if (step.kind === "push-device") {
      lastSettings.current = device;
      save(device);
    } else {
      applyToDevice(step.doc);
      reloadFavorites();
      reloadOwn();
      reloadLayers();
      if (accountMyGoRead.current) startGoOn(myGoRef.current.ride);
      // The account's weight, or cleared when it was cleared elsewhere; an account from before it kept one
      // leaves this device's, which the save below then puts in the account.
      if (step.doc.weight === null) {
        weightStore.current?.clear();
        setWeight(null);
      } else if (step.doc.weight) {
        weightStore.current?.save(step.doc.weight);
        setWeight(step.doc.weight);
      }
      const { speed, speeds } = step.doc;
      if (speed !== undefined || speeds) setRidingSpeeds((now) => ({ all: speed === undefined ? now.all : speed, by: speeds ?? now.by }));
      // The account's units, where this page was opened in the other (a reload, once: the device now keeps them). In
      // a ride or Roam, no reload, which would stop the cues: they switch at once, the reload owed for the ride's end.
      if (step.doc.units && step.doc.units !== units()) {
        if (ridingNow.current || roamingNow.current) void switchUnitsInRide(step.doc.units);
        else void chooseUnits(step.doc.units);
      }
      lastSettings.current = step.doc;
      if (!step.save) layersKept(step.doc);
      // What was changed on this device since load goes to the account (auto-save waits for this read).
      if (step.save) {
        lastSettings.current = step.save;
        save(step.save);
      }
      setWaterPrefsState((prefs) => ({ ...readWaterPrefs(), on: prefs.on }));
      setClimbsFromState(readClimbsFrom());
      views.signedIn({ water: readWaterPrefs().on, climbs: readClimbsOn(), topo: storedTopoLines() === true });
      const plan = planFromSetting(step.doc.plan);
      if (plan && !PLAN_LINK && !rideTouched.current && pointsRef.current.length === 0 && modeRef.current !== "go") {
        setPreset(plan.preset);
        // An empty plan in Plan still starts as a loop when the account's plan replaces the dials.
        setDials(modeRef.current === "plan" ? planStartDials(plan.preset, plan.dials) : plan.dials);
      }
      if (!sameSettings(step.doc, device)) announce(ACCOUNT_SETTINGS_USED);
    }
    setSettingsSynced(true);
    return true;
  };
  useEffect(() => {
    let live = true;
    let stopSync: (() => void) | undefined;
    const origin = window.location.origin;
    void fetchMe(origin).then(async (found) => {
      if (!live) return;
      setMe(found);
      longTripsOn.current = found.long_trips === true;
      // A tab left in Review by an account that may no longer review opens in Plan; this device's last Review
      // comes back once the account is known to be one that may (lib/appMode.ts reopenReview).
      const reviews = found.can_change_lts;
      if (!reviews && modeRef.current === "review") {
        setModeState("plan");
        writeTabMode("plan");
      } else if (reopenReview({ lastReview: readLastReview(), canReview: reviews, by: OPENING.by, switched: modeSwitched.current, mode: modeRef.current })) {
        modeSwitched.current = true;
        setModeState("review");
        leaveGo();
      }
      if (!found.signed_in) {
        // The 311 checklist (lib/report311Log.ts): this device's own, never an account's copy. Only when the
        // server answered signed out (fetchMe's NO_ME is also its answer with no signal, signed in or not).
        if (found !== NO_ME) {
          report311Log().signOut();
          layersSignedOut();
        }
        // Signed out (or the account's copy is from before a sign-out): this device's My Go.
        // Not with no signal (NO_ME): the account's copy, Home and places, is what Go has then (Go with no signal).
        if (forgetAccountCopies(found !== NO_ME)) setMyGo(readStartMyGo().myGo);
        return;
      }
      const trip = tripToOpen(tabSession());
      if (trip && found.long_trips) showLongTripRef.current(trip, []);
      stopSync = retryUntil(() => syncSettingsOnSignIn(origin, () => live), window);
      // The 311 checklist (lib/report311Log.ts): this device's and the account's, merged by entry.
      void report311Log().signIn();
      loadFavorites();
      const account = await fetchMyGo(origin);
      if (!live || !account) return;
      accountMyGoRead.current = true;
      setMyGo(account);
      saveAccountCopy(account);
      // A Home kept on this device while signed out: offered to the account, never merged silently.
      setHomeAsk(homeOffer(deviceHome(), account.home));
      // The view stays the screen's; Go still takes the account's ride type if nothing has been touched.
      startGoOn(account.ride);
    });
    return () => {
      live = false;
      stopSync?.();
    };
  }, []);
  // The installable app (WEB-NAV-plan.md section 8): a new version ready, and offline, said through the
  // same region; shown at the top of the planner (InstallableApp.tsx).
  // Offline, the line said is the one shown (lib/appWorker.ts offlineLine): the last route, where one is on screen.
  const routeOnScreen = useRef(false);
  // A route Go planned on the phone is not the last route: its own line says what it is (lib/offlinePlan.ts).
  const phoneRouteOnScreen = useRef(false);
  const appStatus = useAppStatus(riding, announce, () => (routeOnScreen.current && !phoneRouteOnScreen.current ? OFFLINE_LAST_ROUTE : OFFLINE_SAID));
  // Back online after a plan kept the last route (P11): the plan now on the page is asked for.
  useEffect(() => {
    if (appStatus.offline || !offlineKept) return;
    setOfflineKept(false);
    sendNow.current = true;
    setRouteAsk((n) => n + 1);
  }, [appStatus.offline, offlineKept]);
  useEffect(() => {
    if (!appStatus.offline) uncheckedKept.current?.();
  }, [appStatus.offline]);
  // A fallback route on screen (lib/offlinePlan.ts): the planner is checked quietly (watchPlanner);
  // once it plans again, the plan is asked for again and the server's route replaces it.
  // In Plan too, till the plan is edited. Not during a ride (RideMode plans its route again as the signal returns), and the kept map is let go once no
  // fallback route is shown.
  // A kept route standing in is replaced the same way.
  const noticeShown = route?.offline === true && notice === offlineLib?.FALLBACK_ROUTE_NOTICE ? null : notice;
  const phoneRouteShown = route?.offline === true && !riding;
  planEditedNow.current = planEdited;
  const standInShown = route !== null && (stoodIn || phoneRouteShown) && !riding && !planEdited ? route : null;
  useEffect(() => {
    if (!phoneRouteShown) offlineLib?.releaseOfflinePack();
  }, [phoneRouteShown]);
  // Nothing found on the phone, said under "Fallback mode" (a transit trip): checked the same way.
  const standInFor = standInShown ?? (status.kind === "error" && status.error.title === FALLBACK_MODE ? status.error : null);
  useEffect(() => {
    if (!standInFor) return;
    let live = true;
    let stop: (() => void) | undefined;
    const mine = phoneAsk.current;
    void loadOfflinePlan().then(
      (m) => {
        if (!live) return;
        let stood: StoodInFor | null = null;
        stop = m.watchPlanner(
          async () => (stood = phoneAsk.current)?.ask() ?? null,
          (answer) => takeLate(stood, answer),
        );
      },
      () => {},
    );
    return () => {
      live = false;
      stop?.();
      mine?.stop?.();
    };
  }, [standInFor]);
  // Bumped when a route is kept, so Settings' list reads the store again.
  const [keptVersion, setKeptVersion] = useState(0);
  const [keeping, setKeeping] = useState(false);
  const [keepSpoken, setKeepSpoken] = useState({ text: "", count: 0 });
  const keepAbort = useRef<AbortController | null>(null);
  // Keep for offline: the installed app's (465a) and, by the owner's choice of 2026-10-10, a tab's too (keepOffered is the one switch).
  const keepShown = keepOffered(installedApp());
  // Once a while after load (not at it: the store's first open takes about a second), what a keep or a
  // removal cut short left unnamed is deleted (offlineKeep.ts sweepKept).
  useEffect(() => {
    const timer = window.setTimeout(() => void sweepKept(), 20_000);
    return () => window.clearTimeout(timer);
  }, []);
  // Turn accessibility mode on or off, say so, and keep it (lib/accessMode.ts accessModeToggle). From the page's
  // first button, turning it on puts the focus on Map tools (focusTools); turning it off leaves the focus on the
  // switch pressed, which is always on the page. High contrast and Large text during a ride go with it
  // (accessModeParts): one shared mode, each of the two still a switch of its own in Settings.
  const toggleAccessMode = useCallback(
    (focusTools: boolean) => {
      const step = accessModeToggle(accessMode, focusTools);
      writeAccessMode(step.next);
      const parts = accessModeParts(step.next);
      setAccessibility(parts.contrast);
      setRideText(parts.largeText ? "large" : "normal");
      focusToolsNext.current = step.focusTools;
      focusAtPress.current = document.activeElement;
      setAccessMode(step.next);
      announce(t(step.said));
    },
    [accessMode, announce, setRideText],
  );
  // The mode's class on the page's root, for Go's larger small text (styles.css, ACCESS_MODE_CLASS).
  useEffect(() => {
    document.documentElement.classList.toggle(ACCESS_MODE_CLASS, accessMode);
  }, [accessMode]);
  // Map tools tells App when it is on the page (its onShown). That is the same commit as the press once the map
  // is built, or later while the map is still loading; the move waits for it, and is dropped if the rider has
  // moved on in the meantime (the focus is no longer where it was at the press; the a11y review's N5).
  const toolsShown = useCallback(() => {
    if (!focusToolsNext.current) return;
    focusToolsNext.current = false;
    const now = document.activeElement;
    if (!now || now === document.body || now === focusAtPress.current || now.classList.contains("access-link")) toolsToggleRef.current?.focus();
  }, []);

  // The points notice ("outside the area", "at most 200 points") is a status in the Points section; while a
  // bar sheet or the phone's hidden sheet hides the planner it would say nothing, so it is said through
  // the app-level region then, and only then (no second reading while the planner shows it; recheck S1).
  const plannerShownNow = useRef(true);
  // Go's sheet has no Points section: its notice is said through the app's region there too.
  plannerShownNow.current = view === "planner" && panelOpen && mode === "plan";
  // A notice already said as part of a fuller line (a pressed destination waiting for a start) is not said again.
  const noticeSaidAs = useRef<string | null>(null);
  useEffect(() => {
    const saidAlready = notice !== null && noticeSaidAs.current === notice;
    noticeSaidAs.current = null;
    if (!saidAlready && noticeSaidElsewhere(notice, plannerShownNow.current)) announce(notice as string);
  }, [notice, announce]);
  // More direct and Calmer, said once when they come for the route shown ("2 other routes: more direct, calmer."), through
  // the app's polite region; not again as the rider moves among the routes, nor for the same options re-read.
  const neighboursSaidFor = useRef<object | null>(null);
  useEffect(() => {
    if (kept.length === 0 || neighboursSaidFor.current === neighbours) return;
    neighboursSaidFor.current = neighbours;
    announce(neighboursSaid(kept, displacedBy(answer, picked, kept), neighbours?.go === true));
  }, [kept, neighbours, announce, answer, picked]);
  // Shows `shown` and says `said` in its place, in one announcement.
  const setNoticeSaying = (shown: string, said: string) => {
    noticeSaidAs.current = shown;
    setNotice(shown);
    announce(said);
  };

  // Which bands the Mass Ride map shows changes with the zoom (OWNER-DECISIONS 421). The legend's status
  // line says it; while that key (in Layers' traffic stress section, the owner's 2026-10-19 "include the legend
  // within the accordion settings in layers") is not on screen it is said through the app-level region
  // instead, and only when the set of bands changes (not at every zoom step, nor on coming to the map).
  const massBands = massMap && stressVisible ? massBandsSaid(zoom) : null;
  const massBandsBefore = useRef<string | null>(null);
  const legendShownNow = useRef(false);
  legendShownNow.current = view === "layers" && panelOpen;
  const massKeyOnScreen = () => legendShownNow.current && document.getElementById("stress-section-body")?.hidden === false;
  // Only for a zoom the rider made: after the first fit to a route, or a place search's fly-to, the
  // route's or the place's own sentence is what matters (accessibility review S4).
  const zoomByRider = useRef(false);
  useEffect(() => {
    const said = massBandsChangeSaid(massBandsBefore.current, massBands, massKeyOnScreen());
    massBandsBefore.current = massBands;
    if (said && zoomByRider.current) announce(said);
  }, [massBands, announce]);

  const syncHistory = useCallback(
    () => setCan({ undo: history.current.canUndo, redo: history.current.canRedo }),
    [],
  );

  const applyRide = useCallback((ride: Ride) => {
    rideRef.current = ride;
    setPreset(ride.preset);
    setDials(ride.dials);
    setImported(ride.imported);
  }, []);

  // The plan's edits and its undo and redo (lib/planEdits.ts, where they are
  // tested). An edit that also sets the ride type or the opened file (`ride`)
  // records those as they were too, and undo restores them with the points:
  // one step.
  const edits = useMemo(
    () =>
      planEdits<LonLat[], Ride>({
        history: history.current,
        current: () => pointsRef.current,
        ride: () => rideRef.current,
        set: (next) => {
          // Kept current at once, so a second edit before the next render builds on this one.
          pointsRef.current = next;
          setPoints(next);
        },
        applyRide,
        sync: syncHistory,
      }),
    [syncHistory, applyRide],
  );

  /**
   * Every edit of the points goes through here, so undo can give the list before it back. A point it adds is drawn
   * to in manual mode, or where it splits a drawn leg (lib/pointKinds.ts afterEdit).
   */
  const commit = useCallback(
    (next: LonLat[], ride?: Ride) => edits.commit(VIA_MARKS.afterEdit(pointsRef.current, next, manualRef.current), ride),
    [edits],
  );

  /** Undo or redo: the list the history gives back, which is not itself an edit. */
  const travel = useCallback(
    (direction: "undo" | "redo") => {
      const active = document.activeElement;
      historyPress.current = active instanceof HTMLElement && active.dataset.history ? { direction, button: active, row: active.parentElement } : null;
      const before = rideRef.current;
      const next = edits.travel(direction);
      if (next === undefined) return;
      // Back to the points a Clear or an opened file put away: their notes with them; forward again, without.
      const cleared = notesCleared.current;
      if (cleared && next === cleared.points) {
        setNotes(cleared.notes);
        setTripSpeed(cleared.speed);
      }
      else if (cleared && direction === "redo" && PAGE_NOTES.list === cleared.notes) setNotes([]);
      setNotice(null);
      // A step that brings another loop state back renames the points too (OWNER-DECISIONS 374).
      const renamed = loopChangeSaid(before, rideRef.current, next.length);
      const said = travelSaid(direction, next.length);
      announce(renamed ? `${said} ${renamed}` : said);
    },
    [announce, edits],
  );
  const undo = useCallback(() => travel("undo"), [travel]);
  const redo = useCallback(() => travel("redo"), [travel]);
  // Undo or Redo pressed for the last step it had goes (Redo, the map's buttons) or is disabled (Undo):
  // the focus goes to the other one, or to the Points heading with neither (review a11y-2).
  const historyPress = useRef<{ direction: "undo" | "redo"; button: HTMLElement; row: Element | null } | null>(null);
  useEffect(() => {
    const press = historyPress.current;
    historyPress.current = null;
    if (!press) return;
    const usable = (element: Element): boolean => element instanceof HTMLElement && element.isConnected && !(element as HTMLButtonElement).disabled;
    const other = press.row?.querySelector<HTMLElement>(`[data-history="${press.direction === "undo" ? "redo" : "undo"}"]`) ?? null;
    const where = afterHistoryStep<Element>({ button: press.button, other }, document.activeElement, document.body, usable);
    if (where === "stay") return;
    focusPoint(where === "other" ? other : pointsHeadingRef.current);
    // A phone's hidden sheet hides the heading too: the map, where the buttons were.
    if (document.activeElement === document.body) mapRef.current?.getCanvas().focus();
  }, [can]);
  // A press whose step changed neither button (can unchanged) is not kept for a later change to act on.
  useEffect(() => {
    historyPress.current = null;
  });

  // Ctrl+Z (Cmd+Z) undoes; Ctrl+Shift+Z (Cmd+Shift+Z) and Ctrl+Y redo;
  // anywhere but a text field, which has its own.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      // A ride keeps the plan as started (plan Q2): no undo or redo under it.
      if (riding || typesText(event.target as HTMLElement | null)) return;
      if (isUndoKey(event)) {
        event.preventDefault();
        undo();
      } else if (isRedoKey(event)) {
        event.preventDefault();
        redo();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [undo, redo, riding]);

  const place = useCallback((point: LonLat) => {
    cancelLocateNotice();
    if (!insideCoverage(point)) {
      setNotice(OUTSIDE_NOTICE);
      return;
    }
    // The Home sheet's "Pick on the map" (lib/homeSet.ts): this tap is Home, not a point or a destination.
    if (homePickRef.current) {
      setHomePick(false);
      void setHomeAtRef.current(point);
      return;
    }
    VIA_MARKS.picked(point);
    // In Go, the spot pressed is the destination, in place of any before it, routed as a picked one is.
    if (goTapSetsEnd(modeRef.current)) {
      void goToRef.current(point, goPlaceName(namer.name(point)?.name, point), true);
      return;
    }
    if (pointsRef.current.length >= maxPointsFor(rideRef.current.preset)) {
      setNotice(maxPointsNotice(maxPointsFor(rideRef.current.preset)));
      return;
    }
    setNotice(null);
    const current = pointsRef.current;
    // Manual mode: the tap is the new end, drawn to from the last one (commit marks it), so a path is traced tap by
    // tap. An end drawn to before goes on as a via point; an end that was a chosen place stays a stop.
    const next =
      manualRef.current && current.length >= 1
        ? [...current.slice(0, -1), ...current.slice(-1).map((end) => (current.length > 1 && VIA_MARKS.isDrawn(end) ? VIA_MARKS.withKind(end, "via") : end)), point]
        : addPoint(current, point, loopVias);
    // A point tapped in between the ends is a via point (v0.7.0, "Via points vs stops"); its menu makes it a stop.
    const index = next.indexOf(point);
    if (isMiddle(index, next.length, loopVias) && index < next.length - 1) VIA_MARKS.via(point);
    commit(next);
    const said = kindSaid(next, index, VIA_MARKS.isVia, loopVias, "added");
    announce(index > 0 && VIA_MARKS.isDrawn(point) ? `${said} ${DRAWN_SAID}` : said);
  }, [commit, announce, loopVias]); // namer is the page's one, kept for the page (usePlaceNames)

  // A tap on the map (MapView's onMapClick). In Go it opens the spot's card (GoSpotDialog.tsx: its address, the big
  // Route here, and what's near; Stephen, 2026-10-28: "on a click instead of showing the road, show the address and
  // what's near"), whose Route here routes to the spot as the tap itself did until 2026-10-28: a stray tap no longer
  // plans a ride. Its Road info, a long press and a right-click open the road card. The Home pick's tap, Plan's taps
  // and Map tools' button go to `place` as before.
  const tapMap = useCallback((point: LonLat) => {
    if (goTapSetsEnd(modeRef.current) && !homePickRef.current) {
      cancelLocateNotice();
      if (!insideCoverage(point)) {
        setNotice(OUTSIDE_NOTICE);
        return;
      }
      // The tolerance for "on the route" is a fingertip at the zoom the tap was made at (lib/routeSpot.ts).
      const zoom = mapRef.current?.getZoom();
      setGoSpot({ point, toleranceM: zoom === undefined ? undefined : routeSpotToleranceM(zoom, point[1]) });
      return;
    }
    place(point);
  }, [place]);
  // Go's Route here, and its Set as end before the plan has a point: the spot is the destination, routed from Go's
  // start as a tap was (goTo, a pressed destination).
  const goRouteHere = (point: LonLat) => void goToRef.current(VIA_MARKS.picked(point), goPlaceName(namer.name(point)?.name, point), true);

  // "Use my location": one look-up per press (lib/geolocation.ts), then placeFix decides: from the button,
  // the map click's path; from the "Your location" choice, the search's Start / Destination / Stop choice.
  // A failure is the Points notice (a status, said once; through the app region only while the planner is
  // hidden). It is cleared and set again a moment later, so a second press with the same answer is said again.
  const locateMe = useCallback(async (choice?: PlaceChoice) => {
    const press = gate.begin();
    if (press === null) {
      // A press while one is under way still gets an answer.
      announce(FINDING_LOCATION);
      return;
    }
    setLocating(true);
    cancelLocateNotice();
    setNotice(null);
    announce(FINDING_LOCATION);
    const result = await locate(geoEnv);
    if (!gate.finish(press)) return;
    setLocating(false);
    // A Go destination that waited on this look-up (pressed in Go while it ran): the answer is that destination's.
    if (goWaitingRef.current()) {
      goSettleRef.current(result);
      return;
    }
    // The ride as it is now, not as it was at the press: the rider may have turned the loop on or off meanwhile.
    const ride = rideRef.current;
    const placed = placeFix(result, pointsRef.current, { loop: loopStops(ride.preset, ride.dials.loop), choice, max: maxPointsFor(ride.preset) });
    if ("refuse" in placed) {
      setNotice(null);
      locateNoticeTimer.current = window.setTimeout(() => {
        if (gate.latest(press)) setNotice(placed.refuse);
      }, 150);
      return;
    }
    setNotice(null);
    commit(placed.next);
    announce(placed.said);
    if (result.ok) setHere(result.fix);
    setFromHere((prior) => [...prior, placed.point]);
    mapRef.current?.flyTo({ center: placed.point, zoom: Math.max(mapRef.current.getZoom(), 14) });
  }, [gate, geoEnv, announce, commit]);
  const hereInPlan = here !== null && points.includes(here.point);
  // The accuracy circle: the located point's while it is in the plan; during a ride, the rider's.
  // In Go before a destination, the start's (the dot, youDot below): a rough fix shows how rough (the owner, 2026-10-30).
  const goDotCircle = !hereInPlan && here && mode === "go" && points.length === 0 && goStart.kind === "here" && goStart.point === here.point;
  const hereCircle = (hereInPlan || goDotCircle) && here ? { centre: here.point, radiusM: here.accuracyM } : null;

  const move = useCallback((index: number, point: LonLat) => {
    cancelLocateNotice();
    if (!insideCoverage(point)) {
      setNotice(t("That point is outside the area this map covers; it was put back."));
      setMarkerReset((n) => n + 1);
      return;
    }
    setNotice(null);
    // A dragged location point keeps the Copy link note: the moved point is still the rider's spot. The old
    // point is read now, not inside the updater: React may run the updater after commit() has replaced
    // pointsRef.current (when an update, such as the setNotice above, is already pending; correctness R1).
    const before = pointsRef.current[index];
    setFromHere((prior) => movedFromHere(prior, before, point));
    // A dragged point keeps its kind (lib/pointKinds.ts).
    commit(movePoint(pointsRef.current, index, VIA_MARKS.moved(before, point)));
  }, [commit]);

  // The route line dragged (or clicked) at `point` from leg `leg`: a via in
  // that leg (lineEdit.ts). `routed` is the list the line was planned for;
  // if the points have changed since, the leg means nothing any more. In a
  // loop the closing leg, back to the start, appends the stop
  // (OWNER-DECISIONS 374).
  const insertOnLine = useCallback(
    (leg: number, point: LonLat, routed: LonLat[]) => {
      if (!dropStillValid(routed, pointsRef.current)) return;
      if (!insideCoverage(point)) {
        setNotice(t("That point is outside the area this map covers; it was put back."));
        return;
      }
      // The line dragged is a via point (v0.7.0): it shapes the route, with no stop there.
      const next = insertIntoRide(routed, leg, VIA_MARKS.picked(VIA_MARKS.via(point)), loopVias);
      if (next === null) {
        setNotice(t("A route can have at most {count} points.", { count: MAX_POINTS }));
        return;
      }
      setNotice(null);
      commit(next);
      announce(insertedSaid(leg, next.length, loopVias, VIA_POINT_NAME));
    },
    [commit, announce, loopVias],
  );

  // A point at a station's way in moves to the one quickest to ride to (lib/stationWayIn.ts; Stephen 2026-10-20 at
  // Shady Grove: "Somehow it missed one of the metro entrances"): asked once for each point and where its leg comes
  // from, with a bike only, never during a ride. The moves of one change are one edit and one sentence, so Undo puts
  // them back. Kept as they are: the points of a plan opened (a link, a saved plan, a file), an elevator the
  // rider tapped, and a way in a move left (so an Undo of it stands).
  const wayInAsked = useRef(new Set<string>());
  const wayInKept = useRef(new Set<string>(initialPlan.points.map(lonLatKey)));
  useEffect(() => {
    if (riding || endsOnFoot(preset)) return;
    const asking = wayInChecks(points, RAIL_STATIONS).filter((check) => {
      const key = wayInKey(points[check.index], check.from, preset);
      if (wayInKept.current.has(lonLatKey(points[check.index])) || wayInAsked.current.has(key)) return false;
      wayInAsked.current.add(key);
      return true;
    });
    if (asking.length === 0) return;
    const asked = points;
    void Promise.all(asking.map((check) => requestNearest(check.from, wayInPlaces(check), preset, planDials))).then((results) => {
      // Only onto the plan as it was asked about: a later edit has its own question.
      const current = pointsRef.current;
      if (ridingNow.current || rideRef.current.preset !== preset || current.length !== asked.length || current.some((p, i) => p !== asked[i])) {
        asking.forEach((check) => wayInAsked.current.delete(wayInKey(asked[check.index], check.from, preset)));
        return;
      }
      const moved = [...current];
      const naming = namePoints(current, VIA_MARKS.isVia, loopVias);
      const said: WayInMove[] = [];
      asking.forEach((check, i) => {
        const result = results[i];
        // A request that failed is asked again on the next change.
        if (!result.ok) wayInAsked.current.delete(wayInKey(asked[check.index], check.from, preset));
        const point = current[check.index];
        const to = quickerWayIn(point, check, result);
        if (!to) return;
        moved[check.index] = VIA_MARKS.moved(point, [to[0], to[1]]);
        wayInKept.current.add(lonLatKey(point));
        namer.remember(moved[check.index], stationPlaceName(check.station), stationPlaceLabel(check.station, check.kind));
        said.push({ pointName: namingSaid(naming[check.index]), stationName: stationPlaceName(check.station), kind: check.kind });
      });
      if (said.length === 0) return;
      // A moved point is at its quickest way in from where its leg comes from: marked asked, so the move is not
      // a second question (the v0.10.1 end review). A leg whose start moved too is asked again, as it should be.
      asking.forEach((check) => {
        if (moved[check.index] !== current[check.index] && legFrom(moved, check.index) === check.from) {
          wayInAsked.current.add(wayInKey(moved[check.index], check.from, preset));
        }
      });
      commit(moved);
      announce(wayInSaid(said));
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- asked again on a change of the points, ride type or ride only
  }, [points, preset, riding]);

  // A station's Start here / End here / Add as stop (railStations.ts): an
  // edit of the points like any other, so it can be undone and redone. In Go with no route yet, End here rides
  // there from Go's start (goTo, said as a pressed destination is: "Destination set").
  const placeStation = useCallback((role: StationRole, point: LonLat, place: { name: string; label: string; tapped?: boolean }) => {
    // An elevator tapped on the map is the rider's choice: never moved to a quicker way in (lib/stationWayIn.ts).
    if (place.tapped) wayInKept.current.add(lonLatKey(point));
    // A station on the map or in a list: picked.
    VIA_MARKS.picked(point);
    if (!insideCoverage(point)) {
      setNotice(t("That station is outside the area this map covers."));
      return;
    }
    if (role === "end" && modeRef.current === "go" && pointsRef.current.length === 0) {
      namer.remember(point, place.name, place.label);
      void goToRef.current(point, place.name, true);
      return;
    }
    if (role === "via" && pointsRef.current.length >= maxPointsFor(rideRef.current.preset)) {
      setNotice(maxPointsNotice(maxPointsFor(rideRef.current.preset)));
      return;
    }
    const edit = stationEdit(pointsRef.current, point, role, loopVias);
    if ("refused" in edit) {
      if (edit.refused === "cap") setNotice(t("A route can have at most {count} points.", { count: MAX_POINTS }));
      return;
    }
    setNotice(null);
    // Named for the station, not the street its bike entrance is on (PLAN.md, the stationBikeEntrance naming).
    namer.remember(point, place.name, place.label);
    // End here on a loop ends the ride at the station and turns the loop off, in one edit (railStations.ts stationRoles).
    const loopOff = loopVias && role === "end";
    const ride = rideRef.current;
    commit(edit.next, loopOff ? { ...ride, dials: withLoop(ride.dials, false) } : undefined);
    announce(loopOff ? `${stationSaid(edit.index, edit.next.length, false)} ${t("Loop off.")}` : stationSaid(edit.index, edit.next.length, loopVias));
  }, [commit, announce, loopVias, namer]);

  // The road panel's Set as start / Set as end / Add as stop (OWNER-DECISIONS 441n): the spot
  // right-clicked or held (or the map's center by keyboard), as the search's choice places a
  // place: the coverage check, the cap, the loop; an edit like any other, undone and redone.
  const placeSpot = useCallback((choice: PlaceChoice, spot: LonLat, asVia = false, name?: string, icon?: NoteIcon, details?: string) => {
    // A tapped trail's Route through this trail: a via point, which shapes the route and is never a stop. A stop
    // with a name (the rider's, or the place's it was picked from) keeps it on its own pair (2026-10-24).
    const point: LonLat = asVia ? VIA_MARKS.via([spot[0], spot[1]]) : cleanStopName(name) || icon || details ? VIA_MARKS.named([spot[0], spot[1]], name) : spot;
    // And its icon (2026-11-10) and details (2026-12-13), likewise on its own pair.
    if (!asVia && icon) VIA_MARKS.setIcon(point, icon);
    if (!asVia && details) VIA_MARKS.setDetails(point, details);
    // A spot on the map, a search's or a list's place: picked (never the location's, which is not placed here).
    VIA_MARKS.picked(point);
    cancelLocateNotice();
    if (!insideCoverage(point)) {
      setNotice(OUTSIDE_NOTICE);
      return;
    }
    if (choice === "via" && pointsRef.current.length >= maxPointsFor(rideRef.current.preset)) {
      setNotice(maxPointsNotice(maxPointsFor(rideRef.current.preset)));
      return;
    }
    setNotice(null);
    const placed = placeAtSpot(pointsRef.current, point, choice, loopVias);
    // An end set on a loop turns the loop off in the same edit, so Undo puts both back.
    const ride = rideRef.current;
    commit(placed.next, placed.loopOff ? { ...ride, dials: withLoop(ride.dials, false) } : undefined);
    announce(placed.said);
  }, [commit, announce, loopVias]);

  // Find the nearest water, restroom or Metro station (lib/nearest.ts; owner, 2026-10-10): from the
  // rider's location, the map's center or the plan's start, the three nearest by bike on this ride's
  // own settings. A pick is an edit like any other: Ride here plans from there to it (one edit, so
  // Undo puts the plan back), Add as stop puts it into the plan. The location look-up is this
  // search's own; its fix is kept only as Use my location's is (in memory, in `here`).
  const nearestFromOptions: NearestFrom[] = [
    ...(locateReady.available ? (["location"] as const) : []),
    "centre",
    ...(points.length > 0 ? (["start"] as const) : []),
  ];
  const [nearestFromChosen, setNearestFrom] = useState<NearestFrom>(locateReady.available ? "location" : "centre");
  const nearestFrom = nearestFromOptions.includes(nearestFromChosen) ? nearestFromChosen : nearestFromOptions[0];
  const [nearestBusy, setNearestBusy] = useState(false);
  const nearestBusyRef = useRef(false);
  const [nearestStatus, setNearestStatus] = useState("");
  const [nearestList, setNearestList] = useState<Found | null>(null);
  // Show on map from the Water, Restroom or Metro popup on a phone (the owner, 2026-10-28, as Food's): the popup closes
  // so the map shows, its lettered pins stay until another sheet opens, and the chip opens the same list again.
  const [nearestPinsKept, setNearestPinsKept] = useState(false);
  // The status line is cleared and set again a moment later, so the same words twice are said twice
  // (as the Points notice is); with the planner out of sight it is said through the app's region.
  const nearestTimer = useRef<number | undefined>(undefined);
  const sayNearest = (text: string) => {
    window.clearTimeout(nearestTimer.current);
    setNearestStatus("");
    nearestTimer.current = window.setTimeout(() => setNearestStatus(text), 150);
    // Its own status line is in the Water sheet; out of it, the app's region says it.
    if (!(viewNow.current === "nearest" && panelOpen)) announce(text);
  };
  // A list is for the ride and the spot it was found for: a new ride type or slider (other distances),
  // a new "Search from", or a start that moved under a "start" search put it away.
  // Not the loop: Ride here turns it off in its own edit, and the list stays for a second pick. A search
  // under way when one changes is thrown away when it answers (the epoch).
  const nearestKey = JSON.stringify([preset, { ...routeDials, loop: false }, nearestFrom]);
  const nearestEpoch = useRef(0);
  // The route shown (set where Find food works it out, below): with one, the list is by least detour off it.
  const nearestRoute = useRef<RouteForDetour | null>(null);
  useEffect(() => {
    nearestEpoch.current += 1;
    setNearestList(null);
  }, [nearestKey]);
  useEffect(() => {
    if (nearestList?.from === "start" && String(points[0]) !== String(nearestList.origin)) setNearestList(null);
  }, [points, nearestList]);
  // Go's Water and Restroom chips search from the rider's location: the "Search from" is set first, and the
  // search runs once it has (a change of it puts away a list found for the old one: nearestKey).
  const nearestPending = useRef<NearestKind | null>(null);
  useEffect(() => {
    const kind = nearestPending.current;
    if (kind === null || nearestFrom !== "location") return;
    nearestPending.current = null;
    void findNearest(kind);
  });
  const findNearestHere = (kind: NearestKind) => {
    if (nearestFrom === "location" || !nearestFromOptions.includes("location")) void findNearest(kind);
    else {
      nearestPending.current = kind;
      setNearestFrom("location");
    }
  };
  const findNearest = async (kind: NearestKind) => {
    if (nearestBusyRef.current) {
      sayNearest(STILL_SEARCHING);
      return;
    }
    nearestBusyRef.current = true;
    setNearestBusy(true);
    setNearestList(null);
    sayNearest(findingSaid(kind));
    const ride = rideRef.current;
    const epoch = nearestEpoch.current;
    try {
      const outcome = await searchNearest({
        kind,
        from: nearestFrom,
        locate: async () => {
          // Use my location's gate: one look-up at a time, whichever asked.
          const press = gate.begin();
          if (press === null) return "busy";
          setLocating(true);
          const result = await locate(geoEnv);
          gate.finish(press);
          setLocating(false);
          // A Go destination that waited on this look-up is settled by its answer too.
          if (goWaitingRef.current()) goSettleRef.current(result);
          return result;
        },
        start: () => pointsRef.current[0] ?? null,
        centre: () => {
          const centre = mapRef.current?.getCenter();
          return centre ? [centre.lng, centre.lat] : null;
        },
        inside: insideCoverage,
        water: ensureWater,
        stations: RAIL_STATIONS,
        closedReason: (station) => closedReason(station, { metro: true, marc: false }, railClosures),
        onFoot: () => endsOnFoot(ride.preset),
        // With what the plan adds to its request (planDials): the rider's speed and closure choices.
        request: (from, places) => requestNearest(from, places, ride.preset, planDialsNow.current),
        route: nearestRoute.current,
      });
      if (outcome.fix) {
        setHere(outcome.fix);
        // Go's start, the location before a destination, moves with the new look-up (freshHere, below).
        if (goStartRef.current.kind === "here" && pointsRef.current.length === 0 && insideCoverage(outcome.fix.point)) setGoStart(goHereStart(outcome.fix.point));
      }
      if (outcome.found && epoch !== nearestEpoch.current) {
        sayNearest(NEAREST_STALE);
        return;
      }
      if (outcome.found) setNearestList(outcome.found);
      sayNearest(outcome.said);
    } finally {
      nearestBusyRef.current = false;
      setNearestBusy(false);
    }
  };
  const rideToNearest = (item: Nearby) => {
    if (!nearestList) return;
    const { origin, from } = nearestList;
    const had = pointsRef.current.length > 0;
    namer.remember(item.place.point, item.place.title);
    const ride = rideRef.current;
    // To a place and no further: a loop the rider had on is turned off, in the same edit.
    commit([origin, VIA_MARKS.picked(item.place.point)], ride.dials.loop ? { ...ride, dials: { ...ride.dials, loop: false } } : undefined);
    if (from === "location") setFromHere((prior) => [...prior, origin]);
    setNotice(null);
    announce(`${t("Planning a route to {place}.", { place: item.place.title })}${had ? ` ${t("Undo puts your plan back.")}` : ""}`);
  };
  const addNearestStop = (item: Nearby) => {
    namer.remember(item.place.point, item.place.title);
    placeSpot("via", item.place.point, false, item.place.title);
  };

  // A place picked from search: the start, the destination or a stop, as chosen
  // (geocode.ts, applyPlace), named as it was found, and the map goes there.
  const pickPlace = (found: Place, choice: PlaceChoice) => {
    cancelLocateNotice();
    // A Walk or transit trip takes at most 3 stops (lib/tripStops.ts); the server refuses a fourth.
    if (choice === "via" && pointsRef.current.length >= maxPointsFor(rideRef.current.preset)) {
      setNotice(maxPointsNotice(maxPointsFor(rideRef.current.preset)));
      return;
    }
    // A destination picked on a loop ends the ride there and turns the loop off, in one edit (as Set as end does).
    const endsLoop = loopVias && choice === "end" && pointsRef.current.length >= 1;
    const commitPick = (next: LonLat[]) => {
      const ride = rideRef.current;
      commit(next, endsLoop ? { ...ride, dials: withLoop(ride.dials, false) } : undefined);
    };
    const point = pickIntoPlan(found, choice, {
      current: () => pointsRef.current,
      commit: commitPick,
      loop: loopVias,
      remember: (p, name, label) => {
        namer.remember(VIA_MARKS.picked(p), name, label);
        // Add a stop: the stop keeps the place's name as its own (2026-10-24).
        if (choice === "via") VIA_MARKS.named(p, name);
      },
      entrance: (place) => entranceForPlace(place, choice),
    });
    if (point === null) return;
    setNotice(null);
    if (endsLoop) announce(LOOP_ENDED_BY_SEARCH);
    const map = mapRef.current;
    // A boundary stone's sign shows from zoom 16 (app/BoundaryStonesOverlay.ts).
    const close = found.osm_value === "boundary_stone" ? 16 : 14;
    map?.flyTo({ center: point, zoom: Math.max(map.getZoom(), close) });
  };
  // Go (the owner's commute view): the place picked is the destination and the start is the rider's
  // location, in one edit (Undo puts the plan back). Without a location the destination stands alone and
  // the notice says why; Plan sets a start by hand.
  // Go's one look-up (Where to?, the Home chip and Locate), through Use my location's gate: null when
  // another look-up is under way or a later one replaced it. The fix is kept only as Use my location's is.
  // Go centres the rider's location in the open part of the map, between Go's bar and the panel (lib/visibleCentre.ts).
  // The panel's height, for what sits on the map just above Go's sheet (the attribution, the Beta chip; styles.css
  // --go-sheet-h): the sheet is as tall as its content, so a fixed share of the screen left them floating.
  useLayoutEffect(() => {
    const panel = panelRef.current;
    if (!panel || typeof ResizeObserver === "undefined") return;
    const root = document.documentElement;
    // A hidden panel (a ride) keeps the last height, so the map's corners stay where they were.
    const observer = new ResizeObserver(() => {
      const height = Math.round(panel.getBoundingClientRect().height);
      if (height > 0) root.style.setProperty("--go-sheet-h", `${height}px`);
    });
    observer.observe(panel);
    return () => {
      observer.disconnect();
      root.style.removeProperty("--go-sheet-h");
    };
  }, []);
  // A location found before the map is ready is centred once it is (onReady): `asked`, by a press of the rider's.
  const centreWhenReady = useRef<{ point: LonLat; asked: boolean } | null>(null);
  // `jump`: there at once, no flight (the map's first move to the rider: a flight from far away only costs time).
  const flyToInView = (point: LonLat, zoom: number, jump = false) => {
    const map = mapRef.current;
    centreWhenReady.current = map ? null : { point, asked: !jump };
    if (!map) return;
    const bar = document.querySelector(".go-top")?.getBoundingClientRect().bottom ?? 0;
    const panel = panelRef.current?.getBoundingClientRect() ?? null;
    const offset = visibleCentreOffset(map.getContainer().getBoundingClientRect(), bar, panel, window.matchMedia(NARROW).matches);
    moveMap(map, { center: point, zoom: Math.max(map.getZoom(), zoom), offset }, jump);
  };
  // The map's own first move to the rider, which nobody pressed for: not where there is already something to look at, a
  // plan (a short link's comes after the location) or a spot link's place. Locate still goes to the rider.
  const openOnRider = (point: LonLat) => {
    if (pointsRef.current.length === 0 && !staysOnSpot()) flyToInView(point, 15, true);
  };
  // A spot link's place is kept until the rider presses Locate: no fix found later moves the map from it by itself.
  const locatePressed = useRef(false);
  const staysOnSpot = () => OPEN_AT !== null && !knownOutside(OPEN_AT) && !locatePressed.current;
  // A list's Show on map (Find food, Water, Restroom, Metro, Sights, Repair): the place in the part of the map the
  // sheet leaves (it was under a phone's sheet: Stephen 2026-10-29, "you should see a marker for the location"), its
  // named marker standing out (MapView letteredShown) until the list changes. Show all on map frames them all again.
  const [letteredShown, setLetteredShown] = useState<number | null>(null);
  const [letteredRefit, setLetteredRefit] = useState(0);
  const showLettered = (point: LonLat, index: number) => {
    setLetteredShown(index >= 0 ? index : null);
    flyToInView(point, 15);
  };
  const showAllLettered = () => {
    setLetteredShown(null);
    setLetteredRefit((n) => n + 1);
    announce(t("Showing all the places found on the map."));
  };
  // The last look-up's fix, where it was outside the areas known then (judgeAgain, below).
  const outsideFix = useRef<Fix | null>(null);
  const locateForGo = async (quiet = false, fresh = false): Promise<LocateResult | null> => {
    const press = gate.begin();
    if (!quiet) announceExtra(FINDING_LOCATION);
    if (press === null) return null;
    setLocating(true);
    const result = await locate(geoEnv, undefined, undefined, fresh);
    if (!gate.finish(press)) return null;
    setLocating(false);
    outsideFix.current = result.ok && !insideCoverage(result.fix.point) ? result.fix : null;
    return result;
  };
  // Go's start, when Go opens with an empty plan: the location becomes the start (not yet a point, so the
  // link holds no position until a destination is picked). A start from the link, or one typed first (or
  // placed in Plan), wins; a press on the map in Go is the destination, never the start. Denied, unavailable or timed out: the start stays empty and that is said politely.
  useEffect(() => {
    if (!shouldAskGoStart({ mode, asked: goStartAsked.current, pointCount: pointsRef.current.length })) return;
    goStartAsked.current = true;
    setGoStart({ kind: "locating" });
    void (async () => {
      const result = await locateForGo();
      if (result === null) {
        setGoStart({ kind: "idle" });
        return;
      }
      // It settles a destination that waited on it itself, below.
      goAwaiting.current = false;
      const pending = goPending.current;
      if (!result.ok || !insideCoverage(result.fix.point)) {
        const none = goStartNone(result);
        setGoStart(none);
        if (pointsRef.current.length === 0) {
          if (pending?.pressed) setNoticeSaying(goDestinationNeedsStart(pending.name), goPressNeedsStartSaid(pending.name));
          else if (pending) setNotice(goDestinationNeedsStart(pending.name));
          // Blocked, the start line says so with both ways on (GO_LOCATION_OFF), and it is said, not shown again
          // under the sheet; a fix off the map is said as that, not as "not available" (P11).
          else if (none.kind === "none" && none.why === "denied") announce(GO_LOCATION_OFF);
          else setNotice(none.kind === "none" && none.why === "outside" ? LOCATION_OUTSIDE : GO_START_UNAVAILABLE);
        }
        return;
      }
      setHere(result.fix);
      setGoStart(goHereStart(result.fix.point));
      if (pointsRef.current.length > 0) return;
      // A destination picked while the location was being found: routed now, not dropped.
      if (pending) {
        clearGoPending();
        routeGoRef.current(result.fix.point, true, pending.dest, pending.name, !!pending.pressed && !pending.said, pending.vias);
      } else {
        // Go opens on the rider (the owner, 2026-10-17): the location, centred above the sheet, at once.
        openOnRider(result.fix.point);
        // A rough fix says how rough: the circle's edge is off the screen at this zoom (a11y review, finding 4).
        announce(goStartSaid(result.fix.accuracyM));
      }
    })();
    // Once per page, when Go is first shown (locateForGo reads only refs and stable setters).
  }, [mode]); // eslint-disable-line react-hooks/exhaustive-deps
  // How many times the rough start below has been looked up again (GO_ROUGH_TRIES); the page back in view starts again.
  const roughTries = useRef(0);
  // Look-ups running (rough, follow, back in view): busy while not 0, so one ending never clears another's.
  const roughBusy = useRef(0);
  // A fix inside the map after one outside it (goOutsideLooksAgain; the owner, 2026-12-21, the first fix after a flight):
  // the location becomes Go's start, the outside notice goes, and the map opens on the rider as on Go's first look-up.
  const insideAfterOutside = (fix: { point: LonLat; accuracyM: number }): boolean => {
    if (!goOutsideLooksAgain(goStartRef.current) || pointsRef.current.length > 0 || !insideCoverage(fix.point)) return false;
    roughTries.current = 0;
    setHere(fix);
    setGoStart(goHereStart(fix.point));
    setNotice((now) => (now === LOCATION_OUTSIDE ? null : now));
    openOnRider(fix.point);
    announce(goStartSaid(fix.accuracyM));
    return true;
  };
  // The areas came after a look-up had given up waiting for them (lib/geo.ts untilJudged): its fix is judged again. A
  // destination waiting for a start is routed from it; a start typed meanwhile stays (settleGoWaiting, insideAfterOutside).
  const judgeAgain = () => {
    const fix = outsideFix.current;
    if (!fix || !insideCoverage(fix.point) || modeRef.current !== "go" || onBikeNow.current || !goOutsideLooksAgain(goStartRef.current)) return;
    if (goPending.current && pointsRef.current.length === 0) goSettleRef.current({ ok: true, fix });
    else insideAfterOutside(fix);
  };
  // Back in view after being away (goBackInViewLooks; the owner, 2026-10-19 and 2026-12-18): Go's start is looked up
  // again with no cached fix; if the rider moved (goFollowTo) and the old dot was in view, the map follows. A pick while this runs waits on it as on any look-up (settleGoWaiting); a pick with no fresh start
  // looks it up itself (goPickAction).
  useEffect(() => {
    const refresh = async () => {
      roughTries.current = 0;
      // Also a Rebalance Ride planned from the location by itself (rebalanceFollows): it follows the fresh fix.
      if (document.visibilityState !== "visible" || modeRef.current !== "go" || (pointsRef.current.length > 0 && !rebalanceFollows.current())) return;
      const was = goStartRef.current;
      if (!goBackInViewLooks(was) && !goOutsideLooksAgain(was)) return;
      // Outside, the follow tick may be looking already; one look-up at a time, so the map flies once.
      if (goOutsideLooksAgain(was) && roughBusy.current) return;
      // Quiet: the rider did not ask, so nothing is said (a pick meanwhile says its own words). The follow and rough
      // look-ups wait meanwhile, so neither moves the start first.
      roughBusy.current += 1;
      const result = await locateForGo(true, true).finally(() => { roughBusy.current -= 1; });
      if (result === null) return;
      if (goWaitingRef.current()) {
        goSettleRef.current(result);
        return;
      }
      if (!result.ok || insideAfterOutside(result.fix) || !insideCoverage(result.fix.point)) return;
      const follows = rebalanceFollows.current();
      if (goStartRef.current.kind === "here" && (pointsRef.current.length === 0 || follows)) {
        const fly = !staysOnSpot() && was.kind === "here" && goFollowTo(was, result.fix) !== null && !!mapRef.current?.getBounds().contains(was.point);
        setHere(result.fix);
        setGoStart(goHereStart(result.fix.point));
        if (follows) rebalanceFrom.current(result.fix.point);
        if (fly) flyToInView(result.fix.point, 15);
      }
    };
    const onVisible = () => void refresh();
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
    // locateForGo reads only refs and stable setters, as the opening look-up's does.
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  // A rough start (GO_ROUGH_M: a phone's cell-tower or Wi-Fi fix, miles out; the owner, 2026-10-30) is looked up again
  // every GO_ROUGH_AGAIN_MS while Go shows it, at most GO_ROUGH_TRIES times, without the browser's cached fix. Quiet and
  // around the gate, as the warm look-up is (goWarmFix), so a pick or Locate meanwhile is never dropped. A sure fix
  // moves the map to it once, unless the rider has looked away from the rough dot.
  useEffect(() => {
    const tick = window.setInterval(() => {
      // Not in Roam or a ride (their own watch has the location), and one look-up at a time.
      const inGo = () => modeRef.current === "go" && !onBikeNow.current && (pointsRef.current.length === 0 || rebalanceFollows.current());
      if (document.visibilityState !== "visible" || !inGo() || roughBusy.current) return;
      const was = goStartRef.current;
      const before = hereRef.current?.accuracyM ?? 0;
      if (was.kind !== "here" || !goRoughAgain(was, before, roughTries.current)) return;
      roughTries.current += 1;
      roughBusy.current += 1;
      void locate(geoEnv, undefined, undefined, true).then((result) => {
        roughBusy.current -= 1;
        if (!result.ok || !insideCoverage(result.fix.point)) return;
        // Anything else that set the start meanwhile (Locate, a pick, a typed start) wins.
        if (!inGo() || goStartRef.current !== was) return;
        // Still rough: kept only when less rough than the dot's (a cell-tower retry can be worse than a Wi-Fi fix).
        if (goRough(result.fix.accuracyM) && result.fix.accuracyM >= before) return;
        setHere(result.fix);
        setGoStart(goHereStart(result.fix.point));
        if (rebalanceFollows.current()) rebalanceFrom.current(result.fix.point);
        roughTries.current = goRoughTriesAfter(roughTries.current, result.fix.accuracyM);
        if (goRough(result.fix.accuracyM)) return;
        if (!staysOnSpot() && mapRef.current?.getBounds().contains(was.point)) flyToInView(result.fix.point, 15);
      });
    }, GO_ROUGH_AGAIN_MS);
    return () => window.clearInterval(tick);
    // locate, the refs and flyToInView (refs and the DOM only) are the same for the page.
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  // Go's dot follows the rider (lib/appMode.ts GO_FOLLOW_MS; the owner, 2026-11-21): a sure start is looked up again
  // every GO_FOLLOW_MS while Go shows it, quietly and around the gate as the rough look-up above (whose busy flag it
  // shares, so one look-up at a time). The dot and the start move when the rider has (goFollowTo); the map does not.
  useEffect(() => {
    const tick = window.setInterval(() => {
      const inGo = () => modeRef.current === "go" && !onBikeNow.current && pointsRef.current.length === 0;
      if (document.visibilityState !== "visible" || !inGo() || roughBusy.current) return;
      const was = goStartRef.current;
      const outside = goOutsideLooksAgain(was);
      if (!outside && (was.kind !== "here" || goRough(hereRef.current?.accuracyM ?? 0))) return;
      // Outside, at most GO_ROUGH_TRIES looks, so the GPS rests; back in view and Locate look again.
      if (outside) {
        if (roughTries.current >= GO_ROUGH_TRIES) return;
        roughTries.current += 1;
      }
      roughBusy.current += 1;
      void locate(geoEnv, undefined, undefined, true).then((result) => {
        roughBusy.current -= 1;
        if (!result.ok) return;
        // Anything else that set the start meanwhile (Locate, a pick, a typed start) wins.
        if (!inGo() || goStartRef.current !== was) return;
        if (outside || was.kind !== "here") {
          insideAfterOutside(result.fix);
          return;
        }
        const to = goFollowTo(was, result.fix);
        if (to === null) {
          // A sure fix where the dot is: the start stays fresh (goStartStale), so a pick routes at once.
          if (!goRough(result.fix.accuracyM) && insideCoverage(result.fix.point)) setGoStart(goHereStart(was.point));
          return;
        }
        setHere(result.fix);
        setGoStart(goHereStart(to));
      });
    }, GO_FOLLOW_MS);
    return () => window.clearInterval(tick);
    // locate and the refs are the same for the page.
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  // A start typed into Go's start box: the plan's first point, in place of the location.
  const goStartPick = (found: Place) => {
    const point = placeFromSearch(found, (p, name, label) => namer.remember(VIA_MARKS.picked(p), name, label), (place) => entranceForPlace(place, "start"));
    if (point === null) {
      setNotice(OUTSIDE_NOTICE);
      return;
    }
    setNotice(null);
    // A destination picked before there was a start: the start typed here, then that destination.
    const pending = goPending.current;
    if (pending) {
      clearGoPending();
      routeGo(point, false, pending.dest, pending.name, false, pending.vias);
      return;
    }
    commit([point]);
    announce(t("Start: {place}.", { place: found.name }));
  };
  // A Go route from `start` to `dest` (through `vias`: a climb's bottom), in one edit, with a loop the rider had
  // on turned off (to a place and no further). `pressed`: the destination is a spot pressed on the map, said as
  // "Destination set" (an essential).
  const ferryAdded = useRef<Crossing | null>(null);
  const routeGo = (start: LonLat, located: boolean, dest: LonLat, name: string, pressed = false, vias: LonLat[] = []) => {
    const ride = rideRef.current;
    setNotice(null);
    goPickedNow.current = true;
    goFocusRoute.current = !pressed;
    // A ferry boards on the side the start is on, known only now.
    if (vias.length === 2 && vias[1] === ferryAdded.current?.[1] && haversineM(start, dest) < haversineM(start, vias[0])) [dest, vias] = [vias[0], [dest, vias[1]]];
    // A Rebalance Ride has no destination (2026-11-07): the start alone, should a destination wait for one.
    commit(ride.preset === "rebalance" ? [start] : [start, ...vias, dest], ride.dials.loop ? { ...ride, dials: { ...ride.dials, loop: false } } : undefined);
    if (located) setFromHere((prior) => [...prior, start]);
    if (pressed) announce(goTapRoutedSaid(name, located, saysExtra(announceLevelNow.current)));
    else announceExtra(located ? t("Planning a route to {place} from your location.", { place: name }) : t("Planning a route to {place} from your start.", { place: name }));
    if (goSheetNow.current === "peek") setGoSheet("half");
    // From its top, where the planning, or a busy planner, is said.
    scrollPanelToTop();
    mapRef.current?.flyTo({ center: dest, zoom: Math.max(mapRef.current.getZoom(), 13) });
  };
  // The opening look-up answers after later renders: it routes through the current one.
  const routeGoRef = useRef(routeGo);
  routeGoRef.current = routeGo;
  // Go's destinations, numbered: a look-up for one answers only while it is still the latest.
  const goPickSeq = useRef(0);
  // A destination's fresh look-up (goPickStart): the fix if it comes within GO_PICK_LOOK_MS, else null (a failure, the
  // gate busy with another look-up, or slow). Quiet: the route's own words follow. A fix that comes later still moves
  // the dot and Go's start, and a destination waiting on the gate meanwhile is settled by it, as by any look-up.
  const goPickFix = (): Promise<Fix | null> =>
    new Promise((resolve) => {
      const late = window.setTimeout(() => resolve(null), GO_PICK_LOOK_MS);
      void locateForGo(true).then((result) => {
        window.clearTimeout(late);
        if (result && goWaitingRef.current()) {
          goSettleRef.current(result);
          resolve(null);
          return;
        }
        if (result?.ok && insideCoverage(result.fix.point)) {
          setHere(result.fix);
          // Go's start is renewed: moved to the fix, or kept where it was (with the early route) for a rider who has not moved.
          const was = goStartRef.current;
          if (was.kind === "here" && pointsRef.current.length === 0) setGoStart(goHereStart(goPickStart(was.point, result.fix).point));
          resolve(result.fix);
          return;
        }
        resolve(null);
      });
    });
  // Go's warm look-up (routing audit S28; lib/appMode.ts goWarmDue): the Where to? box focused, or an early start
  // fired, with the location over GO_WARM_AFTER_MS old: looked up again in the background, so the destination's own
  // look-up (goPickFix) gets the browser's recent fix at once. Nothing waits on it, and it goes around the gate and
  // `locating`: the locate button does not look busy, and a Use my location press meanwhile is not dropped. The fix
  // is kept in memory only, as every fix is; it renews the dot and Go's start as goPickFix does.
  const goWarmAt = useRef<number | null>(null);
  const goWarmFix = () => {
    if (modeRef.current !== "go" || pointsRef.current.length > 0) return;
    const now = Date.now();
    if (!goWarmDue(goStartRef.current, goWarmAt.current, now)) return;
    goWarmAt.current = now;
    void locate(geoEnv).then((result) => {
      if (!result.ok || !insideCoverage(result.fix.point)) return;
      if (modeRef.current !== "go" || pointsRef.current.length > 0) return;
      const was = goStartRef.current;
      if (was.kind !== "here") return;
      setHere(result.fix);
      setGoStart(goHereStart(goPickStart(was.point, result.fix).point));
    });
  };
  // Counts what the rider asks for in Go: a recent route that answers after a later ask opens nothing.
  const goAsks = useRef(0);
  const goTo = async (dest: LonLat, name: string, pressed = false, vias: LonLat[] = []) => {
    goAsks.current += 1;
    cancelLocateNotice();
    setNotice(null);
    // A Rebalance Ride has no destination (2026-11-07): a place searched or pressed is not one; said why.
    if (rideRef.current.preset === "rebalance") {
      setNotice(REBALANCE_START_ONLY);
      return;
    }
    if (knownOutside(dest)) {
      setNotice(OUTSIDE_NOTICE);
      return;
    }
    // A destination just picked or pressed: the only kind that offers "End at the bike rack" (pickedEnds, below).
    setPickedEnds((ends) => pickedAfterPick(ends, dest));
    // The start Go already has: the plan's first point (typed, from the link or placed in Plan), else the location
    // found in the last GO_START_MAX_AGE_MS, looked up again for this destination. While the location is still being
    // found, the destination waits for it.
    const action = goPickAction(pointsRef.current, goStartRef.current);
    const pick = ++goPickSeq.current;
    if (action.kind === "route") {
      clearGoPending();
      if (!action.located) {
        routeGo(action.point, false, dest, name, pressed, vias);
        return;
      }
      // The start is the location: looked up again for this destination (goPickStart), for at most GO_PICK_LOOK_MS.
      // A press is said, with what it waits for, once the look-up has taken GO_PRESS_LOCATING_SAY_MS, as a press that
      // waits for a start is; then the route's own words do not say "Destination set" again.
      let said = false;
      const slow = pressed
        ? window.setTimeout(() => {
            if (pick !== goPickSeq.current) return;
            said = true;
            setNoticeSaying(goDestinationLocating(name), goPressLocatingSaid(name));
          }, GO_PRESS_LOCATING_SAY_MS)
        : undefined;
      const fix = await goPickFix();
      window.clearTimeout(slow);
      // A newer pick, a route made meanwhile or a switch to Plan: this pick is over.
      if (pick !== goPickSeq.current || pointsRef.current.length > 0 || modeRef.current !== "go") return;
      routeGo(goPickStart(action.point, fix).point, true, dest, name, pressed && !said, vias);
      return;
    }
    // A pressed destination with no start yet: kept for the start as a picked one is, and said set together with
    // what it waits for, in one announcement (said apart, the second replaced the first a moment later).
    goPending.current = { dest, name, vias, pressed, said: pressed && action.kind === "wait" };
    if (action.kind === "wait") {
      if (pressed) setNoticeSaying(goDestinationLocating(name), goPressLocatingSaid(name));
      else setNotice(goDestinationLocating(name));
      return;
    }
    // No location yet: one more look-up (the rider may have allowed it since); failing that the destination is
    // kept and the start box asks for a start. The destination is never made the start.
    setGoStart({ kind: "locating" });
    // A pressed destination is said, with what it waits for, once the look-up has taken GO_PRESS_LOCATING_SAY_MS
    // (a timeout can take up to a minute); a quick answer (a denial) is said alone, so nothing is replaced at once.
    const mine = goPending.current;
    const sayLocating = () => {
      if (!mine || goPending.current !== mine || mine.said) return;
      mine.said = true;
      setNoticeSaying(goDestinationLocating(name), goPressLocatingSaid(name));
    };
    const slow = pressed ? window.setTimeout(sayLocating, GO_PRESS_LOCATING_SAY_MS) : undefined;
    const result = await locateForGo();
    window.clearTimeout(slow);
    if (result === null) {
      // Another look-up is under way: its answer settles the destination waiting (settleGoWaiting), whichever asked
      // for it (Go's opening look-up, an earlier destination's, Locate's, Use my location's or the nearest finder's).
      // A press is said now, as it is while Go's opening look-up runs.
      if (pressed) sayLocating();
      goAwaiting.current = true;
      return;
    }
    settleGoWaiting(result);
  };
  // A Go look-up's answer for the destination waiting on it (the latest one picked or pressed): found, Go's start
  // is the location and the destination is routed from it; not, the start box asks for a start, shown and said.
  // Either way only while the plan has no start (one typed meanwhile is routed from, as Go's opening look-up does).
  // `reason`: Locate's answer keeps its own reason in the line ("Your location is blocked…, or type a start.").
  const settleGoWaiting = (result: LocateResult, reason = false) => {
    goAwaiting.current = false;
    const pending = goPending.current;
    if (!result.ok || !insideCoverage(result.fix.point)) {
      setGoStart(goStartNone(result));
      if (pending && pointsRef.current.length === 0) {
        const why = reason && !result.ok ? result.reason : null;
        const shown = why ? goDestinationNeedsStartBecause(pending.name, why) : goDestinationNeedsStart(pending.name);
        if (pending.pressed) setNoticeSaying(shown, why ? goPressNeedsStartBecause(pending.name, why) : goPressNeedsStartSaid(pending.name));
        else setNotice(shown);
      }
      return;
    }
    setHere(result.fix);
    setGoStart(goHereStart(result.fix.point));
    clearGoPending();
    if (pending && pointsRef.current.length === 0) routeGo(result.fix.point, true, pending.dest, pending.name, !!pending.pressed && !pending.said, pending.vias);
  };
  // Whether a Go destination found the gate busy and still waits on the look-up under way (goAwaiting, in Go, with a
  // destination waiting): then its answer is settleGoWaiting's, whoever asked for it.
  const goWaiting = () => goAwaiting.current && goPending.current !== null && modeRef.current === "go";
  // For Use my location's callback and the nearest finder, made before these (they read the current ones).
  const goWaitingRef = useRef(goWaiting);
  goWaitingRef.current = goWaiting;
  const goSettleRef = useRef(settleGoWaiting);
  goSettleRef.current = settleGoWaiting;
  // A map press and a station's End here (place, placeStation: callbacks kept across renders) go through the current goTo.
  const goToRef = useRef(goTo);
  goToRef.current = goTo;
  // The top search result's early start waits until it has stayed the top for GO_EARLY_SETTLE_MS (goEarlyToPlace).
  const goEarlyTimer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(goEarlyTimer.current), []);
  const goToPlace = (found: Place) => {
    window.clearTimeout(goEarlyTimer.current);
    const point = placeFromSearch(found, (p, name, label) => namer.remember(VIA_MARKS.picked(p), name, label), entranceForPlace);
    if (point === null) {
      setNotice(OUTSIDE_NOTICE);
      return;
    }
    void goTo(point, found.name);
  };
  // Go's early start (v0.7.0, "Faster routing" step 4; lib/progressive.ts): the route to a place the rider is looking
  // at (the top search result, Home when Go opens), asked for before the tap exactly as the tap will ask for it: from
  // Go's start, no stops, no loop, the dials as they are, the first route. Not for Bikeshare or transit (live
  // stations), nor past GO_EARLY_MAX_KM of straight line; never during a ride.
  const goEarly = (dest: LonLat) => {
    if (modeRef.current !== "go" || shownNow.current.riding || !insideCoverage(dest)) return;
    const action = goPickAction(pointsRef.current, goStartRef.current);
    const ridePreset = rideRef.current.preset;
    if (action.kind !== "route" || twoPointsOnly(ridePreset)) return;
    const ends: LonLat[] = [action.point, dest];
    if (spanKm(ends) > GO_EARLY_MAX_KM) return;
    const { closureBypass: _bypass, barrierAvoid: _avoid, ...kept } = planDialsNow.current;
    const asked = { dials: { ...kept, loop: false }, quick: true };
    earlyStart.current?.start(routeRequestBody(ends, ridePreset, asked), (planId) => requestRoute(ends, ridePreset, { ...asked, planId }));
  };
  // A result shown only between keystrokes costs no router call: the top result must stay the top a moment (Home,
  // asked for when Go opens, goes at once). The box cleared or no results (`found` null): the wait goes, and a place
  // queued behind the request in flight with it (batch-1 review of S4).
  const goEarlyToPlace = (found: Place | null) => {
    window.clearTimeout(goEarlyTimer.current);
    if (!found) {
      earlyStart.current?.forget();
      return;
    }
    goEarlyTimer.current = window.setTimeout(() => {
      goWarmFix();
      const point = placeFromSearch(found, () => undefined, entranceForPlace);
      if (point) goEarly(point);
    }, GO_EARLY_SETTLE_MS);
  };
  // Go's "Add a stop" (v0.7.0, "Keep adding stops by search"; also the nearest and Sights sheets): with a route, a place is a stop where it adds the
  // least distance, routed at once as any Go edit is; one edit, so Undo removes it. Without a route it is the
  // destination, as Where to? makes it.
  const goAddStopAt = (point: LonLat, name: string) => {
    const current = pointsRef.current;
    const ride = rideRef.current;
    // Walk, the transit types, Bikeshare and Rebalance Ride take stops as trips of their own (lib/tripStops.ts).
    if (current.length < 2 || (twoPointsOnly(ride.preset) && !stopsAsTrips(ride.preset))) {
      void goTo(point, name);
      return;
    }
    if (current.length >= maxPointsFor(ride.preset)) {
      setNotice(maxPointsNotice(maxPointsFor(ride.preset)));
      return;
    }
    const loop = loopStops(ride.preset, ride.dials.loop);
    // The stop keeps the place's name as its own (2026-10-24), for the files, the courses and the cues.
    const added = addStopWhereShortest(current, VIA_MARKS.picked(VIA_MARKS.named([point[0], point[1]], name)), loop);
    setNotice(null);
    commit(added.points);
    announce(stopAddedSaid(added.points, added.index, VIA_MARKS.isVia, loop, name));
  };
  const goAddStop = (found: Place) => {
    const point = placeFromSearch(found, (p, name, label) => namer.remember(VIA_MARKS.picked(p), name, label), entranceForPlace);
    if (point === null) {
      setNotice(OUTSIDE_NOTICE);
      return;
    }
    goAddStopAt(point, found.name);
  };
  // Go's Home chip: with a Home (the account's, or this device's when signed out), ride there. Without one the chip
  // opens Go's Home sheet (app/Go.tsx HomeSetter) in place, so it never comes here.
  const goHome = () => {
    const home = myGoRef.current.home;
    if (!home) return;
    namer.remember(home.point, home.label || t("Home"), home.label || t("Home"));
    void goTo(home.point, home.label || t("Home"));
  };
  // A Home set from the Home chip's sheet, where there was none: the trip there is planned too (intuitiveness review,
  // 2026-11-21: the rider pressed Home to go home, set it, and had to press Home again). A changed Home only changes it.
  const setFirstHome = (home: Home | null) => {
    // Not once a ride has begun: a spot's name looked up while Start was pressed (the PR review's 4).
    const first = myGoRef.current.home === null && modeRef.current === "go" && !shownNow.current.riding;
    setHome(home);
    if (first && home) {
      namer.remember(home.point, home.label || t("Home"), home.label || t("Home"));
      void goTo(home.point, home.label || t("Home"));
    }
  };
  // Home at a spot on the map (Pick on the map then a tap): named by a name the page
  // has, else the reverse look-up (through the page's one geocoding gate), else its coordinates.
  const setHomeAt = async (point: LonLat) => {
    if (!insideCoverage(point)) {
      setNotice(OUTSIDE_NOTICE);
      return;
    }
    const known = namer.name(point)?.name;
    const reverse = known ? null : await geoGate.run(() => fetchPlaces(reverseUrl(point))).catch(() => null);
    setFirstHome(homeAtSpot(point, known, reverse));
  };
  const setHomeAtRef = useRef(setHomeAt);
  setHomeAtRef.current = setHomeAt;
  // The ride summary's Save to Favorites (Stephen 2026-10-26: "At the end ride screen offer the opportunity to save that
  // destination as a favorite"): signed in, for a destination that is not Home and not saved yet. Once saved it says so.
  const endedFavorite = (destination: LonLat | null) => {
    if (!me.signed_in || favoritePlaces === null || !destination || !insideCoverage(destination) || (myGo.home && samePoint(myGo.home.point, destination))) return null;
    const name = namer.name(destination)?.name ?? coordinatesText(destination);
    return {
      name,
      saved: favoritePlaces.some((p) => samePoint(p.point, destination)),
      onSave: () => addFavorite({ point: destination, label: name }),
    };
  };
  // A favorite place from the Favorites popout: ridden to as Home is.
  const goFavorite = (place: FavoritePlace) => {
    namer.remember(place.point, place.label, place.label);
    void goTo(place.point, place.label);
  };
  // The road panel's Save to Favorites: named as Home at a spot is.
  const addFavoriteAt = async (point: LonLat) => {
    if (!insideCoverage(point)) {
      setNotice(OUTSIDE_NOTICE);
      return;
    }
    const known = namer.name(point)?.name;
    const reverse = known ? null : await geoGate.run(() => fetchPlaces(reverseUrl(point))).catch(() => null);
    const named = homeAtSpot(point, known, reverse);
    addFavorite({ point: named.point, label: named.label });
  };
  const pickHome = () => {
    const on = !homePickRef.current;
    setHomePick(on);
    if (on && goSheet === "full") setGoSheet("half");
    announce(on ? HOME_PICK_LINE : HOME_PICK_CANCELLED);
  };
  // Picking Home on the map is Go's, and ends when Go does (or a ride starts).
  useEffect(() => {
    if (mode !== "go" || riding) setHomePick(false);
  }, [mode, riding]);
  // Go open with Home set and the rider's location found, and no route yet: the route Home is asked for early, so
  // the Home chip shows it finished (v0.7.0, "Faster routing" step 4). Signed in or out: Home works either way.
  const homeEarly = myGo.home !== null ? myGo.home.point : null;
  useEffect(() => {
    if (mode === "go" && !riding && points.length === 0 && goStart.kind === "here" && homeEarly) goEarly(homeEarly);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- asked once each time these change, not each render
  }, [mode, riding, points.length, goStart.kind, goStart.kind === "here" ? goStart.point[0] : 0, goStart.kind === "here" ? goStart.point[1] : 0, homeEarly?.[0], homeEarly?.[1]]);
  // Go's Locate (the top bar): the map goes to the rider, and nothing is added to the plan.
  const goLocate = async () => {
    locatePressed.current = true;
    const result = await locateForGo();
    if (result === null) return;
    // A destination pressed or picked while Locate looked: its answer is that destination's (routed, or the start
    // box asks for a start), not Locate's own notice or camera move.
    if (goWaiting()) {
      settleGoWaiting(result, true);
      return;
    }
    if (!result.ok) {
      setNotice(LOCATE_MESSAGES[result.reason]);
      return;
    }
    setHere(result.fix);
    // Go's start (the location, before a destination) moves with it.
    // A start missing because the last fix was outside the map takes this one too (goOutsideLooksAgain).
    const startFollows = goStartRef.current.kind === "here" || goOutsideLooksAgain(goStartRef.current);
    if (startFollows && pointsRef.current.length === 0 && insideCoverage(result.fix.point)) setGoStart(goHereStart(result.fix.point));
    if (!insideCoverage(result.fix.point)) setNotice(LOCATION_OUTSIDE);
    else {
      setNotice((now) => (now === LOCATION_OUTSIDE ? null : now));
      announceExtra(t("The map is at your location."));
    }
    flyToInView(result.fix.point, 15);
  };
  // A ride type from Go's popup: as the ride type dialog picks one.
  const pickRide = (id: RideId) => {
    // One of the rider's own in use: a press on the ride type it is made from is that ride type as it comes.
    if (id === rideInUse && !ownInUse) return;
    const to = partsOf(id).preset;
    choosePreset(to, mtbChosen(preset, to, chooseRideType(id, carries(to) ? "cargo" : null, dials, preset)));
    announceExtra(`${presetSaid(id)}.`);
    // Go's sheet back to its totals, where the new ride type's time shows (P3; Mass Ride's was off-screen).
    if (modeRef.current === "go" && viewNow.current === "planner") scrollPanelToTop();
  };
  // The Ride sheet's ride types: a pick closes the sheet; closing it scrolls Go's sheet to the totals (the view effect).
  const pickRideAndClose = (id: RideId) => {
    pickRide(id);
    if (modeRef.current === "go" && viewNow.current === "ride") backToPlanner();
  };
  // One of the rider's own ride types (lib/ownRideTypes.ts) from Go's Ride sheet: its ride type and every slider.
  const pickOwnAndClose = (own: OwnRideType) => {
    const setup = ownSetup(own, dials);
    choosePreset(setup.preset, setup.dials);
    announceExtra(`${own.name}.`);
    if (modeRef.current === "go" && viewNow.current === "ride") backToPlanner();
  };
  // Search prefers places near the rider: the location the app already has (`here`, rounded to about 1 km)
  // while it is in the map's view, else the map's centre.
  const searchBias = (): LonLat | undefined => {
    const map = mapRef.current;
    const centre = map?.getCenter();
    const b = map?.getBounds();
    const view: ViewBounds | undefined = b ? [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()] : undefined;
    return searchBiasPoint(here?.point, centre ? [centre.lng, centre.lat] : undefined, view);
  };
  // Go's searches (P2): the route's start, the rider's location or the start typed in, is what results are near
  // and nearest first, whatever the map shows (a rider who searched "grocery" was offered a store 66 minutes away).
  const goSearchOrigin = (): LonLat | undefined => {
    const first = pointsRef.current[0];
    if (first) return first;
    const start = goStartRef.current;
    return start.kind === "here" ? start.point : here?.point;
  };
  // The place the ride type lists judge by (lib/ridePlaces.ts): the trip's start, else the rider, else the map's middle.
  // Read on the device when a list is drawn; never sent.
  setRideSpot(() => {
    const centre = mapRef.current?.getCenter();
    return goSearchOrigin() ?? (centre ? [centre.lng, centre.lat] : null);
  });
  const goSearchBias = (): LonLat | undefined => startBiasPoint(goSearchOrigin()) ?? searchBias();

  const removeAt = (index: number) => {
    focusAfterRemove.current = index;
    commit(pointsRef.current.filter((_, i) => i !== index));
  };
  // A stop dragged to another stop's place in the points list (lib/pointMover.ts; Stephen 2026-10-18, beside Best
  // order): `from` and `to` are the two stops' points. Only stops move, as Best order moves them: the start and the end
  // stay, and each via point goes with the stop it leads to. One edit, so Undo puts it back; the same pairs, so each
  // keeps its kind, its name and whether it is the location. A drag is said ("Union Market is now Stop 1."); after a
  // key the focus is on the moved stop's grip, whose new name says it.
  const reorderPoint = (from: number, to: number, by: "drag" | "key") => {
    const current = pointsRef.current;
    const split = stopsOnly(current, VIA_MARKS.isVia, loopVias);
    const a = split.points.indexOf(current[from]);
    const b = split.points.indexOf(current[to]);
    if (a < 1 || b < 1 || a === b) return;
    const next = withVias(reorder(split.points.map((_, i) => i), a, b), split);
    commit(next);
    if (by !== "drag") return;
    const moved = next.indexOf(current[from]);
    const role = namingSaid(namePoints(next, VIA_MARKS.isVia, loopVias)[moved]);
    const name = fromHere.includes(current[from]) ? YOUR_LOCATION : namer.name(current[from])?.name;
    announce(name ? t("{name} is now {role}.", { name, role }) : t("Moved to {role}.", { role }));
  };
  // From the map: the focus stays where it was (on a phone the sheet may be
  // hidden), and the removal is said instead.
  const removeFromMap = useCallback(
    (index: number) => {
      const current = pointsRef.current;
      if (index < 0 || index >= current.length) return;
      const said = kindSaid(current, index, VIA_MARKS.isVia, loopVias, "removed");
      commit(current.filter((_, i) => i !== index));
      announce(said);
    },
    [commit, announce, loopVias],
  );
  // The point menu's "Make this a stop / a via point" (v0.7.0): a new pair of the other kind in its place, one
  // edit, so Undo switches it back.
  const switchKind = useCallback(
    (index: number) => {
      const current = pointsRef.current;
      const point = current[index];
      if (!point || namePoints(current, VIA_MARKS.isVia, loopVias)[index]?.role === "start") return;
      const to = VIA_MARKS.isVia(point) ? "stop" : "via";
      commit(current.map((p, i) => (i === index ? VIA_MARKS.withKind(p, to) : p)));
      announce(kindSwitchedSaid(to, namer.name(point)?.name));
    },
    [commit, announce, loopVias, namer],
  );
  // Plan's "Exact spot" on a point's row (Stephen 2026-12-14: "there needs to be a mechanism to force a point"):
  // a new pair at the same place, exact or not, one edit, so Undo takes it back. The mark is on the pair, so the
  // request's `exact_points` follow it however points are added, removed or put in order (lib/pointKinds.ts exactIndices).
  const toggleExact = (index: number) => {
    const current = pointsRef.current;
    if (current[index]) commit(current.map((p, i) => (i === index ? VIA_MARKS.withExact(p, !VIA_MARKS.isExact(p)) : p)));
  };
  // A stop's own name (Stephen 2026-10-24: a new stop "should also ask for a name"): a Ctrl+click on the map, or the
  // road panel's Add as stop (a long press), asks for one before the stop is added; a stop's point menu names it
  // again. The name is optional: none leaves the map's name for the spot, as before.
  const [stopAsk, setStopAsk] = useState<(StopNameAsk & { point?: LonLat; index?: number }) | null>(null);
  const askStopAt = useCallback((point: LonLat) => {
    if (!insideCoverage(point)) {
      setNotice(OUTSIDE_NOTICE);
      return;
    }
    if (pointsRef.current.length >= maxPointsFor(rideRef.current.preset)) {
      setNotice(maxPointsNotice(maxPointsFor(rideRef.current.preset)));
      return;
    }
    setStopAsk({ mode: "add", name: "", point });
  }, []);
  const renameStop = useCallback((index: number) => {
    const point = pointsRef.current[index];
    if (!point || namePoints(pointsRef.current, VIA_MARKS.isVia, loopVias)[index]?.role !== "stop") return;
    setStopAsk({ mode: "rename", name: VIA_MARKS.nameOf(point) ?? "", icon: VIA_MARKS.iconOf(point), details: VIA_MARKS.detailsOf(point), index });
  }, [loopVias]);
  // Plan's route notes (lib/routeNotes.ts; 2026-11-10): Add note in the map's long-press menu asks for its kind and
  // words; a note's sign on the map opens it to change or remove. A change is no new route: the link is written again.
  const addNoteAt = (point: LonLat) => {
    if (!insideCoverage(point)) {
      setNotice(OUTSIDE_NOTICE);
      return;
    }
    if (PAGE_NOTES.list.length >= MAX_NOTES) {
      announce(notesFullSaid());
      return;
    }
    setNoteAsk({ mode: "add", at: [point[0], point[1]], kind: "caution", text: "", icon: KIND_ICON.caution });
  };
  const openNote = (index: number) => {
    const note = PAGE_NOTES.list[index];
    if (note) setNoteAsk({ mode: "edit", index, kind: note.kind, text: note.text, icon: noteIcon(note) });
  };
  const noteDone = (kind: NoteKind, text: string, chosen: NoteIcon) => {
    // The kind's own icon is not kept on the note: the link then leaves it out.
    const icon = chosen === KIND_ICON[kind] ? undefined : chosen;
    const ask = noteAsk;
    if (!ask) return null;
    const current = PAGE_NOTES.list;
    const adding = ask.mode === "add" && ask.at;
    const next = adding
      ? [...current, { at: ask.at as LonLat, kind, text, ...(icon ? { icon } : {}) }]
      : current.map((note, i) => (i === ask.index ? { at: note.at, kind, text, ...(icon ? { icon } : {}) } : note));
    // The words must fit the route's link (routeNotes.ts NOTES_LINK_MAX): the dialog stays open to shorten them.
    if (!notesFit(next)) return noteTooLongSaid();
    setNoteAsk(null);
    if (!adding && (ask.index === undefined || !current[ask.index])) return null;
    setNotes(next);
    announce(noteSaid(adding ? "added" : "changed"));
    return null;
  };
  const noteRemoved = () => {
    const ask = noteAsk;
    setNoteAsk(null);
    if (ask?.index === undefined) return;
    setNotes(PAGE_NOTES.list.filter((_, i) => i !== ask.index));
    announce(noteSaid("removed"));
  };
  // In place: only a label changes, so no new route is asked for; the link is written again (namesVersion).
  // The details must fit the route's link (lib/stopEdit.ts): the dialog stays open to shorten them.
  const stopNamed = (name: string, icon: NoteIcon | undefined, details: string): string | null => {
    const ask = stopAsk;
    if (!ask) return null;
    const edit = editStop(ask, pointsRef.current, loopVias, name, icon, details);
    if (edit.kind === "too-long") return edit.why;
    setStopAsk(null);
    if (edit.kind === "add") placeSpot("via", edit.point, false, name, icon, edit.details);
    if (edit.kind === "changed") {
      setNamesVersion((v) => v + 1);
      announce(edit.said);
    }
    return null;
  };
  // Reverse: in a loop the start stays and the stops go the other way around
  // (OWNER-DECISIONS 374); with a start and one stop that is no change, so a
  // press says why and changes nothing.
  const reverseHint = reverseUnavailableHint(points, loopVias);
  const reverse = () => {
    const current = pointsRef.current;
    const unavailable = reverseUnavailableHint(current, loopVias);
    if (unavailable) {
      announce(unavailable);
      return;
    }
    if (!canReverse(current, loopVias)) return;
    const reversed = reversedPoints(current, loopVias);
    // A leg drawn in manual mode stays drawn, now ridden the other way (a loop's drawn legs are not used).
    const drawn = drawnLegs(current);
    const end = current.length - 2;
    commit(drawn.length && reversed[0] !== current[0] ? VIA_MARKS.withLegs(reversed, drawn.map((leg) => end - leg)) : reversed);
    announce(reversedSaid(loopVias));
  };
  // Best order (OWNER-DECISIONS 449): the stops in the order the router rates best, as
  // one edit Undo takes back. The answer is used only for the ride it was asked about
  // (stopOrder.applyAnswer). What came of it is the Points notice, a status, so it is seen
  // and said once; it is cleared once the points change again.
  const [ordering, setOrdering] = useState(false);
  const orderingRef = useRef(false);
  const orderNoticeFor = useRef<readonly LonLat[] | null>(null);
  // Shown only with two or more stops to order: on a ride of a start, an end and at
  // most one stop it could change nothing, and a standing reason would crowd every
  // short ride's tools (the tips say when it appears: lib/pointText.ts editingTips).
  // Never on a Mass Ride (OWNER-DECISIONS 449), whose field rides the stops in the order set.
  // Best order moves stops only (v0.7.0): via points go with the stop they lead to.
  const orderStops = stopsOnly(points, VIA_MARKS.isVia, loopVias).points;
  const orderShown = bestOrderOffered(orderStops, loopVias, isMassRide(preset));
  // Go with a route (v0.7.0, "Keep adding stops by search"): "Add a stop" and Best order in the route sheet, and a
  // chip's place a stop; never during a ride. A two-point ride type takes stops only where each stop starts a new trip
  // (stopsAsTrips: Walk, the transit types, and Bikeshare since v0.22.0; Rebalance Ride has no destination).
  const goStops = mode === "go" && !riding && points.length >= 2 && (!twoPointsOnly(preset) || stopsAsTrips(preset)) && !isMassRide(preset);
  const reverseButton = useRef<HTMLButtonElement>(null);
  const orderFocused = useRef(false);
  // The button leaves when the stops drop below two (an undo, a removal, the loop): if it
  // had the focus, the focus goes to Reverse beside it rather than to the page's top.
  useLayoutEffect(() => {
    if (orderShown || !orderFocused.current) return;
    orderFocused.current = false;
    if (document.activeElement === null || document.activeElement === document.body) reverseButton.current?.focus();
  }, [orderShown]);
  useEffect(() => {
    if (orderNoticeFor.current !== null && orderNoticeFor.current !== points) {
      orderNoticeFor.current = null;
      setNotice(null);
    }
  }, [points]);
  const orderNotice = (text: string, after: readonly LonLat[]) => {
    // Cleared and set again a moment later, as the location's notice is, so the same
    // answer twice is said twice.
    // The location's timer, shared, so a later notice of either is not overwritten by the other's.
    cancelLocateNotice();
    setNotice(null);
    locateNoticeTimer.current = window.setTimeout(() => {
      if (pointsRef.current !== after) return;
      orderNoticeFor.current = after;
      setNotice(text);
    }, 150);
  };
  const bestOrder = async () => {
    if (orderingRef.current) {
      announce(STILL_FINDING_ORDER_SAID);
      return;
    }
    const current = pointsRef.current;
    const ride = rideRef.current;
    const loop = loopStops(ride.preset, ride.dials.loop);
    const stops = stopsOnly(current, VIA_MARKS.isVia, loop);
    if (!bestOrderOffered(stops.points, loop, isMassRide(ride.preset))) return;
    orderingRef.current = true;
    setOrdering(true);
    announce(FINDING_ORDER_SAID);
    const result = await requestStopOrder(stops.points, ride.preset, planDialsNow.current);
    orderingRef.current = false;
    setOrdering(false);
    const now = rideRef.current;
    const applied = applyAnswer(
      { points: current, preset: ride.preset, dials: ride.dials, loop, stops: stops.points.length < current.length ? stops : undefined },
      { points: pointsRef.current, preset: now.preset, dials: now.dials },
      result,
      namer,
    );
    if (applied.commit) commit(applied.commit);
    orderNotice(applied.say, pointsRef.current);
  };
  const clearAll = (kept: LonLat[] = []) => {
    setConfirmedKm(null);
    setCardOpen(null);
    setTripSpeed(null);
    // Clearing an opened file's plan puts the file away too; undo brings both back.
    const ride = rideRef.current;
    // Cleared, the next save is a new saved route.
    openSavedRoute.current = null;
    // Not a file's, which may be followed another way after Undo, nor one kept on this device: that is read again,
    // with its "may be out of date".
    if (shown && routedStand.current && !ride.imported && !keptShown.current) leftStand.current = { ...routedStand.current, answer: shown };
    // In Plan the cleared plan starts as a loop again (planStartDials), in the same edit, so Undo puts back the loop
    // state the points had.
    const startDials = modeRef.current === "plan" ? planStartDials(ride.preset, ride.dials) : ride.dials;
    // The route's notes go with its points; Undo brings them back with the points (notesCleared).
    notesCleared.current = { points: pointsRef.current, notes: PAGE_NOTES.list, speed: tripSpeed };
    setNotes([]);
    commit(kept, ride.imported || startDials !== ride.dials ? { ...ride, imported: null, dials: startDials } : undefined);
    // Said, and the focus to the place search, as every other removal hands it on (review a11y-1).
    announce(modeRef.current === "go" ? GO_CLEARED_SAID : CLEARED_SAID);
    focusAfterRemove.current = -1;
    // Not kept past the clear's own renders: a route that does not go would leave it for a later edit.
    window.setTimeout(() => {
      if (focusAfterRemove.current === -1) focusAfterRemove.current = null;
    }, CLEAR_FOCUS_WAIT_MS);
  };
  // An opened GPX file (GpxPanel): one edit, so one undo takes it back -
  // its points, the ride type it names (through the ride-type choice, which
  // moves the sliders; gpxEdit.ts) and its faint line. It holds at most
  // MAX_POINTS points (gpxPlan.ts); names the file gives its points are kept
  // like a search pick's, and the rest are looked up as any point is.
  const openImported = (plan: ImportedPlan) => {
    setConfirmedKm(null);
    setNotice(null);
    for (const [point, name] of namesToKeep(plan)) namer.remember(point, name);
    // A file's named points are stops, its unnamed ones (and those a RouteMaker file names "Via point") via points
    // (Stephen 2026-10-24); a stop keeps the file's name for it as its own.
    const opened = plan.points.slice(0, MAX_POINTS);
    const kinds = importedKinds(plan.pointNames, opened.length);
    VIA_MARKS.detailsAt(VIA_MARKS.nameAt(VIA_MARKS.markAt(opened, kinds.vias), kinds.names), plan.pointDetails ?? new Map());
    opened.forEach((point) => wayInKept.current.add(lonLatKey(point)));
    // A file is a new plan: the notes of the one before do not come with it (Undo brings them back, notesCleared).
    notesCleared.current = { points: pointsRef.current, notes: PAGE_NOTES.list, speed: tripSpeed };
    setNotes([]);
    commit(opened, { ...rideAfterImport(plan, rideRef.current), imported: plan });
    // An opened file is a saved route: it opens drawn (v0.7.0), and is not compared with the plan before it.
    forgetDrawn();
    setRouteAsk((n) => n + 1);
  };
  const getMap = useCallback(() => mapRef.current, []);
  // A fitting round for an opened track: part of the same edit as the import
  // (the rider did not make it), so it is not an undo step of its own.
  const refineImported = useCallback((next: LonLat[]) => {
    // The points a fitting round adds have no names: via points, as a file's unnamed points are (2026-10-24).
    const had = new Set(pointsRef.current);
    next.forEach((point, i) => {
      if (!had.has(point) && i > 0 && i < next.length - 1) VIA_MARKS.via(point);
    });
    if (importBase.current) importBase.current = { ...importBase.current, points: next };
    pointsRef.current = next;
    setPoints(next);
  }, []);
  const addAtCentre = () => {
    const map = mapRef.current;
    if (!map) return;
    // Map tools' Add point while the plan is full (aria-disabled, review a11y-7): its reason, said each press.
    if (!goTapSetsEnd(mode) && pointsRef.current.length >= maxPointsFor(preset)) {
      announce(maxPointsNotice(maxPointsFor(preset)));
      return;
    }
    const { lng, lat } = map.getCenter();
    place([lng, lat]);
  };
  // The keyboard's way to the road panel (OWNER-DECISIONS 441a): the road at the map's center.
  const roadInfoAtCentre = () => {
    const map = mapRef.current;
    if (!map) return;
    const { lng, lat } = map.getCenter();
    // Where mountain-bike trails are drawn, a trail at the centre is described ahead of a road beside it,
    // as a tap on its line does: the keyboard reaches the trail panel too.
    setRoadInfo({ point: [lng, lat], origin: "centre", trail: mtbTrailsOn() || routableLevel !== null });
  };
  // Try again (and a transit departure missed) is one press: sent at once, with no debounce (routing audit S26).
  // `dials`: the ice card's Full or Reduced on a loaded route (adjustForIce) passes its own, the mode's level, before the
  // mode's state has made planDials.
  const planNow = (dials: Dials, ice = iceMode) => {
    // Sent as it is: no ice check still running may ask over it.
    endIceFirst();
    scheduler.current?.request({ points, preset, dials, confirmLong: sendsConfirmation(points, confirmedKm), ride: rideRef.current, dialsKey: planKey, pins: stationPins, transitPick, iceMode: ice }, { now: true });
  };
  const retry = () => planNow(planDials);
  // The Mountain Bike ride type's level (slice 6): the map draws the trails up to it as routable.
  // Every other ride type, and a Mountain Bike ride with trails off, draws them as not for routes.
  // Nor one with no mountain-bike trails (the Surface setting's Gravel or Paved only, level 0).
  const routableLevel = isMtb(preset) && !trailsAreOff(preset, dials) && dials.mtbLevel !== 0 ? mtbLevelOf(dials) : null;
  useEffect(() => {
    setRoutableMtb(routableLevel);
  }, [routableLevel]);
  // The road panel's Route through this trail: only where this ride type's router uses the trail (lib/roadInfo.ts).
  const trailRider = useMemo<TrailRider>(() => ({ rideType: preset, mtbLevel: isMtb(preset) ? mtbLevelOf(dials) : null, atvTrails: dials.atvTrails === true }), [preset, dials]);
  // The Adjust panel's sliders and toggles. Turning the loop on or off renames
  // the points (OWNER-DECISIONS 374), which a screen reader would not hear.
  const commitDials = (next: Dials) => {
    const said = loopChangeSaid({ preset, dials }, { preset, dials: next }, points.length);
    if (said) announce(said);
    setDials(next);
    noteReplan(preset, null);
    // Account settings that arrive after this leave the rider's sliders alone.
    rideTouched.current = true;
  };
  // A change of Go's ride settings or ride type with a route shown: the route to compare the new plan with (P3).
  const noteReplan = (next: PresetId, ride: string | null) => {
    const shown = shownNow.current.answer;
    if (modeRef.current !== "go" || shownNow.current.riding || !shown) return;
    const from = replanFrom.current;
    const kept = from && Date.now() - from.at <= REPLAN_LAPSES_MS ? from.route : shown;
    replanFrom.current = { route: kept, preset: next, ride: ride ?? (from && from.preset === next ? from.ride : null), at: Date.now() };
  };
  // What choosing it said, for the route planned at once (reroute) to say again with its own line.
  const choiceSaidNow = useRef("");
  const sayChosen = (text: string) => {
    choiceSaidNow.current = text;
    announce(text);
  };
  // A new ride type moves the sliders to where it starts them (RideTypePicker)
  // and keeps Make it a loop (rideTypeDialog.choose). Mass Ride has no loop, so
  // into or out of it renames the points; between two others nothing is said.
  const choosePreset = (id: PresetId, chosen: Dials) => {
    choiceSaidNow.current = "";
    // An empty plan in Plan starts as a loop on whatever ride type is chosen (lib/loop.ts planStartDials).
    const next = mode === "plan" && points.length === 0 ? planStartDials(id, chosen) : chosen;
    const loopSaid = loopChangeSaid({ preset, dials }, { preset: id, dials: next }, points.length);
    rideTouched.current = true;
    const ride = rideIdOf(id, next);
    noteReplan(id, ride === rideInUse ? null : presetSaid(ride));
    // Its layers come with it (app/useMapViews.ts), but on the Mass Ride map, which has no views; Mountain Bike's loop is
    // on in `next` (mtbChosen).
    if (!isMassRide(id) || !capacityTiles) views.ridePicked(id);
    // Into or out of riding on foot, a point at a Metro station moves to the way in for the new ride type: its
    // elevator with a bike, its nearest entrance on foot (railStations.ts, stationMoves). One edit with the ride
    // type, so Undo puts both back; the point keeps its kind (a via, a drawn leg) and its station's name, and is said.
    const current = pointsRef.current;
    // A Rebalance Ride has no destination (Stephen, 2026-11-07): the start alone, the end and stops dropped as one edit with
    // the ride type (Undo puts them back); in Go with no plan yet, the start is where the rider is.
    const goAt = goStartRef.current;
    const rebalanceFrom =
      id !== "rebalance" ? null : current.length > 1 ? [current[0]] : current.length === 0 && mode === "go" && goAt.kind === "here" ? [goAt.point as LonLat] : null;
    if (rebalanceFrom) {
      if (current.length === 0) setFromHere((f) => [...f, rebalanceFrom[0]]);
      commit(rebalanceFrom, { ...rideRef.current, preset: id, dials: next });
      // The end and stops that went are said (Undo puts them back).
      sayChosen([loopSaid, current.length > 1 ? REBALANCE_START_ONLY : null].filter(Boolean).join(" "));
      setStationPins({});
      return;
    }
    const onFoot = endsOnFoot(id);
    const moves = onFoot === endsOnFoot(rideRef.current.preset) ? [] : stationMoves(current, RAIL_STATIONS, onFoot);
    if (moves.length > 0) {
      const moved = [...current];
      const naming = namePoints(current, VIA_MARKS.isVia, loopVias);
      const said: string[] = loopSaid ? [loopSaid] : [];
      for (const move of moves) {
        moved[move.index] = VIA_MARKS.moved(current[move.index], move.to);
        namer.remember(move.to, stationPlaceName(move.station), stationPlaceLabel(move.station, move.kind));
        // "End moved to Bethesda Metro station's nearest entrance."
        const moving = { point: namingSaid(naming[move.index]), station: stationPlaceName(move.station) };
        said.push(move.kind === "elevator" || move.kind === "osm-elevator" ? tEs("{point} moved to {station}'s elevator.", moving) : tEs("{point} moved to {station}'s nearest entrance.", moving));
      }
      commit(moved, { ...rideRef.current, preset: id, dials: next });
      sayChosen(said.join(" "));
    } else {
      if (loopSaid) sayChosen(loopSaid);
      setPreset(id);
      setDials(next);
    }
    // A station chosen on Bikeshare is not carried to the next ride type, or back (OWNER-DECISIONS 466a).
    setStationPins({});
  };
  const chooseStation = (action: StationAction, station: NearbyStation | null, point: LonLat) => {
    setStationPins((pins) => ({
      ...pins,
      [action]: station ? { id: station.station_id, name: station.name, at: point } : undefined,
    }));
    announce(chosenSaid(action, station));
  };
  const confirmLong = () => {
    const asked = status.kind === "confirm" && status.error.spanKm !== undefined ? status.error.spanKm : spanKm(points);
    const upTo = confirmedUpTo(Math.max(asked, spanKm(points)));
    setConfirmedKm(upTo);
    // "Not planned", from an earlier Cancel, is no longer true.
    setNotice(null);
    // Sent here as well as by the effect, which does not run again when the
    // confirmed span is unchanged; the debounce folds the two into one.
    endIceFirst();
    scheduler.current?.request({ points, preset, dials: planDials, confirmLong: true, ride: rideRef.current, dialsKey: planKey, pins: stationPins, transitPick, iceMode });
    // The question goes away; the focus goes to where the answer will be.
    routeHeadingRef.current?.focus();
  };
  const cancelLong = () => {
    setStatus({ kind: "idle" });
    setNotice(t("Not planned. Move or remove points for a shorter ride."));
    // To the points, which are what the rider changes next.
    focusPoint(pointsHeadingRef.current);
  };

  // The bottom bar: a sheet opens in the panel body (Legend opens Map layers at its legend), and
  // Back, or Escape, closes it and gives the focus back to the button that opened it.
  // The Plan button: the planner's view, and the focus on its heading (OWNER-DECISIONS 392). The phone
  // header's "Show planner" also shows the planner but leaves the focus on the toggle (cause panelToggle). From a sheet the view changes and focusOnViewChange (cause planButton) does it;
  // already on the planner nothing changes, so the heading is focused and the panel scrolled to the top here.
  const showPlanner = (focusHeading = true) => {
    viewCause.current = focusHeading ? "planButton" : "panelToggle";
    opened.current = [];
    if (viewNow.current === "planner") {
      if (focusHeading) {
        plannerHeadingRef.current?.focus();
        panelBodyRef.current?.scrollTo?.({ top: 0 });
      }
    } else setView("planner");
  };
  // A sheet: from the bar, a map chip or Go's Menu (a new way back), or from inside a sheet (Layers' Legend,
  // Suggest's Review, the Menu's pages: one more step back). The focus goes to its heading.
  const openView = (next: PanelView, opener: HTMLElement | null, nested = false) => {
    if (next === "planner") {
      showPlanner();
      return;
    }
    goAsks.current += 1;
    opened.current = openOnto(opened.current, viewNow.current, opener, nested);
    if (viewNow.current === "planner")
      plannerScroll.current = narrow && mode === "plan" ? { body: panelBodyRef.current?.scrollTop ?? 0, panel: panelRef.current?.scrollTop ?? 0, points, route: shown } : null;
    viewCause.current = "bar";
    setPanelOpen(true);
    if (goSheetNow.current === "peek") setGoSheet("half");
    setView(next);
  };
  const openSheet = (item: BarItem, button: HTMLButtonElement) => openView(item.opens, button);
  // Go's climb figure (P3): the Ride sheet, its settings open, the Hills slider focused and in view; two presses to
  // a flatter route (the figure, then the slider), where it was four, the last two out of sight.
  const openHills = (opener: HTMLElement) => {
    hillsOnOpen.current = true;
    if (viewNow.current === "ride") {
      hillsOnOpen.current = false;
      askSettings("hills");
    }
    openView("ride", opener);
  };
  // Back from Garmin or Wahoo: Settings, where its line says what happened.
  useEffect(() => {
    if (GARMIN_RETURNED !== null || WAHOO_RETURNED !== null) openView("settings", null);
    // A shared Reach link (lib/reach.ts): Plan, with the rings.
    else if (reachFromHash(OPENED_HASH)) {
      if (modeRef.current !== "plan") changeMode("plan");
      openView("reach", null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, on arrival
  }, []);
  // Back (or Escape): to the sheet this one was opened from, or the planner, and the focus to what opened it.
  const backToPlanner = () => {
    const step = backFrom(opened.current);
    opened.current = step.stack;
    backTo.current = step.opener;
    viewCause.current = "back";
    setView(step.view);
  };
  const backLabel = (of: PanelView): string => {
    const step = opened.current[opened.current.length - 1];
    // Go's Menu, Layers and chips' sheets close back to the map and its sheet (the mockup's "Menu Close").
    if (!step || viewNow.current !== of || step.from === "planner") return mode === "go" ? GO_CLOSE_LABEL : BACK_LABEL;
    return t("Back to {title}", { title: SHEET_TITLES[step.from as Exclude<PanelView, "planner">] });
  };
  const sheetNav: SheetNav = { view, back: backToPlanner, backLabel };
  // A popup on a phone (Sidebar.tsx SheetFrame) covers the map: a list's action that shows on the map (Show on map,
  // Plan's Ride here) closes it first, and is done and said once the page behind is live again.
  const popupShown = (of: PanelView) => narrow && viewNow.current === of && POPUP_VIEWS.includes(of);
  const closePopupThen = (then: () => void) => {
    backToPlanner();
    requestAnimationFrame(() => then());
  };

  // Go and Plan (lib/appMode.ts): the switch changes the view, keeps the route, and is remembered for this tab
  // only; the next visit opens by screen size (the owner, 2026-10-22).
  const changeMode = (next: AppMode) => {
    if (next === mode) return;
    modeSwitched.current = true;
    writeTabMode(next);
    opened.current = [];
    setView("planner");
    setPanelOpen(true);
    setGoSheet("half");
    setModeState(next);
    if (next !== "go") leaveGo();
    announceExtra(modeSaid(next));
    // Review is remembered on this device.
    writeLastReview(next === "review");
  };
  // A place shared to RouteMaker (the Share sheet, or a geo: link on desktop): Go's destination (app/sharedLaunch.ts).
  const [whereToTyped, setWhereToTyped] = useState<{ text: string; n: number } | null>(null);
  useSharedLaunch((place) => {
    if (modeRef.current !== "go") changeMode("go");
    goToPlace(place);
  }, setNotice, (query) => {
    if (modeRef.current !== "go") changeMode("go");
    setWhereToTyped((last) => ({ text: query, n: (last?.n ?? 0) + 1 }));
  });
  // "Same ride or a new one?" (SameRideDialog; 2026-11-05): a Group or Mass Ride plan of the page's own whose link went
  // out more than 12 hours ago (lib/rideGroup.ts asksSameRide) is asked about before its link goes out again or its ride
  // starts. Same ride keeps the key; New ride makes a new one, for every plan that had the old; going back does nothing.
  // A ride link (Share ride, Broadcast; `ride`) is asked about by its leader's secret, the one it would go out with
  // (rideLeadNow): New ride drops every leader the ride links went out with too, so the next goes with a new one.
  // Start ride (`start`) is asked about by the secret the ride would go under: the led line's this page shared, else the plan's.
  // A plan changed after its link went out (`edited`, editedFrom) is asked about too, by the secret that went out.
  const [sameRideAsk, setSameRideAsk] = useState<{ then: (secret: string) => void; secret: string; cancel?: () => void; edited?: boolean } | null>(null);
  const sameRideFirst = (go: (secret: string) => void, ride = false, cancel?: () => void, start = false) => {
    const now = Date.now();
    const lead = ride && followedInRide() === null ? rideLeadNow() : null;
    const led = start && !riding && sharedOpenNow.current?.own && sharedOpenNow.current.answer === shown ? rideSecretOf(sharedOpenNow.current, groupSecret) : null;
    const asked = ride
      ? lead && asksSameRide(lead.secret, now)
        ? lead.secret
        : null
      : led && led !== groupSecret && asksSameRide(led, now)
        ? led
        : !riding && isRideLink(preset, points) && groupSecretOwn.current && asksSameRide(groupSecret, now)
          ? groupSecret
          : null;
    const edited = !asked && !ride && !led && !riding && isRideLink(preset, points) && groupSecretOwn.current && !wasRideSent(groupSecret) ? editedFrom.current : null;
    if (asked) setSameRideAsk({ then: go, secret: asked, cancel });
    else if (edited) setSameRideAsk({ then: go, secret: edited, cancel, edited: true });
    else go(groupSecret);
  };
  // The same, for a press that answers what to say (the ride screen's Broadcast): "" when going back.
  const sameRideThen = (go: () => Promise<string>): Promise<string> =>
    new Promise((resolve) => sameRideFirst(() => void go().then(resolve), true, () => resolve("")));
  const answerSameRide = (same: boolean | null) => {
    const ask = sameRideAsk;
    setSameRideAsk(null);
    if (!ask) return;
    if (same === null) return ask.cancel?.();
    if (ask.edited) {
      editedFrom.current = null;
      if (!same) return ask.then(groupSecret);
      // Same ride: the changed plan goes out under the link that went out, kept for it from now on.
      markRideSent(ask.secret, Date.now(), true);
      setGroupSecret(ask.secret);
      return ask.then(ask.secret);
    }
    if (same) {
      markRideSent(ask.secret, Date.now(), true);
      return ask.then(groupSecret);
    }
    rideLinkSent.current = null;
    // Nor the line as led by this page (a pasted or opened link's stays): a ride started now goes under the new key.
    const after = sharedAfterRide(sharedOpenNow.current);
    if (after !== sharedOpenNow.current) {
      sharedOpenNow.current = after;
      setSharedOpen(after);
    }
    const fresh = newRide(leads.current, ownSecrets.current!, groupSecret);
    prepareLead();
    setGroupSecret(fresh);
    ask.then(fresh);
  };
  // When the plan's own secret first went out in a link: asked about once it is 12 hours old.
  const planLinkSent = (secret: string) => {
    if (isRideLinkType(preset) && groupSecretOwn.current) markRideSent(secret, Date.now());
  };
  // "Share": Copy link's link, to the phone's share sheet. The location line describes the button,
  // so it is read before the sheet opens. Nothing is said when the sheet opened or the rider closed it;
  // a failure is said, offering Copy link. It shares the said lines with Copy link, so the last press speaks.
  // A press while the sheet is open is skipped. shareLink is called before any await, so the press's user
  // activation still holds. The distance is the route shown, so it is left out while a re-plan is pending
  // (the link carries the current points).
  // v0.7.0, "share the identical route" (lib/sharedRoutes.ts): with the route settled, the link also names the
  // exact line shown, sent to the server as the sheet opens, and the sheet carries the GPX file Download GPX
  // would save where the browser can share files. A route shared again keeps its first id. A line too big to
  // keep, or one that could not be sent, leaves the link with the inputs only, said in one line.
  const sharing = useRef(false);
  // What Share said, under the route's one Share (app/ShareMenu.tsx); the count makes a line said
  // again heard again.
  const [shareSaid, setShareSaid] = useState({ text: "", count: 0 });
  // The link Share route or Share ride could neither share nor copy, in a box under its line (LinkBox.tsx).
  const [shareBox, setShareBox] = useState("");
  // Share's own presses: a Copy link press does not swallow what Share has to say.
  const sharePresses = useRef(0);
  const sharedLine = useRef<{ of: unknown; keep: string; id: string; kept: Promise<boolean> } | null>(null);
  // How long the server keeps the shared line, chosen under Share's choices in Plan (lib/sharedRoutes.ts ShareKeep). A
  // route shared again with another keeping is a new line under a new id.
  const [shareKeep, setShareKeep] = useState<ShareKeep>(SHARE_KEEP_DEFAULT);
  // A link turned off or replaced in My routes: Share makes a new one rather than hand out its id again.
  const forgetSharedLine = () => {
    sharedLine.current = null;
    rideLinkSent.current = null;
  };
  // The ride's own plan, for its Share live link, where the plan shown is no longer the ride's: a ride resumed after
  // the page closed (lib/rideResume.ts), or the plan made again since Start. A ride kept on this device only, so never
  // a trip's leg, Ride the rest or a detour from Roam (Stephen 2026-10-29: "Sharing a ride disappeared from go"). One
  // following someone's broadcast passes on its link instead (rideStart.passOn).
  const rideOwnShare = () => (riding && rideStart?.kept && rideStart.route !== shown ? rideStart : null);
  const shareExact = () => {
    const ride = rideOwnShare();
    if (ride) {
      const name = defaultRouteName(fileNamed(ride.points[0]), fileNamed(ride.points[ride.points.length - 1]));
      return {
        of: ride.route,
        save: planSave(name, ride.route, ride.points, ride.preset, ride.dials),
        file: routeGpxFile(ride.route, ride.points, ride.loop, federalRouteLines(ride.route, ride.points, federalData)),
      };
    }
    const verbatim = imported?.verbatim;
    if (verbatim && !importEdited) {
      const name = fileName();
      // The route shown for the file, once settled (v0.9.0, "share the exact route"): the link opens that very line,
      // followed by the rules or exactly, not the file planned again. A new line (the other mode) is a new link.
      const settled = fileShown();
      return {
        of: settled ?? verbatim,
        save: gpxSave(name, verbatim.text ?? trackGpx(name, verbatim.track), verbatim.track, points, preset, dials, settled),
        file: verbatimDownload(verbatim, importEdited, imported?.name),
      };
    }
    if (!shown || stale || routedPoints !== points || planEdited) return null;
    const name = defaultRouteName(fileNamed(routedPoints[0]), routedPoints.length > 1 ? fileNamed(routedPoints[routedPoints.length - 1]) : null);
    return { of: shown, save: planSave(name, shown, routedPoints, preset, dials), file: routeGpxFile(shown, routedPoints, routedLoop, federalRoute) };
  };
  // The route on screen is the plan's as it stands (PL-04): not being planned, the same points, nothing changed in Plan
  // since it was routed. Save and the files ask it first, and say why they wait where it is not; a ride's own route and
  // a followed broadcast are the route.
  const onScreen = (): RouteOnScreen => ({
    stale,
    samePoints: routedPoints === points,
    edited: planEdited,
    ridden: riding || (!!shown && followsBroadcast(shown)),
    go: mode === "go",
  });
  // Share's link: the plan's inputs, and the exact line's id with that line sent (once per line and keeping).
  // Share as image's QR code makes its link here too.
  // `secret`: the plan's, or the new one "New ride" just made (SameRideDialog), before the page has it.
  const sharedLinkNow = (secret = groupSecret) => {
    const from = rideOwnShare() ?? { points, preset, dials };
    let link = withSecret(linkToCopy(window.location, from.points, from.preset, from.dials, viaIndices(from.points, VIA_MARKS.isVia)), isRideLinkType(from.preset) ? secret : null);
    const exact = shareExact();
    let kept: Promise<boolean> | null = null;
    // Too big to keep and too far to plan again: its link would open nothing.
    let tooLong = false;
    if (exact) {
      // Permanently and Until a date are a signed-in owner's (core.shared_routes.OWNER_KEEPS); signed out, the year.
      const keepChoice = me.signed_in ? shareKeep : SHARE_KEEP_DEFAULT;
      // Home too: a link made before it was set or moved may not be embedded or pictured as this one would.
      const keep = JSON.stringify([keepFields(keepChoice), myGo.home?.point]);
      const before = sharedLine.current?.of === exact.of && sharedLine.current.keep === keep ? sharedLine.current : null;
      const id = before?.id ?? newSharedId();
      const body = before ? null : sharedBody(id, exact.save, keepChoice, previewImageOk(exact.save.line, exact.save.inputs.points, myGo.home, me.signed_in));
      if (before || body) {
        link = withSharedId(link, id);
        kept = before?.kept ?? storeShared(origin, body!.json);
        if (!before) sharedLine.current = { of: exact.of, keep, id, kept };
      } else {
        kept = Promise.resolve(false);
        const ends = exact.save.inputs.points;
        tooLong = longTripsOn.current && haversineM(ends[0] as LonLat, ends[ends.length - 1] as LonLat) > LONGEST_M;
      }
    }
    return { link, kept, exact, tooLong };
  };
  // Share as image's QR code (lib/shareCard.ts): the link only once its exact line is kept; a line not kept is
  // tried again under a new id next time, as Share does.
  const shareCardLink = async (): Promise<string | null> => {
    const { link: withAny, kept } = sharedLinkNow();
    // An image is posted where anyone sees it: its QR code never carries a Group or Mass Ride's secret (2026-10-29),
    // which goes only in a link sent to the ride's riders.
    const link = withoutSecret(withAny);
    if (!kept) return null;
    if (await kept) return link;
    if (sharedLine.current?.kept === kept) sharedLine.current = null;
    return null;
  };
  // Copy embed code (lib/embedCode.ts), a choice of Plan's Share: the exact line kept as Share keeps it, and the code
  // that shows it on another site copied inside the press. A line not kept is tried again under a new id next time.
  const copyEmbed = async () => {
    const press = ++sharePresses.current;
    setShareSaid((before) => ({ text: "", count: before.count }));
    setShareBox("");
    const exact = shareExact();
    let sent: Promise<boolean> | null = null;
    const { said, box } = await embedPressed({
      origin,
      save: exact?.save ?? null,
      wait: notWrittenOut(onScreen()) ?? STILL_PLANNING,
      layers: EMBED_LAYERS.filter((layer) => ({ stress: stressVisible && stress === "available", mtb: showMtbTrails, topo: showTopoLines })[layer]),
      home: myGo.home,
      keep: () => {
        const { kept } = sharedLinkNow();
        sent = kept;
        const line = sharedLine.current;
        return kept && line?.kept === kept ? { id: line.id, kept } : null;
      },
      notKept: () => {
        if (sharedLine.current?.kept === sent) sharedLine.current = null;
      },
      copy: (text) => copyText(text, navigator.clipboard, selectionCopy),
    });
    if (press !== sharePresses.current) return;
    setShareSaid((before) => ({ text: said, count: before.count + 1 }));
    setShareBox(box);
  };
  // The sharer's token and its leader key, made before the press: the share sheet needs the press's own activation,
  // which an await before it would spend. A new pair after each ride shared.
  // With the ride's secret (lib/rideSeal.ts), which its link carries: the ride is sealed end to end.
  const leadPrep = useRef<Lead | null>(null);
  const prepareLead = useCallback(() => {
    const token = newToken();
    const secret = newRideSecret();
    void leaderKey(token).then((key) => {
      leadPrep.current = { token, key, secret };
    });
  }, []);
  useEffect(prepareLead, [prepareLead]);
  // The lead each shared line went out with: the same line shared again (to another chat) goes with the same key, so
  // the first link's followers keep their leader.
  const leads = useRef(new Map<string, Lead>());
  // The ride link last sent, and the route it was sent for: shared again for that route (the ride started on it, a
  // re-route or a plan made again since), it is that same link (Stephen 2026-10-26: "if you press and share multiple
  // times in the same ride, it's the same link").
  const rideLinkSent = useRef<{ route: RouteResponse; keep: ShareKeep; link: string; lead: Lead | null; id: string | null } | null>(null);
  // The leader a ride link pressed now would go out with, as shareRoute picks it (lib/rideGroup.ts rideLeadFor).
  const rideLeadNow = () => {
    const sharedRoute = rideOwnShare()?.route ?? shown;
    const rideRoute = riding && rideStart ? rideStart.route : sharedRoute;
    const sent = rideLinkSent.current?.route === rideRoute && rideLinkSent.current.keep === shareKeep ? rideLinkSent.current : null;
    const exact = sent ? null : shareExact();
    const line = sent ? sent.id : exact && sharedLine.current?.of === exact.of ? sharedLine.current.id : null;
    return rideLeadFor(sent, line, leads.current, leadPrep.current);
  };
  // A ride ended: its link is not the next ride's.
  const rodeBefore = useRef(false);
  useEffect(() => {
    if (rodeBefore.current && !riding) {
      rideLinkSent.current = null;
      // Nor its lead: the next ride on the same line is a new ride, under a new token and secret, so the earlier
      // link's holders do not see it (2026-10-29). Roam's leads end with Roam.
      for (const id of [...leads.current.keys()]) if (!id.startsWith("roam|")) leads.current.delete(id);
      // Nor the line as led: the sharer's ride link ends with the ride (lib/rideGroup.ts sharedAfterRide).
      const after = sharedAfterRide(sharedOpenNow.current);
      if (after !== sharedOpenNow.current) {
        sharedOpenNow.current = after;
        setSharedOpen(after);
      }
      // A Group or Mass Ride secret this page made is made again: last ride's link reads nothing on the next. One from a link
      // opened here is the link's, the ride its sender leads.
      editedFrom.current = null;
      if (groupSecretOwn.current) setGroupSecret((ridden) => ownSecrets.current!.renew(ridden));
      // The ride's dot answers too, for a ride page already gone with the ride (Plan): the next ride asks again.
      forgetAnsweredHere();
    }
    rodeBefore.current = riding && !sim;
  }, [riding]); // eslint-disable-line react-hooks/exhaustive-deps -- a simulated ride ends as it is taken away
  // Share ride: the same link marked as a ride (lib/sharedRoutes.ts RIDE_PARAM), opened fixed with location sharing,
  // and led by the sharer (LEAD_PARAM). Answers whether it was shared as a ride the sharer leads (Broadcast starts it),
  // and what was said.
  // `nav`: the sheet to open; Broadcast passes broadcastNav, which copies the link where there is no sheet.
  // `secret`: as for sharedLinkNow.
  // Answers `box` too: the link to show for copying, where routeNav could neither share nor copy it ("" otherwise).
  // `quiet`: what it says goes to the caller only, not to Save & load's line (Plan's Save and Share, on Save's own line).
  const shareRoute = async (ride = false, nav: ShareNavigator | undefined = shareNav, secret = groupSecret, quiet = false): Promise<{ led: boolean; said: string; box: string }> => {
    const ownRide = rideOwnShare();
    const sharedRoute = ownRide?.route ?? shown;
    if (!sharedRoute || sharing.current) return { led: false, said: "", box: "" };
    const press = ++sharePresses.current;
    // A ride only with its exact line, kept with the route shown for it: while the route is still being planned the
    // link would plan again, a route, so it is said rather than shared.
    if (ride && !shareExact()?.save.answer) {
      setShareSaid((before) => ({ text: SHARE_RIDE_WAIT, count: before.count + 1 }));
      return { led: false, said: SHARE_RIDE_WAIT, box: "" };
    }
    sharing.current = true;
    let led = false;
    // Shared as a ride without the leader's key (not ready, or no SHA-256 here): Broadcast says so and starts nothing.
    let unled = false;
    if (!quiet) setShareSaid((before) => ({ text: "", count: before.count }));
    if (!quiet) setShareBox("");
    // Share route and Share ride's own sheet (routeNav): a copy is said, and a link neither shared nor copied is shown.
    const ownSheet = nav === routeNav;
    let box = "";
    const distanceM = ownRide ? ownRide.route.distance_m : !stale && routedPoints === points && shown ? shown.distance_m : null;
    // The ride's own route while riding (the plan's may have been made again since), else the one shown.
    const rideRoute = riding && rideStart ? rideStart.route : sharedRoute;
    const again = ride && rideLinkSent.current?.route === rideRoute && rideLinkSent.current.keep === shareKeep ? rideLinkSent.current : null;
    const now = again ? null : sharedLinkNow(secret);
    const kept = again ? Promise.resolve(true) : now!.kept;
    const exact = again ? null : now!.exact;
    if (now?.tooLong) {
      sharing.current = false;
      if (!quiet) setShareSaid((before) => ({ text: SHARED_TOO_LONG, count: before.count + 1 }));
      return { led: false, said: SHARED_TOO_LONG, box: "" };
    }
    const sharedId = again ? again.id : (sharedLine.current?.id ?? null);
    const lead = ride && kept ? rideLeadFor(again, sharedId, leads.current, leadPrep.current) : null;
    // A ride link carries its own leader's secret, never the plan's (a Group Ride's): one without a leader carries none.
    const link = again ? again.link : ride && kept ? (lead ? withSecret(asRideLink(now!.link, lead.key), lead.secret) : withoutSecret(asRideLink(now!.link))) : now!.link;
    const file = exact?.file ? gpxShareFile(exact.file.text, exact.file.fileName) : null;
    const rideName = presetSaid(ownRide ? rideIdOf(ownRide.preset, ownRide.route.dials) : rideInUse);
    // A ride's link goes alone (2026-10-31, phone Chrome: "could not open the share sheet"): Chrome on Android shares
    // only some file types and may refuse the sheet over a GPX file; those who open it are offered the GPX there.
    const content = ride ? shareContent(link, distanceM, rideName) : withGpxFile(nav, shareContent(link, distanceM, rideName), file);
    const outcome = shareLink(nav, content);
    let said: string;
    try {
      const done = await outcome;
      said = shareSaidFor(done);
      const copied = ownSheet && done === "shared" && (!canShare || routeCopied.current);
      if (copied) said = COPY_LINK_DONE;
      if (ownSheet && done === "failed") {
        said = COPY_LINK_FAILED;
        box = link;
      }
      // The plan's link, with its Group or Mass Ride secret, went out (a ride link carries the leader's instead).
      if (!ride && done === "shared") planLinkSent(secret);
      // A ride link, with its leader's: when it first went out, asked about once it is 12 hours old.
      if (ride && lead && done === "shared") markRideSent(lead.secret, Date.now());
      // The line not kept: the link plans again when opened. Said unless the sheet failed (that line says more),
      // and the next press tries again with a new id.
      if (kept && !(await kept)) {
        if (sharedLine.current?.kept === kept) sharedLine.current = null;
        if (done !== "failed" && done !== "cancelled") said = copied ? `${COPY_LINK_DONE} ${SHARED_INPUTS_ONLY}` : SHARED_INPUTS_ONLY;
        // The link went out with the prepared lead's key and secret, kept or not: the next ride shared gets new ones.
        if (ride && done === "shared" && lead && lead === leadPrep.current) prepareLead();
      } else if (ride && kept && done === "shared") {
        // The one who shared a ride has the same location sharing, but leads it: re-routed off it as any ride is (the
        // owner, 2026-10-18: "Maybe make the sharer able to reroute").
        // The sharer leads it (Stephen 2026-10-22): shown as Lead line under the token the link's key names.
        if (lead && sharedId) {
          const on = await rideOf(lead.secret);
          if (on) leadConsent(on.id, lead.token);
          if (!leads.current.has(sharedId)) {
            leads.current.set(sharedId, lead);
            prepareLead();
          }
          led = true;
        } else unled = true;
        if (led) rideLinkSent.current = { route: rideRoute, keep: shareKeep, link, lead, id: sharedId };
        // Broadcast from the ride screen: kept with the ride left going, so a reload mid-ride resumes it led.
        if (led && riding && rideStart?.kept) {
          keepLeftRideLeads(link);
          setRideStart((before) => (before ? { ...before, leads: link } : before));
        }
        const open = { answer: rideRoute, ride: true, own: true, id: sharedId ?? undefined, lead: lead && sharedId ? lead.key : null, secret: lead && sharedId ? lead.secret : null };
        sharedOpenNow.current = open;
        setSharedOpen(open);
      }
    } finally {
      sharing.current = false;
    }
    if (said && !quiet)
      window.setTimeout(() => {
        if (press === sharePresses.current) setShareSaid((before) => ({ text: said, count: before.count + 1 }));
        if (press === sharePresses.current) setShareBox(box);
      }, 150);
    return { led, said: unled ? BROADCAST_NO_LEAD : said, box };
  };

  // Start ride (plan Q1, Q3): the ride starts at once, with the cues as Settings > Ride mode has them. The
  // voice is unlocked inside this press (iOS speaks only after a gesture).
  // unlocked: Start's own press has already unlocked the voice (startRideChecked), before its closure check.
  // `rest`: Ride the rest's own route (rideRest, below), ridden in place of the plan's.
  // The transit trip ridden, kept checked (lib/tripCheck.ts): its route, ride type, destination and arrival as last said.
  const tripCheck = useRef<{ route: RouteResponse; preset: PresetId; to: LonLat; trip: CheckedTrip } | null>(null);
  // The stops left after the trip ridden now (lib/tripStops.ts): planned on from the stop by "Start the next leg".
  const tripStopsLeft = useRef<StopsLeft | null>(null);
  // A transit trip is kept checked till its first boarding (lib/tripCheck.ts, Stephen 2026-11-02): at Start, and at Resume.
  const checkTripOf = (route: RouteResponse, ends: readonly LonLat[]) => {
    const checked = route.transit && tripChecked(route.transit.mode) && ends.length > 1 ? checkedTripOf(route.transit) : null;
    return checked && route.transit ? { route, preset: route.transit.mode, to: ends[ends.length - 1], trip: checked } : null;
  };
  // A simulated trip's as it starts (its window has no beginRide of its own), and gone with it.
  const simTrip = useRef<SimRide | null>(null);
  if (simTrip.current !== sim) {
    simTrip.current = sim;
    tripStopsLeft.current = sim?.ride.stopsLeft ?? null;
    tripCheck.current = sim ? checkTripOf(sim.ride.route, sim.ride.points) : null;
  }
  // What a ride's next leg is planned with: a simulated ride's window has no plan of its own.
  const tripDials = sim?.ride.dials ?? planDials;
  // A Start or Resume pressed before Ride mode's code is in (src/app/later.tsx): one wait at a time, a second press
  // ignored; once in, the press carries on through this render's own function (the plan or question as they are now,
  // so a question since dropped stays dropped); where the code cannot come, the rider stays and is told. While it
  // waits, the pressed Start or Resume shows busy and "Opening Ride…" is said (lib/rideCodeWait.ts).
  const [rideOpening, setRideOpening] = useState<"start" | "resume" | null>(null);
  // Whether the route shown is the one before a change still being planned (oldRoute, below): no ride starts on it, not
  // even from a press whose closure check or code was still under way when the change came.
  const oldRouteNow = useRef(false);
  const rideLatest = useRef<{ begin: typeof beginRide; resume: typeof resumeLeft } | null>(null);
  const afterRideCode = useMemo(() => rideCodeWaiter<"start" | "resume">(() => RideMode.load(), { waiting: setRideOpening, announce, failed: RIDE_NEEDS_SIGNAL }), [announce]);
  // The docks the rider found not working on this ride (newPickup), by id.
  const brokenDocks = useRef<string[]>([]);
  const beginRide = (prefs: RidePrefs, unlocked = false, rest?: { route: RouteResponse; points: LonLat[]; roam?: boolean; station?: FromStation | null; stop?: number }) => {
    const asked = rest?.route ?? shown;
    // Nor from a press on a route since replaced: its closure check can outlast the new route's planning.
    if (!asked || (!rest && (oldRouteNow.current || points !== pointsRef.current || preset !== rideRef.current.preset))) {
      // A followed ride's own start, Ride's code in while its route was still settling: it starts once the route has.
      if (Date.now() < autoStartBy.current) autoRode.current = false;
      return;
    }
    // A trip with stops (lib/tripStops.ts, Stephen 2026-11-03): its first trip is ridden, to the first stop; the stops
    // left are kept for "Start the next leg" there. A trip check's change or Ride the rest keeps them; a new ride drops them.
    const askedPoints = rest?.points ?? routedPoints;
    const left = asked.transit || asked.bikeshare ? stopsLeftOf(asked, askedPoints, (asked.transit?.mode ?? asked.preset) as PresetId) : null;
    if (left) tripStopsLeft.current = left;
    else if (!rest || rest.roam) tripStopsLeft.current = null;
    if (left && rest?.stop) left.stop = rest.stop;
    if (!rest || rest.roam) brokenDocks.current = [];
    const route = left ? firstTripOf(asked) : asked;
    const ridePoints = left ? askedPoints.slice(0, 2) : askedPoints;
    // Ride mode's code not in yet (a Start soon after the first open): the press unlocks the voice silently, as before
    // the closure check, and carries on once the code is in, "Ride started." said then; where it cannot come, the rider
    // stays in Plan and is told.
    if (!RideMode.loaded()) {
      if (!unlocked) primeRideVoice(prefs);
      afterRideCode("start", () => rideLatest.current?.begin(prefs, unlocked, rest));
      return;
    }
    if (!unlocked) startRideGesture(prefs, walksLine(route), route.preset === "run");
    // Anonymous daily totals (lib/usage.ts): a new ride counts once; Ride the rest is the same ride.
    if (!rest) countUse(window.location.origin, route.preset === "run" ? "run" : walksLine(route) ? "walk" : "ride");
    const leg = rideLegOf(route, ridePoints, rest ? false : routedLoop);
    // A More direct or Calmer chosen rides at its own traffic setting, so a re-route keeps to it; the plan's dials and
    // the saved default stay the rider's (lib/neighbours.ts rideDials).
    // A route everyone shares stays fixed (the owner, 2026-10-18: "For sharing mass rides and group rides, rerouting
    // defeats the purpose"; "ride is the fixed one ... route is so people can review or do it themselves
    // separately"): a link shared as a ride, opened unchanged; a Mass Ride or Group Ride, unless shared as a route.
    // Its sharer is not held to it ("Maybe make the sharer able to reroute").
    const opened = sharedOpenNow.current?.answer === asked ? sharedOpenNow.current : null;
    // A fixed saved route (the owner, 2026-11-10) is ridden as a shared ride is (fixedRide's own trip rules kept).
    const onFixed = !rest && keepsLine(route, fixedLine.current);
    const fixed = fixedRide(leg, opened ?? (onFixed ? { ride: true } : null), !!rest);
    setResumeStats(null);
    // A ride is now: Plan's start time (lib/startTime.ts) never goes with it into its re-plans.
    const rideDialsNow = rideDials({ ...tripDials, closuresNow: true, startAt: undefined }, rest ? null : route);
    // Kept on this device so a page closed mid-ride can resume it (lib/rideResume.ts): a Bikeshare or transit trip
    // whole, its leg worked out again at Resume (Stephen 2026-11-04: on the train, switching apps "terminated the route
    // without offering a resume"), and Ride the rest; a detour from Roam is not.
    const kept = !rest?.roam;
    // Following someone's broadcast: its link, for Share live to pass on, a resumed ride too.
    const follows = !!opened && !opened.own && !!opened.lead;
    const passOn = follows && !followedNoKey() ? followedLink() : null;
    // Leading a broadcast already (Broadcast beside Start): its link, so a resumed ride leads it again.
    const ledLink = opened?.own && opened.lead && rideLinkSent.current?.route === asked ? rideLinkSent.current.link : null;
    tripCheck.current = checkTripOf(route, ridePoints);
    // A trip is kept whole, as rideLegOf was given it (its loop too: a walk_in loop or run), its leg worked out again
    // at Resume; Undo keeps it again from here.
    const station = rest?.station ?? null;
    const whole = leg.trip ? { points: ridePoints, loop: rest ? false : routedLoop, preset: route.preset, wholeTrip: true } : { points: leg.points, loop: leg.loop, preset: leg.preset };
    const note = rideNote.current;
    rideNote.current = "";
    // A new leg of a ride under way (Ride the rest, a quicker trip, the next leg): its Ride mode takes this one's watch.
    if (ridingNow.current) rideEnv.geolocation?.keepForNext?.();
    setRideStart((before) => ({ route, ...leg, dials: rideDialsNow, fixed, roam: rest?.roam === true, station, whole: leg.trip ? whole : null, knownClosures: follows ? null : closureLetGo.current === lineKey(asked.geometry.coordinates) ? closuresShown.current : [], startFirst: !rest, kept, passOn, follows, leads: ledLink, note, n: (before?.n ?? 0) + 1 }));
    if (kept) {
      // The destination's name kept too, so a Resume after a reload can name the ride (the UI review, 2026-10-28).
      const destination = leg.loop ? null : (namer.name(ridePoints[ridePoints.length - 1] ?? leg.points[leg.points.length - 1])?.name ?? null);
      keepLeftRide({ route, ...whole, dials: rideDialsNow, fixed, destination, passOn, follows, leads: ledLink, stopsLeft: tripStopsLeft.current }, VIA_MARKS, Date.now());
      if (station && !station.getOff) keepLeftRideStation(station);
    }
    else forgetLeftRide();
    // The installed app keeps the ride's route as the last ride (OWNER-DECISIONS 465a); End ride gives it
    // the map the ride kept. A browser tab keeps nothing unless the rider presses Keep for offline.
    // A Keep for offline still fetching stops: the ride keeps its own corridor, and two walks would share the page's queue.
    if (!sim) keepAbort.current?.abort();
    // Not a route planned on the phone (lib/offlinePlan.ts): it would stand in for the server's when this plan is next opened.
    if (!rest && shown && !shown.offline && installedApp() && routedKey.current) {
      void keepLastRide({ plan: routedKey.current, title: keptTitle(), distanceM: shown.distance_m, answer: shown })
        .then(() => setKeptVersion((v) => v + 1))
        .catch(() => undefined);
    }
    setFollow(true);
    setRideView(null);
    if (autoStartBy.current) autoStartBy.current = 1;
    setRiding(true);
  };
  // Keep for offline (P3): the plan, its answer and the map along it; the press asks the browser to
  // keep the site's storage (navigator.storage.persist), and what it did is said politely.
  const keptTitle = () => {
    const first = routedPoints[0];
    const last = routedPoints[routedPoints.length - 1];
    return routeTitle(fileNamed(first), fileNamed(last), routedLoop);
  };
  const keepForOffline = async (): Promise<{ said: string; kept: boolean }> => {
    const plan = routedKey.current;
    // A route planned on the phone is never kept: it would stand in for the server's route for this plan.
    if (!shown || shown.offline || keeping || !plan) return { said: "", kept: false };
    setKeeping(true);
    // The app itself is kept too, not waiting for the map (the service worker's install).
    mapDrawn();
    const controller = new AbortController();
    keepAbort.current = controller;
    setKeepSpoken((s) => ({ text: KEEPING_SAID(), count: s.count + 1 }));
    void askPersist();
    const title = keptTitle();
    const { outcome, removed } = await keepRoute({ plan, title, distanceM: shown.distance_m, answer: shown, line: shown.geometry.coordinates }, controller.signal).catch(() => ({ outcome: "failed" as const, removed: false }));
    if (keepAbort.current === controller) keepAbort.current = null;
    setKeeping(false);
    if (!removed) keepRideMaps(shown.geometry.coordinates as LonLat[]);
    setKeptVersion((v) => v + 1);
    // Stopped by Remove of this route in Settings: Remove has said what happened; the keep says nothing.
    if (removed) {
      setKeepSpoken({ text: "", count: 0 });
      return { said: "", kept: false };
    }
    const said = keepSaid(outcome, title);
    setKeepSpoken((s) => ({ text: said, count: s.count + 1 }));
    return { said, kept: outcome === "kept" || outcome === "partial" || outcome === "no-map" };
  };
  // Settings' Open: the kept plan, into the planner (with no signal, the scheduler answers from the kept route).
  const openKept = (kept: KeptRoute) => {
    showPlanner(true);
    // The kept plan carries its own Mass Ride ride size (keptPlanKey): the route was chosen for it.
    const hash = kept.plan;
    if (window.location.hash !== hash) {
      forgetOpenRoute();
      ownHashOpen.current = true;
      window.location.hash = hash;
    }
    announce(t("Opening {name}.", { name: kept.title }));
  };
  const startRide = (unlocked = false) => {
    const opener = document.activeElement;
    // Back to Plan's Start on the map bar, also from the card's, which shows only while the bar is away.
    rideOpener.current = opener instanceof HTMLElement && opener.closest(".start-ride, .description-actions") && !opener.classList.contains("bar-away") ? opener : startRideRef.current;
    // Straight to the ride, from Go (the owner, 2026-10-11 20:23 UTC: "just ... find a destination and go") and from
    // Plan (2026-10-24: "When you start the ride in plan it should just start"): no first-ride question; the cues are
    // Settings > Ride mode's (the defaults until changed there).
    beginRide(ridePrefs, unlocked);
  };
  // ---- v0.7.0: saved routes, the verbatim GPX and the closure check ----
  const origin = window.location.origin;
  // Signed in, a change to the settings is saved once it settles (one save for a slider dragged).
  useEffect(() => {
    if (!me.signed_in || !settingsSynced) return;
    const timer = window.setTimeout(() => {
      const doc = deviceSettings({ preset, dials }, undefined, weightStore.current?.setting());
      if (sameSettings(doc, lastSettings.current)) return;
      lastSettings.current = doc;
      // Saved with its units: a Units choice still pending (saveUnitsUnsynced) is in the account now.
      void saveSettings(window.location.origin, doc).then((saved) => {
        if (!saved) return;
        setUnitsPending(false);
        layersKept(doc);
      });
    }, SAVE_SETTLE_MS);
    return () => window.clearTimeout(timer);
  }, [me.signed_in, settingsSynced, preset, dials, waterPrefs, climbsOn, climbsFrom, showTopoLines, favoriteRides, ownRides, views.saved, views.rides, weight, ridingSpeeds]);
  const answerHome = (move: boolean) => {
    const offer = homeAsk;
    if (!offer) return;
    answerHomeOffer(offer.device);
    setHomeAsk(null);
    if (move) saveMyGoNow({ ...myGoRef.current, home: offer.device }, false);
    announce(move ? HOME_MOVED : HOME_KEPT);
  };
  // An opened file not edited since: its points and ride type as the import left them (a fitting round moves
  // the base with it, refineImported).
  const importBase = useRef<{ imported: ImportedPlan; points: LonLat[]; preset: PresetId; unfollowed?: boolean; exact?: boolean } | null>(null);
  if (!imported) importBase.current = null;
  else if (importBase.current?.imported !== imported) importBase.current = { imported, points, preset, exact: imported.exact === true };
  const importEdited = !imported || importBase.current?.points !== points || importBase.current?.preset !== preset;
  // A loaded route as it was before the ice card's Full or Reduced planned it again (adjustForIce): its line standing in,
  // fixed line and the file's follow, brought back by the card's Off (iceOff). Kept while the plan is the same: its
  // points, or the same file not edited (a fitting round moves its points), and the same ride type (lib/iceUndo.ts).
  const iceUndo = useRef<IceUndo<LonLat[], ImportedPlan, StandIn<RouteResponse>, RouteResponse["geometry"]["coordinates"]> | null>(null);
  if (iceUndo.current && !iceUndoHolds(iceUndo.current, { points, preset, imported, importEdited })) iceUndo.current = null;
  // "Follow the file exactly" (Stephen 2026-10-17, "give a manual mode option"): the file planned again, followed as
  // ridden. Off for each file opened; offered while it is not edited (its line is what is followed).
  const setFollowExact = (on: boolean) => {
    if (!importBase.current) return;
    importBase.current = { ...importBase.current, exact: on, unfollowed: false };
    // A saved or shared file's line stands for its own mode only: the other is planned.
    savedShown.current = null;
    setRouteAsk((n) => n + 1);
    fixedStand.current = null;
    iceUndo.current = null;
  };
  const fileName = () => imported?.name || keptTitle();
  // The route on screen for an opened file, once it answers the file's plan as it stands; null while one is planned.
  // A file followed in one mode while the other is planned (the switch just pressed) is not yet the route shown. Nor a
  // line the ice card planned (iceUndo): saved or shared, the file is kept as the file.
  const fileShown = () =>
    !iceUndo.current &&
    shown && !stale && routedPoints === points && (!shown.follows_file || (shown.follows_exactly === true) === (importBase.current?.exact === true && mode === "plan"))
      ? shown
      : null;
  // A saved route's line about today's map (more than 5% apart in distance), with Update route.
  // A fixed route's (the owner, 2026-11-10: "Update route can be offered when a closure occurs on a road"): closures on
  // its line now, with Update route; never the distance line, its line being the route.
  const [savedNote, setSavedNote] = useState<{ key: string; savedM: number; todayM: number } | { key: string; closed: true; on?: RouteResponse } | { key: string; said: string } | null>(null);
  const [myRoutesVersion, setMyRoutesVersion] = useState(0);
  // The saved route on screen (opened from My routes, or saved last): in Plan, saved again under its own name it
  // is a new version of that route (lib/savedRoutes.ts versionOf). A new file, a link, a kept or shared route or Clear forget it.
  const openSavedRoute = useRef<OpenSaved | null>(null);
  // A fixed saved route's line (the owner, 2026-11-10), while it is the route shown: a ride on it is never re-routed
  // (lib/rideTrip.ts fixedRide), off it the way back. Matched by the line's own array, which no re-plan reuses.
  const fixedLine = useRef<RouteResponse["geometry"]["coordinates"] | null>(null);
  // That of a trip over 124 mi: Save offers it fixed, since it cannot be planned again in one go.
  const longLine = useRef<RouteResponse["geometry"]["coordinates"] | null>(null);
  // The assistant's draft on screen, if one was opened (lib/drafts.ts).
  const draftOpen = useRef<OpenDraft | null>(null);
  // Counts the routes and files opened, so a file read late does not open over the plan opened after it.
  const opens = useRef(0);
  /** Another plan opened in its place: the next save is a new saved route. */
  const forgetOpenRoute = () => {
    opens.current += 1;
    setTripSpeed(null);
    openSavedRoute.current = null;
    draftOpen.current = null;
    fixedLine.current = null;
  };
  // A full account's question (FullAccountDialog): the save waiting on it, sent again with make_room on Delete.
  const [roomAsk, setRoomAsk] = useState<{ propose: RoomProposal; body: SaveBody; name: string; onSaved?: () => void } | null>(null);
  // After a save (here, or after a full account's Delete): the route on screen is that saved route in Plan, and saved
  // fixed, a ride on the line shown stays on it; saved by its via points, it is re-routed as before.
  const savedNow = (route: SavedSummary, tags?: string[], fixed?: boolean) => {
    const isFixed = route.fixed ?? fixed;
    if (mode === "plan") openSavedRoute.current = { id: route.id, name: route.name, tags: route.tags ?? tags, fixed: isFixed };
    if (isFixed !== undefined) fixedLine.current = isFixed ? (shown?.geometry.coordinates ?? null) : null;
    if (shown) keepRideMaps(shown.geometry.coordinates as LonLat[]);
  };
  const saveCurrent = async (name: string, tags?: string[], fixed?: boolean, onSaved?: () => void): Promise<string> => {
    const verbatim = imported?.verbatim;
    const body =
      verbatim && !importEdited
        ? gpxSave(name, verbatim.text ?? trackGpx(name, verbatim.track), verbatim.track, points, preset, dials, fileShown())
        : shown
          ? planSave(name, shown, routedPoints, preset, dials)
          : null;
    if (!body) return SAVE_FAILED();
    // With no route kept to say how the file is followed, its link does, as for a file added in Load route.
    if (body.source === "gpx" && !body.answer) body.inputs.hash = withFollow(body.inputs.hash, (iceUndo.current ?? importBase.current)?.exact === true);
    // A planned route only as the plan stands (PL-04): else what to do first is the line said.
    let why = "";
    if (!(verbatim && !importEdited) && !writeOut(onScreen(), (line) => (why = line))) return why;
    const of = versionOf(openSavedRoute.current, name, mode === "plan");
    // The assistant's draft on screen, as drafted (lib/drafts.ts): saved, it is no longer listed as a draft.
    const draft = draftOpen.current && Math.abs(body.distance_m - draftOpen.current.distanceM) < 1 ? draftOpen.current : null;
    const sent = { ...body, ...(tags ? { tags } : {}), ...(fixed !== undefined ? { fixed } : {}), ...(draft ? { from_draft: draft.id } : {}) };
    const outcome = await saveAsVersion(origin, sent, of);
    if (!outcome.ok && outcome.propose) {
      setRoomAsk({ propose: outcome.propose, body: sent, name, onSaved });
      return onSaved ? `${FULL_HEADING()}.` : FULL_HEADING();
    }
    if (!outcome.ok) return outcome.message || SAVE_FAILED();
    if (draft && draftOpen.current === draft) draftOpen.current = null;
    setMyRoutesVersion((v) => v + 1);
    savedNow(outcome.route, tags, fixed);
    onSaved?.();
    // No `versioned`: a plain save (or the route was gone, and this one is new).
    if (outcome.versioned === undefined) return savedLine(name, outcome.route);
    return outcome.versioned === false ? UNCHANGED_SAID(outcome.route.name, body.source) : VERSION_SAID(outcome.route.name);
  };
  const saveProps = me.signed_in
    ? {
        defaultName: () =>
          (mode === "plan" ? openSavedRoute.current?.name : undefined) ??
          defaultRouteName(fileNamed(routedPoints[0]), routedPoints.length > 1 ? fileNamed(routedPoints[routedPoints.length - 1]) : null),
        onSave: saveCurrent,
        // Plan's Save asks for tags and Fixed route too (the owner, 2026-11-07 and 2026-11-10: unticked, our default,
        // but on a fixed route); Go's Save stays a name alone (the owner, 2026-11-10: "Go shouldn't include it. Those
        // are intended for transportation and the like").
        ...(mode === "plan" ? { defaultTags: () => openSavedRoute.current?.tags ?? [], defaultFixed: () => openSavedRoute.current?.fixed ?? false } : {}),
        // A very long trip just opened: ticked, as its line cannot be planned again in one go.
        ...(mode === "plan" && longLine.current ? { defaultFixed: () => openSavedRoute.current?.fixed ?? longLine.current === shown?.geometry.coordinates } : {}),
      }
    : null;

  // The closure check (v0.7.0, "closure warning first", and its correction): a route opened, Start ride, and a
  // download are checked against the closures in force now; any hit asks in the major dialog.
  const [closureAsk, setClosureAsk] = useState<ClosureAsk | null>(null);
  const closurePending = useRef<{ line: number[][]; index: number[]; closures: Closure[]; gpx: boolean; nowOnly: boolean; proceed: () => void; afterGpx?: (track: number[][]) => void } | null>(null);
  // A line the rider chose to ride anyway is not asked about again (on Start ride, say).
  const closureLetGo = useRef<string | null>(null);
  // The closures the last question showed, which a ride on that line does not ask about again (RideMode knownClosures).
  const closuresShown = useRef<string[]>([]);
  const lineKey = (line: readonly (readonly number[])[]) => `${line.length}:${line[0]?.join(",")}:${line[line.length - 1]?.join(",")}`;
  // A press's check under way (Start ride, a download, a save): another press waits for it, ignored (v0.7.0 end
  // review). The check gives up after CHECK_TIMEOUT_MS and the press goes ahead unchecked.
  const closureChecking = useRef(false);
  // `onFoot`: the line checked is a run or walk's, whose planner does not route round closures (Run release review
  // S4), so the ask has no Reroute; an opened file's own track is never one (its closed stretches get ways round).
  const checkThen = async (why: CheckFor, line: readonly (readonly number[])[], gpx: boolean, proceed: () => void, afterGpx?: (track: number[][]) => void, onAsk?: () => void, onFoot = false) => {
    if (line.length < 2 || closureLetGo.current === lineKey(line)) {
      proceed();
      return;
    }
    const pressed = why !== "open";
    if (pressed && closureChecking.current) return;
    if (pressed) closureChecking.current = true;
    // At the plan's ride time (its When or Leave at; Start ride is now), with the closures it routes through anyway (v0.7.0).
    // Go, and Start ride from either view, check only the closures known to be on (v0.9.1, lib/dials.ts closuresNow).
    const nowOnly = !!planDials.closuresNow || why === "ride";
    const cleared = notesCleared.current;
    const found = await checkClosures(origin, line, fetch, { when: planDials.when, startAt: why === "ride" ? undefined : planDials.startAt, bypass: planDials.closureBypass, nowOnly }).finally(() => {
      if (pressed) closureChecking.current = false;
    });
    if (!found || found.closures.length === 0) {
      proceed();
      return;
    }
    // Its route was left meanwhile (X or Clear), and no Undo has brought it back.
    const left = notesCleared.current;
    if (!pressed && left !== cleared && left?.points !== pointsRef.current) return;
    onAsk?.();
    closurePending.current = { line: line.map((v) => [...v]), index: found.index, closures: found.closures, gpx, nowOnly, proceed, afterGpx };
    setClosureAsk({ why, closures: found.closures, unchecked: found.unchecked, notices: found.notices, onFoot });
  };
  const closureAnyway = () => {
    const pending = closurePending.current;
    closurePending.current = null;
    setClosureAsk(null);
    if (!pending) return;
    closureLetGo.current = lineKey(pending.line);
    closuresShown.current = pending.closures.map((c) => c.id);
    pending.proceed();
  };
  const closureCancel = () => {
    closurePending.current = null;
    rideNote.current = "";
    setClosureAsk(null);
  };
  // Reroute around them: an opened file keeps every point but the closed stretches, each replaced by a way round
  // planned between the points either side; a planned route is planned again with today's map. A ride is not
  // started by it: the rider presses Start ride again.
  const closureReroute = async () => {
    const pending = closurePending.current;
    closurePending.current = null;
    rideNote.current = "";
    setClosureAsk(null);
    if (!pending) return;
    const file = rideRef.current.imported;
    if (!pending.gpx || !file?.verbatim) {
      savedShown.current = null;
      setSavedNote(null);
      announce(t("Planning again around the closures."));
      retry();
      return;
    }
    const asked = pointsRef.current;
    const stretches = closedStretches(pending.line, pending.closures, pending.index);
    // Shown by the route too, in the saved route's note's place: a busy planner can take a while.
    const show = (said: string) => {
      announce(said);
      setSavedNote({ key: routedKey.current ?? "", said });
    };
    show(t("Finding a way round the closures."));
    // Only onto the plan it was asked for: not one changed, opened or ridden meanwhile (a fitting round's points are
    // the file's own). The file is checked again on its next download or ride.
    const live = () => {
      const now = pointsRef.current;
      return !ridingNow.current && rideRef.current.imported === file && (now === asked || now === importBase.current?.points);
    };
    // One after the other, a busy planner asked once more (v0.48.2): all at once, its small pool refused some.
    const detours: (LonLat[] | null)[] = [];
    let busy = false;
    for (const { before, after } of stretches) {
      const ends: LonLat[] = [
        [pending.line[before][0], pending.line[before][1]],
        [pending.line[after][0], pending.line[after][1]],
      ];
      // The detour's line alone is used: no routes to choose from (review speed-5).
      // The detours go round what the check found: on Start ride, only the closures known to be on.
      // A detour on Start ride is for now, never Plan's start time (lib/startTime.ts).
      const dials = pending.nowOnly ? { ...planDials, closuresNow: true, startAt: undefined } : planDials;
      const result = await askTwice(() => requestRoute(ends, rideRef.current.preset, { dials, routeOnly: true }), live);
      if (!live()) {
        // Its own note alone: a saved route opened meanwhile keeps its Update offer.
        setSavedNote((was) => (was && "said" in was ? null : was));
        return;
      }
      busy ||= !result.ok && unanswered(result.error);
      detours.push(result.ok ? result.route.geometry.coordinates.map(([lon, lat]) => [lon, lat] as LonLat) : null);
    }
    const failed = detours.filter((d) => d === null).length;
    const said = reroutedSaid(stretches.length, failed, busy);
    if (failed === stretches.length) {
      show(said);
      return;
    }
    setSavedNote(null);
    announce(said);
    const track = spliceDetours(pending.line, stretches, detours).map((v) => [...v]) as NonNullable<ImportedPlan["verbatim"]>["track"];
    // The plan's own points inside a closed stretch go; the rest stay where the file put them.
    const inside = (p: LonLat) => {
      let best = 0;
      let bestD = Infinity;
      pending.line.forEach((v, i) => {
        const d = (v[0] - p[0]) ** 2 + (v[1] - p[1]) ** 2;
        if (d < bestD) {
          bestD = d;
          best = i;
        }
      });
      return stretches.some((s, k) => detours[k] !== null && best > s.before && best < s.after);
    };
    const kept = pointsRef.current.filter((p, i, all) => i === 0 || i === all.length - 1 || !inside(p));
    // A snapped line (lib/gpxMatch.ts) was of the line before the detours: it goes with it.
    const { matched: _snapped, ...unsnapped } = file;
    const next: ImportedPlan = { ...unsnapped, verbatim: { text: null, track }, reference: track.map(([lon, lat]) => [lon, lat] as LonLat) };
    commit(kept, { ...rideRef.current, imported: next });
    // Planned at once, as an opened file is: one press, no Update route after it.
    setRouteAsk((n) => n + 1);
    pending.afterGpx?.(track);
  };
  // Check a route's Use this way (CheckRoute.tsx, the owner's pick 2026-11-13): the calmer way goes into the file's
  // full line in place of the stretch, as a closure's detour does (closureReroute), and the plan follows that line. One
  // edit, so Undo takes it out; the download is then the line with it (its text is gone, as after a detour).
  const takeCalmerWay = async (stretch: WorstStretch, way: LonLat[]) => {
    const file = rideRef.current.imported;
    const route = shown;
    if (!file?.verbatim || !route) return;
    // Loaded already with the list (CheckRoute.tsx), so this waits on nothing.
    const { CHECK_NOT_PUT, pointsKept, spliceAt, stretchEnds, usedSaid } = await import("./lib/worstStretches.ts");
    const line = file.verbatim.track;
    const ends = stretchEnds(route, stretch);
    const cut = spliceAt(line, way, ends.share, ends.paddedM, ends.padded);
    if (!cut) {
      announce(CHECK_NOT_PUT);
      return;
    }
    // The calmer way's own ends are kept too (they are not the file's vertices, as a closure's detour ends are).
    const track = spliceDetours(line, [cut], [[[line[cut.before][0], line[cut.before][1]], ...way, [line[cut.after][0], line[cut.after][1]]]]).map((v) => [...v]) as NonNullable<ImportedPlan["verbatim"]>["track"];
    // The plan's own points on the part replaced go; the rest stay where the file put them.
    const kept = pointsKept(pointsRef.current, route, stretch);
    // A snapped line (lib/gpxMatch.ts) was of the line before: it goes with it.
    const { matched: _snapped, ...unsnapped } = file;
    const next: ImportedPlan = { ...unsnapped, verbatim: { text: null, track }, reference: track.map(([lon, lat]) => [lon, lat] as LonLat) };
    commit(kept, { ...rideRef.current, imported: next });
    // Planned at once, as an opened file is (openImported): one press, no Update route after it.
    setRouteAsk((n) => n + 1);
    announce(usedSaid(stretch.street));
    // The button goes with the list while the route is planned again: the focus waits on the Route heading.
    routeHeadingRef.current?.focus();
  };
  // The chart's picked stretch taken round (ChartStretch.tsx): on a file the plan follows, as Use this way above; on
  // any other plan, via points on the way round in place of the points inside it (lib/chartStretch.ts viasAround).
  const avoidStretch = async (stretch: WorstStretch, way: LonLat[]) => {
    if (rideRef.current.imported?.verbatim && shown?.follows_file) return takeCalmerWay(stretch, way);
    const route = shown;
    const routed = routedPoints;
    if (!route) return;
    const { STRETCH_REPLAN, STRETCH_STOP, takenSaid, viasAround } = await import("./lib/chartStretch.ts");
    if (stale || !dropStillValid(routed, pointsRef.current)) {
      announce(STRETCH_REPLAN);
      setNotice(STRETCH_REPLAN);
      return;
    }
    const next = viasAround(routed, route, stretch, way, loopVias, (p) => VIA_MARKS.via(p), (p) => VIA_MARKS.isVia(p));
    if (next === null || next === "stop") {
      const said = next === "stop" ? STRETCH_STOP : t("A route can have at most {count} points.", { count: MAX_POINTS });
      announce(said);
      setNotice(said);
      return;
    }
    setNotice(null);
    commit(next);
    // Planned at once, as Check a route's Use this way is: one press, no Update route after it.
    setRouteAsk((n) => n + 1);
    announce(takenSaid(stretch.street));
    routeHeadingRef.current?.focus();
  };
  // A click on Plan's chart (Enter from the keyboard): the map centred on that spot, clear of the panels and the dock.
  const centreOn = (point: LonLat) =>
    mapRef.current?.easeTo({ center: point, ...centredIn(framePadding()), duration: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 400 });
  // Download GPX: an opened file not edited since downloads as it came; otherwise the route on screen.
  // `said` (the GPX sheet's) gets the line saying what was saved, once it is, for the sheet's status region.
  const downloadRoute = (said?: (line: string) => void) => {
    // In the phone app, where a download does nothing, the file is handed to Android's "Open with" list instead
    // (lib/sendToGarmin.ts handGpx); the line then says so.
    const save = (text: string, name: string, line: string) => {
      const bridge = nativeBridge();
      if (!bridge) {
        downloadText(text, name);
        said?.(line);
      } else void handGpx(text, name, bridge).then((handed) => said?.(handed ?? line));
    };
    const verbatim = imported?.verbatim;
    const file = verbatim ? verbatimDownload(verbatim, importEdited, imported?.name) : null;
    if (file && verbatim) {
      const name = fileName();
      void checkUnlessFollowing(
        "download",
        verbatim.track,
        true,
        () => save(file.text, file.fileName, GPX_SAID_OPENED),
        (track) => save(trackGpx(name, track as NonNullable<ImportedPlan["verbatim"]>["track"]), verbatimFileName(name), GPX_SAID_TRACK),
      );
      return;
    }
    if (!shown) return;
    if (!writeOut(onScreen(), said ?? announce)) return;
    const route = shown;
    const at = routedPoints;
    void checkUnlessFollowing("download", route.geometry.coordinates, false, () => {
      const made = routeGpxFile(route, at, routedLoop, federalRoute);
      save(made.text, made.fileName, GPX_SAID_ROUTE);
    }, undefined, undefined, walksLine(route));
  };
  // Download a FIT or TCX course or a PDF cue sheet (Plan's GPX sheet): the route on screen, checked as Download GPX
  // is; `said` gets the line saying what was made, for the sheet's status region.
  const downloadCourseRoute = (format: FileFormat, profile: DeviceProfileId, said: Said) => {
    if (!shown) return;
    if (!writeOut(onScreen(), said)) return;
    const route = shown;
    const at = routedPoints;
    void checkThen("download", route.geometry.coordinates, false, () => void Promise.resolve(downloadCourse(route, at, format, profile)).then(said), undefined, undefined, walksLine(route));
  };
  // Send to Garmin (Go and Plan's GPX sheet): the route on screen as a FIT course for Garmin Connect, checked as
  // Download GPX is.
  const sendToGarminRoute = (said: Said) => {
    if (!shown) return;
    if (!writeOut(onScreen(), said)) return;
    const route = shown;
    const at = routedPoints;
    void checkUnlessFollowing("download", route.geometry.coordinates, false, () => void sendCourseToGarmin(route, at, openSavedRoute.current).then(said), undefined, undefined, walksLine(route));
  };
  // Send to Wahoo (the GPX sheet, once Wahoo is connected): the route on screen as a FIT course for the Wahoo app.
  const sendToWahooRoute = (said: Said) => {
    if (!shown) return;
    if (!writeOut(onScreen(), said)) return;
    const route = shown;
    const at = routedPoints;
    void checkUnlessFollowing("download", route.geometry.coordinates, false, () => void sendCourseToWahoo(route, at, openSavedRoute.current).then(said), undefined, undefined, walksLine(route));
  };
  // GPX, Garmin and Wahoo for a broadcast one follows are not checked for closures: the leader's to weigh, as at Start
  // (Stephen 2026-10-26), and the join sheet's buttons (BroadcastJoinDialog) come up over the ride itself.
  const checkUnlessFollowing: typeof checkThen = async (why, line, gpx, proceed, afterGpx, onAsk, onFoot) => {
    if (shown && followsBroadcast(shown)) return proceed();
    return checkThen(why, line, gpx, proceed, afterGpx, onAsk, onFoot);
  };
  // Start ride: the line about to be ridden, checked first ("Ride it anyway" goes on to the ride).
  // The voice is unlocked first, synchronously inside the press (iOS speaks only in a gesture; after the
  // check's await it would be too late).
  // Which press asked: Broadcast or its QR code (before its share sheet, so Go back sends nothing).
  const [computerAsk, setComputerAsk] = useState<"broadcast" | "qr" | null>(null);
  // Start anyway, kept in memory too: a tab that cannot store it (a private window) still starts.
  const computerOk = useRef(false);
  // A broadcast's route this page follows (opened from its link, not the sharer's own).
  const followsBroadcast = (route: RouteResponse) => {
    const open = sharedOpenNow.current;
    return !!open && open.ride && !!open.lead && !open.own && open.answer === route;
  };
  const startRideChecked = () => sameRideFirst(() => startRideNoted(""), false, undefined, true);
  // Start ride on a computer (lib/startOnComputer.ts): the ride simulated in a window of its own, handed the route as
  // planned; where the browser opens none, here. Nothing of it is kept, counted or sent (sim/simRide.tsx).
  const simulating = useRef(false);
  const simulate = () => {
    if (!shown || oldRouteNow.current || points !== pointsRef.current || preset !== rideRef.current.preset || simulating.current) return;
    // As beginRide has it: of a trip with stops, the first trip, the stops after it left for "Start the next leg".
    const left = shown.transit || shown.bikeshare ? stopsLeftOf(shown, routedPoints, (shown.transit?.mode ?? shown.preset) as PresetId) : null;
    const route = left ? firstTripOf(shown) : shown;
    const ridePoints = left ? routedPoints.slice(0, 2) : routedPoints;
    const leg = rideLegOf(route, ridePoints, routedLoop);
    // A Rebalance Ride is planned from its start alone; a ride handed over has two ends.
    const ends = ridePoints.length > 1 || routedLoop ? ridePoints : [ridePoints[0], route.geometry.coordinates[route.geometry.coordinates.length - 1] as LonLat];
    let ride = "";
    // Fixed where Start's would be: a link shared as a ride, a fixed saved route.
    const opened = sharedOpenNow.current?.answer === shown ? sharedOpenNow.current : null;
    const fixed = fixedRide(leg, opened ?? (shown.geometry.coordinates === fixedLine.current ? { ride: true } : null), false);
    // The ride as Resume would have it, kept in this text alone.
    keepLeftRide({ route, points: ends, loop: routedLoop, preset: leg.preset, dials: rideDials({ ...planDials, closuresNow: true, startAt: undefined }, route), fixed, wholeTrip: !!leg.trip, stopsLeft: left }, VIA_MARKS, Date.now(), { getItem: () => null, setItem: (_, text) => void (ride = text), removeItem: () => undefined });
    // Its places' names too, as typed or found here.
    const names = routedPoints.flatMap((point) => {
      const place = namer.name(point);
      return place ? [{ point, name: place.name, label: place.label }] : [];
    });
    const handed = JSON.stringify({ ride, notes: PAGE_NOTES.list, names });
    if (openSimWindow(handed)) return;
    simulating.current = true;
    primeRideVoice(ridePrefs);
    void Promise.all([import("./sim/simRide.tsx"), RideMode.load()])
      .then(([code]) => {
        const started = code.startSim(handed, false);
        setSimRide(started);
        setRideStart(simStart(started));
        setFollow(true);
        setRideView(null);
        setRiding(true);
      }, () => announce(RIDE_NEEDS_SIGNAL))
      .finally(() => (simulating.current = false));
  };
  const endSim = () => {
    sim?.end();
    if (simNow()) return;
    setSimRide(null);
    setRiding(false);
    setRideStart(null);
    setRideView(null);
    // Changes made during it went with it.
    setRidePrefs(readRidePrefs());
    setHeadingUpState(readHeadingUp());
    setRideTextState(readRideText());
    requestAnimationFrame(() => startRideRef.current?.focus());
  };
  const pressStart = () => (simulatesRides() ? simulate() : startRideChecked());
  // Go's two option Starts (RoutePanel NeighbourStarts): the option chosen, as its line on
  // the map chooses it (no setting changes), then Start ride on it, in the one press. Nothing at all while a start is
  // under way (its closure check, the ride opening, or a question it asked), so its route is not changed under it.
  const startPending = () => oldRouteNow.current || closureChecking.current || rideOpening !== null || closureAsk !== null || computerAsk !== null || sameRideAsk !== null;
  const startChoice = useChooseThenStart(choose, pressStart, startPending);
  // `note`: what the ride screen says once up (rideStart.note): Broadcast's link copied, else nothing. Set by each press,
  // so a ride started any other way after a Broadcast that did not start one says nothing.
  const startRideNoted = (note: string) => {
    rideNote.current = note;
    if (oldRouteNow.current) return;
    // No closure check without a route, or for a broadcast one follows: the leader's to weigh (Stephen 2026-10-26).
    if (!shown || followsBroadcast(shown)) return startRide(false);
    // A second press while the first one's check runs is ignored (checkThen).
    if (closureChecking.current) return;
    // Unlocked silently inside the press; "Ride started." is said once the ride starts, after the
    // check or "Ride it anyway" (review F1: never before a closure is found).
    primeRideVoice(ridePrefs);
    // A slow check is said politely.
    const slow = window.setTimeout(() => announce(CHECKING_CLOSURES), CLOSURE_SLOW_MS);
    void checkThen("ride", shown.geometry.coordinates, false, () => {
      window.clearTimeout(slow);
      startRide(false);
    }, undefined, () => {
      window.clearTimeout(slow);
    }, walksLine(shown));
  };
  // Broadcast's QR code (lib/broadcastQr.ts, BroadcastQrDialog.tsx): the link, and Start ride where it was held beside
  // Start before the ride. The link is made as the share sheet's would be, handed to a sheet that only keeps it.
  const [qrAsk, setQrAsk] = useState<{ link: string; start: (() => void) | null } | null>(null);
  const keepsLink = (got: { url: string }): ShareNavigator => ({
    share: async (content) => {
      got.url = content.url;
    },
  });
  // A broadcast this page follows: the link it opened, passed on as it is (its leader stays the leader).
  const followedLink = () => (SHARED_LINK && sharedOpenNow.current?.lead && !sharedOpenNow.current.own && sharedOpenNow.current.id === SHARED_ID ? SHARED_LINK : null);
  // That link without its ride key (lib/rideGroup.ts followsWithoutKey): never passed on, and no ride of the rider's
  // own is made in its place; Broadcast says the link is missing its key.
  const followedNoKey = () => followedLink() !== null && followsWithoutKey({ leading: false, secret: sharedOpenNow.current?.secret });
  // Answers whether it went, and what to say.
  const passOn = async (link: string, nav: ShareNavigator | undefined): Promise<{ sent: boolean; said: string }> => {
    const done = await shareLink(nav, shareContent(link, null, presetSaid(rideInUse)));
    if (done !== "shared") return { sent: false, said: done === "failed" && !canShare ? BROADCAST_RIDE_COPY_FAILED : shareSaidFor(done) };
    return { sent: true, said: broadcastSaid("") };
  };
  // Broadcast (Stephen 2026-10-22: "a small button next to start ... You then get a share screen and send it"): Share
  // ride's link, led by the sharer, then the ride starts as Start's does. The voice is unlocked inside the press, as
  // the share sheet's own wait would spend it; nothing starts where the link was not sent or its line not kept.
  // What went wrong is said beside Start, under the Share that Share live was chosen from.
  // On a computer it asks first, before the link goes (review S1): Go back shares nothing, Start anyway presses again.
  const [broadcastNote, setBroadcastNote] = useState({ text: "", count: 0 });
  const broadcastRide = () => sameRideFirst(broadcastRideNow, true);
  const broadcastRideNow = () => {
    if (followedNoKey()) {
      setBroadcastNote((n) => ({ text: BROADCAST_NO_KEY, count: n.count + 1 }));
      return;
    }
    if (!computerOk.current && askBeforeStart(looksLikePhone(), tabSession())) {
      setComputerAsk("broadcast");
      return;
    }
    primeRideVoice(ridePrefs);
    setBroadcastNote((n) => ({ text: "", count: n.count }));
    // Following someone's broadcast: their link, passed on, then the ride.
    const followed = followedLink();
    if (followed) {
      void passOn(followed, broadcastNav).then(({ sent, said }) => {
        if (sent) startRideNoted(said);
        else if (said) setBroadcastNote((n) => ({ text: said, count: n.count + 1 }));
      });
      return;
    }
    void shareRoute(true, broadcastNav).then(({ led, said }) => {
      if (led) {
        // With no share sheet the link was copied: the ride screen says so, for the rider to paste it.
        startRideNoted(broadcastSaid(""));
      } else if (said) setBroadcastNote((n) => ({ text: said === SHARE_FAILED ? (canShare ? BROADCAST_SHARE_FAILED : BROADCAST_COPY_FAILED) : said, count: n.count + 1 }));
    });
  };
  // Broadcast from a ride (Stephen 2026-10-24: "Let people broadcast from a ride"): Share ride's link as Plan's and Go's
  // Broadcast sends it, the ride already going; the rider leads once it went with its key. Answers what to say.
  // The broadcast a ride follows: the link this page opened, else the one kept with a resumed ride.
  const followedInRide = () => followedLink() ?? rideStart?.passOn ?? null;
  const broadcastFromRide = () => sameRideThen(broadcastFromRideNow);
  const broadcastFromRideNow = async (): Promise<string> => {
    if (followedNoKey()) return BROADCAST_NO_KEY;
    const followed = followedInRide();
    if (followed) return (await passOn(followed, broadcastNav)).said;
    const { led, said } = await shareRoute(true, broadcastNav);
    if (led) return broadcastSaid(ROAM_BROADCAST_ON);
    if (said === BROADCAST_NO_LEAD) return BROADCAST_RIDE_NO_LEAD;
    return said === SHARE_FAILED ? (canShare ? BROADCAST_RIDE_FAILED : BROADCAST_RIDE_COPY_FAILED) : said;
  };
  // Broadcast held beside Start: its link as a QR code, with Start ride; the sharer leads, as Broadcast's sheet does.
  const broadcastQr = () => sameRideFirst(broadcastQrNow, true);
  const broadcastQrNow = () => {
    if (followedNoKey()) {
      setBroadcastNote((n) => ({ text: BROADCAST_NO_KEY, count: n.count + 1 }));
      return;
    }
    // On a computer, asked first, as Broadcast is: Go back makes no link.
    if (!riding && !computerOk.current && askBeforeStart(looksLikePhone(), tabSession())) {
      setComputerAsk("qr");
      return;
    }
    const start = riding ? null : () => startRideNoted("");
    const followed = followedLink();
    if (followed) return setQrAsk({ link: followed, start });
    const got = { url: "" };
    void shareRoute(true, keepsLink(got)).then(({ led, said }) => {
      if (led && got.url) setQrAsk({ link: got.url, start });
      else if (said) setBroadcastNote((n) => ({ text: said, count: n.count + 1 }));
    });
  };
  // Held on the ride screen: the same, without Start (the ride is going). Answers what to say.
  const broadcastQrFromRide = () => sameRideThen(broadcastQrFromRideNow);
  const broadcastQrFromRideNow = async (): Promise<string> => {
    if (followedNoKey()) return BROADCAST_NO_KEY;
    const followed = followedInRide();
    if (followed) {
      setQrAsk({ link: followed, start: null });
      return "";
    }
    const got = { url: "" };
    const { led, said } = await shareRoute(true, keepsLink(got));
    if (led && got.url) {
      setQrAsk({ link: got.url, start: null });
      return "";
    }
    return said === BROADCAST_NO_LEAD ? BROADCAST_RIDE_NO_LEAD : said;
  };
  // Ride the rest (lib/rideTrip.ts): after a transit plan's transit, a ride for its last riding leg, planned
  // as a normal route request from where the rider is (the ride's fix) to the destination, on the leg's
  // ride type; from the trip panel, or with no fix yet, from the leg's own start (no new location look-up).
  // From the ride screen it answers in the ride's own outputs (the returned words; null: the new ride
  // started); from the trip panel, the page's status line says it, and the line is checked for closures
  // first, as Start ride's is.
  // On the ride screen the closure dialog is out of view (the panel is hidden), so closures on the rest's
  // line are said instead, and the route held: a second press within REST_ANYWAY_MS rides it anyway.
  const restHeld = useRef<{ route: RouteResponse; points: LonLat[]; station: FromStation | null; n: number | undefined; at: number; ready?: boolean } | null>(null);
  // The one planned early, while it runs: waited for, as the server plans two at a time for an address.
  const restEarly = useRef<Promise<unknown> | null>(null);
  // Its id. Given up after REST_EARLY_MS, and stopped at the server by that id (lib/api.ts requestRoute): a lost one holds a
  // press no longer, and the next request, naming it, waits there a moment for the slot it frees.
  const restEarlyId = useRef<string>(undefined);
  // `ready`: only planned and held, for a rider who may still be on the bus (RideMode offReady); started from near there.
  // `offAt`: the bus stop it starts from by itself (FromStation getOff).
  const rideRest = async (riderAt: LonLat | null, fromRide: boolean, ready = false, offAt: FromStation | null = null): Promise<RestAnswer> => {
    // The ride pressed from is still on (End ride, or another ride, while the request runs: nothing starts).
    const n = rideNow.current.start?.n;
    const stillOn = () => (fromRide ? ridingNow.current && rideNow.current.start?.n === n : !ridingNow.current);
    while (fromRide && !ready && restEarly.current) await restEarly.current;
    if (!stillOn()) return null;
    const held = restHeld.current;
    const holds = fromRide && held !== null && held.n === n && (held.ready ? !!riderAt && haversineM(held.points[0], riderAt) < 150 && Date.now() - held.at < REST_READY_MS : Date.now() - held.at < REST_ANYWAY_MS);
    if (ready && holds) return null;
    restHeld.current = null;
    if (held && holds) {
      if (!held.ready) closureLetGo.current = lineKey(held.route.geometry.coordinates);
      beginRide(ridePrefs, false, { ...held, station: held.station ?? offAt });
      return null;
    }
    // From the panel, a trip with stops: its first trip's rest, to the first stop, the stops after it kept for the ride
    // (lib/tripStops.ts; review of #907: never the last leg's, past the stops).
    const panelLeft = !fromRide && shown ? stopsLeftOf(shown, routedPoints, (shown.transit?.mode ?? preset) as PresetId) : null;
    const trip = fromRide ? rideStart?.trip : shown ? rideTripOf(panelLeft ? firstTripOf(shown) : shown, panelLeft ? routedPoints.slice(0, 2) : routedPoints) : null;
    if (!fromRide) tripStopsLeft.current = panelLeft;
    const rest = trip?.rest;
    if (!rest) return null;
    const asked = restRequest(rest, riderAt);
    if (!asked) return NO_FIX_YET;
    // On the rest's own ride type: the plan's transit and share-bike fields go (rideTrip.ts legDials), as a re-plan's do.
    const planned = shown ?? sim?.ride.route;
    const restDials = legDials({ ...tripDials, loop: false, closuresNow: true }, asked.preset, planned ? shareBikeOf(planned, tripDials) : null);
    const replaces = restEarlyId.current;
    const planId = newPlanId();
    restEarlyId.current = ready ? planId : undefined;
    const ask = () => requestRoute(asked.points, asked.preset, { timeLimitMs: ready ? REST_EARLY_MS : undefined, planId, replaces, dials: restDials, routeOnly: true });
    // Refused as busy, not lost: asked once more. (Early, there is another ask to come.)
    const result = await (ready ? ask() : askTwice(ask, stillOn));
    if (!stillOn()) return null;
    if (!result.ok) {
      const said = `${result.error.title}. ${result.error.message}`;
      return result.error.kind === "network" ? { said, retry: true } : said;
    }
    if (!rideableRoute(result.route)) return rideTooLong(installState().ios);
    const line = result.route.geometry.coordinates;
    const station = rest.rail && rest.alight ? { point: rest.alight, at: Date.now(), ...(rest.alightName ? { name: rest.alightName } : {}) } : offAt;
    const go = () => {
      if (stillOn()) beginRide(ridePrefs, false, { route: result.route, points: asked.points, station });
    };
    if (!fromRide) {
      void checkThen("ride", line, false, go, undefined, undefined, walksLine(result.route));
      return null;
    }
    const found = closureLetGo.current === lineKey(line) ? null : await checkClosures(origin, line, fetch, { when: tripDials.when, bypass: tripDials.closureBypass, nowOnly: true });
    if (!stillOn()) return null;
    if (ready) {
      if (!found?.closures.length) restHeld.current = { route: result.route, points: asked.points, station, n, at: Date.now(), ready };
      return null;
    }
    if (found && found.closures.length > 0) {
      restHeld.current = { route: result.route, points: asked.points, station, n, at: Date.now() };
      closuresShown.current = found.closures.map((c) => c.id);
      return restClosedSaid(found.closures.map((c) => c.road ?? c.title ?? t("a closure")));
    }
    go();
    return null;
  };
  const restReady = async (riderAt: LonLat | null) => {
    while (restEarly.current) await restEarly.current;
    const early = rideRest(riderAt, true, true).finally(() => (restEarly.current = null));
    restEarly.current = early;
    await early;
    return restHeld.current?.ready ? restHeld.current : null;
  };
  // "Start the next leg" at a stop (lib/tripStops.ts, Stephen 2026-11-03: "Each stop starts a new trip"): the rest of
  // the trip planned again from where the rider is, leaving now, and its first trip ridden.
  const nextLeg = async (riderAt: LonLat | null): Promise<string | null> => {
    const left = tripStopsLeft.current;
    if (!left) return null;
    const n = rideNow.current.start?.n;
    const stillOn = () => ridingNow.current && rideNow.current.start?.n === n;
    const points = nextLegPoints(left, riderAt);
    // The last leg goes as a trip of two points, so it asks to keep the bike as the whole trip did.
    // A chosen pick-up station is the start's, not this stop's (Bikeshare, v0.22.0); a chosen drop-off is still the end's.
    const legDials = withStations(tripDials, { dropoff: stationChoice.dropoff });
    const stopsDone = left.stop ?? 1;
    const result = await requestRoute(points, left.preset, { dials: { ...rideNowDials(legDials), avoidStations: brokenDocks.current }, keepBike: true, ...(points.length > 2 && { stopsDone }) });
    if (!stillOn()) return null;
    if (!result.ok) return `${result.error.title}. ${result.error.message}`;
    if (!rideableRoute(result.route)) return rideTooLong(installState().ios);
    // The last leg has no stops after it: none left once it starts (beginRide keeps them only for a trip with stops).
    tripStopsLeft.current = null;
    beginRide(ridePrefs, false, { route: result.route, points, stop: stopsDone + 1 });
    return null;
  };
  // A check of the transit trip ridden (lib/tripCheck.ts): planned again from `riderAt`, leaving now, with the trip's
  // own key so the API keeps it or says it is gone. A quicker trip (planned by its key) replaces the ride at once, said
  // as it starts, where it still has its transit after its line; a delay is said on the ride screen (the words
  // returned). `open`: the ride screen still checks (not paused, not at the train), asked again after each answer.
  const checkTrip = async (riderAt: LonLat, open: () => boolean): Promise<string | null> => {
    const checking = tripCheck.current;
    const current = () => open() && ridingNow.current && rideNow.current.start?.route === checking?.route && tripCheck.current === checking;
    if (!checking || !current()) return null;
    const ask = (key: string) => requestRoute([riderAt, checking.to], checking.preset, { dials: { ...rideNowDials(tripDials), avoidStations: brokenDocks.current, transitOption: key } });
    const result = await ask(checking.trip.key);
    if (!current() || !result.ok || !result.route.transit) return null;
    const verdict = tripVerdict(checking.trip, result.route.transit, Date.now());
    if (!verdict) return null;
    if (verdict.kind === "gone") {
      // Said once: the checks stop, as there is no trip left to change to.
      tripCheck.current = null;
      return TRIP_GONE_SAID;
    }
    if (verdict.kind !== "switch") {
      const told = checking.trip.arrivesAt;
      checking.trip = { ...checking.trip, key: verdict.key, arrivesAt: told === null || verdict.kind === "late" ? verdict.arrivesAt : told };
      return verdict.kind === "late" ? lateSaid(verdict.arrivesAt) : null;
    }
    let route = result.route;
    let change: ReturnType<typeof switchTo> = verdict;
    if (route.transit?.key !== verdict.key) {
      const again = await ask(verdict.key);
      if (!current() || !again.ok || !again.route.transit) return null;
      route = again.route;
      change = switchTo(checking.trip, verdict, again.route.transit);
      if (!change) return null;
    }
    const points = [riderAt, checking.to];
    // Planned at the stop itself, the new trip's line can be the ride after its train: not a trip to change to.
    const trip = rideTripOf(route, points);
    if (change.kind === "gone" || !trip?.onward?.some((part) => part.kind === "transit") || !rideableRoute(route)) {
      // Gone, and nothing to change to from here: said once, and the checks stop.
      if (verdict.savedS !== null) return null;
      tripCheck.current = null;
      return TRIP_GONE_SAID;
    }
    rideNote.current = switchSaid(change);
    beginRide(ridePrefs, true, { route, points });
    return null;
  };
  // The share bike's pick-up dock empty on the walk to it (lib/dockWatch.ts): the trip planned again from `riderAt` on
  // its own ride type, so the server picks a start with a bike of its kind (a transit trip's own trip kept by its key,
  // core/transit.py same_trip, which leaves its docks free), the drop-off pin kept as Ride the rest keeps it. Another
  // start found: that ride begins, the change said as it starts. True then; false where nothing changed.
  // `open`: the ride screen still walks to that dock (the bike not taken meanwhile), asked again at the answer.
  // `broken`: the rider says the dock is not working, by its id: it is used no more on this ride.
  const newPickup = async (riderAt: LonLat, was: WatchedDock, bike: Bike, open: () => boolean, left = 0, broken?: string): Promise<boolean> => {
    if (broken && !brokenDocks.current.includes(broken)) brokenDocks.current = [...brokenDocks.current, broken].slice(-10);
    const start = rideNow.current.start;
    const whole = start?.whole;
    if (!start || !whole?.wholeTrip || whole.points.length < 2) return false;
    const n = start.n;
    const stillOn = () => open() && ridingNow.current && rideNow.current.start?.n === n;
    const to = whole.points[whole.points.length - 1];
    // Off the train that comes before the dock: the rest of the trip alone, by Bikeshare where no train comes after it.
    const offTrain = !!start.trip?.approach?.parts;
    const tripPreset = offTrain && !start.trip?.onward?.some((p) => p.kind === "transit") ? "bikeshare" : ((start.route.transit?.mode ?? start.route.preset) as PresetId);
    const checking = !offTrain && tripCheck.current?.route === start.route ? tripCheck.current : null;
    // The ride's own kind of bike: after Resume, Plan's settings may be another plan's.
    const nowDials = { ...rideNowDials(withStations(tripDials, { dropoff: stationChoice.dropoff })), bike, avoidStations: brokenDocks.current };
    const dials = offTrain ? legDials(nowDials, tripPreset) : nowDials;
    const asking = requestRoute([riderAt, to], tripPreset, { dials: checking ? { ...dials, transitOption: checking.trip.key } : dials });
    let result = await answerOrOut(asking);
    // Our server out of reach: the next dock is found on the phone (lib/offlineShare.ts), its counts unknown.
    if (result === OUT || (!result.ok && plannerOut(result.error))) {
      const phone = await loadOfflinePlan().then((m) => m.planOffline([riderAt, to], tripPreset, dials), () => null);
      offlineLib?.releaseOfflinePack();
      result = phone ? { ok: true, route: phone } : await asking;
    }
    if (!stillOn() || !result.ok || !rideableRoute(result.route)) return false;
    const points = [riderAt, to];
    const place = movedPickup(was, rideTripOf(result.route, points)?.approach);
    if (!place) return false;
    rideNote.current = broken ? nextDockSaid(place) : pickupChangedSaid(was.name, bike, place, left);
    beginRide(ridePrefs, true, { route: result.route, points });
    return true;
  };
  const restPanelBusy = useRef(false);
  const rideRestFromPanel = () => {
    if (restPanelBusy.current) return;
    restPanelBusy.current = true;
    // The voice is unlocked inside the press (iOS), as Start's is; "Ride started." is said when the ride starts.
    primeRideVoice(ridePrefs);
    // The focus comes back to this button when the ride ends, as it does to Start's.
    if (document.activeElement instanceof HTMLElement) rideOpener.current = document.activeElement;
    announce(RIDE_REST_FINDING);
    void rideRest(null, false)
      .then((said) => {
        if (said) announce(typeof said === "string" ? said : said.said);
      })
      .finally(() => {
        restPanelBusy.current = false;
      });
  };
  // An opened file is checked at once, against its own track.
  // `check`: false for a broadcast one follows (its closures are the leader's to weigh, startRideNoted).
  const openImportedChecked = (asOpened: ImportedPlan, check = true) => {
    // A file chosen from Load route's popup opens on the ride type picked there, followed as chosen there.
    const choice = gpxChoice.current;
    gpxChoice.current = null;
    const plan = choice ? withGpxChoice(asOpened, choice) : asOpened;
    // Another file is not the saved route on screen (a saved file reopened sets it again, openSaved).
    openSavedRoute.current = null;
    opens.current += 1;
    setTripSpeed(null);
    openImported(plan);
    if (plan.verbatim && check) void checkThen("open", plan.verbatim.track, true, () => {});
  };
  // A plan link (or a plan left open) is checked once its first route is on screen.
  const checkFirstAnswer = useRef(PLAN_LINK);
  useEffect(() => {
    if (!checkFirstAnswer.current || !route || riding) return;
    checkFirstAnswer.current = false;
    if (!imported) void checkThen("open", route.geometry.coordinates, false, () => {}, undefined, undefined, walksLine(route));
  }, [route]);
  // My routes: open as saved (the line unchanged), or export.
  const openSaved = (saved: Pick<SavedRoute, "name" | "source" | "distance_m" | "line" | "inputs" | "answer" | "gpx" | "tags" | "fixed"> & { id?: number | string; draft_until?: string | null }, said = saved.fixed ? OPENED_FIXED_SAID(saved.name) : OPENED_SAID(saved.name), check = true) => {
    const opening = (opens.current += 1);
    setTripSpeed(null);
    // A choice from Load route's popup is for a file picked there, not a saved route.
    gpxChoice.current = null;
    // Nor are the last saved route's quiet requests, not yet sent, this one's.
    savedFollow.current = null;
    // An assistant's draft (from Load route, or its link): a ride on it ends with Save route.
    draftOpen.current = typeof saved.id === "string" && saved.draft_until ? { id: saved.id, name: saved.name, distanceM: saved.distance_m, expiresAt: saved.draft_until } : null;
    showPlanner(true);
    setSharedNote(null);
    setSavedNote(null);
    const tooFar = tooFarToPlan(saved);
    const fixed = saved.fixed === true || tooFar;
    // A saved route's own id (a shared route's is a string, and is not one of the rider's).
    const own: OpenSaved | null = typeof saved.id === "number" ? { id: saved.id, name: saved.name, tags: saved.tags ?? [], fixed } : null;
    openSavedRoute.current = own;
    // A fixed route's own line, as the page will show it; any other route opened is ridden as before.
    fixedLine.current = fixed && saved.answer ? saved.answer.geometry.coordinates : null;
    if (tooFar) longLine.current = fixedLine.current;
    if (saved.source === "gpx" && saved.gpx) {
      // Kept with the route shown for it (v0.9.0, "share the exact route"): the file opens on the plan it was kept
      // with (its points, ride type and sliders) and that very line answers it, in the mode it was followed in.
      const answer = saved.answer ?? null;
      const at = answer ? decodePlan(saved.inputs.hash) : null;
      if (at) VIA_MARKS.markExact(VIA_MARKS.markDrawn(at.points, at.drawn), at.exact);
      const keepShown = () => {
        if (answer && at) savedShown.current = { key: keptPlanKey(at.points, at.preset, at.dials, at.vias), answer };
      };
      // The link's own plan (the same points) is answered by that line too while the file is read.
      keepShown();
      void readGpx(new Blob([saved.gpx])).then((outcome) => {
        if (opening !== opens.current) return;
        if (!outcome.ok) {
          announce(outcome.message);
          return;
        }
        keepShown();
        // One added from Load route has no route kept with it: it opens as chosen there (lib/gpxAdd.ts).
        const added = answer ? null : keptChoice(saved.inputs.hash, decodePlan(saved.inputs.hash).preset);
        const plan = asKept({ ...outcome.plan, name: saved.name }, at, answer);
        openImportedChecked(added ? withGpxChoice(plan, added) : plan, check);
        // The saved route's own notes (its link's), which opening the file as a new plan put away.
        if (at) setNotes(at.notes);
        openSavedRoute.current = own;
        announce(said);
      });
      return;
    }
    // Its plan, with its drawn legs and via points as the link names them (lib/standIn.ts savedOpening, PL-02).
    const { plan, key, asked } = savedOpening(saved.inputs.hash);
    const kept = savedAnswer(saved);
    const follow = kept ? directionsLine(kept, plan.dials.loop) : undefined;
    const answer = kept && !follow ? withoutOldClosures(kept) : kept;
    savedShown.current = answer ? { key, answer } : null;
    if (window.location.hash !== saved.inputs.hash) {
      ownHashOpen.current = true;
      window.location.hash = saved.inputs.hash;
    }
    else retry();
    announce(said);
    // A fixed route with closures on its line now: Update route offered after all, under the closure's own question.
    const closedNote = fixed
      ? () => {
          if (savedShown.current?.key === key) setSavedNote({ key, closed: true });
        }
      : undefined;
    if (check) void checkThen("open", saved.line, false, () => {}, undefined, closedNote, answer ? walksLine(answer) : plan.preset === "walk" || runs(plan.preset));
    // Today's directions for the same line, asked quietly (lib/savedRoutes.ts withTodaysDirections): a cue fixed since
    // the save reaches the saved route, its line unchanged. Not once a ride has begun on the saved answer.
    const todaysDirections = async () => {
      if (!answer || !follow) return;
      const today = await requestRoute(plan.points, plan.preset, { ...asked, follow, followExact: true });
      // Only while the saved route is still the one on screen, as opened: never another plan's, nor a ride's.
      const shown = savedShown.current;
      if (!today.ok || shown?.key !== key || shown.answer !== answer || routedKey.current !== key || shownNow.current.riding) return;
      const fresh = withTodaysDirections(answer, today.route);
      if (!fresh) return;
      savedShown.current = { ...shown, answer: fresh };
      setRoute(fresh);
      // A link shared as a ride is still that ride: only its directions are new.
      setSharedOpen((open) => (open?.answer === unitsFirstDeep(answer) ? { ...open, answer: unitsFirstDeep(fresh) } : open));
    };
    // Today's map, asked quietly: more than 5% apart in distance offers Update route; nothing changes without it. A
    // fixed route is never compared: its line is the route. With the same via points.
    const todaysMap = async () => {
      if (fixed) return;
      const today = await requestRoute(plan.points, plan.preset, asked);
      if (today.ok && savedShown.current?.key === key && differsTooMuch(saved.distance_m, today.route.distance_m))
        setSavedNote({ key, savedM: saved.distance_m, todayM: today.route.distance_m });
    };
    // Both after the saved line is shown, one after the other, in the scheduler's lowest-priority request after a
    // route (its `after`, as Go's More direct and Calmer): never beside a plan the rider asks for (PL-07).
    savedFollow.current = {
      key,
      run: async () => {
        await todaysDirections().catch(() => undefined);
        await todaysMap().catch(() => undefined);
      },
    };
  };
  // A finished trip over 124 mi, from its card or Load route: a fixed route, not yet one of My routes.
  const openLongTrip = (saved: SavedRoute, names: readonly string[]) => {
    const { points: ends } = saved.inputs;
    [ends[0], ends[ends.length - 1]].forEach((point, i) => names[i] && namer.remember([point[0], point[1]], names[i]));
    setLong(null);
    openSaved({ ...saved, id: undefined }, t("Opened {name}.", { name: saved.name }));
  };
  // One still under way: its card, in Plan.
  const showLongTrip = (id: string, names: readonly string[]) => {
    if (modeRef.current !== "plan") changeMode("plan");
    setPanelOpen(true);
    setLong({ points: pointsRef.current, preset, planKey, body: null, pressed: false, id, names });
  };
  const showLongTripRef = useRef(showLongTrip);
  showLongTripRef.current = showLongTrip;
  const exportSaved = (saved: SavedRoute) => {
    if (saved.gpx) return downloadText(saved.gpx, verbatimFileName(saved.name));
    const answer = savedAnswer(saved);
    if (answer) downloadGpx(answer, saved.inputs.points, loopStops(saved.inputs.preset, saved.inputs.dials.loop));
    else downloadText(trackGpx(saved.name, saved.line), verbatimFileName(saved.name));
  };
  const updateSaved = () => {
    savedShown.current = null;
    setSavedNote(null);
    retry();
  };
  // A shared route's link (lib/sharedRoutes.ts): its exact line opens as a saved route does (the closure check,
  // Update route); a line no longer kept leaves the link's inputs planned again, said in one line.
  const [sharedNote, setSharedNote] = useState<string | null>(null);
  // The route a shared link opened as (its kept answer), and whether it was shared as a ride (Share ride) or as a
  // route: while it is the route shown or ridden, a ride is ridden fixed with location sharing offered (RideGroup),
  // and a route is the opener's own to change and ride, even a Mass Ride's. `own`: the ride this rider shared, not
  // held to it.
  // `id` and `lead`: a broadcast's shared line and leader key (RideGroup follows the leader; the sharer leads).
  // `name`: the shared route's, for the join sheet's title (BroadcastJoinDialog).
  const [sharedOpen, setSharedOpen] = useState<{ answer: RouteResponse; ride: boolean; own?: boolean; id?: string; lead?: string | null; secret?: string | null; name?: string } | null>(null);
  // The shared ride in a ref too: Broadcast starts the ride from its own press's closure, before the state re-renders.
  const sharedOpenNow = useRef(sharedOpen);
  sharedOpenNow.current = sharedOpen;
  // The "planned again" line is about the plan the link named: a change to the plan clears it.
  useEffect(() => setSharedNote(null), [points, preset, dials]);
  // Whether the link's own plan is one the page plans: two points or more, or a plan from its start alone (a Run loop,
  // a Rebalance Ride; lib/loop.ts plansFromStart), as the routing effect reads it.
  const plansAnything = (plan: ReturnType<typeof decodePlan>) => plan.points.length >= 2 || plansFromStart(plan.preset, plan.points, plan.dials);
  useEffect(() => {
    if (!SHARED_ID) return;
    let live = true;
    void readShared(origin, SHARED_ID).then((shared) => {
      if (!live) return;
      if (shared === "revoked") {
        sharedRevoked = true;
        // Shown and said by the plan's error where the link carries a plan; where it carries none, shown here as a
        // plan's error is, and said.
        if (decodePlan(window.location.hash).points.length < 2) {
          setStatus({ kind: "error", error: SHARED_REVOKED_ERROR });
          announce(SHARED_REVOKED);
        }
      } else if (shared && shared !== "gone") {
        // The open's own check stands for the link's first-answer check.
        checkFirstAnswer.current = false;
        // A broadcast's follower is not asked about closures (Stephen 2026-10-26: "The closure part should be leader
        // only. In general many of these closures aren't always real").
        openSaved(shared, SHARED_OPENED(shared.name), !(SHARED_RIDE && SHARED_LEAD && shared.answer));
        // The answer openSaved shows (a loop's is a copy, without its old closures), as the shared ride is known by it.
        if (shared.answer) setSharedOpen({ answer: unitsFirstDeep(savedShown.current?.answer ?? shared.answer), ride: SHARED_RIDE, id: SHARED_ID, lead: SHARED_LEAD, secret: SHARED_SECRET, name: shared.name });
      } else if (!plansAnything(decodePlan(window.location.hash))) {
        // Nothing to plan again (a link without its plan, as an assistant's link pasted short): said in the route's
        // place, never an empty Go.
        const error = shared === "gone" ? SHARED_EXPIRED_ERROR : SHARED_UNREAD_ERROR;
        setStatus({ kind: "error", error });
        announce(error.message);
      } else {
        setSharedNote(SHARED_GONE);
        announce(SHARED_GONE);
      }
      sharedArrived();
    });
    return () => {
      live = false;
    };
  }, []);
  // Whether Plan settles the ice before this plan: one that is priced for it, and whose weather is forecast.
  const icePriced = () =>
    !riding &&
    preset !== "mass-ride" &&
    !seeksClimbs(preset) &&
    !savedShown.current &&
    !fixedLine.current &&
    followLine(importBase.current, points, planDials.loop) === undefined &&
    !dials.when &&
    (startsMs === null || (startsMs >= Date.now() && startsMs - Date.now() < 40 * 3600_000));
  // ...and whether the rider has answered for it already.
  const iceKnown = () => !!(heldLevel && winterHeld?.ride === winterRide && iceAnswered.current === `${winterArea} ${winterRide}`);
  // Its Full or Reduced (IceCard: onMode, then onAdjust; Off, already shown, does nothing): the mode's level is noted as
  // asked, so the routing effect plans nothing again when planDials catches up.
  const loadedIceMode = (to: IceMode) => {
    if (asked.current) asked.current = { ...asked.current, ice: iceLevelFor(winterHeld, to, points[0], Date.now()) };
    setIceMode(to);
  };
  // Full or Reduced: the plan again with its own points at that level (sent here, as the mode's state is not yet
  // planDials), never the loaded line standing in (savedShown) or the file followed. A fixed route's line is no longer
  // the route shown (the saved route itself is unchanged); a file's points are planned, not followed (`unfollowed`, as
  // when the planner cannot follow it), until "Follow the file exactly" is pressed again.
  const adjustForIce = (to: IceMode) => {
    const base = importBase.current;
    // A plan settled with no ice comes back with none, whatever the weather has since said.
    const plain = iceSettled.current.has(points) && !shown?.ice;
    iceUndo.current ??= { points, preset, imported, mode: plain ? "off" : iceMode, ice: plain ? undefined : planDials.ice, stand: savedShown.current, fixed: fixedLine.current, unfollowed: base?.unfollowed, exact: base?.exact };
    fixedLine.current = null;
    // Planned, not followed by the rules or exactly: "Follow the file exactly" is offered unticked to follow it again.
    if (base) importBase.current = { ...base, unfollowed: true, exact: false };
    savedShown.current = null;
    setSavedNote(null);
    planNow({ ...planDials, ice: iceLevelFor(winterHeld, to, points[0], Date.now()) }, to);
  };
  // The card's Off on a loaded route the card planned again: the loaded line back, asked as it was shown (its mode and
  // ice), so the card asks again with Off pressed; the other dials are today's (lib/iceUndo.ts iceOffDials). Any other
  // choice, or any other route, is the mode alone.
  const iceOff = (to: IceMode) => {
    const was = iceUndo.current;
    if (!iceOffRestores(to, was)) {
      iceChosen.current = to !== iceMode;
      return setIceMode(to);
    }
    iceUndo.current = null;
    savedShown.current = was.stand;
    fixedLine.current = was.fixed;
    if (importBase.current) importBase.current = { ...importBase.current, unfollowed: was.unfollowed, exact: was.exact };
    loadedIceMode(was.mode);
    planNow(iceOffDials(planDials, was.ice), was.mode);
  };
  const savedNoteShown = sharedNote ? (
    <p className="notice saved-note">{sharedNote}</p>
  ) : savedNote && savedNote.key === routedKey.current && !("on" in savedNote && savedNote.on !== answer) ? (
    "said" in savedNote ? (
      <p className="notice saved-note">{savedNote.said}</p>
    ) : (
      <p className="notice saved-note">
        {"closed" in savedNote ? closureLead("open") : differenceLine(savedNote.savedM, savedNote.todayM)}{" "}
        <button type="button" className="link" onClick={updateSaved}>
          {UPDATE_ROUTE()}
        </button>
      </p>
    )
  ) : null;

  const backToRideOpener = () => {
    const opener = rideOpener.current;
    // Ended part way in Plan, the plan has changed: the bar has Update route in Start's place.
    (opener?.isConnected ? opener : (startRideRef.current ?? document.querySelector<HTMLElement>(".plan-map-bar .plan-bar-route")))?.focus();
  };
  // The ride just ended, kept for Undo while its summary shows (the owner, 2026-10-20: "When ending a ride, perhaps
  // summary stats rather than programming that ride again"). In memory only, as the ride itself is.
  // `from`: the plan End ride left starting where the rider was (Plan, part way), so Undo takes that edit back too.
  // `shared` and `linkSent`: the line the ride was shared as and the link it went out with, which the ride's end lets
  // go (sharedAfterRide) and Undo puts back, so the ride is led again under the same key.
  const endedRide = useRef<{
    start: NonNullable<typeof rideStart>;
    from: LonLat[] | null;
    stats: RideStats;
    shared: typeof sharedOpen;
    linkSent: typeof rideLinkSent.current;
    /** A trip past its line: the walk or train it was following, so Undo carries on from it. */
    past: OnwardState | null;
    /** On a trip's share bike, so Undo carries on on it. */
    bike: LeftBike | null;
    stopsLeft: StopsLeft | null;
  } | null>(null);
  // Undo's ride carries on from the ended ride's figures (RideMode's resumeStats); a new Start begins from nought.
  const [resumeStats, setResumeStats] = useState<RideStats | null>(null);
  // `destination`: the ride's end, not a loop's (its start), for the summary's Save to Favorites (Stephen 2026-10-26).
  const [rideEnded, setRideEnded] = useState<{
    n: number;
    stats: RideStats;
    at: number;
    note: string | null;
    destination: LonLat | null;
    /** A Rebalance Ride (lib/rebalanceDay.ts): the day with this trip and before it, where the next one starts, the dock. */
    rebalance?: { day: RebalanceDay; before: RebalanceDay; from: LonLat; dock: string } | null;
    /** A ride on an assistant's draft, unchanged since it was opened (lib/drafts.ts): offered Save route. */
    draft?: OpenDraft | null;
    /** The line ridden (the route as it stood at the end), for the survey spots it passed (lib/surveySpots.ts). */
    line?: LonLat[];
  } | null>(null);
  // The ended ride's draft's Save: under way, done, or what the server said.
  const [draftSave, setDraftSave] = useState<{ saving: boolean; saved: boolean; said: string | null }>({ saving: false, saved: false, said: null });
  // Not while riding: a tap mid-ride would open a modal card. The ride summary offers the spots passed instead.
  const surveyShown = surveyOn && !massMap && !onBike;
  // Loaded with the layer on, or when a signed-in rider's ride ends (the spots it passed; lib/surveySpots.ts spotsPassed).
  const survey = useSurveySpots(surveyShown || (rideEnded !== null && me.signed_in), window.location.origin, me.signed_in ? "in" : "out");
  useEffect(() => {
    if (!surveyShown || !me.signed_in) return;
    void loadSurveyMine(window.location.origin).then((mine) => mine && setSurveyMine(mine));
  }, [surveyShown, me.signed_in]);
  // A spot picked on the map (or from the Layers list) drops what was left of a ride's queue.
  const pickSurveySpot = useCallback((spot: SurveySpot) => {
    setSurveyOpen(surveyRun([spot]));
  }, []);
  const saveEndedDraft = (draft: OpenDraft) => {
    if (draftSave.saving) return;
    setDraftSave({ saving: true, saved: false, said: null });
    void saveDraft(origin, draft.id).then((outcome) => {
      if (outcome === "unreachable") {
        // Offline or a timeout at the ride's end: the draft may still be there, so the button stays to try again.
        setDraftSave({ saving: false, saved: false, said: DRAFT_UNREACHABLE() });
        announce(DRAFT_UNREACHABLE());
        return;
      }
      if (outcome?.ok) {
        setDraftSave({ saving: false, saved: true, said: SAVED_SAID(outcome.route.name) });
        announce(SAVED_SAID(outcome.route.name));
        if (draftOpen.current?.id === draft.id) draftOpen.current = null;
        return;
      }
      const said = outcome ? outcome.message : t("That draft is gone.");
      setDraftSave({ saving: false, saved: outcome === null, said });
      announce(said);
    });
  };
  const rideNow = useRef({ start: rideStart, mode });
  rideNow.current = { start: rideStart, mode };
  const endRide = useCallback((after: EndedPlan, stats: RideStats, docked?: RebalanceDocked | null, riding?: EndedRiding | null) => {
    const { start, mode: endedIn } = rideNow.current;
    // Past a trip's line, the walk or train followed (as kept for Resume), for Undo.
    const past = start?.whole ? leftRidePast() : null;
    const bike = start?.whole ? leftRideBike() : null;
    forgetLeftRide();
    // A trip's stops left go with the ride: a later Ride the rest never offers them (review of #907); Undo puts them back.
    const stopsLeft = tripStopsLeft.current;
    tripStopsLeft.current = null;
    // A detour from Roam: back to roaming, with no summary (the ride was a short way to water, a restroom or food).
    if (start?.roam) {
      setRiding(false);
      setRideStart(null);
      setRideView(null);
      setFollow(true);
      setRoaming(true);
      announce(BACK_TO_ROAM);
      return;
    }
    // Go: the plan is left as it was until Done, which empties Go for the next trip; Undo rides it again.
    // Plan: the plan stays, every route of it, to adjust and ride again (the owner, 2026-10-16: "You should keep
    // all the routes ... But be able to adjust things"). Part way, it starts where the rider is ("If you went part
    // way it changes your start location"): the stops passed dropped, a loop's finish still its start, as one
    // edit of the points (re-planned as any is; Undo of the plan takes it back). The start is the ride's own
    // last fix: no new location look-up.
    let from: LonLat[] | null = null;
    // Not a Rebalance Ride, which has the start alone: Do another trip plans the next from where it ended.
    if (endedIn !== "go" && after && after !== "no-fix" && after.points.length >= 2 && start?.route.preset !== "rebalance") {
      from = after.points;
      const ride = rideRef.current;
      commit(from, ride.dials.loop ? { ...ride, dials: { ...ride.dials, loop: false } } : undefined);
      setFromHere((f) => [...f, from![0]]);
    }
    const note = from ? RIDE_ENDED_FROM_HERE_NOTE : endedIn !== "go" && after === "no-fix" ? RIDE_ENDED_NO_FIX_NOTE : null;
    // A Rebalance Ride's chosen dock (lib/rebalanceDock.ts): Keep riding carries on to it, not to the plan's walk again.
    // Else the ride as it stood (RideMode `riding`), its re-plans, dials and what they had learnt, not the route as it
    // was at Start: Keep riding put the rider back on a route they had re-planned away from, off it at once (the hunt,
    // round 2, R2-6). Not a trip (its leg is the whole trip's), nor a shared ride, whose line is the one shared.
    const asRidden = start && riding && !docked && !start.trip && !start.whole && !sharedOpenNow.current ? { ...start, ...riding } : start;
    const kept = start && docked ? { ...start, planned: start.planned ?? start.route, route: docked.route, points: docked.points, trip: start.trip ? { ...start.trip, approach: null, docked: docked.name } : null } : asRidden;
    endedRide.current = kept ? { start: kept, from, stats, shared: sharedOpenNow.current, linkSent: rideLinkSent.current, past, bike, stopsLeft } : null;
    setRiding(false);
    setRideStart(null);
    setRideView(null);
    const destination = start && !start.loop && start.points.length >= 2 ? start.points[start.points.length - 1] : null;
    // A Rebalance Ride: counted in the day's totals as it ends (Keep riding takes it out again); the next one starts
    // where the ride ended, else at the dock it rode to.
    // By the route's own ride type: the ride's is the bike leg's (lib/rideTrip.ts rideLegOf).
    const planRoute = start?.planned ?? start?.route;
    const share = planRoute?.preset === "rebalance" ? (planRoute.bikeshare ?? null) : null;
    const before = share ? readDay() : null;
    const rebalance =
      share && before
        ? { day: recordTrip(tripOf(share, stats)), before, from: stats.last?.point ?? ([share.end.lon, share.end.lat] as LonLat), dock: docked?.name ?? share.end.name }
        : null;
    // Ridden as the assistant drafted it: the line at Start is the draft's own (a change to it plans another length).
    const openDraft = draftOpen.current;
    const draft = openDraft && planRoute && Math.abs(planRoute.distance_m - openDraft.distanceM) < 1 ? openDraft : null;
    setDraftSave({ saving: false, saved: false, said: null });
    const line = kept?.route.geometry.coordinates ?? [];
    setRideEnded((was) => ({ n: (was?.n ?? 0) + 1, stats, at: Date.now(), note, destination, rebalance, draft, line }));
    // Said by the page's region, always mounted; the focus goes to Done (RideSummaryCard), not back to Start (review F6).
    // Problems still to report to 311 are said too: the focus goes to Done, past the summary's line about them.
    const owed = openCount(report311Log().list());
    announce([RIDE_ENDED_SAID, note, owed > 0 ? `${outstandingSaid(owed)} ${REPORTS_WHERE}` : null].filter(Boolean).join(" "));
  }, [announce, commit, setRideView]);
  // A back gesture during a ride does nothing; End ride is the way out (lib/rideBack.ts, review RIDE-2).
  // Each held back is told, politely, once (review RIDE-2).
  useEffect(() => (onBike ? holdBackDuringRide(window, () => announce(roaming ? STILL_ROAMING_SAID : STILL_RIDING_SAID)) : undefined), [onBike, roaming, announce]);
  useEffect(() => {
    if (!onBike) return undefined;
    movedByHand.current = false;
    return watchIdleRecentre(window, {
      away: () => (!followNow.current && !seeAllNow.current) || movedByHand.current,
      panelOpen: () => document.querySelector(RIDE_PANEL_OPEN) !== null,
      // The cards and side menus close first, but never in accessibility mode (lib/idleRecentre.ts).
      closePanels: () => !accessModeNow.current && closeIdlePanels(document),
      recentre: () => {
        movedByHand.current = false;
        setFollow(true);
        setFollowReset((n) => n + 1);
      },
    });
  }, [onBike]);
  // A Detour row's Show on map in a ride or Roam (2026-10-28, as Find food's popup): the place and the rider framed in the
  // map the card, the side buttons and the bottom panel leave open, the map's turn kept. The ride has stopped following,
  // so the idle recentre above (or Where am I?) puts the map back on the rider. See everyone's view ends there, as a
  // move by hand ends it, or its next dot move would frame the riders again and the place would leave the screen.
  const stopEveryone = useRef<() => void>(() => {});
  const showOnRideMap = useCallback((point: LonLat) => {
    stopEveryone.current();
    requestAnimationFrame(() => {
      const map = mapRef.current;
      if (!map) return;
      const rider = rideRider.get()?.point ?? roamRider.get()?.point ?? null;
      const box = (selector: string) => document.querySelector(selector)?.getBoundingClientRect() ?? null;
      const padding = rideOpenPadding(map.getContainer().getBoundingClientRect(), box(".ride-middle"), box(".ride-rail"));
      const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      map.fitBounds(frameAround(rider ? [point, rider] : [point]), { padding, bearing: map.getBearing(), maxZoom: 17, duration: still ? 0 : 400 });
    });
  }, [rideRider, roamRider]);
  // See everyone (lib/seeEveryone.ts, Stephen 2026-10-30): the other riders' dots, framed with the rider on request
  // whenever other riders share their dots. While on, the idle recentre leaves the view be.
  const [rideDots, setRideDots] = useState<readonly LonLat[]>([]);
  const riderNow = useCallback(() => rideRider.get()?.point ?? roamRider.get()?.point ?? null, [rideRider, roamRider]);
  const everyone = useSeeEveryone({
    getMap,
    dots: rideDots,
    rider: riderNow,
    active: onBike,
    follow,
    onUnfollow: useCallback(() => setFollow(false), []),
    onBackToRider: useCallback(() => {
      movedByHand.current = false;
      setFollow(true);
      setFollowReset((n) => n + 1);
    }, []),
  });
  seeAllNow.current = everyone.on;
  stopEveryone.current = everyone.stop;
  // No ride is on at load: a ride's entry left by a reload is the page's own again.
  useEffect(() => forgetStaleRideEntry(window), []);
  // A ride left going when the page closed (lib/rideResume.ts): asked once at load. Resume starts it again from where
  // the rider is (the voice unlocked inside the press); its first fix past a stop asks which are done.
  // Not over a ride link opened to follow (Stephen 2026-10-30: "when a ride was in progress, it discarded the ride share
  // and asked to restart the ride"): the link is what the rider tapped, so it joins that ride; Resume would drop it.
  // Resume and Keep riding on a trip's share bike: from the bike, not the walk to its dock again (lib/dockWatch.ts
  // backOnBike). A Rebalance Ride with no dock chosen yet asks for it at its dock again.
  const onShareBike = (start: Pick<NonNullable<typeof rideStart>, "route" | "points" | "trip" | "planned">, bike: LeftBike | null) => {
    if (!bike || !start.trip) return {};
    if (start.trip.docked) return { undockedAt: bike.undockAt };
    if (!start.trip.shareDocks) return {};
    return { ...backOnBike({ route: start.route, points: start.points, trip: start.trip }, bike), ...(bike.dock ? { planned: start.planned ?? start.route } : {}) };
  };
  const [leftAsk, setLeftAsk] = useState(() => (SHARED_RIDE && SHARED_LEAD ? null : leftRide(VIA_MARKS, Date.now())));
  // A ride no press began (a broadcast's link, carryOn): kept until a click while riding or roaming unlocks the voice.
  const unlockVoiceOnTap = useRef(() => {
    const unlock = () => {
      if (!ridingNow.current && !roamingNow.current) return;
      document.removeEventListener("click", unlock, true);
      if (!window.speechSynthesis?.speaking) primeRideVoice(ridePrefsNow.current);
    };
    document.addEventListener("click", unlock, true);
  });
  // On a train trip, or just off its train, it carries on by itself instead (lib/carryOn.ts); not over a link just opened.
  const [carryOn, setCarryOn] = useState(() => leftAsk !== null && SHARED_ID === null && !ROAM_FOLLOW && leftCarriesOn(leftAsk, initialPlan.points, Date.now()));
  const resumeLeft = (_?: unknown, unlocked = false) => {
    const left = leftAsk;
    if (!left) return;
    // As beginRide: Resume waits for Ride mode's code (the voice unlocked silently meanwhile), its question still open
    // where the code cannot come.
    if (!RideMode.loaded()) {
      if (!unlocked) primeRideVoice(ridePrefs);
      afterRideCode("resume", () => rideLatest.current?.resume(undefined, unlocked));
      return;
    }
    if (!unlocked) startRideGesture(ridePrefs);
    setLeftAsk(null);
    endedRide.current = null;
    setRideEnded(null);
    // A trip's riding leg worked out again from the whole trip; past its line, the walk or train followed carries on.
    const leg = left.wholeTrip ? rideLegOf(left.route, left.points, left.loop) : null;
    const whole = { points: left.points, loop: left.loop, preset: left.preset, wholeTrip: true };
    // A Rebalance Ride's drop-off chosen before the reload: on to it, as Keep riding does (endRide), not the walk again.
    const docked = leg && left.docked ? left.docked : null;
    const legNow =
      leg && docked
        ? { route: docked.route, points: docked.points, loop: false, preset: leg.preset, trip: leg.trip ? { ...leg.trip, approach: null, docked: docked.name } : null, planned: left.route, past: null, whole }
        : leg
          ? { points: leg.points, loop: leg.loop, preset: leg.preset, trip: leg.trip, past: left.past ?? null, whole }
          : { trip: null, past: null, whole: null };
    // The trip's check (till its first boarding) and its stops left, as Start had them.
    tripStopsLeft.current = left.stopsLeft ?? null;
    tripCheck.current = checkTripOf(left.route, left.points);
    // Back within minutes of the page being put away (a phone reloads a page in the background): no "Already done?".
    const quiet = carryOn || resumesQuietly(left, Date.now());
    // Its figures carry on too (distance, time, climb), not from 0.
    setResumeStats(quiet ? (left.stats ?? null) : null);
    const resumed = { ...legNow, knownClosures: quiet || left.follows ? null : [] };
    setRideStart((before) => ({ ...left, ...resumed, ...onShareBike({ ...left, ...resumed }, left.bike ?? null), kept: true, startFirst: false, quiet, n: (before?.n ?? 0) + 1 }));
    keepLeftRide(left, VIA_MARKS, Date.now());
    // On a broadcast, followed or led: the ride is on it again, its dots, alerts and leader with it (lib/rideResume.ts).
    const on = resumedBroadcast(left);
    if (on) {
      const open = { answer: left.route, ride: true, own: on.own, id: on.id, lead: on.lead, secret: on.secret };
      sharedOpenNow.current = open;
      setSharedOpen(open);
      // The leader's Share live sends the same link again, under the token its key names (kept with the ride's answer).
      if (on.own && left.leads) {
        const link = left.leads;
        void rideOf(on.secret).then(async (ride) => {
          const token = ride ? consentFor(ride.id)?.token : undefined;
          // Only the token the link's key names leads it (an answer since forgotten would lead under another key).
          if (!token || (await leaderKey(token)) !== on.lead || sharedOpenNow.current !== open) return;
          const lead = { token, key: on.lead, secret: on.secret };
          leads.current.set(on.id, lead);
          rideLinkSent.current = { route: left.route, keep: shareKeep, link, lead, id: on.id };
        });
      }
    }
    setFollow(true);
    setRideView(null);
    setRiding(true);
  };
  rideLatest.current = { begin: beginRide, resume: resumeLeft };
  // No press unlocked its voice: the first tap on the ride does.
  useEffect(() => {
    if (!carryOn) return;
    unlockVoiceOnTap.current();
    resumeLeft(undefined, true);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps -- once, at load
  // Ride mode's code could not come (no signal, never kept): the question, for a second try.
  const carryTried = useRef(false);
  useEffect(() => {
    if (rideOpening === "resume") carryTried.current = true;
    else if (carryTried.current) setCarryOn(false);
  }, [rideOpening]);
  const dropLeft = () => {
    setLeftAsk(null);
    forgetLeftRide();
  };
  const undoEndRide = () => {
    const ended = endedRide.current;
    endedRide.current = null;
    // Keep riding: the Rebalance Ride is not a trip yet.
    if (rideEnded?.rebalance) restoreDay(rideEnded.rebalance.before);
    setRideEnded(null);
    if (!ended) return;
    // The plan End ride moved to where the rider was goes back, unless it has been edited since.
    if (ended.from && pointsRef.current === ended.from) edits.retract();
    startRideGesture(ridePrefs);
    setResumeStats(ended.stats);
    // A trip past its line carries on with the walk or train it was following; else from its line.
    setRideStart({ ...ended.start, ...onShareBike(ended.start, ended.bike), past: ended.past });
    tripStopsLeft.current = ended.stopsLeft;
    // The same shared ride, led under the same key: those following keep their leader.
    if (ended.shared) {
      sharedOpenNow.current = ended.shared;
      setSharedOpen(ended.shared);
    }
    if (ended.linkSent) {
      rideLinkSent.current = ended.linkSent;
      if (ended.linkSent.id && ended.linkSent.lead) leads.current.set(ended.linkSent.id, ended.linkSent.lead);
    }
    // A trip is kept whole again, as at its start (End ride forgot it), so switching apps after Undo still resumes.
    // Kept riding to a Rebalance Ride's chosen dock: the plan kept whole as at Start, with the dock and its ride.
    const start = ended.start;
    const docked = start.planned && start.trip?.docked ? { name: start.trip.docked, route: start.route, points: start.points } : null;
    const whole = start.whole ? { ...start, ...start.whole, ...(start.planned ? { route: start.planned } : {}), ...(docked ? { docked } : {}) } : start;
    if (start.kept) keepLeftRide({ ...whole, past: ended.past, bike: ended.bike, stopsLeft: ended.stopsLeft }, VIA_MARKS, Date.now());
    setFollow(true);
    setRideView(null);
    setRiding(true);
  };
  // Done on the ride's summary: in Go, Go is left empty for the next trip rather than the same ride set up again
  // (the owner, 2026-10-20); in Plan the plan stays to adjust. The focus goes to Go's place search or Plan's Start ride.
  const finishRide = () => {
    // Finish session on a Rebalance Ride: Go does not plan the next one by itself (the effect below).
    if (rideEnded?.rebalance) rebalanceFinished.current = true;
    endedRide.current = null;
    setRideEnded(null);
    if (mode === "go" && pointsRef.current.length > 0) {
      clearPlan();
      // Done shows the empty Go map, not Where to? opened on the last places (the audit's P14): the clear's move of
      // the focus to the search is dropped, and the focus goes to Go's start row once it shows.
      focusAfterRemove.current = null;
      if (document.activeElement instanceof HTMLElement && document.activeElement.closest(".go-search")) document.activeElement.blur();
      // With the location off the start row is no button: Settings, the bar's first, has it.
      window.requestAnimationFrame(() => (document.querySelector<HTMLElement>(".go-start-open") ?? document.querySelector<HTMLElement>(".go-menu"))?.focus());
    } else backToRideOpener();
    // Units switched during the ride (lib/units.ts switchUnitsInRide): the reload that brings the rest of the page
    // round too, now the ride is done.
    // A moment later, once the cleared plan is in the address (the hash is written by an effect after this render).
    reloadIfUnitsOwed();
  };
  // Do another trip, on a Rebalance Ride's summary (Stephen, 2026-11-07: "Instead of "go back" you start the next one"):
  // the trip counted, and the next Rebalance Ride planned from where this one ended, to Start ride from there.
  const anotherRebalance = () => {
    const ended = rideEnded?.rebalance;
    if (!ended) return;
    endedRide.current = null;
    setRideEnded(null);
    setFromHere((f) => [...f, ended.from]);
    // The summary goes: the focus to the route's heading in Go, else the plan's Start ride, and the next trip said.
    goFocusRoute.current = mode === "go";
    commit([ended.from], { ...rideRef.current, preset: "rebalance" });
    sendNow.current = true;
    setRouteAsk((n) => n + 1);
    announce(REBALANCE_NEXT_SAID);
    if (mode !== "go") backToRideOpener();
  };
  // Go on a Rebalance Ride with no plan: planned from where the rider is as soon as that is known, as choosing the ride
  // type does (choosePreset). Only as Go opens, the ride type is chosen or the location is found: never again after
  // Finish session empties Go, which ends the session.
  const goHereKind = goStart.kind;
  const rebalanceFinished = useRef(false);
  // A Go Rebalance Ride planned from the location by itself, before it is ridden: Go's look-ups again (a rough fix, the
  // page back in view after a while) move its start, as they move Go's start before a destination.
  const rebalanceFollows = useRef<() => boolean>(() => false);
  rebalanceFollows.current = () =>
    modeRef.current === "go" && rideRef.current.preset === "rebalance" && !onBikeNow.current && rideEnded === null && pointsRef.current.length === 1 && fromHere.includes(pointsRef.current[0]);
  const rebalanceFrom = useRef<(point: LonLat) => void>(() => {});
  rebalanceFrom.current = (point: LonLat) => {
    setFromHere((f) => [...f, point]);
    commit([point]);
  };
  useEffect(() => {
    // Another ride type or mode starts the session afresh.
    if (preset !== "rebalance" || mode !== "go") rebalanceFinished.current = false;
  }, [preset, mode]);
  useEffect(() => {
    const goAt = goStartRef.current;
    if (mode !== "go" || preset !== "rebalance" || riding || goAt.kind !== "here" || pointsRef.current.length > 0) return;
    if (rebalanceFinished.current) return;
    setFromHere((f) => [...f, goAt.point as LonLat]);
    commit([goAt.point as LonLat]);
  }, [mode, preset, goHereKind]); // eslint-disable-line react-hooks/exhaustive-deps -- only on those changes, as said above
  // Units switched during a ride or Roam (lib/units.ts switchUnitsInRide, or a late settings read): the reload owed
  // brings the rest of the page round (labels and figures made once at load) once the ride or Roam is over. A detour
  // ridden from Roam comes back to Roam, not here, so the reload waits for Roam's end (endRoam).
  function reloadIfUnitsOwed() {
    if (unitsReloadOwed()) window.setTimeout(() => window.location.reload(), 300);
  }
  // Roam (RoamMode.tsx): Go's one button while Go has no destination. The voice is unlocked inside the press (iOS).
  const startRoam = () => {
    goAsks.current += 1;
    // The location blocked (Go's look-up said so): Roam would only wait for it, so Go stays and says why (P11).
    const start = goStartRef.current;
    if (start.kind === "none" && start.why === "denied") {
      setNotice(ROAM_LOCATION_OFF);
      return;
    }
    startRideGesture(ridePrefs);
    endedRide.current = null;
    setRideEnded(null);
    setFollow(true);
    setRoamRider(null);
    setRoaming(true);
    announce(ROAM_STARTED);
  };
  // Broadcast from Roam (Stephen 2026-10-22: "have it as a tap within roam"): a link to a ride with no route, led by
  // the rider; those who open it follow the rider's dot. The share sheet opens inside the press (no await before it);
  // the rider leads only once the link was sent with its key. Answers what to say, "" for nothing.
  const [roamBroadcast, setRoamBroadcast] = useState<{ id: string; lead: string; leading: boolean; secret: string | null } | null>(() =>
    ROAM_FOLLOW ? { ...ROAM_FOLLOW, leading: false } : null,
  );
  // Following a Roam broadcast from a link without its key (lib/rideGroup.ts followsWithoutKey): Broadcast is not offered.
  const roamKeyless = followsWithoutKey(roamBroadcast);
  // `nav`: the sheet (or Broadcast's QR code, broadcastRoamQr). Following someone's Roam broadcast, their link is passed on.
  const broadcastRoam = async (nav: ShareNavigator | undefined = broadcastNav): Promise<string> => {
    // A QR hold passes its own `nav`: never said as copied after an earlier press's copy.
    sheetCopied.current = false;
    if (roamBroadcast && !roamBroadcast.leading) {
      // A link without its key is never passed on: those it reached could not see the leader either.
      if (roamKeyless) return BROADCAST_NO_KEY;
      const done = await shareLink(nav, { title: ROAM_BROADCAST_TITLE, text: ROAM_BROADCAST_TEXT, url: roamLink(window.location.origin, roamBroadcast.id, roamBroadcast.lead, roamBroadcast.secret) });
      if (done !== "shared") return done === "failed" && !canShare ? BROADCAST_RIDE_COPY_FAILED : shareSaidFor(done);
      return broadcastSaid("");
    }
    const mine = roamBroadcast?.leading ? roamBroadcast : null;
    const lead = mine ? leads.current.get(`roam|${mine.id}`) : leadPrep.current;
    if (!lead) return ROAM_BROADCAST_NOT_READY;
    const id = mine?.id ?? newSharedId();
    const done = await shareLink(nav, { title: ROAM_BROADCAST_TITLE, text: ROAM_BROADCAST_TEXT, url: roamLink(window.location.origin, id, lead.key, lead.secret) });
    if (done !== "shared") return done === "failed" && !canShare ? BROADCAST_RIDE_COPY_FAILED : shareSaidFor(done);
    // Again while leading: the sheet was the answer; a copy is said.
    if (mine) return broadcastSaid("");
    // Roam ended while the sheet was open: the link went out with the prepared lead, so the next broadcast gets a new one.
    if (!roamingNow.current) {
      prepareLead();
      return "";
    }
    const on = await rideOf(lead.secret);
    if (on) leadConsent(on.id, lead.token);
    leads.current.set(`roam|${id}`, lead);
    prepareLead();
    setRoamBroadcast({ id, lead: lead.key, leading: true, secret: lead.secret });
    return broadcastSaid(ROAM_BROADCAST_ON);
  };
  // Held in Roam: its link as a QR code (no Start: Roam is going).
  const broadcastRoamQr = async (): Promise<string> => {
    const got = { url: "" };
    const said = await broadcastRoam(keepsLink(got));
    if (!got.url) return said;
    setQrAsk({ link: got.url, start: null });
    return said === BROADCAST_COPIED ? "" : said;
  };
  const endRoam = () => {
    // The broadcast ends with the roam: its followers see the leader's dot go within two minutes.
    setRoamBroadcast((b) => (b?.leading ? null : b));
    setRoaming(false);
    setRoamRider(null);
    announce(ROAM_ENDED);
    // Back to Go's Menu, the first control of its bar (the Roam button is under it).
    window.setTimeout(() => document.querySelector<HTMLElement>(".go-menu")?.focus(), 0);
    reloadIfUnitsOwed();
  };
  // Roam's watch found the location blocked (or none to be had): back in Go, which says why in one line (P11),
  // rather than a Roam card looking for the road for ever.
  const roamLocationOff = (reason: "denied" | "insecure" | "unsupported") => {
    setRoamBroadcast((b) => (b?.leading ? null : b));
    setRoaming(false);
    setRoamRider(null);
    if (reason === "denied") setGoStart((s) => (s.kind === "here" ? s : { kind: "none", why: "denied" }));
    setNotice(reason === "denied" ? ROAM_LOCATION_OFF : LOCATE_MESSAGES[reason]);
    window.setTimeout(() => document.querySelector<HTMLElement>(".go-menu")?.focus(), 0);
    reloadIfUnitsOwed();
  };
  // Ride here from Roam's Detour: a route from where the rider is to the place, on Go's ride type and settings, ridden
  // as any ride is; its end comes back to Roam (endRide). Answers the words to say why not, or null once it started.
  const roamDetour = async (from: LonLat, place: { point: LonLat }): Promise<string | null> => {
    const asked: LonLat[] = [from, place.point];
    // A Bikeshare or transit ride type rides the detour as the default ride does (as the nearest search measures it),
    // never a dock or a train to a water fountain.
    const plain = twoPointsOnly(preset);
    const detourDials: Dials = plain
      ? rideNowDials(legDials(planDials, plainPreset(planDials, preset)))
      : rideNowDials(planDials);
    const result = await requestRoute(asked, plain ? plainPreset(planDials, preset) : preset, { dials: detourDials, routeOnly: true });
    if (!roamingNow.current) return null;
    if (!result.ok) return `${result.error.title}. ${result.error.message}`;
    if (!rideableRoute(result.route)) return rideTooLong(installState().ios);
    setRoaming(false);
    setRoamRider(null);
    beginRide(ridePrefs, false, { route: result.route, points: asked, roam: true });
    return null;
  };
  const roamingNow = useRef(roaming);
  roamingNow.current = roaming;
  // Open Reports on the summary, while 311 problems are still to report: closed as Done closes it, then Reports opens
  // with the focus on its heading. Back goes to Plan's Start ride, or Go's Menu (Go's plan is emptied, as Done empties
  // it, without the clear's move of the focus to Where to?).
  const rideEndReports = () => {
    endedRide.current = null;
    setRideEnded(null);
    const go = mode === "go";
    if (go && pointsRef.current.length > 0) {
      clearPlan();
      focusAfterRemove.current = null;
    }
    const opener = go ? document.querySelector<HTMLElement>(".go-menu") : rideOpener.current?.isConnected ? rideOpener.current : startRideRef.current;
    openView("suggest", opener);
  };
  // A new destination or a ride started while the summary is up: the summary goes, so Done can't clear the next trip
  // and Undo can't ride the old one over it (end review M1). The destination, by value: Go's start follows the rider.
  const summaryEnd = useRef<string | null>(null);
  const planEnd = points.length > 0 ? points[points.length - 1].join(",") : "";
  useEffect(() => {
    if (!rideEnded) {
      summaryEnd.current = null;
      return;
    }
    if (!riding && (summaryEnd.current === null || summaryEnd.current === planEnd)) {
      summaryEnd.current = planEnd;
      return;
    }
    summaryEnd.current = null;
    endedRide.current = null;
    setRideEnded(null);
  }, [planEnd, riding, rideEnded]);

  // The map frames a route in the part the panel does not cover.
  const framePadding = useCallback((): Frame => {
    const panel = panelRef.current?.getBoundingClientRect();
    // Go's tapped-spot card (GoSpotDialog.tsx), while open: its pins and a stop's card are kept clear of it too.
    const spotCard = document.querySelector<HTMLElement>("dialog.go-spot[open]")?.getBoundingClientRect();
    const plan = document.querySelector(".plan-map-bar")?.getBoundingClientRect();
    if (window.matchMedia(NARROW).matches) {
      // The attribution sits above the sheet on a phone (in Go beside the one scale, in Plan under two); leave room for
      // it too. Go's top bar covers the map's top: the route is framed below it, so neither end hides under it (the
      // 2026-11-12 backlog).
      const mapTop = mapRef.current?.getContainer().getBoundingClientRect().top ?? 0;
      const bar = document.querySelector(".go-top")?.getBoundingClientRect();
      // Plan's Save and Start buttons the same (the owner, 2026-12-24: the End pin opened under them).
      const over = bar ?? plan;
      const top = over && over.height > 0 ? Math.min(200, Math.max(40, over.bottom - mapTop + 24)) : 40;
      // Accessibility mode's bigger map controls (zoom, Map tools, the scale) on the right, and Go's column with Locate:
      // the route is framed clear of them (intuitiveness review, 2026-11-21: Map tools sat on the End pin).
      const tools = bar || document.documentElement.classList.contains(ACCESS_MODE_CLASS)
        ? document.querySelector(".maplibregl-ctrl-top-right")?.getBoundingClientRect()
        : null;
      const right = tools && tools.width > 0 ? Math.max(30, tools.width + 28) : 30;
      return { top, left: 30, right, bottom: Math.max(panel?.height ?? 0, (spotCard?.height ?? 0) - 50) + (bar ? 56 : 90) };
    }
    // On a wide screen the route is a card on the map's right, on every tab (styles.css, Plan on a wide screen): clear of it too.
    const out = panelRef.current?.querySelector<HTMLElement>(".planner-view > .route-section");
    const card = out && getComputedStyle(out).position === "fixed" ? out.getBoundingClientRect() : null;
    const right = Math.max(card && card.width > 0 ? window.innerWidth - card.left + 40 : 60, spotCard && spotCard.width > 0 ? window.innerWidth - spotCard.left + 40 : 0);
    // Plan's chart docked under the map (ElevationChart.tsx, .pc-dock): clear of it too.
    const dock = document.querySelector<HTMLElement>(".pc-dock");
    const docked = dock && getComputedStyle(dock).position === "fixed" ? dock.getBoundingClientRect() : null;
    const bottom = docked && docked.height > 0 ? window.innerHeight - docked.top + 30 : 60;
    // Clear of the Save and Start buttons over the map's top, taller with Large text, so no end hides under them.
    const top = Math.min(200, Math.max(60, (plan?.bottom ?? 0) + 48));
    return { top, bottom, right, left: (panel?.right ?? 0) + 40 };
  }, []);

  // On a phone, the map's bottom under the sheet: the map may move far enough for the area's edge to show above it.
  const coveredBelow = useCallback((): number => {
    if (!window.matchMedia(NARROW).matches) return 0;
    const panel = panelRef.current?.getBoundingClientRect();
    const map = mapRef.current?.getContainer().getBoundingClientRect();
    // A hidden panel (a ride) measures 0 and covers nothing.
    if (!panel || !map || panel.height === 0) return 0;
    return Math.max(0, map.bottom - Math.max(panel.top, map.top));
  }, []);

  // Copy link keeps full precision; when the rider's location or Home is in the plan it says so (review privacy-2).
  const linkNote = linkLocationNote(points, fromHere, myGo.home?.point ?? null);

  const stale = status.kind === "loading" || status.kind === "waiting";
  const shown = status.kind === "error" || status.kind === "confirm" ? null : route;
  // The trip whose zones its times are read in (lib/zones.ts), set before anything below says one: the ride's own line,
  // else the route shown, else the points so far.
  setTrip((((riding ? (rideView?.route ?? rideStart?.route) : null) ?? shown)?.geometry.coordinates as LonLat[] | undefined) ?? points);
  // The ride's own line, its re-plans and next legs too, never the plan's; a simulated ride has none.
  const riddenRoute = riding && !sim ? (rideView?.route ?? rideStart?.route) : null;
  useRideMaps(shown ? (shown.geometry.coordinates as LonLat[]) : null, riding, riddenRoute ? (riddenRoute.geometry.coordinates as LonLat[]) : null);
  // Go: the route shown is not the plan's any more (a new destination, stop, ride type or setting), its own still to come:
  // Start ride waits for that one. A route only planned again for the same plan (the ice level, a trip missed) can still
  // be started, and with no signal the last route can too, unless it goes somewhere else.
  const oldRoute = mode === "go" && !riding && shown !== null && (routedPoints !== points || (stale && planChanged(drawn, points, preset, planKey)));
  oldRouteNow.current = oldRoute;
  routeOnScreen.current = shown !== null;
  phoneRouteOnScreen.current = shown?.offline === true;
  // Offline, a planner out of reach is said once, in the error box with its Try again (lib/api.ts routeErrorShown).
  const offlineError = appStatus.offline && status.kind === "error" && status.error.kind === "network";
  // Send feedback's place-free details (lib/feedback.ts), worked out at Send.
  const detailsForFeedback = () =>
    feedbackDetails({ userAgent: navigator.userAgent, rideType: preset, language: language(), mode, nativeApp: findShell() !== null });
  // The server's own line while something is down (lib/serverStatus.ts): asked again when a plan fails.
  const serverLine = useServerStatusLine(status.kind === "error", announce, appStatus.offline);
  // A broadcast link opened on a phone goes straight into Ride mode, the leader's dot on its map (lib/rideGroup.ts
  // opensIntoRide): a route's broadcast starts its ride as Start's press does (no closure check: the leader's, Stephen
  // 2026-10-26); a Roam broadcast starts Roam. Judged
  // once, when the link is first ready: a ride already going or the Resume question then, and it never starts later.
  // Started without a press, so the voice is unlocked by the first tap after (iOS), unless it is already speaking.
  const autoRode = useRef(false);
  /** Until when a followed ride may still start by itself (30 s from its first try, our default, unmeasured): 0 before
   *  that, 1 once a ride has begun, so it never starts later under a rider who has moved on. */
  const autoStartBy = useRef(0);
  // Joining a broadcast (lib/broadcastJoin.ts, Stephen 2026-10-28): once its link has started the ride, one big sheet
  // offers its route as a GPX file, and to Garmin and Wahoo where connected. Once per joined ride, kept on this device;
  // shown only while that ride goes.
  const [joinAsk, setJoinAsk] = useState<JoinAsk | null>(null);
  // Made once the connections are read, shown once the ride is up.
  const [joinPending, setJoinPending] = useState<{ key: string; ask: JoinAsk } | null>(null);
  // One screen, not two (Stephen 2026-10-30): from offering the sheet until it is up (or not shown), the group's
  // "Show me as a dot?" waits (RideGroup's askHeld), then asks with the sheet's route and buttons (RideGroup's join).
  const [joinHeld, setJoinHeld] = useState(false);
  // Held from the offer until the sheet is up, even when its connections are read before the ride is: the question
  // never opens without the route (the v0.15.1 review). A ride that ends lets go of it, and of a sheet still to come.
  const joinRode = useRef(false);
  // Rides ended so far: an offer whose connections come back after its ride ended is dropped (the v0.15.1 review).
  const ridesEnded = useRef(0);
  useEffect(() => {
    const ended = joinRode.current && !riding;
    joinRode.current = riding;
    if (!riding) setJoinAsk(null);
    if (ended) {
      ridesEnded.current += 1;
      setJoinHeld(false);
      setJoinPending(null);
    }
    if (!joinPending || !riding) return;
    setJoinPending(null);
    const store = browserStore();
    if (!showJoin({ following: true, started: riding, shownBefore: joinShown(joinPending.key, store, Date.now()), actions: joinPending.ask.actions.length })) {
      setJoinHeld(false);
      return;
    }
    keepJoinShown(joinPending.key, store, Date.now());
    setJoinAsk(joinPending.ask);
  }, [riding, joinPending]);
  const offerJoin = (key: string, route: RouteResponse, name: string | undefined) => {
    if (joinShown(key, browserStore(), Date.now())) return;
    // Connections are asked only of a rider who may have one (not when the server said signed out).
    const asks = !(meRef.current !== NO_ME && !meRef.current.signed_in);
    setJoinHeld(true);
    const ride = ridesEnded.current;
    void Promise.all(asks ? [readGarmin(origin), readWahoo(origin)] : [undefined, undefined])
      .then(([garmin, wahoo]) => {
        // Its ride ended meanwhile: the ended ride let go of the hold, and the next ride is not this one.
        if (ride !== ridesEnded.current) return;
        const actions = joinActions({ canHandFile: canSendToGarmin(), garmin, wahoo });
        setJoinPending({ key, ask: { title: joinTitle(name), line: joinLine(route), actions } });
      })
      .catch(() => ride === ridesEnded.current && setJoinHeld(false));
  };
  const closeJoin = () => {
    setJoinAsk(null);
    setJoinHeld(false);
  };
  const joinAction = (action: JoinAction, said: Said) => {
    if (action === "gpx") downloadRoute(said);
    else if (action === "garmin") sendToGarminRoute(said);
    else sendToWahooRoute(said);
  };
  const sharedFollow = sharedOpen?.ride === true && !!sharedOpen.lead && !sharedOpen.own && shown === sharedOpen.answer && !stale && !oldRoute && rideableRoute(shown);
  const roamFollow = roamBroadcast !== null && !roamBroadcast.leading;
  useEffect(() => {
    const ready = sharedFollow || roamFollow;
    if (!ready || autoRode.current) return;
    autoRode.current = true;
    if (autoStartBy.current && Date.now() >= autoStartBy.current) return;
    // A link without its ride key (an old v0.14 link, or one a chat app cut short) never shows the leader: said in
    // place of Following the leader live, and RideGroup asks no dot question (lib/rideGroup.ts followsWithoutKey).
    const keyless = followsWithoutKey(sharedFollow ? (sharedOpen ? { leading: false, secret: sharedOpen.secret } : null) : roamBroadcast);
    if (!opensIntoRide({ phone: looksLikePhone(), onBike, resumeAsked: leftAsk !== null })) {
      if (keyless) {
        setSharedNote(BROADCAST_NO_KEY);
        announce(BROADCAST_NO_KEY);
      }
      return;
    }
    if (sharedFollow) autoStartBy.current ||= Date.now() + 30_000;
    unlockVoiceOnTap.current();
    if (sharedFollow) {
      startRideNoted(keyless ? BROADCAST_NO_KEY : BROADCAST_FOLLOWING);
      // No join sheet for a link without its key: it would say what the note says, and mark the ride's sheet shown,
      // so the leader's link sent again with its key would open without one.
      if (!keyless && sharedOpen?.id && sharedOpen.lead) offerJoin(joinKey(sharedOpen.id, sharedOpen.lead), sharedOpen.answer, sharedOpen.name);
    } else {
      startRoam();
      // After "Roaming.", as the ride screen says its start note.
      window.setTimeout(() => roamingNow.current && announce(keyless ? BROADCAST_NO_KEY : BROADCAST_FOLLOWING), START_NOTE_MS);
    }
  }, [sharedFollow, roamFollow]);
  // Light times on the route (lib/lightTimes.ts): near dawn or dusk, where the rider will be at each, leaving now
  // (or at Plan's start time).
  // The clock runs only with a route shown, outside a ride; the same marks are kept while nothing they say changed.
  const minute = useMinute(shown !== null && !riding && (mode === "plan" || mode === "go"));
  const lightKept = useRef<LightMark[]>([]);
  // Plan's start time (lib/startTime.ts): the marks and the arrival are for leaving then, not now.
  const startsMs = mode === "plan" ? startMs(planDials.startAt) : null;
  const light = useMemo(() => {
    const next = routeLightMarks(shown, startsMs ?? minute, startsMs !== null ? null : (dials.when ?? null));
    if (!sameLightMarks(lightKept.current, next)) lightKept.current = next;
    return lightKept.current;
  }, [shown, minute, dials.when, startsMs]);
  // The beach path (lib/beaches.ts; the owner, 2026-11-23): on a route that rides it, ride it at low tide, with that
  // day's low tides at the nearest NOAA station (lib/tides.ts), fetched only then.
  const beachAlong = useMemo(() => (shown ? beachAlongRoute(shown.geometry.coordinates, beachData) : null), [shown, beachData]);
  const [tideData, setTideData] = useState<TideData | null>(null);
  useEffect(() => {
    if (beachAlong && !tideData) void loadTides(tidesUrl).then(setTideData);
  }, [beachAlong, tideData]);
  const beachText = useMemo(() => {
    if (!beachAlong) return null;
    const station = tideData ? nearestStation(tideData, beachAlong.at) : null;
    const day = new Date(startsMs ?? minute);
    return beachNote(beachAlong, tideData && station ? lowTidesOn(tideData, station, day) : null);
  }, [beachAlong, tideData, startsMs, minute]);
  // The route's arrival leaving now (or at Plan's start time), after its time in Go and Plan (lib/arrival.ts), on the same minute's clock.
  const arriveMs = leaveNowArriveMs(shown, startsMs ?? minute, startsMs !== null ? null : (dials.when ?? null));
  // Weather along the route (lib/weather.ts, Stephen 2026-10-24): the NWS alerts and rain coming, leaving now, shown
  // with the route's warnings in Go and Plan; checked when the route changes and every 10 minutes while it shows. Not
  // for a plan set to another time (its When): the forecast is for leaving now.
  // Plan's start time within the forecast's 48 hours is checked for then (the ride weather plan, 2026-12-03): each
  // point's seconds count from now.
  const startInS = startsMs !== null ? Math.round((startsMs - Date.now()) / 1000) : 0;
  const weatherKey = shown !== null && !riding && (mode === "plan" || mode === "go") && !dials.when && startInS >= 0 && startInS < 40 * 3600 ? `${lineKey(shown.geometry.coordinates)}@${startsMs ?? "now"}` : null;
  const weather = useWeather(
    weatherKey,
    () => {
      if (!shown || !(shown.duration_s > 0)) return null;
      const sent = weatherPoints(shown.geometry.coordinates, 0, shown.distance_m / shown.duration_s);
      return startInS > 0 ? { ...sent, points: sent.points.map(([lon, lat, s]) => [lon, lat, Math.min(48 * 3600, s + startInS)] as [number, number, number]) } : sent;
    },
    ROUTE_WEATHER_MS,
  );
  // The ride weather sheet (WeatherSheet.tsx, Stephen 2026-12-03): the route's hours from yesterday to two days ahead,
  // so the sheet's Leaving time moves without asking again; its line takes the weather lines' place before Start.
  const sheetPace = shown && shown.duration_s > 0 ? shown.distance_m / shown.duration_s : 0;
  // As the weather lines are (weatherKey): not for a time-of-week traffic plan, nor a start past or over 40 hours ahead.
  const hoursKey = weatherKey !== null && shown !== null ? lineKey(shown.geometry.coordinates) : null;
  // Its reckoning (lib/rideWeather.ts) loads at first use, kept out of the first load (lib/sizeBudgetPlugin.mjs).
  const [wxLib, setWxLib] = useState<typeof import("./lib/rideWeather.ts") | null>(null);
  useEffect(() => {
    if (hoursKey !== null && wxLib === null) void import("./lib/rideWeather.ts").then((m) => setWxLib(m));
  }, [hoursKey, wxLib]);
  const sheetPoints = useMemo(() => (wxLib && shown && sheetPace > 0 ? wxLib.linePoints(shown.geometry.coordinates, sheetPace) : []), [wxLib, shown, sheetPace]);
  const sheetShore = useMemo(() => (wxLib && shown ? wxLib.shorePoints(shown.geometry.coordinates) : []), [wxLib, shown]);
  const rideHours = useRideHours(wxLib ? hoursKey : null, () => sheetPoints, () => sheetShore);
  const [weatherSheetOpen, setWeatherSheetOpen] = useState(false);
  const closeWeatherSheet = useCallback(() => setWeatherSheetOpen(false), []);
  const leadSheet = useMemo(() => (wxLib && rideHours.hours && sheetPoints.length > 0 ? wxLib.rideWeather(rideHours.hours, sheetPoints, startsMs ?? minute, sheetPace, weather?.alerts ?? NO_ALERTS) : null), [wxLib, rideHours.hours, sheetPoints, startsMs, minute, sheetPace, weather]);
  const leadTemp = wxLib && rideHours.hours && sheetPoints.length > 0 ? wxLib.startTemp(rideHours.hours, sheetPoints, startsMs ?? minute) : null;
  // How likely ice or snow is on this ride, held (lib/winterRoute.ts holdWinter): read only before a ride, so a ride
  // keeps what it started with.
  const winterNow = wxLib && leadSheet ? wxLib.winterLevel(leadSheet, shown?.winter_reports) : null;
  const winterArea = areaOf(points[0]);
  // The weather is the route shown's: held for where that route starts, not for the plan's own start, which a clear or
  // a new start moves while the route is still on the screen.
  const winterHeldFor = areaOf(routedPoints[0]);
  const winterRide = String(startsMs ?? "now");
  // No weather for this plan (a time-of-week plan, a start past the forecast): nothing held, so nothing asked unseen.
  const noWeather = shown !== null && !riding && weatherKey === null;
  useEffect(() => {
    // The route still shown is not the plan just answered for: its weather changes nothing.
    const settled = iceSettled.current.has(points);
    if (settled && routedPoints !== points) return;
    if (noWeather) setWinterHeld(null);
    else if (wxLib && leadSheet) setWinterHeld((held) => wxLib.holdWinter(held, winterNow, winterHeldFor, Date.now(), winterRide, settled));
  }, [wxLib, leadSheet, winterNow, winterHeldFor, winterRide, noWeather, points, routedPoints]);
  // A saved route or assistant's draft shown as saved, on a day with possible ice or snow it was not planned for (the
  // owner, 2026-12-11: "ask if there's a winter penalty. It can use the same vias and adjust."): the ice card shows it
  // not adjusted, Off pressed (IceCard onAdjust), and its Full or Reduced plans it again with its own via points at that
  // mode's level (the owner, 2026-12-11: "Adjust for ice should do the full reduced off"). A fixed route and an opened
  // file are asked too ("Offer it even if gpx locked"): a file followed, by the rules or exactly, whenever a level is
  // held, its line never priced for ice. Not a shared ride, whose line is the leader's, nor Plan's Use kept route, nor a
  // ride. Asked by the level held, not the mode: Off chosen earlier this visit still offers Full and Reduced.
  // After `shown` and `stale`, which fileShown reads.
  const savedStand = savedShown.current;
  const heldLevel = iceLevelFor(winterHeld, "full", points[0], Date.now());
  const savedIceAsk =
    !riding &&
    sharedOpen?.ride !== true &&
    ((savedStand !== null && !savedStand.once && savedStand.key === routedKey.current && savedNeedsIce(savedStand.answer.ice, heldLevel)) ||
      (imported !== null && fileNeedsIce(fileShown(), heldLevel)) ||
      // A long plan settled before it started (IceFirstDialog.tsx), not priced for ice.
      (iceSettled.current.has(points) && routedPoints === points && heldLevel !== undefined && !!shown && !shown.ice));
  const iceCardShown = winterHeld !== null && winterHeld.area === winterArea;
  // Why the card shows (the owner, 2026-12-07: "Add more description as to why that rating"): the weather's readings,
  // then riders' reports on this route.
  // Three lines at most, riders' reports kept (the card was trimmed, 2026-12-07).
  const iceWhy = useMemo(() => (shown?.winter_reports ? [...(leadSheet?.winterWhy ?? []).slice(0, 2), t("Riders reported snow or ice on this route today or yesterday.")] : (leadSheet?.winterWhy ?? [])), [leadSheet, shown?.winter_reports]);
  // The card stays while the weather line is read again for a new line, so its switch keeps the focus.
  const weatherLead =
    (wxLib && leadSheet) || iceCardShown ? (
      <>
        {wxLib && leadSheet && <WeatherLead line={wxLib.leadLine(leadSheet)} temp={leadTemp === null ? null : wxLib.formatTemp(leadTemp)} urgent={(leadSheet.issues[0]?.rank ?? 99) <= 2} onOpen={() => setWeatherSheetOpen(true)} />}
        {/* Go says it with its warnings (RoutePanel.tsx). */}
        {mode !== "go" && <WeatherLines report={weather} riding={false} now={minute} part="unchecked" />}
        {iceCardShown && <IceCard mode={iceMode} route={shown} why={iceWhy} onMode={savedIceAsk ? loadedIceMode : iceOff} onAdjust={savedIceAsk ? adjustForIce : undefined} />}
      </>
    ) : null;
  // Share as image (ShareCardDialog, lib/shareCard.ts), a choice of Plan's Share: the route shown, the rider's
  // Home (an end or stop there is cut out of the image unless the rider unchecks it), and an opened file's own name.
  const [shareCardOpen, setShareCardOpen] = useState(false);
  const verbatimTrack = !importEdited ? imported?.verbatim?.track : undefined;
  const verbatimEnds = useMemo<LonLat[]>(
    () => (verbatimTrack && verbatimTrack.length > 0 ? [verbatimTrack[0], verbatimTrack[verbatimTrack.length - 1]].map(([lon, lat]) => [lon, lat] as LonLat) : []),
    [verbatimTrack],
  );
  const shareCardSource = useMemo<ShareCardSource | null>(
    () =>
      shown
        ? {
            line: shown.geometry.coordinates,
            points: routedPoints,
            home: myGo.home,
            name: imported?.name ?? null,
            distanceM: shown.distance_m,
            climbM: shown.climb_m ?? null,
            profile: usableProfile(shown),
            // An unedited opened file is shared as its own track: its ends are checked for Home too.
            homeCheck: verbatimEnds,
          }
        : null,
    [shown, routedPoints, myGo.home, imported?.name, verbatimEnds],
  );
  // Go, a ride, or the route gone closes it for good, so it does not open again on its own.
  useEffect(() => {
    if (mode === "go" || riding || !shown) setShareCardOpen(false);
  }, [mode, riding, shown]);
  const shareCardSettled = (!!imported?.verbatim && !importEdited) || (!!shown && !stale && routedPoints === points);
  // Go's Bikeshare options (lib/bikeshareOptions.ts): the first answer's list, kept for the trip, since a
  // re-plan of one option answers with that pair only.
  const [keptOptions, setKeptOptions] = useState<KeptOptions | null>(null);
  useEffect(() => {
    setKeptOptions((kept) => keepOptions(kept, bikeshareOf(route), optionsKey(routedPoints, route?.preset ?? "")));
  }, [route, routedPoints]);
  // An e-bike left outside a dock, picked for one destination, is not carried to the next (it costs extra).
  const endingFor = useRef<{ end: LonLat; ending: Ending | undefined } | null>(null);
  useEffect(() => {
    if (points.length < 2) return;
    const end = points[points.length - 1];
    const lapses = mode === "go" && endingLapses(endingFor.current, end);
    endingFor.current = { end, ending: lapses ? "dock" : dials.ending };
    if (lapses) setDials((d) => ({ ...d, ending: "dock" }));
  }, [points, dials.ending, mode]);
  // Novice and Nervous where only a busy road connects (v0.7.0): both transit trips found in the background, so they
  // show beside the bike route unasked, each with its time; a later route's offer asks again. One after the other, and a
  // busy planner is asked once more after its Retry-After: both at once, its small pool refused the second (v0.48.2).
  const [noviceTrips, setNoviceTrips] = useState<{ key: string; trips: Partial<Record<PresetId, NoviceTrip>> } | null>(null);
  const noviceKey = noviceOfferShown(shown, preset) ? JSON.stringify(routedPoints) : null;
  useEffect(() => {
    if (noviceKey === null) return;
    const ends = noviceTripPoints(routedPoints);
    const found = (id: PresetId, trip: NoviceTrip) =>
      setNoviceTrips((was) => (was?.key === noviceKey ? { key: noviceKey, trips: { ...was.trips, [id]: trip } } : was));
    setNoviceTrips({ key: noviceKey, trips: {} });
    let live = true;
    void (async () => {
      for (const choice of NOVICE_TRANSIT_CHOICES) {
        // The busy stretch's ends (v0.11.0): each trip also tries hopping past it on a train or bus.
        const answer = await askTwice(() => requestRoute(ends, choice.preset, { dials: noviceTransitDials(choice.preset, noviceHopOf(shown)) }), () => live);
        if (!live) return;
        found(choice.preset, noviceTripOf(answer));
      }
    })();
    return () => {
      live = false;
    };
    // routedPoints is in noviceKey.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [noviceKey]);
  const noviceTripsShown = noviceTrips && noviceTrips.key === noviceKey ? noviceTrips.trips : undefined;
  const goOptions =
    mode === "go" && usesBikeshare(preset) && shown && keptOptions && keptOptions.key === optionsKey(points, preset) && keptOptions.options.length > 1
      ? keptOptions.options
      : null;
  const pickOption = (index: number) => {
    const option = goOptions?.[index];
    // The one already planned: nothing to re-plan.
    if (!option || index === pickedOption(goOptions, bikeshareOf(shown))) return;
    if (replaysFirst(option)) {
      // A free e-bike: the first answer, shown again as it was (asking again could plan another bike or a
      // dock). Only for the plan it answered; else it is not re-planned, and that is said.
      const first = firstAnswer.current;
      if (!first || first.trip !== optionsKey(points, preset) || first.key !== sentPlanKey(points, preset, withStations({ ...planDials, ending: option.ending }, FIRST_ANSWER_PINS))) {
        // Shown and said (Go's notice), so the option is plainly not re-planned.
        setNotice(stationlessUnavailable(placeLetter(index)));
        return;
      }
      replayAsked.current = first.key;
      setStationPins(FIRST_ANSWER_PINS);
      setDials((d) => ({ ...d, ending: option.ending }));
      announce(optionReplaySaid(placeLetter(index), option));
      return;
    }
    setStationPins(optionPins(option, points));
    setDials((d) => ({ ...d, ending: option.ending }));
    announce(optionSaid(placeLetter(index), option));
  };
  // A new answer: the Keep button's line was about the route before it.
  useEffect(() => setKeepSpoken({ text: "", count: 0 }), [answer]);
  // The water and restrooms along the route shown, in riding order: the route's "Water and restrooms" fold.
  // It is route data, not map clutter, so it is listed with the map layer off too (review of PR #96); the
  // layer's two filters still apply. The file is loaded once a route is shown.
  const routeShown = shown !== null;
  useEffect(() => {
    if (routeShown) void ensureWater();
  }, [routeShown, ensureWater]);
  const waterAlong = useMemo(
    () =>
      waterData && shown
        ? waterAlongRoute(shown.geometry.coordinates, waterData.filter((p) => waterVisible(p, waterPrefs)))
        : null,
    [waterData, waterPrefs, shown],
  );
  const intervals = useIntervals(getMap, intervalsShown);
  const intervalsDrawn = useMemo(() => (intervals.data ? intervalsAtLeast(intervals.data, intervalsMinutes) : null), [intervals.data, intervalsMinutes]);
  const climbs = useClimbs(getMap, climbsOn, climbsFrom, shown?.geometry.coordinates ?? null, roadInfo?.point ?? null);
  // The Climbs layer in words: the climbs the route rides, in riding order.
  const climbsAlong = useMemo(
    () =>
      climbs.byRoute && shown
        ? climbsAlongRoute(shown.geometry.coordinates, climbs.byRoute).filter((item) => climbShown(item.climb, climbsFrom, hidingBusyClimbs, trailClimbsShown))
        : null,
    [climbs.byRoute, shown, climbsFrom, hidingBusyClimbs, trailClimbsShown],
  );
  // Find food (lib/food.ts; FOOD-SEARCH, owner 2026-10-11): a map search by cuisine or name (blank for all
  // food), near the rider (the whole area, the default) or in the map's view. A search loads the map's squares
  // it needs (app/foodData.ts). The results are worked out again when the route changes, so each detour is off the
  // route shown (and the list is sorted by it); without a route, by distance from the rider's location where
  // the app has one (the owner, 2026-10-18), else from the map's center where the search was made.
  const [foodQuery, setFoodQuery] = useState("");
  const [foodScope, setFoodScope] = useState<FoodScope>("near");
  // The rider moved the map since the list was found: Search this area is offered.
  const [foodMoved, setFoodMoved] = useState(false);
  // Show on map from the Food popup on a phone (the owner, 2026-10-28): the popup closes so the map shows, and its
  // lettered pins stay on the map until another sheet opens; the Eat chip then opens the same list again, with
  // Search this area once the rider has moved the map.
  const [foodPinsKept, setFoodPinsKept] = useState(false);
  const foodListKept = useRef(false);
  const [foodAsked, setFoodAsked] = useState<{ query: string; scope: FoodScope; bounds: Bounds | null; centre: LonLat; fromRider: boolean; n: number } | null>(null);
  const [foodCount, setFoodCount] = useState(FOOD_PAGE);
  const [foodBusy, setFoodBusy] = useState(false);
  const [foodStatus, setFoodStatus] = useState("");
  const foodTimer = useRef<number | undefined>(undefined);
  // Cleared and set again a moment later, so the same words twice are said twice (as sayNearest).
  const sayFood = (text: string) => {
    window.clearTimeout(foodTimer.current);
    setFoodStatus("");
    foodTimer.current = window.setTimeout(() => setFoodStatus(text), 150);
    // Its own status line is in the Food sheet; out of it, the app's region says it.
    if (!(viewNow.current === "food" && panelOpen)) announce(text);
  };
  const foodRoute = useMemo(() => routeForDetour(shown), [shown]);
  nearestRoute.current = foodRoute;
  // A Water sheet list ranked by detour is for the route it was found on: a new route puts it away.
  useEffect(() => {
    setNearestList((list) => (list?.items[0]?.detour ? null : list));
  }, [foodRoute]);
  const foodSearch = useMemo(() => foodAsked && { ...foodAsked, route: foodRoute }, [foodAsked, foodRoute]);
  const [foodFound, setFoodFound] = useState<(FoodFound & { search: typeof foodSearch }) | null>(null);
  const foodAll = foodFound?.results ?? null;
  // The Grocery chip's stores (lib/grocery.ts), listed in place of the places to eat until the next search.
  const [grocery, setGrocery] = useState<FoodResult[] | null>(null);
  const groceryShown = useRef(false);
  groceryShown.current = grocery !== null;
  const foodPage = useMemo(() => foodAll?.slice(0, foodCount) ?? null, [foodAll, foodCount]);
  const foodResults = grocery ?? foodPage;
  // The latest search wins: a chip tapped while the opening search is still loading is not lost.
  const foodSeq = useRef(0);
  // The search (its `n`) and the route the status line last spoke for: not said again for Show more, or for the same
  // words from where the rider is now.
  const foodSaid = useRef<{ n: number; route: RouteForDetour | null } | null>(null);
  useEffect(() => {
    if (!foodSearch) return;
    // The next page's too, so Show more has them.
    const want = foodCount + FOOD_PAGE;
    const more = foodFound?.search === foodSearch;
    if (more && (foodFound.total === foodFound.results.length || foodFound.results.length >= want)) return;
    let off = false;
    void findFood(foodSearch, want).then((found) => {
      if (off) return;
      if (foodSeq.current === foodSearch.n) setFoodBusy(false);
      if (!found || found.empty) {
        if (more) return;
        setFoodFound(null);
        if (!groceryShown.current) sayFood(found ? NO_FOOD_DATA : FOOD_NOT_LOADED);
        return;
      }
      setFoodFound({ ...found, search: foodSearch });
      const { n, route } = foodSearch;
      // The stores' own words stand while they are listed.
      if (groceryShown.current || (foodSaid.current?.n === n && foodSaid.current.route === route)) return;
      foodSaid.current = { n, route };
      // The rows shown are the page's first few until its Show more (lib/foodFinder.ts foodRowsShown), so that is the count said.
      sayFood(foodFoundSaid(foodSearch.query, foodSearch.scope, found.total, foodRowsShown(Math.min(foodCount, found.results.length), false), route !== null, foodSearch.fromRider));
    });
    return () => {
      off = true;
    };
    // `foodFound` is what this effect sets.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [foodSearch, foodCount]);
  // A list "near you" is from where the rider is now, not where the app last looked (the owner, 2026-10-18: "I was
  // trying to find food when there was no route yet" and the location did not update). Where the app already has a
  // location, an opening or a search shows its list from it at once and asks once more (one look-up, never a watch:
  // OWNER-DECISIONS 395); a new place answers with the list again from there. With none yet, nothing is asked: the
  // map's center stands in, as before. Go's start (the location, before a destination) moves with it.
  const lastHere = (): LonLat | null => here?.point ?? (goStartRef.current.kind === "here" ? goStartRef.current.point : null);
  const freshHere = async (): Promise<LonLat | null> => {
    const press = gate.begin();
    if (press === null) return null;
    setLocating(true);
    const result = await locate(geoEnv);
    if (!gate.finish(press)) return null;
    setLocating(false);
    // A Go destination that found the gate busy waits on this look-up: its answer settles it, as the others' do.
    if (goWaiting()) {
      settleGoWaiting(result);
      return result.ok && insideCoverage(result.fix.point) ? result.fix.point : null;
    }
    if (!result.ok || !insideCoverage(result.fix.point)) return null;
    // A plan's located start keeps its own fix: its note and accuracy circle are that point's.
    if (!(here && pointsRef.current.includes(here.point))) setHere(result.fix);
    if (goStartRef.current.kind === "here" && pointsRef.current.length === 0) setGoStart(goHereStart(result.fix.point));
    return result.fix.point;
  };
  // Only with no route (a route's lists go by least detour off it) and outside a ride (whose watch has the location).
  const freshWanted = () => nearestRoute.current === null && !ridingNow.current;
  const searchFoodNow = async (asked?: string, scope: FoodScope = foodScope) => {
    const seq = ++foodSeq.current;
    const query = asked ?? foodQuery;
    // A new list is for the map as it is now: Search this area waits for the next move.
    setFoodMoved(false);
    if (isGroceryQuery(query)) {
      void searchGrocery(seq);
      return;
    }
    setGrocery(null);
    setFoodBusy(true);
    const map = mapRef.current;
    const b = map?.getBounds();
    const c = map?.getCenter();
    // From the rider where the app has a location (Go's fix, or the GPS dot), as the place sheets do.
    const fix = lastHere();
    setFoodCount(FOOD_PAGE);
    setFoodAsked({
      query,
      scope,
      bounds: b ? [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()] : null,
      centre: fix ?? (c ? [c.lng, c.lat] : [(COVERAGE_BBOX[0] + COVERAGE_BBOX[2]) / 2, (COVERAGE_BBOX[1] + COVERAGE_BBOX[3]) / 2]),
      fromRider: fix !== null,
      n: seq,
    });
    // Near you: the list again from where the rider is now, once the look-up answers (whichever search asked it: a
    // second one while it is under way finds the gate busy and is answered by the first's).
    if (fix === null || scope !== "near" || !freshWanted()) return;
    const now = await freshHere();
    if (!now || haversineM(now, fix) < MOVED_M || viewNow.current !== "food") return;
    setFoodAsked((asked) => {
      if (asked?.scope !== "near" || !asked.fromRider) return asked;
      // The same `n`: shown again, not said again (foodSaid).
      return { ...asked, centre: now };
    });
  };
  // The Grocery chip (the owner, 2026-10-28), or its words typed: the grocery stores nearest the route's start (Go's
  // start, the rider's location or the start typed in; Plan's first point), from the geocoder's supermarket search
  // biased there, nearest first (lib/grocery.ts). One request, through the page's one geocoder gate.
  const searchGrocery = async (seq: number) => {
    const start = goSearchOrigin();
    const c = mapRef.current?.getCenter();
    const origin: LonLat | undefined = start ?? (c ? [c.lng, c.lat] : undefined);
    if (!origin) return;
    // With a plan its first point is the start (the location or not); before one, Go's start is the rider's location.
    const from: GroceryFrom = !start ? "centre" : pointsRef.current.length > 0 ? "start" : "rider";
    setFoodBusy(true);
    sayFood(GROCERY_LOOKING);
    const answer = await geoGate.run(() => fetchPlaces(searchUrl(GROCERY_QUERY, startBiasPoint(origin) ?? searchBias(), MAX_DETOUR_SEARCH))).catch(() => null);
    if (seq !== foodSeq.current) return;
    setFoodBusy(false);
    if (!answer?.ok) {
      // No stores, not the places to eat again: the line above says why.
      setGrocery([]);
      sayFood(GROCERY_UNAVAILABLE);
      return;
    }
    const found = groceryResults(answer.places, origin, from);
    setGrocery(found);
    sayFood(groceryFoundSaid(found.length, from));
  };
  // Opening the Food sheet with nothing typed shows all food at once (the owner, 2026-10-18: "when searching
  // for food, all food should be shown up"), so a hungry rider needs no typing; each opening is from where the
  // rider is then. Each opening is near the rider again; the map's view is Search this area's, once the map is moved.
  useEffect(() => {
    if (view !== "planner") setFoodPinsKept(false);
    if (view !== "planner" && view !== "food") foodListKept.current = false;
    if (!(view === "food" && panelOpen)) return;
    // Back from Show on map: the same list, as it was.
    if (foodListKept.current) {
      foodListKept.current = false;
      return;
    }
    setFoodScope("near");
    setFoodMoved(false);
    if (!foodQuery.trim()) void searchFoodNow("", "near");
    // Only on opening the sheet.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view, panelOpen]);
  // Search this area (the 2026-10-28 audit, P7, in place of the Near you / In the map view radios): offered once the
  // rider moves the map themselves while the sheet is open (a move with an originalEvent: a drag, a pinch, a zoom
  // button), never for the app's own framing of the list.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !((view === "food" && panelOpen) || foodPinsKept)) return;
    const onMove = (event: { originalEvent?: unknown }) => {
      if (event.originalEvent) setFoodMoved(true);
    };
    map.on("movestart", onMove);
    return () => {
      map.off("movestart", onMove);
    };
  }, [view, panelOpen, foodPinsKept, mapReady]);
  const searchFoodArea = () => {
    setFoodScope("view");
    void searchFoodNow(undefined, "view");
  };
  const showFood = (result: FoodResult) => {
    const n = foodResults?.indexOf(result) ?? -1;
    const show = () => {
      showLettered([result.place.lon, result.place.lat], n);
      announce(n >= 0 ? t("Showing {place} on the map, marker {letter}.", { place: result.place.name, letter: placeLetter(n) }) : t("Showing {place} on the map.", { place: result.place.name }));
    };
    if (!popupShown("food")) return show();
    foodListKept.current = true;
    setFoodPinsKept(true);
    closePopupThen(show);
  };
  // Show all on map (Stephen 2026-10-29: "There should be a button to show all the searched on map"): as a row's
  // Show on map, the popup closes with its list and its named markers kept, and the map frames all of them.
  const showAllFood = () => {
    if (!popupShown("food")) return showAllLettered();
    foodListKept.current = true;
    setFoodPinsKept(true);
    closePopupThen(showAllLettered);
  };
  const addFoodStop = (result: FoodResult) => {
    const point: LonLat = [result.place.lon, result.place.lat];
    namer.remember(point, result.place.name);
    placeSpot("via", point, false, result.place.name);
  };
  // v0.7.0's place sheets (app/PlacesSheets.tsx): Go's Repair and Sights behind More, Plan's Places to see.
  // Both list from the rider's location where the app has one (the owner, 2026-10-18: "The default for search
  // should be the current location"), else from the map's center.
  const placesOrigin = (): { point: LonLat; fromRider: boolean } | null => {
    const fix = lastHere();
    if (fix) return { point: fix, fromRider: true };
    const c = mapRef.current?.getCenter();
    return c ? { point: [c.lng, c.lat], fromRider: false } : null;
  };
  const repairList = useMemo(() => {
    if (view !== "repair") return null;
    if (repairData === null) return { items: [] as RepairNearby[], said: tEs("Loading repair stands and bike shops…") };
    if (repairData === "unavailable") return { items: [] as RepairNearby[], said: REPAIR_UNAVAILABLE };
    const from = placesOrigin();
    if (!from) return { items: [] as RepairNearby[], said: REPAIR_NO_ORIGIN };
    // With a route shown, the least detour off it first (the owner, 2026-10-18: "Same for the other detour types").
    const items = nearestRepair(from.point, repairData, undefined, undefined, foodRoute);
    return { items, said: repairFoundSaid(items, from.fromRider) };
    // placesAsked: a new press is a new list from where the rider is now.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view, repairData, placesAsked, foodRoute]);
  const placesFound = useMemo((): { list: SightResult[]; fromRider: boolean } | null => {
    if (view !== "places" || !Array.isArray(placesData)) return null;
    const from = placesOrigin();
    if (!from) return { list: [], fromRider: false };
    const list = mode === "go" ? sightsForGo(placesData, from.point, foodRoute) : placesToSee(placesData, from.point, foodRoute, placesFilter);
    return { list, fromRider: from.fromRider };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view, placesData, foodRoute, placesFilter, mode, placesAsked]);
  const placesAll = placesFound?.list ?? null;
  const placesShown = placesAll && mode !== "go" ? placesAll.slice(0, placesCount) : placesAll;
  const placesStatus =
    placesData === null
      ? t("Loading places to see…")
      : placesData === "unavailable"
        ? PLACES_UNAVAILABLE
        : placesData.length === 0
          ? PLACES_NONE
          : placesAll
            ? placesSaid(placesAll.length, mode === "go" ? "all" : placesFilter, foodRoute !== null, placesFound?.fromRider ?? false)
            : "";
  // Each opening lists from the last location at once, then from a fresh one where the rider has moved (freshHere).
  const placesFromNow = () => {
    const fix = lastHere();
    if (!fix || !freshWanted()) return;
    void freshHere().then((now) => {
      if (now && haversineM(now, fix) >= MOVED_M) setPlacesAsked((n) => n + 1);
    });
  };
  const openRepair = (chip: HTMLElement) => {
    void ensureRepair();
    setPlacesAsked((n) => n + 1);
    openView("repair", chip);
    placesFromNow();
  };
  const openPlaces = (chip: HTMLElement) => {
    ensurePlaces();
    setPlacesAsked((n) => n + 1);
    setPlacesCount(PLACES_PAGE);
    openView("places", chip);
    placesFromNow();
  };
  const showSight = (r: SightResult) => {
    const n = placesShown?.indexOf(r) ?? -1;
    showLettered([r.place.lon, r.place.lat], n);
    announce(n >= 0 ? t("Showing {place} on the map, marker {letter}.", { place: r.place.name, letter: placeLetter(n) }) : t("Showing {place} on the map.", { place: r.place.name }));
  };
  const addSightStop = (r: SightResult) => {
    const point: LonLat = [r.place.lon, r.place.lat];
    namer.remember(point, r.place.name);
    placeSpot("via", point, false, r.place.name);
  };
  // The nearest finder (Plan's Water chip, Go's Water and Restroom chips): its own sheet now.
  const nearestProps = {
    from: nearestFrom,
    fromOptions: nearestFromOptions,
    onFrom: setNearestFrom,
    onFind: (kind: NearestKind) => void findNearest(kind),
    busy: nearestBusy,
    status: nearestStatus,
    list: nearestList,
    canAddStop: points.length >= 2,
    // Plan: the route is planned on the map, so a popup on a phone closes first (closePopupThen).
    onRide: (item: Nearby) => (mode === "go" ? goToLettered(item.place.point, item.place.title) : popupShown("nearest") ? closePopupThen(() => rideToNearest(item)) : rideToNearest(item)),
    onAddStop: addNearestStop,
    onShow: (item: Nearby, index: number) => {
      const show = () => {
        showLettered(item.place.point, index);
        announce(detourShownSaid(item, index));
      };
      if (!popupShown("nearest")) return show();
      setNearestPinsKept(true);
      closePopupThen(show);
    },
    onShowAll: () => {
      if (!popupShown("nearest")) return showAllLettered();
      setNearestPinsKept(true);
      closePopupThen(showAllLettered);
    },
  };
  // Another sheet put the kept pins away; the chip's own sheet shows them as its list does.
  useEffect(() => {
    if (view !== "planner" && view !== "nearest") setNearestPinsKept(false);
  }, [view]);
  // Go's Water, Restroom and Metro chips: the same list again after Show on map, else a new search from the rider.
  const openNearest = (kind: NearestKind, chip: HTMLElement | null) => {
    const kept = nearestPinsKept && nearestList?.kind === kind;
    openView("nearest", chip);
    if (!kept) findNearestHere(kind);
  };
  // An instance admin's review (rider suggestions, Mass Ride hazard reports): from Suggest, or Go's Menu. It opens
  // Review, the third view (lib/appMode.ts), on the riders' suggestions.
  const reviewOpener = canReview
    ? () => {
        setReviewList("suggestions");
        changeMode("review");
      }
    : null;
  const myGoControls = { myGo, signedIn: me.signed_in, save: saveMyGoNow, setHome, said: myGoSaid, geoGate, searchBias };
  // Go's Settings (P12: it was Go's Menu): Reports, Save & load and an admin's Review above the tabs, each one step
  // in. No Plan: the Go/Plan switch is beside the button.
  const menu = {
    onSuggest: (opener: HTMLElement) => openView("suggest", opener, true),
    onGpx: (opener: HTMLElement) => openView("gpx", opener, true),
    onReview: canReview ? () => changeMode("review") : null,
  };
  // The lettered places (the owner, 2026-10-11 21:04 UTC; lib/letteredPlaces.ts): the list on the sheet open,
  // the nearest water, restrooms or Metro, or the food found, lettered on the map as in the list. A pick (its
  // marker, its letter's key, or a row of Go's Repair or Sights) opens the place's card (pickLettered); the lists'
  // own Ride here and Add as stop buttons act at once.
  const letteredOf: "nearest" | "food" | "repair" | "places" | "bikeshare" | null =
    (view === "nearest" || (nearestPinsKept && view === "planner")) && nearestList && nearestList.items.length > 0
      ? "nearest"
      : (view === "food" || (foodPinsKept && view === "planner")) && foodResults && foodResults.length > 0
        ? "food"
        : view === "repair" && repairList && repairList.items.length > 0
          ? "repair"
          : view === "places" && placesShown && placesShown.length > 0
            ? "places"
        : goOptions && !(panelOpen && view !== "planner")
          ? "bikeshare"
          : null;
  const lettered = useMemo(
    () =>
      letteredOf === "nearest" && nearestList
        ? letterPlaces(nearestList.items, (item) => ({ point: item.place.point, title: item.place.title, metres: item.detour ? null : item.distanceM }), true)
        : letteredOf === "food" && foodResults
          ? letterPlaces(foodResults, (r) => ({ point: [r.place.lon, r.place.lat] as LonLat, title: r.place.name, metres: r.detour ? null : r.fromCentreM }), true)
          : letteredOf === "repair" && repairList
            ? letterPlaces(repairList.items, (item) => ({ point: [item.place.lon, item.place.lat] as LonLat, title: repairTitle(item.place), metres: item.metres }), true)
            : letteredOf === "places" && placesShown
              ? letterPlaces(placesShown, (r) => ({ point: [r.place.lon, r.place.lat] as LonLat, title: r.place.name, metres: r.detour ? null : r.metres }), true)
          : letteredOf === "bikeshare" && goOptions
            ? // Each option at its pick-up station, named as its button is.
              goOptions.map((o, i) => ({ letter: placeLetter(i), point: [o.pickup.lon, o.pickup.lat] as LonLat, name: optionName(placeLetter(i), o) }))
            : null,
    [letteredOf, nearestList, foodResults, repairList, placesShown, goOptions],
  );
  // A new list (or none) has no row shown yet.
  useEffect(() => setLetteredShown(null), [lettered, riding]);
  const goToLettered = (point: LonLat, title: string) => {
    namer.remember(point, title);
    showPlanner(true);
    void goTo(VIA_MARKS.picked(point), title);
  };
  // A stop's card (lib/stopCard.ts; Stephen 2026-10-19: "provide information on what's there including a link to
  // the website if available. Then offer a route/detour here", and "don't auto route"): one action, Ride here
  // before there is a route and Add as stop (the detour) with one; nothing while riding.
  const routeHereInPlan = (point: LonLat, name: string) => {
    namer.remember(point, name);
    const fix = pointsRef.current.length === 0 ? lastHere() : null;
    if (!fix || !insideCoverage(point)) {
      placeSpot("end", point);
      return;
    }
    // From the rider, as the nearest's Ride here: one edit, a loop turned off in it.
    const ride = rideRef.current;
    commit([fix, VIA_MARKS.picked(point)], ride.dials.loop ? { ...ride, dials: { ...ride.dials, loop: false } } : undefined);
    setFromHere((prior) => [...prior, fix]);
    setNotice(null);
    announce(t("Planning a route to {place}.", { place: name }));
  };
  const stopActionNow = useRef<StopActionFor>(() => null);
  stopActionNow.current = (point, name) => {
    if (onBike) return null;
    if (mode === "go") {
      if (!goStops) return { text: ROUTE_HERE, run: () => goToLettered(point, name) };
      return {
        text: ADD_AS_STOP,
        run: () => {
          namer.remember(point, name);
          showPlanner(true);
          goAddStopAt(point, name);
        },
      };
    }
    if (pointsRef.current.length < 2) return { text: ROUTE_HERE, run: () => routeHereInPlan(point, name) };
    return {
      text: ADD_AS_STOP,
      run: () => {
        namer.remember(point, name);
        placeSpot("via", point, false, name);
      },
    };
  };
  const stopActionFor = useCallback<StopActionFor>((point, name) => stopActionNow.current(point, name), []);
  // A ferry's card (lib/ferries.ts, loaded with the card): its crossing put in the route, as two stops and a via on
  // the ferry's own line between them; with no route yet, a ride from here over it. One edit, as a stop is.
  const ferryActionNow = useRef<FerryActionFor>(() => null);
  ferryActionNow.current = (ferry) => {
    const { cross } = ferry.properties;
    if (!cross || onBike || twoPointsOnly(preset) || isMassRide(preset) || !insideCoverage(cross[0]) || !insideCoverage(cross[2])) return null;
    const mark = ([a, on, b]: Crossing): LonLat[] => [VIA_MARKS.picked(VIA_MARKS.named([...a], t("Ferry dock"))), VIA_MARKS.via([...on]), VIA_MARKS.picked(VIA_MARKS.named([...b], t("Ferry dock")))];
    const add = async () => {
      // The ride type may have changed under the open card.
      if (!ferryActionNow.current(ferry)) return;
      const { addCrossing, ferryName } = await import("./lib/ferries.ts");
      const name = ferryName(ferry);
      const current = pointsRef.current;
      const ride = rideRef.current;
      if (current.length + 3 > maxPointsFor(ride.preset)) {
        setNotice(maxPointsNotice(maxPointsFor(ride.preset)));
        return;
      }
      const fix = current.length === 0 ? lastHere() : null;
      const loop = loopStops(ride.preset, ride.dials.loop);
      const dock = (i: number) => current[i] && VIA_MARKS.nameOf(current[i]) === t("Ferry dock");
      const added = addCrossing(fix ? [fix] : current, cross, loop, mark, (i) => current[i] && VIA_MARKS.isVia(current[i]) && dock(i - 1) && dock(i + 1));
      ferryAdded.current = added.points.slice(added.index, added.index + 3) as unknown as Crossing;
      if (mode === "go") {
        showPlanner(true);
        if (current.length < 2) {
          const [board, on, landing] = ferryAdded.current;
          void goTo(landing, name, false, [board, on]);
          return;
        }
      }
      setNotice(null);
      // A ride over it from here or from a start alone ends across the water, so it is no loop.
      commit(added.points, current.length < 2 && ride.dials.loop ? { ...ride, dials: { ...ride.dials, loop: false } } : undefined);
      if (fix) setFromHere((prior) => [...prior, fix]);
      announce(current.length < 2 ? t("Planning a route to {place}.", { place: name }) : stopAddedSaid(added.points, added.index, VIA_MARKS.isVia, loop, name));
    };
    return { text: pointsRef.current.length < 2 ? ROUTE_HERE : ADD_TO_ROUTE, run: () => void add() };
  };
  const ferryActionFor = useCallback<FerryActionFor>((ferry) => ferryActionNow.current(ferry), []);
  // A dock that no street on our map reaches: the router goes round by land, which the rider is told.
  useEffect(() => {
    const ferry = ferryAdded.current;
    if (!route || !ferry || !routedPoints?.some((p) => p[0] === ferry[1][0] && p[1] === ferry[1][1])) return;
    ferryAdded.current = null;
    void import("./lib/ferries.ts").then(({ takesFerry }) => {
      if (!takesFerry(route.geometry.coordinates, ferry)) setNotice(t("No way onto this ferry yet, so the route goes by land."));
    });
  }, [route, routedPoints]);
  // A card's action is for the state it opened in: a ride starting or Go and Plan swapping closes it.
  useEffect(() => closeStopCard(), [onBike, mode]);
  /** The lettered place at `index`, as its card shows it. */
  const letteredStop = (index: number): { point: LonLat; words: StopCardWords } | null => {
    const at = new Date();
    if (letteredOf === "nearest" && nearestList) {
      const item = nearestList.items[index];
      return item ? { point: item.place.point, words: nearbyWords(item) } : null;
    }
    if (letteredOf === "food" && foodResults) {
      const r = foodResults[index];
      return r ? { point: [r.place.lon, r.place.lat], words: foodWords(r, at) } : null;
    }
    if (letteredOf === "repair" && repairList) {
      const item = repairList.items[index];
      return item ? { point: [item.place.lon, item.place.lat], words: repairWords(item.place, at, item) } : null;
    }
    if (letteredOf === "places" && placesShown) {
      const r = placesShown[index];
      return r ? { point: [r.place.lon, r.place.lat], words: sightWords(r.place, at, r) } : null;
    }
    return null;
  };
  // A lettered pin, its letter's key, or a Go Repair or Sights row's Show on map: the place's card, never a route by itself.
  const pickLettered = (index: number) => {
    if (letteredOf === "bikeshare") {
      pickOption(index);
      return;
    }
    const stop = letteredStop(index);
    const map = mapRef.current;
    if (!stop || !map) return;
    openStopCard(map, stop.point, stop.words, stopActionFor(stop.point, stop.words.title), true);
  };
  const pickLetteredRef = useRef(pickLettered);
  pickLetteredRef.current = pickLettered;
  // Go's tapped-spot card (GoSpotDialog.tsx; Stephen, 2026-10-28: "show the address and what's near", "Let them show
  // all on the map so you can select them", "For restaurants and the like, label them"): the places the map already
  // has, loaded the first time a card opens, the nearest few as labelled pins (app/spotPins.ts) while it is open.
  const spotOpen = goSpot !== null && mode === "go" && !onBike;
  const [spotGhosts, setSpotGhosts] = useState<SpotRow[]>([]);
  const [spotFood, setSpotFood] = useState<{ at: LonLat; places: FoodPlace[] } | null>(null);
  useEffect(() => {
    if (!spotOpen) return;
    void ensureWater();
    void ensureRepair();
    void ensureRacks();
    ensurePlaces();
    const at = goSpot!.point;
    let off = false;
    void foodWithin(at, SPOT_NEAR_M).then((places) => off || setSpotFood({ at, places: places ?? [] }));
    setSpotGhosts([]);
    void ghostRowsNear(at).then((rows) => off || setSpotGhosts(rows));
    return () => {
      off = true;
    };
  }, [spotOpen, goSpot]); // eslint-disable-line react-hooks/exhaustive-deps
  const spotSources = useMemo(
    () => [
      ...(waterData ? waterSpotPlaces(waterData) : []),
      ...(spotFood ? foodSpotPlaces(spotFood.places) : []),
      ...(Array.isArray(repairData) ? repairSpotPlaces(repairData) : []),
      ...(Array.isArray(placesData) ? sightSpotPlaces(placesData) : []),
      ...metroSpotPlaces(RAIL_STATIONS, railClosedReason),
    ],
    [waterData, spotFood, repairData, placesData, railClosedReason],
  );
  // Each source in, or failed (a failed one is left out rather than holding the list).
  const spotReady = (waterData !== null || waterStatus === "unavailable") && spotFood !== null && spotFood.at === goSpot?.point && repairData !== null && placesData !== null;
  // The places, then the racks near the spot (Stephen, 2026-11-01: "show the nearby racks"), each a pin; the racks
  // join the list when their file is in, rather than holding it.
  const spotRows = useMemo(
    () => (spotOpen && goSpot && spotReady ? [...spotNearby(goSpot.point, spotSources), ...(racks ? rackSpotRows(racksNear(goSpot.point, racks)) : []), ...spotGhosts] : null),
    [spotOpen, goSpot, spotReady, spotSources, racks, spotGhosts],
  );
  // The card's "Ride to the bike rack": the nearest rack, when one is near and the spot is not already at it.
  const spotRack = spotOpen && goSpot && racks ? rackOffer(goSpot.point, racks) : null;
  // With a route on Go's map, the card asks about the route at the spot first (lib/routeSpot.ts; Stephen, 2026-11-22).
  const spotOnRoute = useMemo(
    // The route drawn (`shown`: none after a failed plan), and not a transit or bikeshare trip, whose body is its first
    // bike leg alone, so its "to the end" would be to the station. Not while a new plan loads (`stale`): `shown` is then
    // the route being replaced.
    () => (spotOpen && goSpot && !stale && points.length >= 2 && shown && !shown.transit && !shown.bikeshare ? routeSpotAt(shown, goSpot.point, goSpot.toleranceM) : null),
    [spotOpen, goSpot, stale, points.length, shown],
  );
  // `heading`: the spot card's address, which names the rack's place ("Bike rack near 1234 R Street Northwest").
  const rideToRack = (near: RackNear, heading: string | null) => {
    const name = rackPlaceName(near, heading ?? namer.name(goSpot?.point ?? rackPoint(near.rack))?.name ?? null);
    namer.remember(rackPoint(near.rack), name);
    void goToRef.current(VIA_MARKS.picked(rackPoint(near.rack)), name, true);
  };
  // Go's route to a place, picked or pressed (Stephen, 2026-11-01: "by map press or by selecting a location"): the
  // racks near its end are pins, and "End at the bike rack" under the route card moves the end to the nearest. Only on a
  // trip that ends with a bike to lock (parksBike).
  const goEnd = mode === "go" && parksBike(shown?.preset ?? preset, bikeshareOf(shown)?.ending === "outside_dock") && !onBike && !riding && points.length >= 2 && !loopVias ? points[points.length - 1] : null;
  // At a rack already, the offer is the next one, for a full rack (Stephen, 2026-11-01: "In DC often the problem is
  // that Bike racks are full. So maybe a way to find other ones"): each press tries the nearest not yet tried.
  const endAtRackNow = goEnd && racks ? rackAt(goEnd, racks) : null;
  // The presses so far (lib/bikeParking.ts RackRun): the search stays around the first rack, and a run that no longer
  // matches the route's end rack is over.
  const [rackRun, setRackRun] = useState<RackRun | null>(null);
  const endPicked = goEnd !== null && endWasPicked(goEnd, pickedEnds);
  const endRack = goEnd && racks && endPicked ? (endAtRackNow ? nextRack(goEnd, endAtRackNow, racks, rackRun) : rackOffer(goEnd, racks)) : null;
  const goEndRef = useRef(goEnd);
  goEndRef.current = goEnd;
  useEffect(() => {
    if (goEnd) void ensureRacks();
  }, [goEnd !== null, ensureRacks]); // eslint-disable-line react-hooks/exhaustive-deps
  const endRackRows = useMemo<SpotRow[] | null>(() => (goEnd && racks && !spotOpen ? rackSpotRows(racksNear(goEnd, racks).filter((n) => n.metres > RACK_AT_M)) : null), [goEnd, racks, spotOpen]);
  const endAtRack = (point: LonLat, name: string, said: string) => {
    const now = pointsRef.current;
    if (now.length < 2) return;
    namer.remember(point, name);
    // A rack moved to from a picked end is picked too; from a route opened another way, not (its card's Ride here).
    setPickedEnds((ends) => pickedAfterMove(ends, now[now.length - 1], point));
    // A picked option's dock let go: with it kept, the answer is that pair alone, and no way back to a dock is offered.
    // A dock chosen by hand (Choose a station) stays.
    if (goOptions && pickedOption(goOptions, bikeshareOf(shown)) >= 0) setStationPins({});
    commit([...now.slice(0, -1), point]);
    announce(said);
  };
  const endAtNearestRack = (near: RackNear) => {
    const end = pointsRef.current[pointsRef.current.length - 1];
    const endName = end ? (namer.name(end)?.name ?? null) : null;
    if (endAtRackNow && end) {
      // The next rack keeps the place's name ("Bike rack near Safeway"); the full one is not offered again.
      setRackRun((run) => rackRunAfter(run, end, endAtRackNow, near.rack));
      endAtRack(rackPoint(near.rack), endName ?? rackPlaceName(near, null), endAtRackSaid(near));
      return;
    }
    endAtRack(rackPoint(near.rack), rackPlaceName(near, endName), endAtRackSaid(near));
  };
  // A rack's own card (a pin, or the layer): Ride here ends a Go route there; otherwise as any stop's card.
  const rackActionFor = useCallback<StopActionFor>(
    (point, name) => {
      if (goEndRef.current) return { text: ROUTE_HERE, run: () => endAtRack(point, name, t("Route now ends at {place}.", { place: name })) };
      return stopActionFor(point, name);
    },
    [stopActionFor], // eslint-disable-line react-hooks/exhaustive-deps -- endAtRack reads refs
  );
  const pickEndRack = (index: number, focus: boolean) => {
    const row = endRackRows?.[index];
    const map = mapRef.current;
    if (!row || !map) return;
    const words = row.words(t("{distance} from where the route ends.", { distance: formatDistance(row.metres) }), new Date());
    openStopCard(map, row.point, words, rackActionFor(row.point, words.title), focus);
  };
  useRackPins(getMap, mapReady, endRackRows, pickEndRack);
  // The ride's arrival line's rack (RideMode: "Rack full? Next one"), pinned while shown; its pin opens the rack's card.
  const [rideRack, setRideRack] = useState<RackNear | null>(null);
  const showRideRack = useCallback((near: RackNear | null) => setRideRack(near), []);
  const rideRackRows = useMemo<SpotRow[] | null>(() => (rideRack && onBike ? rackSpotRows([rideRack]) : null), [rideRack, onBike]);
  const pickRideRack = (index: number, focus: boolean) => {
    const row = rideRackRows?.[index];
    const map = mapRef.current;
    if (!row || !map || !rideRack) return;
    openStopCard(map, row.point, rackWords(rideRack.rack), null, focus);
  };
  useRackPins(getMap, mapReady, rideRackRows, pickRideRack);
  // A pin or a row of the folded list: the place's card (lib/stopCard.ts), never a route by itself; the spot's card
  // stays open under it. Its Route here plans the route, which closes the spot's card (below).
  const pickSpot = (index: number, focus: boolean) => {
    const row = spotRows?.[index];
    const map = mapRef.current;
    if (!row || !map) return;
    const words = row.words(spotFarLine(row.metres), new Date());
    openStopCard(map, row.point, words, row.noRide ? null : stopActionFor(row.point, words.title), focus);
  };
  useSpotPins(getMap, spotOpen && goSpot ? goSpot.point : null, spotRows, pickSpot, framePadding);
  // The street address when one is near ("1234 Franklin Street Northeast"; Stephen, 2026-10-29), else the street.
  const spotLookup = useMemo(() => nameSender(geoGate, undefined, true), [geoGate]);
  // The card closes when a route is planned, Go is left or a ride starts, and when the road card opens over it.
  useEffect(() => setGoSpot(null), [points, mode, onBike]);
  useEffect(() => {
    if (roadInfo) setGoSpot(null);
  }, [roadInfo]);
  // A letter's key picks that option while its list's sheet is open (not while typing, nor on the map).
  useEffect(() => {
    if (!lettered) return;
    const onKey = (event: KeyboardEvent) => {
      const index = letterKeyIndex(event, Math.min(lettered.length, 26));
      if (index === null) return;
      event.preventDefault();
      pickLetteredRef.current(index);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [lettered]);
  const foodFinder = (
    <FoodFinder
      folded={false}
      onRide={mode === "go" ? (r) => goToLettered([r.place.lon, r.place.lat], r.place.name) : undefined}
      query={foodQuery}
      onQuery={setFoodQuery}
      onSearch={() => void searchFoodNow()}
      onSearchArea={searchFoodArea}
      areaMoved={foodMoved}
      chips={
        <FoodChips
          onChip={(food) => {
            setFoodQuery(food);
            void searchFoodNow(food);
          }}
        />
      }
      busy={foodBusy}
      status={foodStatus}
      results={foodResults}
      searchNumber={grocery ? undefined : foodFound?.search?.n}
      total={grocery ? grocery.length : (foodFound?.total ?? foodAll?.length ?? 0)}
      heading={grocery ? GROCERY_HEADING : undefined}
      onMore={() => {
        if (grocery || !foodAll) return;
        const next = Math.min(foodCount + FOOD_PAGE, foodAll.length);
        setFoodCount(next);
        sayFood(foodMoreSaid(next, foodFound?.total ?? null));
      }}
      onRest={(n) => {
        if (!grocery && foodAll) sayFood(foodMoreSaid(n, foodFound?.total ?? null));
      }}
      canAddStop={points.length >= 2}
      onShow={showFood}
      onShowAll={showAllFood}
      onAddStop={addFoodStop}
    />
  );
  // A Mass Ride's federal-land lines for the description and the GPX file (item 239; lib/federalStops.ts):
  // the stops on federal land and the parkway stretches, from the route as planned, or one line saying
  // federal land could not be checked while the data is loading or unavailable.
  const federalRoute = useMemo(
    () => (shown ? federalRouteLines(shown, routedPoints, federalData) : []),
    [shown, routedPoints, federalData],
  );
  // The climb card's "Ride this climb" (lib/climbCard.ts; the owner, 2026-10-12: "add it to a destination").
  // Go: the climb's top is the destination and its bottom a stop on the way, planned at once from Go's start.
  // Plan: its bottom then its top go in as the next two stops before the destination (rideClimbEdit). One
  // edit either way, so Undo takes it back.
  const rideClimb = (climb: Climb) => {
    const { bottom, top } = climbEnds(climb);
    VIA_MARKS.picked(bottom);
    VIA_MARKS.picked(top);
    namer.remember(bottom, climbEndName(climb, "Bottom"));
    namer.remember(top, climbEndName(climb, "Top"));
    if (modeRef.current === "go") {
      showPlanner(true);
      void goTo(top, climbEndName(climb, "the top"), false, [bottom]);
      return;
    }
    if (!insideCoverage(bottom) || !insideCoverage(top)) {
      setNotice(OUTSIDE_NOTICE);
      return;
    }
    const edit = rideClimbEdit(pointsRef.current, { bottom, top }, loopVias);
    if ("refused" in edit) {
      setNotice(edit.refused);
      return;
    }
    setNotice(null);
    commit(edit.next);
    announce(edit.said);
  };
  // The road panel's "Climb details" (the keyboard's way to a climb's card): the card, focused, once the panel has closed.
  const [climbCardRequest, setClimbCardRequest] = useState<{ climb: Climb; n: number } | null>(null);
  const showClimbCard = (climb: Climb) => window.setTimeout(() => setClimbCardRequest((prior) => ({ climb, n: (prior?.n ?? 0) + 1 })), 0);
  // Named in the plan as the list says it, as a place picked from search is.
  const addWaterStop = (item: WaterAlong) => {
    const point: LonLat = [item.point.lon, item.point.lat];
    namer.remember(point, waterTitle(item.point));
    placeSpot("via", point, false, waterTitle(item.point));
  };
  // The line can be dragged when it is the route of the points as they are:
  // not while a new one is being planned, when its legs are the old list's.
  const lineEdit = useMemo<LineEdit | null>(() => {
    const routeShown = shown !== null;
    const vertexCount = shown?.geometry.coordinates.length ?? 0;
    if (!shown || !canDragLine({ routeShown, stale, routedIsCurrent: routedPoints === points, vertexCount })) {
      // Plan's straight lines, while they show (no route, or not one for the points as they are: MapView planLegsData):
      // a drag on one adds a via in that leg, as on the route (lib/planLegs.ts planLegEdit). Not on a ride type of a
      // start and an end only.
      const linesShown = !shown || stale || routedPoints !== points;
      return linesShown && mode === "plan" && !twoPointsOnly(preset) ? planLegEdit(points, loopVias) : null;
    }
    // A bikeshare ride runs dock to dock, not between the points, and a transit ride's line is its
    // first ride only: neither line is theirs to drag.
    if (bikeshareOf(shown) || shown.transit) return null;
    const path = shown.geometry.coordinates;
    // A loop's legs close on the start (OWNER-DECISIONS 374), so the API's
    // leg ends fit them.
    const legs = legPoints(routedPoints, loopVias);
    return { path, ends: legEnds(path, legs, shown.leg_ends), points: routedPoints, legPoints: legs };
  }, [shown, stale, routedPoints, points, loopVias, mode, preset]);
  // On a phone the sheet is half the screen; a route that is showing (a
  // shared link, usually), a question or an error comes first in it, before
  // the ride types (sheet.ts).
  const veryLong = status.kind === "error" && status.error.kind === "very-long";
  const longShown = long !== null && planFirst && long.points === points && (long.id !== null || veryLong) ? long : null;
  // All its ways in view, once a trip, when the map is there too.
  const longId = longShown?.id ?? null;
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !longWays || longFitted.current === longId) return;
    longFitted.current = longId;
    map.fitBounds(frameAround(longWays.flat()), { padding: framePadding(), duration: 0 });
  }, [longWays, longId, mapReady, framePadding]);
  // The plan as it stands is the card's: Route would only ask for the same trip.
  const longStands = longShown?.body != null && longShown.preset === preset && longShown.planKey === planKey;
  const order = sheetOrder(narrow, longShown ? "error" : status.kind, shown !== null);
  const routeFirst = order[0] === "route";
  // Plan on a phone with a route drawn: the points and the ride fold into the ride card (app/RideCard.tsx).
  const cardFolds = narrow && mode === "plan" && shown !== null;
  // The first route arriving while the rider types in one of the points' boxes: the points stay open, so the rest of the
  // word is not taken as Plan's keys. `pointTyped`: the box typed in since Route was pressed, empty again or not.
  const pointTyped = useRef<EventTarget | null>(null);
  const [folding, setFolding] = useState(cardFolds);
  if (folding !== cardFolds) {
    setFolding(cardFolds);
    const box = document.activeElement;
    if (cardFolds && box?.matches("#points-body input[type=search]") && ((box as HTMLInputElement).value || pointTyped.current === box)) setCardOpen("points");
  }

  // Reordering the sheet moves sections in the DOM, and a focused element
  // that moves loses the focus; put it back where it was. When the route
  // comes first, the sheet shows it from the top: the stats, not whatever
  // the sheet was scrolled to for the question or error before it.
  const focusBeforeRender = useRef<Element | null>(null);
  focusBeforeRender.current = document.activeElement;
  // What scrolls is .panel-scroll, or on a short or zoomed screen the whole panel (styles.css).
  const scrollPanelToTop = () => {
    plannerScroll.current = null;
    panelBodyRef.current?.scrollTo({ top: 0 });
    panelRef.current?.scrollTo?.({ top: 0 });
  };
  useLayoutEffect(() => {
    const before = focusBeforeRender.current;
    if (
      before instanceof HTMLElement &&
      before !== document.body &&
      before.isConnected &&
      document.activeElement !== before
    ) {
      before.focus({ preventScroll: true });
    }
    // Typing in the points as the first route arrives: that box stays in view instead.
    if (cardFolds && before?.closest("#points-body:not([hidden])")) before.scrollIntoView?.({ block: "nearest" });
    else if (routeFirst) scrollPanelToTop();
  }, [routeFirst]);

  // The points folded away by a new route with the focus in them: it goes on to the route's heading, with its numbers.
  useLayoutEffect(() => {
    const now = document.activeElement;
    if (cardFolds && focusBeforeRender.current?.closest("#points-body[hidden]") && (!now || now === document.body || now.closest("[hidden]"))) routeHeadingRef.current?.focus({ preventScroll: true });
    // And where the route going moved the sheet under it (Remove on the End): back in view.
    else if (!cardFolds && now?.closest("#points-body")) now.scrollIntoView?.({ block: "nearest" });
  }, [cardFolds, cardOpen]);
  // A phone turned (720 px) takes away the ride card's own buttons and the numbers above it: the focus goes to their section's heading.
  useLayoutEffect(() => {
    const before = focusBeforeRender.current;
    if (!before || before.isConnected || document.activeElement !== document.body) return;
    (before.closest(".ride-card-part, #ride-card-ways") ? pointsHeadingRef : routeHeadingRef).current?.focus();
  }, [narrow]);

  // Each new question or error is shown from the top of the sheet, where the
  // Route section now is: a sheet left scrolled down to the ride types would
  // open with the reason it opened out of sight.
  const attention = opensSheet(status.kind) ? status : null;
  useLayoutEffect(() => {
    if (attention && routeFirst) scrollPanelToTop();
  }, [attention]);

  const announcement =
    status.kind === "loading"
      ? planningSaid(presetSaid(rideInUse))
      : status.kind === "waiting"
        ? waitingSaid(status.seconds, status.queued === true)
        : status.kind === "ok" && route
          ? // On arrival the answer's own count is said (More direct and Calmer come later, said once by their own
            // line); a route chosen is said by its place among all the routes shown, or by its name.
            announceRoute(route, routedPoints, chosen ? announceHow(picked, choice, true) : announceHow(answer, choice, false))
          : "";
  // The route's sentence once it has stood a moment (lib/settle.ts): routes
  // that replace each other quickly are said once, the last. "Planning..." is
  // shown but not said, so a release is one announcement, not two.
  // While an opened GPX file is being fitted, each round's route is held back: the fitted route is said once, at the end
  // (the a11y review's a11y-5).
  const settledSaid = useSettled(status.kind === "ok" && !gpxFitting ? announcement : "", ANNOUNCE_SETTLE_MS);
  // While a full plan stands in for Go's first route, the region keeps the first route's sentence: the swap has its
  // own line (lib/progressive.ts betterRouteSaid), said once, and a better route is not read out twice.
  const routeSaid = routeRegionSaid(refinedHeld, answer, settledSaid);
  routeSaidNow.current = routeSaid;
  // A plan still going after a few seconds is said once, so a screen-reader rider
  // can tell a slow plan (a calm route at the top of the slider takes up to half a
  // minute) from a dead one (the a11y review's SF1).
  const slow = useLongerThan(status.kind === "loading", STILL_PLANNING_AFTER_MS);

  // Mass Ride's points on federal land (item 239; lib/federalStops.ts): each one's warning, on its row in
  // the points list and on its marker. The planner says so when none is (the correctness review's S3);
  // the Map layers sheet keeps its own list.
  const federalAreas = useMemo(() => pointAreas(points, federalData, federalShown(preset, true)), [points, federalData, preset]);
  const pointWarnings = federalAreas.map((area) => (area ? stopWarningShort(area) : null));
  const federalPlanner = federalShown(preset, true) && federalData && points.length > 0 && federalAreas.every((area) => area === null) && (
    <p className="hint federal-points">{FEDERAL_POINTS_NONE}</p>
  );
  const loop = loopView(preset, dials.loop, points, dials.outAndBack === true);
  const loopHintId = useId();
  const [tips, setTips] = useState(false);
  const tipsId = useId();
  // ---- Plan mode's plan panel (v0.7.0, "Plan mode: write the plan first, then route"; lib/planFirst.ts) ----
  // (planEdited: with the plan drawn, above.)
  // The ghost and the change summary last until the next change.
  useEffect(() => {
    if (!planEdited) return;
    setGhost(null);
    setChangeLine(null);
    setChangeDetails([]);
  }, [planEdited]);
  // While routing: the seconds since it began, for the step in words and the count.
  const routingNow = status.kind === "loading" || status.kind === "waiting";
  // The ice check and its question are part of the wait, before any step.
  const waitingNow = routingNow || iceFirst !== null;
  // Plan's step in words: Go shows its first route instead of waiting for the whole plan.
  const planStep = usePlanStep(mode === "plan" && status.kind === "loading" ? planSent : null);
  const [routingSince, setRoutingSince] = useState(0);
  const [routingTick, setRoutingTick] = useState(0);
  useEffect(() => {
    if (!routingNow) return;
    const start = Date.now();
    setRoutingSince(start);
    setRoutingTick(start);
    const timer = window.setInterval(() => setRoutingTick(Date.now()), 500);
    return () => window.clearInterval(timer);
  }, [routingNow]);
  const pressRoute = () => {
    setCardOpen(null);
    sendNow.current = true;
    setRouteAsk((n) => n + 1);
    announce(PLANNING_SAID);
    routePressed.current = pointsRef.current;
    pointTyped.current = null;
    // On a phone the sheet shows the route's numbers from here on, wherever it was scrolled to. A focus left in the sheet
    // (Add a stop, Ride settings) goes with it to the Route heading, which also closes the keyboard; one on the map bar,
    // still in view, stays.
    if (mode === "plan" && narrow && routeFirst) {
      scrollPanelToTop();
      if (panelRef.current?.contains(document.activeElement)) routeHeadingRef.current?.focus({ preventScroll: true });
    }
  };
  // Use this in the ride types, with a route planned: as Route pressed, where the points are enough for the ride type chosen.
  const reroute = (id: PresetId, chosen: Dials) => {
    if (points.length < 2 && !plansFromStart(id, points, chosen)) return;
    pressRoute();
    if (choiceSaidNow.current) announce(`${choiceSaidNow.current} ${PLANNING_SAID}`);
  };
  const cancelRouting = () => {
    scheduler.current?.clear();
    // Nothing is asked now: a station chosen later re-plans only after the next Route.
    asked.current = null;
    setStatus(answer ? { kind: "ok" } : { kind: "idle" });
    announce(CANCELLED_SAID);
  };
  // Reset: back to the plan the route was drawn for (its points, ride type and sliders), with no re-routing;
  // one edit, so Undo brings the changes back.
  const resetPlan = () => {
    const back = drawnRef.current;
    if (!back || !planEdited) return;
    commit(back.points as LonLat[], back.ride);
    setStationPins(back.pins);
    setTransitPick(back.transitPick);
    setNotice(null);
    announce(RESET_SAID);
  };
  // Clear: every point, the drawn route, its ghost and the change summary; the ride type and sliders stay.
  const clearPlan = () => {
    setCompareKept(null);
    setGhost(null);
    setChangeLine(null);
    setChangeDetails([]);
    clearAll();
    setLeft(pointsRef.current);
  };
  // Keep to compare: the route shown, up to date, with the plan it answers.
  const comparing = compareKept !== null && !!shown && !sameRoute(compareKept.route, shown);
  // The kept route is the dashed line once the plan moves on from it: changed and not yet routed, or routed.
  const keptDashed = compareKept !== null && (comparing || planEdited);
  const keepToCompare = () => {
    const at = drawnRef.current;
    if (!at || !shown || planEdited) return;
    setCompareKept({ drawn: at, dials: planDials, route: shown });
    announce(KEPT_SAID);
  };
  // Use kept route: the kept plan back (one edit, so Undo takes it back), answered by the kept route itself, not
  // planned again; the route there was becomes the one kept, so the rider can go back and forth.
  const useKeptRoute = () => {
    const back = compareKept;
    const at = drawnRef.current;
    if (!back || !shown) return;
    setCompareKept(at && !planEdited ? { drawn: at, dials: planDials, route: shown } : null);
    // Its request as sent, so the stand-in answers it whatever it carries, a start time too (PL-08).
    const backVias = viaIndices(back.drawn.points, VIA_MARKS.isVia);
    savedShown.current = {
      key: keptPlanKey(back.drawn.points, back.drawn.ride.preset, back.dials, backVias),
      answer: back.route,
      once: true,
      asked: askedKey(back.drawn.points, back.drawn.ride.preset, back.dials, backVias, drawnLegs(back.drawn.points)),
    };
    commit(back.drawn.points as LonLat[], back.drawn.ride);
    setStationPins(back.drawn.pins);
    setTransitPick(back.drawn.transitPick);
    setNotice(null);
    sendNow.current = true;
    setRouteAsk((n) => n + 1);
    announce(USED_KEPT_SAID);
  };
  const stopComparing = () => {
    setCompareKept(null);
    announce(STOPPED_SAID);
  };
  const fromStart = plansFromStart(preset, points, planDials);
  const routeNow = routeButton({ points: points.length, drawn: drawn !== null, changed: planEdited, routeShown: shown !== null, loop: loopVias, fromStart });
  // Plan's bar at the top of the map (the owner, 2026-10-17: "In plan, make "Update route" a big button at the top of
  // the map ... Update route or start route. don't show if there's nothing to change. Also put the undo and clear there
  // as well, smaller"): the Route button big while there is something to route (or it is routing), Undo, Redo and
  // Clear small beside it while each has something to do. A focus left on a button of the bar that went (the
  // big one after routing, Clear after clearing) moves to the plan panel where it shows, else the map (never to
  // Clear, where a second Enter would clear the plan). The bar's Route is the only one (P10: the panel's went).
  const barRoute = planFirst && (waitingNow || (routeNow.unavailable === null && !longStands));
  // Once the route is up to date and chosen, the big button saves it (the owner, 2026-10-21: "plan should offer an
  // option to save the route in the same button location as the update route ... Basically once an option was
  // chosen"). A route without others to choose from is chosen as drawn. Its form also downloads the GPX ("Save should
  // save, but also allow a GPX export too"); signed out, it offers Discord sign-in in the name's place.
  const barSave =
    planFirst && !barRoute && !!shown && !stale && routedPoints === points && (chosen || candidateRows(picked) === null);
  // Start beside Save, on a route a browser can ride, as Go's bar (the owner, 2026-10-21: "We might also want to allow for
  // a start route too"): Plan's one Start, so shown with several routes offered and none chosen too.
  const barStart = planFirst && !barRoute && !!shown && !stale && routedPoints === points && rideableRoute(shown);
  // An empty plan: Load route there (the owner, 2026-10-21: "Also, add a load route"), opening its popup (the owner,
  // 2026-10-22: "Load route should have a popup ... Basically let people load a gpx or select their saved routes").
  const barLoad = planFirst && points.length === 0 && !routingNow;
  const planBar = planFirst && (barRoute || barSave || barLoad || can.undo || can.redo || points.length > 0);
  // The bar wraps on a narrow phone or at a large text size: its height, for the map chips under it (styles.css).
  const planBarHeight = useCallback((bar: HTMLElement | null) => {
    const app = bar?.closest<HTMLElement>(".app");
    if (!bar || !app || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => app.style.setProperty("--plan-bar-h", `${bar.offsetHeight}px`));
    watch.observe(bar);
    return () => {
      watch.disconnect();
      app.style.removeProperty("--plan-bar-h");
    };
  }, []);
  // Load route's popup, and where it was opened from: Plan's bar (an empty plan) or Go's sheet (Load route on its first screen).
  const [loadOpen, setLoadOpen] = useState<"plan" | "go" | null>(null);
  const loadShown = loadOpen === "plan" ? barLoad : loadOpen === "go" && mode === "go" && !riding;
  // A popup closed by a mode change or a ride (not by its own Close) does not open again on the way back.
  useEffect(() => setLoadOpen(null), [mode, riding]);
  const gpxOpener = useRef<((file: File) => void) | null>(null);
  // A route opened in Go takes the place of a destination still waiting for its start: the next start typed is a start.
  const dropGoWait = () => {
    setNotice(null);
    clearGoPending();
    goPickSeq.current += 1;
  };
  // A route picked in that popup, or under Go's start row: the row goes with it, so the focus goes to the route.
  const fromList = <R,>(open: (route: R) => void) => (route: R) => {
    setLoadOpen(null);
    dropGoWait();
    goFocusRoute.current = mode === "go";
    open(route);
  };
  const openFromList = {
    onOpenSaved: fromList((route: SavedRoute) => openSaved(route)),
    onOpenDraft: fromList((route: SharedRoute) => openSaved(route, SHARED_OPENED(route.name))),
    onOpenKept: fromList(openKept),
    onOpenTrip: (route: SavedRoute, names: readonly string[]) => fromList((r: SavedRoute) => openLongTrip(r, names))(route),
    onTrip: (id: string, names: readonly string[]) => {
      setLoadOpen(null);
      showLongTrip(id, names);
    },
  };
  const gpxChoice = useRef<GpxChoice | null>(null);
  const barFocused = useRef(false);
  useEffect(() => {
    if (!barFocused.current) return;
    const active = document.activeElement;
    if (active && active !== document.body && active.isConnected) return;
    barFocused.current = false;
    // Update route gone for Save route in its place: the focus stays in that place, so the new name is read.
    const save = document.querySelector<HTMLElement>(".plan-map-bar .save-route-open");
    const route = document.querySelector<HTMLElement>(".plan-panel");
    (save ?? (route?.offsetParent ? route : document.querySelector<HTMLElement>(".maplibregl-canvas")))?.focus();
  });
  // An error with its own Try again (lib/api.ts routeErrorShown): Route would be a second one (P11).
  const errorRetries = status.kind === "error" && routeErrorShown(status.error, null).retry;
  // Only once the plan has stood a moment: a place just picked is idle for a frame before its own request.
  const [stood, setStood] = useState<LonLat[] | null>(null);
  useEffect(() => {
    if (status.kind !== "idle") return;
    const timer = window.setTimeout(() => setStood(points), 300);
    return () => window.clearTimeout(timer);
  }, [status, points]);
  const goRoute = mode === "go" && !shown && !routingNow && !errorRetries && status.kind !== "confirm" && stood === points && routeNow.unavailable === null ? { label: routeNow.label, press: pressRoute } : null;
  const goRouteShown = points.length > 1 || status.kind !== "idle";
  // Go's X: the route goes, and the start with it unless the rider picked it (not the location, nor a link's or a
  // file's). Undo on the first screen is for this, and for the route a finished ride cleared.
  const [left, setLeft] = useState<LonLat[] | null>(null);
  const leaveRoute = () => {
    const start = points[0];
    setCompareKept(null);
    setGhost(null);
    setChangeLine(null);
    setNotice(null);
    clearAll(start && !fromStart && VIA_MARKS.isPicked(start) ? [start] : []);
    setLeft(pointsRef.current);
  };
  // On a route, Undo is for an edit of it: its first plan's undo would only leave it, as X does.
  const goUndo =
    left === points
      ? () => {
          goFocusRoute.current = true;
          undo();
        }
      : goRouteShown && (history.current.last?.points.length ?? 0) > 1
        ? undo
        : null;
  // Words shared while a route is on screen go to Where to?: the route is left, and Undo brings it back.
  const wordsWait = whereToTyped !== null && mode === "go" && !onBike && !rideEnded && goRouteShown;
  useEffect(() => {
    if (wordsWait) leaveRoute();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per words that come
  }, [wordsWait]);
  // Plan's keyboard shortcuts (lib/planKeys.ts; the "?" sheet lists them, and turns the character keys off).
  const [keysOpen, setKeysOpen] = useState(false);
  const [keysOn, setKeysOn] = useState(readPlanKeys);
  useEffect(() => setKeysOpen(false), [mode, riding]);
  /** The focus to something in the points, opened first where the ride card folds them (a phone). */
  const focusInPoints = (part: HTMLElement) => {
    if (cardFolds) setCardOpen("points");
    if (part.closest("#points-body[hidden]")) window.setTimeout(() => part.focus(), 0);
    else part.focus();
  };
  const planKeyRef = useRef<(key: PlanKey) => void>(() => {});
  planKeyRef.current = (key: PlanKey) => {
    const rows = removeRefs.current.slice(0, points.length);
    const at = pointRowAt(document.activeElement);
    switch (key.kind) {
      case "help":
        setKeysOpen(true);
        return;
      case "search": {
        const box = pointsSearchRef.current?.querySelector<HTMLInputElement>("input:not([type=hidden])") ?? null;
        if (box) focusInPoints(box);
        else announce(planKeySaid.noSearch());
        return;
      }
      case "route":
        if (waitingNow) return;
        if (routeNow.unavailable === null) pressRoute();
        else announce(routeNow.unavailable);
        return;
      case "reverse":
        if (points.length < 2) announce(planKeySaid.twoPoints());
        else reverse();
        return;
      case "loop": {
        if (!loop) {
          announce(planKeySaid.noLoop());
          return;
        }
        const ways = loopWays(preset).filter(({ way }) => !(loop.implied && way === "one-way"));
        const now = ways.findIndex(({ way }) => way === loopWay(dials, loop.implied));
        const next = ways[(now + 1) % ways.length];
        if (!next) return;
        commitDials(withLoopWay(dials, next.way, loop.implied));
        announce(next.label);
        return;
      }
      case "save": {
        const save = document.querySelector<HTMLElement>(".plan-map-bar .save-route-open");
        if (save) save.click();
        else announce(shown && !stale ? planKeySaid.chooseFirst() : planKeySaid.routeToSave());
        return;
      }
      case "export":
        if (shown && !stale) downloadRoute(announce);
        else announce(planKeySaid.routeToExport());
        return;
      case "previous":
      case "next": {
        const index = stepPoint(at, points.length, key.kind === "next" ? 1 : -1);
        if (index === null) {
          announce(planKeySaid.noPoints());
          return;
        }
        const point = points[index];
        if (point) mapRef.current?.easeTo({ center: point, duration: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 400 });
        const row = rows[index];
        // In a closed run of via points (lib/pointsList.ts): opened, so the focus can go there.
        const run = row?.closest<HTMLDetailsElement>(".points-fold > details");
        if (run) run.open = true;
        // Folded into the ride card, the row that opens the points stands for them.
        if (row && (row.closest("#points-body[hidden]") ? document.getElementById(CARD_POINTS_ID) : row)?.offsetParent) focusInPoints(row);
        else announce(namingSaid(namePoints(points, VIA_MARKS.isVia, loopVias)[index]));
        return;
      }
      case "remove":
        // keyFreeAt let it through only on a point's row.
        if (at !== null && at < points.length) removeAt(at);
        return;
      case "fold": {
        const folds = Array.from(document.querySelectorAll<HTMLDetailsElement>(`details[name="${ROUTE_FOLD_GROUP}"]`)).filter((fold) => fold.offsetParent !== null || fold.getClientRects().length > 0);
        const fold = folds[key.index];
        if (!fold) {
          announce(folds.length === 0 ? planKeySaid.noFolds() : planKeySaid.folds(folds.length));
          return;
        }
        fold.open = true;
        const summary = fold.querySelector<HTMLElement>("summary");
        summary?.focus();
        summary?.scrollIntoView?.({ block: "nearest" });
        return;
      }
    }
  };
  useEffect(() => {
    if (mode !== "plan" || riding) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.repeat) return;
      const key = planKeyFor(event);
      if (!key || (!keysOn && characterKey(key))) return;
      if (dialogShown()) return; // (The sheet's own too.)
      if (!keyFreeAt(key, event.target as Element | null)) return;
      event.preventDefault();
      planKeyRef.current(key);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mode, riding, keysOn]);
  const switchKeys = (on: boolean) => {
    setKeysOn(on);
    writePlanKeys(on);
  };
  const planPanel = (
    <PlanPanel
      key="plan"
      sentences={planSentences(points, VIA_MARKS.isVia, loopVias, (p) => namer.name(p)?.name, {
        ride: presetSaid(rideInUse),
        traffic: stressMax(preset) > 0 ? stressWords(dials.stress) : null,
        hills: hillsWords(dials.hills, seeksClimbs(preset)),
        named: presetNamesRide(rideInUse),
      })}
      button={routeNow}
      onRoute={pressRoute}
      routing={routingNow && planFirst ? { step: planStep, elapsed: elapsedText(routingTick - routingSince), note: status.kind === "waiting" ? announcement : slow && planStep === null ? stillPlanningSaid(preset, dials) : null } : null}
      onCancel={cancelRouting}
      change={planEdited || compareKept ? null : changeLine}
      details={changeDetails}
      onCloseChange={() => {
        setChangeLine(null);
        setChangeDetails([]);
        setGhost(null);
      }}
      note={cardFolds && planEdited && !routingNow ? `${routeNow.unavailable ? `${routeNow.unavailable} ` : ""}${OLD_FIGURES}` : null}
      resetUnavailable={planEdited ? null : RESET_NOTHING}
      onReset={resetPlan}
      locate={
        points.length === 0
          ? { onLocate: () => void locateMe("start"), busy: locating, unavailable: locateReady.available ? null : locateReady.reason }
          : null
      }
      onSay={announce}
    />
  );
  // A bike loop from a start and a distance (lib/bikeLoop.ts; Plan only, Stephen 2026-11-12): the picked shape is one
  // edit, so Undo takes it back to the start alone.
  const bikeLoop =
    mode === "plan" ? (
      <BikeLoopPicker
        preset={preset}
        dials={dials}
        points={points}
        announce={announce}
        onPick={(start, shape) => {
          commit(shapePoints(start, shape, (p) => VIA_MARKS.via(p), (p) => VIA_MARKS.named(p, FINISH_NAME)));
          // Planned at once, as an opened file is: the rider asked for a loop and picked it.
          setRouteAsk((n) => n + 1);
        }}
      />
    ) : null;
  // The points the last plan asked on the bike way or street beside them (the API's `fronted_points`), by place: Plan's
  // Exact spot box shows on those rows and on a pinned one, not on every row (the owner: no clutter).
  const fronted = (point: LonLat) => !!answer?.fronted_points?.some((i) => String(routedPoints[i]) === String(point));
  const pointsSection = (
    <PointsSection key="points"
      {...{
        bikeLoop,
        pointsHeadingRef, pointsSearchRef, points, loopVias, geoGate,
        searchBias, pickPlace, locateReady, locating, hereInPlan, here, locateMe, loop, loopHintId, commitDials,
        dials, accessMode, namer, located: fromHere, removeAt, reorderPoint,
        // Plan's alone: Go keeps one control per feature, and still sends a mark from Plan or a link.
        toggleExact: mode === "plan" ? toggleExact : undefined, fronted, pointWarnings, removeRefs, preset, stationChoice, chooseStation,
        federalPlanner,
        card: cardFolds ? (cardOpen === "points" ? "open" : "folded") : null, reverseButton, reverse, reverseHint, orderShown, bestOrder, orderFocused, ordering, historyHere: !narrow && !planFirst,
        undo, can, redo, coverageShown, toggleAccessMode, announce, notice: noticeShown, noticeLive: mode !== "go", plan: mode === "plan", tips, setTips, tipsId,
        // Enter in the empty Add a stop box routes (intuitiveness review, 2026-11-21); with nothing to route, says why.
        onEnterRoute:
          mode === "plan" && planFirst
            ? () => {
                if (waitingNow) return;
                if (routeNow.unavailable === null) pressRoute();
                else announce(routeNow.unavailable);
              }
            : undefined,
      }}
    />
  );
  const goMode = mode === "go";
  // Plan on a phone (P10): the panel is a sheet with Go's handle and sizes. Its peek is the planner hidden (Hide
  // planner's place: the handle row only); half and full are Go's. A computer keeps the panel as it was.
  const planSheet = !goMode && narrow;
  const planSheetSize: GoSheetSize = panelOpen ? planSize : "peek";
  const sizePlanSheet = (next: GoSheetSize) => {
    if (next === "peek") {
      setPanelOpen(false);
      return;
    }
    setPlanSize(next);
    if (!panelOpen) {
      setPanelOpen(true);
      // As Show planner did: the planner shows, even if a sheet was open when it was hidden (OWNER-DECISIONS 392);
      // the focus stays on the handle.
      showPlanner(false);
    }
  };
  // Review (lib/appMode.ts): the panel holds the queues and the map their roads; the plan stays as it was, unshown.
  const reviewing = mode === "review" && canReview;
  // Go's route stays as it is on the map until Edit route is open (lib/appMode.ts mapEditsLocked).
  const editsLocked = mapEditsLocked(mode, view === "points");
  // A locked pin pressed (intuitiveness review, 2026-11-21: the lock was silent, its only words a hover title): said
  // once a press, in the page's status line.
  const sayRouteLocked = () => announce(t("Route locked. Open Edit route to change it."));
  // The stops' and the end's names beside their pins (lib/stopLabels.ts; Stephen 2026-12-13: "the stop name should
  // always show up on the map, both when viewing and on the ride"): in a ride its stops ahead, else the plan's stops
  // and end, each by its own name or the map's for the spot. A via point has none; a stop with neither shows its number only.
  const pointKinds = markerLabels(points, VIA_MARKS.isVia, loopVias);
  const stopLabels: StopLabel[] | null = riding
    ? (rideView?.stops ?? []).flatMap((s) => (s.name ? [{ point: s.point, name: s.name }] : []))
    : onBike || reviewing
      ? null
      : points.flatMap((point, i) => {
          const name = pointKinds[i]?.kind === "via" || pointKinds[i]?.kind === "end" ? namer.name(point)?.name : undefined;
          return name ? [{ point, name }] : [];
        });
  // A stop's pin tapped on a locked route (Go, an opened link; Stephen 2026-12-13: "press the stop and get more
  // details"): its card, read-only, with its name, details and how far along the route it is. Plan keeps its point menu.
  const [viewStop, setViewStop] = useState<{ stop: RideStopMark; place?: string; pin: HTMLElement } | null>(null);
  const openViewStop = (index: number, pin: HTMLElement) => {
    const point = points[index];
    const number = Number(pointKinds[index]?.text);
    if (!point || !number) return;
    const line = (shown?.geometry.coordinates ?? []) as LonLat[];
    const stop: RideStopMark = { point, number, name: namer.name(point)?.name, details: VIA_MARKS.detailsOf(point) };
    const along = line.length > 1 ? t("{distance} from the start", { distance: formatDistance(projectOnRoute(line, point).alongM) }) : null;
    setViewStop({ stop, place: along ? `${t("Stop {number}", { number })} · ${along}` : undefined, pin });
  };
  // Go's routes to choose from, all on the map in their colours, a press on one choosing it (lib/routeChoice.ts; the
  // owner, 2026-10-19). Not while riding, in Review, on a stale route, or while the way round an Avoid junction shows.
  // Plan draws them too where they are the later look's other calm corridors (Stephen, 2026-12-22).
  const choicesDrawn = choicesShownFor(mode === "go", picked) && !riding && !reviewing && !stale && !planEdited && !aroundAvoid && shown !== null;
  // The palette too: the rider's own route is drawn in the route's colour for it (routeColours.ts, routeCasing).
  const choices = useMemo(() => (choicesDrawn ? choiceFeatures(picked, choice) : null), [choicesDrawn, picked, choice, palette]);
  const routeColour = choicesDrawn && choice > 0 && picked ? choiceColour(candidateRoute(picked, choice) ?? picked, choice) : null;
  announceLevelNow.current = announceLevel(announceChoice, mode);
  const chooseAnnounce = (level: AnnounceLevel) => {
    setAnnounceChoice(level);
    writeAnnounceChoice(level);
    announce(level === "brief" ? t("Screen-reader detail: brief.") : t("Screen-reader detail: full."));
  };
  // A bikeshare ride's station choice (the Points section's, before): under Route, closed, as the mockup has it.
  const stations =
    usesBikeshare(preset) && points.length > 0 && hasStationLists(bikeshareOf(shown)) ? (
      <Fold title={t("Choose a station")} icon="bikeshare" className="stations-fold">
        <NearbyStations
          points={points}
          pins={stationChoice}
          onChoose={chooseStation}
          // A Rebalance Ride has no destination: the drop-off list is near the dock it starts from (Stephen,
          // 2026-11-07: "People should get around 3 options for start dock and end dock").
          startOnly={preset === "rebalance"}
        />
      </Fold>
    ) : null;
  // Discord sign-in from a Save form (the owner, 2026-10-21), where the server signs riders in: the plan is kept across it.
  const signInFromSave = me.sign_in
    ? (e: MouseEvent<HTMLAnchorElement>) => isPlainClick(e) && rememberPlanForSignIn(tabSession(), window.location.hash, linkNote !== "")
    : null;
  const actions = {
    // Signed out, Plan's Save route keeps the route on this device (intuitiveness review, 2026-11-21), so More has no
    // second Keep for offline then.
    routedLoop, linkNote, shareImage: () => setShareCardOpen(true), copyEmbed: () => void copyEmbed(), keepShown: keepShown && me.signed_in, keepForOffline, keeping, keepSpoken,
    downloadRoute,
    // The one Share's choices (RoutePanel.tsx ShareMenu; the owner's call on the 2026-12-02 review): the link through
    // the share sheet, and Plan's Share ride; how long the link is kept is Plan's, signed in.
    share: {
      route: () => sameRideFirst((secret) => void shareRoute(false, routeNav, secret)),
      ride: () => sameRideFirst(() => void shareRoute(true, routeNav), true),
      said: shareSaid,
      box: shareBox,
      keep: shareKeep,
      onKeep: mode === "plan" && me.signed_in ? setShareKeep : null,
    },
    // Go's Save (U2): signed in, to the account; signed out, kept on this device with Sign in to sync, as Plan's bar
    // does (a shared route's too). Where a browser cannot keep it, the form offers sign-in.
    save: saveProps ?? { defaultName: () => "", onSave: null, keepHere: keepShown ? keepForOffline : null, signIn: signInFromSave },
    savedNote: savedNoteShown,
  };
  // Go's ride types: before a route under the place chips, with one under the route card (edit-route redesign).
  // P3: the ride type in use first, pressed, then the rider's own and starred ones, in one row that scrolls sideways.
  // Go's default from the ride type list (the owner, 2026-11-21): a built-in ride type is My Go's ride; one of the
  // rider's own is My Go's ride set to its ride type, and Go starts on its sliders too (GO_START).
  const goDefault: GoDefault = {
    current: ownRides.goOwn ? `own:${ownRides.goOwn}` : goRide(myGo.ride, ownRides.goEbike),
    onSet: (key) => {
      const own = key.startsWith("own:") ? ownRides.list.find((o) => `own:${o.id}` === key) : undefined;
      if (own) setGoOwn(own.id);
      const base = own && ownSetup(own).preset;
      saveMyGoNow({ ...myGoRef.current, ride: base ? (base === "default" ? null : base) : setGoRide(key as RideId) });
      announceExtra(t("Go starts on {ride}.", { ride: own ? own.name : presetSaid(key as RideId) }));
    },
  };
  const ownInUse = matchingOwn(ownRides.list, preset, dials);
  // After a ride (the owner, 2026-11-21: "have the 'save as default' be an option after the ride is finished"): the ride
  // type ridden, a built-in one or one of the rider's own, where it is not already what Go starts on. A changed ride
  // type that is not one of the rider's own is not offered: it has no name to start on.
  const endedGoKey = ownInUse ? `own:${ownInUse.id}` : isCustom(preset, dials) ? null : rideInUse;
  const endedGoDefault =
    rideEnded && endedGoKey && takesGoDefault(preset) && (goDefaultSetAfter === rideEnded.n || goDefault.current !== endedGoKey)
      ? {
          name: ownInUse ? ownInUse.name : presetSaid(rideInUse),
          set: goDefaultSetAfter === rideEnded.n,
          onSet: () => {
            goDefault.onSet(endedGoKey);
            setGoDefaultSetAfter(rideEnded.n);
          },
        }
      : null;
  const rideTypeButton = (
    <RideTypeButton ride={rideInUse} mine={ownInUse?.name ?? null} changed={isCustom(preset, dials)} onOpen={(opener) => openView("ride", opener)} />
  );
  // The party on the share-bike ride types (PartySize.tsx; Stephen, 2026-12-12), under the ride type button.
  const goRides = offersParty(preset) ? (
    <>
      {rideTypeButton}
      <PartySize party={partyOf(dials)} onChange={(n) => commitDials({ ...dials, party: n > 1 ? n : undefined })} />
    </>
  ) : (
    rideTypeButton
  );
  const go = {
    onCalmer: takeCalmer,
    peek: goSheet === "peek",
    full: goSheet === "full" || (!narrow && goSheet !== "peek"),
    options: goOptions ? { list: goOptions, picked: pickedOption(goOptions, bikeshareOf(shown)), busy: stale, onPick: pickOption } : null,
    // Novice and Nervous's offer where only a busy road connects (v0.7.0): the trip on a transit ride type, its
    // bike legs still planned as Novice and Nervous plans them (`noviceLegs`, sent as novice_legs, kept in the link).
    onNoviceTransit: (id: PresetId) => {
      // The busy stretch to hop past (v0.11.0), for this trip only, as a chosen transit option is.
      const hop = noviceHopOf(shown);
      setNoviceHopPick(hop ? { trip: optionsKey(points, id), hop } : null);
      choosePreset(id, { ...chooseRideType(id, null, dials, preset), noviceLegs: true });
      const label = NOVICE_TRANSIT_CHOICES.find((c) => c.preset === id)?.label ?? presetSaid(id);
      announce(noviceTransitSaid(label));
    },
    noviceTrips: noviceTripsShown,
    onOpenPlan: () => changeMode("plan"),
    onGroupRideNoTrails: () => {
      choosePreset("group-ride", { ...chooseRideType("group-ride", null, dials, preset), trailsOff: true });
      // One press, as a transit pick is: in Plan too it plans at once rather than waiting for Route.
      sendNow.current = true;
      if (planFirst) setRouteAsk((n) => n + 1);
      announceExtra(`${presetSaid("group-ride")}.`);
    },
    // The route card (edit-route redesign, Stephen 2026-10-18): the start and the destination, and Edit route, which
    // opens Plan's points in a sheet; with a route and never during a ride.
    routeCard:
      !riding && (points.length >= 2 || plansFromStart(preset, points, planDials)) ? (
        <GoRouteCard
          start={fromHere.includes(points[0]) ? YOUR_LOCATION : goPlaceName(namer.name(points[0])?.name, points[0])}
          destination={
            loopVias
              ? tEs("Back to the start")
              : preset === "rebalance"
                ? // No destination: the dock is chosen at the pick-up dock, from the counts then (lib/rebalanceDock.ts).
                  REBALANCE_ENDS_AT_DOCK
                : goPlaceName(namer.name(points[points.length - 1])?.name, points[points.length - 1])
          }
          between={middleCountSaid(points, VIA_MARKS.isVia, loopVias)}
          onEdit={(opener) => openView("points", opener)}
        />
      ) : null,
    rides: goRides,
    onRoute: goRoute,
    // The nearest bike rack to the end, one press to end there (Stephen, 2026-11-01).
    endRack: endRack ? (
      <button type="button" className="secondary go-end-rack" onClick={() => endAtNearestRack(endRack)}>
        <Icon name="rack" size={18} />
        {endAtRackNow ? nextRackText(endRack) : endAtRackText(endRack)}
      </button>
    ) : null,
    // The climb figure opens Ride settings at the Hills slider (P3).
    onClimb: openHills,
    place: points.length >= 2 && !loopVias ? goPlaceName(namer.name(points[points.length - 1])?.name, points[points.length - 1]) : null,
    // "Add a stop", under the route card (Stephen 2026-10-18: kept one tap away); only with a route, never riding.
    addStop: goStops ? (
      <GoAddStop
        geoGate={geoGate}
        searchBias={goSearchBias}
        searchOrigin={goSearchOrigin}
        onPick={goAddStop}
        full={points.length >= maxPointsFor(preset)}
        orderShown={orderShown}
        ordering={ordering}
        onBestOrder={() => void bestOrder()}
      />
    ) : null,
    // A tap on the stress bar (the 2026-11-12 backlog, Go item 9): the map flies to the route's worst stretch, framed
    // clear of the sheet. The colour key is in Layers.
    // A full sheet covers the map, so it goes to half first and the stretch is framed once it has.
    onWorst: (line: LonLat[]) => {
      if (line.length === 0) return;
      if (goSheet === "full") setGoSheet("half");
      if (planSize === "full") setPlanSize("half");
      requestAnimationFrame(() => {
        const map = mapRef.current;
        if (!map) return;
        const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        map.fitBounds(frameAround(line), { padding: framePadding(), maxZoom: 17, duration: still ? 0 : 400 });
      });
    },
  };
  // A transit plan's options (lib/transit.ts): a press plans that one, for this trip; a departure the
  // rider would miss plans again, which takes the next one (lib/departure.ts).
  const transitControls = {
    onPick: (key: string) => {
      const option = transitOf(shown)?.options.find((o) => o.key === key);
      // A pick is one press: its plan goes at once (routing audit S26). The new pick changes planDials, so the
      // route effect runs and clears the flag in Go as in Plan.
      sendNow.current = true;
      setTransitPick({ trip, key });
      // In Plan too a trip picked is planned at once, as Route would (Stephen, 2026-10-21: "I can't even click on
      // the other options": the pick waited for Update route, and the list showed no change).
      if (planFirst) setRouteAsk((n) => n + 1);
      if (option) announce(optionChosenSaid(option));
    },
    announce,
    onMissed: retry,
    onRideRest: rideRestFromPanel,
  };
  const longTrip = longShown && (
    <LongTripCard
      key={longShown.body ?? longShown.id}
      id={longShown.id}
      plan={
        longShown.body === null
          ? null
          : {
              points: longShown.points,
              body: longShown.body,
              pressed: longShown.pressed,
              names: [longShown.points[0], longShown.points[longShown.points.length - 1]].map((point) =>
                myGo.home && atHome(point, myGo.home.point) ? t("Home") : (VIA_MARKS.nameOf(point) ?? namer.name(point)?.name ?? ""),
              ),
              located: fromHere,
              isPicked: VIA_MARKS.isPicked,
              places: [...(myGo.home ? [myGo.home] : []), ...(favoritePlaces ?? [])].map((place) => place.point),
            }
      }
      names={longShown.names}
      focus={longShown.body === null}
      signedIn={me.signed_in}
      signIn={
        signInFromSave &&
        ((e) => {
          signInFromSave(e);
          // The plan's own trip is found again by its plan.
          if (isPlainClick(e) && longShown.id && longShown.body === null) rememberTripForSignIn(tabSession(), longShown.id);
        })
      }
      onTrip={(id) => setLong((now) => now && (id === null && now.body === null ? null : { ...now, id, pressed: false }))}
      onStarted={() => {
        routePressed.current = null;
        setLong((now) => now && { ...now, pressed: false });
      }}
      getMap={getMap}
      mapOn={!riding && !reviewing}
      onWays={setLongWays}
      onOpen={openLongTrip}
    />
  );
  const routeSection = (
    <RouteSection key="route"
      {...{
        part: cardFolds ? "top" : undefined, mode, actions, stations, go, transitControls,
        stale, routeHeadingRef, status, announcement, slow, preset, dials, points, cancelLong, planButtonRef,
        confirmLong, errorRef, retry, longTrip, shown, answer: picked, choice, aroundAvoid, setAroundAvoid, routedPoints, federalRoute,
        narrow, setJunctionFocus, setScrubPoint, choose, startRide: pressStart, startChoice, startBusy: rideOpening === "start", startWaits: oldRoute ? (stale ? "planning" : "offline") : undefined, broadcastRide: { onPress: broadcastRide, onHold: broadcastQr, note: broadcastNote }, startRideRef, rideSize, setDials,
        mapOffer: shown && !riding ? <RouteMapOffer line={shown.geometry.coordinates as LonLat[]} after={startRideRef} /> : null,
        waterStatus, waterAlong, addWaterStop, climbsAlong, light, beachText, arriveMs, weather, weatherLead, offline: offlineError,
        barrierAvoid: planDials.barrierAvoid,
        // Plan's card after an edit (intuitiveness review, 2026-11-21).
        edited:
          mode === "plan" && planEdited
            ? {
                label: waitingNow ? ROUTING_LABEL : routeNow.label,
                onUpdate: routeNow.unavailable === null ? pressRoute : null,
                busy: waitingNow,
                why: routeNow.unavailable,
              }
            : null,
        compare:
          !planFirst || !shown || stale || routingNow
            ? null
            : {
                rows: comparing && compareKept && !planEdited ? compareRows(compareKept.route, shown) : null,
                kept: compareKept !== null,
                edited: planEdited,
                onKeep: keepToCompare,
                onUse: useKeptRoute,
                onStop: stopComparing,
              },
        // Check a route (the 2026-11-13 backlog, item 3): Plan only, on the route that follows the opened file as it stands.
        check:
          mode === "plan" && imported && fileShown()?.follows_file ? (
            <CheckRoute route={shown as RouteResponse} preset={preset} dials={planDials} getMap={getMap} plan={planCalmer} onUse={imported.verbatim ? (stretch, way) => void takeCalmerWay(stretch, way) : undefined} />
          ) : null,
        // Plan's chart tools (Plan experience item 5): click to centre the map, pick a stretch, try a way round it.
        chartTools:
          mode === "plan" && shown
            ? {
                onCentre: centreOn,
                stretch: (fromM: number, toM: number, clear: () => void) => {
                  const profile = usableProfile(shown);
                  // A file the plan follows without its own line has nothing to take a way round into.
                  const take = !(imported && fileShown()?.follows_file) || imported.verbatim;
                  return profile ? (
                    <ChartStretch route={shown} profile={profile} fromM={fromM} toM={toM} onClear={clear} preset={preset} dials={planDials} getMap={getMap} plan={planCalmer} onUse={take ? (stretch, way) => void avoidStretch(stretch, way) : undefined} />
                  ) : null;
                },
              }
            : null,
      }}
    />
  );

  const way = loop ? loopWay(dials, loop.implied) : "one-way";
  const sections: Record<SheetSection, ReactElement> = {
    presets: (
      <RideSection key="presets"
        {...{
          preset, dials, choosePreset, commitDials, route, typeCard: mode !== "go",
          // One distance control (the v0.26.0 review): while Plan's Loop by distance box shows, the Target distance
          // dial does not.
          hideTarget: mode === "plan" && showsBikeLoop(preset, points, dials.loop === true),
          // A day and start time, in Plan only (the owner, 2026-11-13: Go always plans from now).
          startTime: mode === "plan" && offersStartTime(preset),
          // Mountain Bike's ATV trails switch, in Plan only (the owner's choice, 2026-12-24: Go stays simple).
          atvTrails: mode === "plan",
          // Every ride setting in a popup (the owner, 2026-11-20: "Have it pop out to all ride parameters"), the same one
          // in Go (2026-11-21: "just have the same control popout for both"), so a link's waits, sharp turns and Fewer
          // turns are planned with, and seen, in Go too.
          popout: true,
          go: goDefault,
          shown: mode !== "go" || view === "ride",
          onDone: mode === "go" ? backToPlanner : undefined,
          ask: mode === "go" ? settingsAsk : undefined,
          // On a phone this screen covers the map bar, so its Done is Update route once a setting changed.
          card: cardFolds,
          onUpdate: narrow && settingsEdited && !waitingNow && routeNow.unavailable === null ? pressRoute : null,
          onReroute: drawn || waitingNow ? reroute : null,
          // Start from here (the owner, 2026-10-16: "You should be able to make changes then start from the edit
          // default"): the route these changes planned, ridden at once; the changes are saved as they are made. The
          // same Start as the route panel's, closing the settings first.
          end:
            mode === "go" && shown && !stale && !oldRoute && !riding && rideableRoute(shown) ? (
              <div className="actions ride-sheet-start">
                <button
                  type="button"
                  className="start-button"
                  aria-busy={rideOpening === "start" || undefined}
                  aria-disabled={rideOpening === "start" || undefined}
                  onClick={() => {
                    // A press while Ride's code is still loading is ignored, the settings left open.
                    if (rideOpening) return;
                    showPlanner(false);
                    pressStart();
                  }}
                >
                  <Icon name="play" />
                  {simulatesRides() ? SIMULATE_RIDE : t("Start ride")}
                </button>
              </div>
            ) : null,
          onSaid: announce,
          // The rider's own speed, under Hills (the owner, 2026-10-27: "next to hill speed or max grade").
          ridingSpeed: {
            mph: ridingSpeed,
            saved: speedFor(ridingSpeeds, rideInUse),
            onChange: (mph: number | null) => setTripSpeed({ ride: rideInUse, mph }),
            onSave: me.signed_in
              ? (mph: number | null) => {
                  setRidingSpeeds((now) => keepSpeed(now, rideInUse, mph));
                  setTripSpeed(null);
                  announce(savedWords(mph, ownSpeedMph(preset, dials.assist)));
                }
              : undefined,
          },
        }}
      />
    ),
    points: pointsSection,
    route: routeSection,
  };

  const rideCard = (
    <RideCard
      key="card"
      folds={cardFolds}
      title={() => cardTitle(points, (point) => (fromHere.includes(point) ? t("your location") : namer.name(point)?.name), VIA_MARKS.isVia, loopVias, way)}
      open={cardOpen}
      onOpen={setCardOpen}
      points={sections.points}
      ways={
        loop && {
          label: loopWays(preset).find((choice) => choice.way === way)?.label ?? "",
          choice: <LoopWays loop={loop} loopHintId={loopHintId} preset={preset} dials={dials} commitDials={commitDials} />,
        }
      }
      ride={sections.presets}
      below={<FerryCheck preset={preset} dials={dials} route={route} onCommit={commitDials} />}
      onInput={(event) => {
        pointTyped.current = event.target;
      }}
    />
  );

  // A Mass Ride or Group Ride link, in Go or riding: the others on the route (RideGroup), by the link's points. A
  // link shared as a ride (Share ride), any ride type, while its route is the one shown or ridden: as a Group Ride
  // where it is not a Mass Ride. One shared as a route has none.
  const rideGroupPoints = riding && rideStart ? rideStart.points : points;
  const onShared = sharedOpen !== null && (riding ? rideStart?.route : shown) === sharedOpen.answer ? sharedOpen : null;
  // The shared line itself, not a re-route its sharer took off it: everyone is placed along the one route.
  const rideGroupRoute = onShared ? onShared.answer : riding && rideView ? rideView.route : shown;
  const rideGroupType: RideLinkType | null =
    onShared && !onShared.ride ? null : isRideLink(preset, rideGroupPoints) ? preset : onShared && rideGroupPoints.length >= 2 ? "group-ride" : null;
  // A broadcast (a ride link with its leader): the sharer leads it, and one who opened it follows the leader, in Plan
  // too (watching from a computer), not only in Go or riding.
  // Following a broadcast whose link this page opened: Broadcast passes that link on (followedLink), never one
  // without its key (lib/rideGroup.ts followsWithoutKey).
  const passesOn =
    onShared !== null && !onShared.own && !!onShared.lead && SHARED_LINK !== null && onShared.id === SHARED_ID && !followsWithoutKey({ leading: false, secret: onShared.secret });
  const rideBroadcast = onShared?.ride && onShared.id && onShared.lead ? { id: onShared.id, lead: onShared.lead, leading: onShared.own === true, secret: onShared.secret ?? null } : null;
  // Ride mode's Broadcast: the plan's own route, or a ride kept on this device whose plan is gone (resumed, or planned
  // again since: its link is then the ride's own, rideOwnShare), not Ride the rest's or a detour from Roam. A ride
  // opened from someone else's link too (Stephen 2026-10-29: "A ride opened should allow sharing too"): their
  // broadcast is passed on as it is, its sharer still leading (never one without its key, nor a ride of the rider's own
  // in its place); a route they shared becomes the rider's own broadcast.
  const rideCanBroadcast = !sim && !!rideStart && !rideStart.roam && (rideStart.route === shown || rideStart.kept === true) && (!rideStart.follows || !!rideStart.passOn);
  // While leading a broadcast from Roam, its own riders' group is the only one (a Group Ride detour starts none).
  const rideGroupLine =
    !sim && !roamBroadcast?.leading && (goMode || riding || (rideBroadcast && !rideBroadcast.leading)) && rideGroupType && rideGroupRoute ? (rideGroupRoute.geometry.coordinates as LonLat[]) : null;

  // Units (lib/units.ts) reload the page: signed in, the account gets the new choice first, so the sign-in on the
  // reload does not put the old one back. Before the account's settings are read, nothing is saved (it would replace
  // them): the account is read then and saved with only the units changed, or, still unreadable, the choice stays on
  // this device (saveUnitsUnsynced) while the sign-in read is tried again. Settings and a ride's settings popup both use it.
  const saveSettingsNow = !me.signed_in
    ? undefined
    : !settingsSynced
      ? () => saveUnitsUnsynced(window.location.origin, deviceSettings({ preset, dials }, undefined, weightStore.current?.setting()).units)
      : async () => {
          const doc = deviceSettings({ preset, dials }, undefined, weightStore.current?.setting());
          const saved = await saveSettings(window.location.origin, doc);
          if (saved) {
            lastSettings.current = doc;
            layersKept(doc);
          }
          return saved;
        };
  // Save route (signed in), for the route shown or the file opened: Save & load's top. Share is the route's own one
  // Share (RoutePanel.tsx ShareMenu), beside Start.
  const locateButton = <LocateButton onLocate={() => void goLocate()} locating={locating} />;
  const gpxShareControls = saveProps && (shown || (imported?.verbatim && !importEdited)) ? <SaveRoute {...saveProps} /> : null;
  return (
    <div className={`app${onBike ? " riding" : ""}${roaming ? " roaming" : ""}${goMode && !onBike ? " go-mode" : ""}${accessMode ? " access-mode" : ""}`}>
      {/* Past the map, its markers and its controls (up to 150 junction
          markers come before the planner), to the planner (lib/skipLink.ts). */}
      {/* The page's first stop and first in a screen reader's order, hidden until focused: accessibility mode's
          switch (OWNER-DECISIONS 455, 455a): a button with aria-pressed and a constant name. */}
      <button type="button" className="access-link" aria-pressed={accessMode} onClick={() => toggleAccessMode(true)}>
        {t(ACCESS_LABEL)}
      </button>
      {onBike ? (
        // During a ride (or Roam) the planner is hidden: the link goes to Ride mode instead.
        <a className="skip-link" href="#ride-heading" onClick={(event) => skipToPlanner(event, document.getElementById("ride-heading"))}>
          {SKIP_TO_RIDE_TEXT}
        </a>
      ) : (
        <a className="skip-link" href="#route-planner" onClick={(event) => skipToPlanner(event, panelRef.current)}>
          {SKIP_LINK_TEXT}
        </a>
      )}
      {/* Go's bar over the map, first in the reading order as it is at the top of the screen. */}
      {!onBike && goMode && (
        <GoTopBar
          mode={mode}
          onMode={changeMode}
          modes={switchModes(canReview)}
          onMenu={(button) => openView("settings", button)}
          onLayers={(button) => openView("layers", button)}
          locate={accessMode && locateButton}
        />
      )}
      {/* The map, the planner and the overlays each in a guard: an error in one during a ride or Roam leaves it out and
          the ride goes on (RideGuard.tsx); off the bike the crash screen shows as before. */}
      <RideGuard on={onBike}>
      <LiveMap
        points={onBike || reviewing ? NO_POINTS : points}
        loopVias={loopVias}
        openAt={OPEN_AT}
        openNear={OPEN_NEAR}
        pointWarnings={onBike || reviewing ? undefined : pointWarnings}
        route={riding && rideView ? rideView.route : reviewing || roaming ? null : shown}
        stale={riding ? false : stale || planEdited}
        permitsOn={!riding && permitsShown(permitsOn, mode)}
        // Plan's ghost of the last route; else the standard way through a closure the route goes round, dashed
        // beside it (v0.8.2), in Go and Plan, and on the ride the line not being followed.
        ghost={riding ? (rideView?.other ?? null) : reviewing ? null : ((planFirst && keptDashed && compareKept ? compareKept.route.geometry.coordinates : null) ?? ghost ?? shown?.closure_through?.geometry.coordinates ?? null)}
        wayBackTo={riding ? (rideView?.wayBackTo ?? null) : null}
        planLegs={riding || reviewing || mode !== "plan" ? null : loopVias ? NO_LEGS : planDrawn}
        {...(longShown && longWays && !riding && !reviewing ? { ghost: null, planLegs: null } : {})}
        lightMarks={riding || mode !== "plan" ? null : light}
        stressVisible={stressVisible && stress === "available"}
        when={mapWhen(dials.when ?? null)}
        framePadding={framePadding}
        coveredBelow={coveredBelow}
        onStressAvailability={setStress}
        onMapClick={onBike || reviewing ? ignore : tapMap}
        onMovePoint={onBike || editsLocked ? ignore : move}
        pointsLocked={editsLocked}
        onLockedPress={editsLocked && !riding && !reviewing ? sayRouteLocked : undefined}
        lineEdit={riding || reviewing || editsLocked ? null : lineEdit}
        choices={choices}
        routeColour={routeColour}
        onPickRoute={choicesDrawn ? choose : undefined}
        onLineDrop={riding || reviewing || editsLocked ? ignore : insertOnLine}
        pressSetsEnd={goTapSetsEnd(mode)}
        onRemovePoint={riding || editsLocked ? ignore : removeFromMap}
        onSwitchKind={riding || editsLocked ? ignore : switchKind}
        // A Ctrl+click is a stop, its name asked first (2026-10-24); in Go only once there is a route to add it to.
        onStopAt={onBike || reviewing || editsLocked || (goTapSetsEnd(mode) && points.length < 2) ? undefined : askStopAt}
        onRenameStop={onBike || reviewing || editsLocked ? undefined : renameStop}
        stopLabels={stopLabels}
        onStopPress={editsLocked && !onBike && !reviewing ? openViewStop : undefined}
        rideStops={riding ? (rideView?.stops ?? null) : null}
        onRideStop={riding ? rideView?.onStop : undefined}
        legFocus={riding ? (rideView?.legFocus ?? null) : null}
        // The route's notes: on the map in Plan, Go and a ride; in Plan each opens to change or remove it.
        routeNotes={reviewing || roaming ? null : notes}
        onNotePress={mode === "plan" && !onBike && !reviewing ? openNote : undefined}
        markerReset={markerReset}
        // The rider and the accuracy circle from the ride's or Roam's store; off the bike, the located point's circle.
        riderFrom={riding ? rideRider : roaming ? roamRider : null}
        hereCircle={hereCircle}
        nextVehicle={riding ? (rideView?.vehicle ?? null) : null}
        transitPath={riding ? (rideView?.transitPath ?? null) : null}
        // Go, before a destination: its start, the location found, drawn as the ride's still dot (the owner,
        // 2026-10-17: the location centred, so it is seen). With a route its start pin marks it.
        youDot={!onBike && mode === "go" && points.length === 0 && goStart.kind === "here" ? goStart.point : null}
        follow={onBike && follow}
        rideLabels={onBike}
        // The owner, 2026-10-20: the map's junction buttons, zoom and credits are only extra swipes for a screen reader in a ride.
        screenReaderRide={onBike && ridePrefs.output === "screen-reader"}
        headingUp={headingUp}
        onFollowBroken={() => setFollow(false)}
        onRiderMoved={() => {
          movedByHand.current = true;
          everyone.stop();
        }}
        followReset={followReset}
        ridePanelFrom={ridePanel}
        junctionFocus={junctionFocus}
        scrubFrom={scrubPoint}
        lettered={riding ? (rideView?.lettered ?? null) : roaming && roamLettered ? roamLettered.places : lettered}
        onLettered={riding ? (rideView?.onLettered ?? ignore) : roaming && roamLettered ? roamLettered.pick : pickLettered}
        letteredShown={riding || (roaming && roamLettered) ? null : letteredShown}
        letteredRefit={letteredRefit}
        stopActionFor={stopActionFor}
        // Not on a ride: its re-plans use the dials it started with, so a press there would change nothing.
        barrierAvoided={riding ? NO_BARRIERS : barrierAvoided}
        onBarrierAvoid={riding ? undefined : (item, on) => {
          setBarrierAvoid((now) => toggleBarrierAvoid(now, bypassPlan, item, on));
          // One press plans again, in Plan too: the card says "Planning again".
          setRouteAsk((n) => n + 1);
          announce(barrierAvoidSaid(on));
        }}
        onClosureBypass={(item, on) => {
          setClosureBypass((now) => toggleBypass(now, bypassPlan, item.id, on));
          announce(bypassSaid(item, on));
        }}
        onReady={(map) => {
          mapRef.current = map;
          setMapReady(true);
          setStopCardFrame({ padding: framePadding, instant: () => window.matchMedia("(prefers-reduced-motion: reduce)").matches });
          const found = centreWhenReady.current;
          centreWhenReady.current = null;
          if (found?.asked) flyToInView(found.point, 15, true);
          else if (found) openOnRider(found.point);
          void fetchCoverage(window.location.origin).then((coverage) => {
            // Look-ups waiting on the answer go on once this has run.
            settleCoverage();
            if (coverage) {
              setMapDay(mapDataDay(coverage.properties));
              setAtvTrailsReady(coverage.properties);
              // Where the bikeshare and transit ride types make sense, judged here on the device (the owner, 2026-12-23).
              setRidePlaces(parseRidePlaces(coverage.properties));
            }
            if (coverage && mapRef.current === map) {
              // The map's areas, as the API serves them: where a point is covered, and how far the map pans.
              const rings = coverageRings(coverage);
              setCoverageRings(rings);
              keepAreas(rings);
              // A first fix far away, judged before the areas came, is kept now.
              if (hereRef.current) writeLastSpot(hereRef.current.point);
              // A map with Southwest Florida (Naples) has its beaches (lib/beaches.ts).
              if (insideCoverage([-81.795, 26.142])) void loadBeaches(beachesUrl).then(setBeachData);
              const [w, s, e, n] = coverageEnvelope();
              map.setMaxBounds([
                [w - MAX_BOUNDS_PAD, s - MAX_BOUNDS_PAD],
                [e + MAX_BOUNDS_PAD, n + MAX_BOUNDS_PAD],
              ]);
              syncWidestZoom(map);
              // A spot link's place, now known to be off this map: the map opens as usual.
              if (OPEN_AT && knownOutside(OPEN_AT)) {
                map.jumpTo({ center: DC_CENTRE, zoom: OPENING_ZOOM });
                if (goStartRef.current.kind === "here") openOnRider(goStartRef.current.point);
              }
              if (addCoverageMask(map, coverage)) setCoverageShown(true);
              judgeAgain();
            }
          });
          watchForFacilities(map, setFacilitiesShown);
          watchForCapacity(map, () => setCapacityTiles(true));
          watchZoom(map, (z, byRider) => {
            zoomByRider.current = byRider;
            setZoom(z);
          });
        }}
        onCanvasFocus={(focused) => setCrosshair((c) => (c.canvas === focused ? c : { ...c, canvas: focused }))}
        rail={rail}
        railClosedReason={railClosedReason}
        railStatusNow={railStatusNow}
        railBadges={railBadgesOf}
        massCapacity={massMap}
        massArea={isMassRide(preset)}
        massHazards={massHazards}
        water={waterData}
        beaches={beachData}
        waterPrefs={waterPrefs}
        climbs={climbs.data}
        climbsOn={climbsOn}
        climbsFrom={climbsFrom}
        onRideClimb={onBike ? ignore : rideClimb}
        climbCardRequest={climbCardRequest}
        federalVisible={federalShown(preset, federalOn)}
        federalWanted={federalShown(preset, true) /* Mass Ride: the planner's points list needs the data whatever the switch says */}
        onFederalStatus={setFederalStatus}
        onFederalData={setFederalData}
        onStationPoint={onBike ? ignore : placeStation}
        stationEndFromHere={mode === "go" && !onBike}
        stationOnFoot={endsOnFoot(preset)}
        onTransitStops={(stations) => (transitStops.current = stations)}
        stationFrom={walkFrom}
        onRoadInfo={onBike ? ignore : setRoadInfo /* no road panel (and its Add a stop) during a ride or Roam */}
        help={
          planFirst && !onBike ? (
            <PlanEnglish value>
              <div {...planLanguageAttributes()}>
                <PlanTips points={points.length} loopVias={loopVias} accessMode={accessMode} coverageShown={coverageShown} toggleAccessMode={toggleAccessMode} announce={announce} onKeys={() => setKeysOpen(true)} />
              </div>
            </PlanEnglish>
          ) : null
        }
        tools={
          onBike ? null : !accessMode ? (goMode && <div className="maplibregl-ctrl-group">{locateButton}</div>) : (
          <MapTools
            toggleRef={toolsToggleRef}
            onAddPoint={addAtCentre}
            addDisabled={!goTapSetsEnd(mode) && points.length >= maxPointsFor(preset)}
            maxPoints={maxPointsFor(preset)}
            setsEnd={goTapSetsEnd(mode)}
            onRoadInfo={roadInfoAtCentre}
            onCrosshair={toolsCrosshair}
            onShown={toolsShown}
          />
          )
        }
      />
      </RideGuard>
      {/* The map's overlays: one failing during a ride leaves them out, not the ride (RideGuard.tsx). */}
      <RideGuard on={onBike}>
      <RepairStandsOverlay getMap={getMap} places={Array.isArray(repairData) ? repairData : null} on={waterPrefs.on && !onBike} pixelRatio={Math.min(2, Math.max(1, Math.round(window.devicePixelRatio || 1)))} actionFor={stopActionFor} />
      <RacksOverlay getMap={getMap} racks={racks} on={waterPrefs.on && !onBike} pixelRatio={Math.min(2, Math.max(1, Math.round(window.devicePixelRatio || 1)))} actionFor={rackActionFor} />
      <Once when={placesOn}>
        <PlacesOverlay getMap={getMap} places={Array.isArray(placesData) ? placesData : null} on={placesOn && !onBike} words={sightWords} actionFor={stopActionFor} framePadding={framePadding} />
      </Once>
      <Once when={campsitesOn}>
        <CampsitesOverlay getMap={getMap} url={campsitesUrl} on={campsitesOn} pixelRatio={Math.min(2, Math.max(1, Math.round(window.devicePixelRatio || 1)))} actionFor={stopActionFor} onMissing={setCampsitesMissing} />
      </Once>
      <Wilderness getMap={getMap} />
      <Ferries getMap={getMap} riding={onBike} actionFor={ferryActionFor} />
      <TimeZones getMap={getMap} served={coverageShown} />
      <GhostBikes getMap={getMap} riding={onBike} />
      <PlanetWalk getMap={getMap} riding={onBike} actionFor={stopActionFor} />
      <BoundaryStones getMap={getMap} riding={onBike} actionFor={stopActionFor} />
      <FoodOverlay getMap={getMap} results={grocery ? null : foodAll} search={foodFound?.search ?? null} on={letteredOf === "food" && !onBike} actionFor={stopActionFor} />
      <TrailMilesOverlay getMap={getMap} data={trailMiles} pixelRatio={Math.min(2, Math.max(1, Math.round(window.devicePixelRatio || 1)))} />
      {/* Not in Go, and not on the Mass Ride map (lib/scenicLayer.ts scenicShown). */}
      <ScenicOverlay getMap={getMap} places={Array.isArray(placesData) ? placesData : null} on={scenicShown(scenicOn, mode, massMap)} placesOn={placesOn && !onBike} />
      {/* Go and Plan, not the Mass Ride map (lib/intervals.ts). */}
      <IntervalsOverlay getMap={getMap} on={intervalsShown} data={intervalsDrawn} />
      {winterHeld && <WinterMarks getMap={getMap} />}
      <SurveyOverlay getMap={getMap} on={surveyShown} spots={survey.spots} onPick={pickSurveySpot} />
      <Once when={surveyOpen.spot !== null}>
        <SurveyCard
          spot={surveyOpen.spot}
          origin={window.location.origin}
          signedIn={me.signed_in}
          onSent={(spot, mine) => {
            survey.drop(spot.id);
            setSurveyMine(mine);
          }}
          // Done after a send moves on to the next spot the ride passed; Cancel or Escape stops there. Skip moves on
          // without sending: the skipped one stays on the map, to be asked another time.
          onClose={(sent) => setSurveyOpen((run) => (sent ? surveyRunNext(run) : surveyRun([])))}
          progress={surveyRunProgress(surveyOpen)}
          onSkip={() => setSurveyOpen(surveyRunNext)}
        />
      </Once>
      <BikeshareDocksOverlay
        active={docksActive}
        getMap={getMap}
        ask={docksAsk}
        operators={docksOperators}
        pixelRatio={Math.min(2, Math.max(1, Math.round(window.devicePixelRatio || 1)))}
        riding={onBike}
        onReport={onDocksReport}
      />
      </RideGuard>
      {roamBroadcast && (roamBroadcast.leading ? onBike : !rideGroupLine) && (
        <LiveRiderPoint ride={rideRider} roam={roamRider} fallback={here ? here.point : null}>
          {(riderHere, riderLive) => (
            <RideGroup
              type="group-ride"
              line={NO_POINTS}
              getMap={getMap}
              here={riderHere}
              livePoint={riderLive}
              broadcast={{ ...roamBroadcast, roam: true }}
              home={myGo.home?.point ?? null}
              riding={onBike}
              onAlert={onGroupAlert}
              leaderRoute={null}
              onDots={setRideDots}
              controls={onBike || !goMode}
              leads={roamBroadcast.leading}
            />
          )}
        </LiveRiderPoint>
      )}
      {rideGroupLine && (
        <LiveRiderPoint ride={rideRider} roam={null} fallback={here ? here.point : null}>
          {(riderHere, riderLive) => (
            <RideGroup
              type={rideGroupType ?? "group-ride"}
              line={rideGroupLine}
              getMap={getMap}
              here={riderHere}
              livePoint={riderLive}
              broadcast={rideBroadcast}
              home={myGo.home?.point ?? null}
              secret={rideGroupType !== null && !onShared ? groupSecret : null}
              riding={riding}
              onAlert={onGroupAlert}
              onDots={setRideDots}
              onRiders={setRideRiders}
              ridersElsewhere={riding && rideCanBroadcast && rideBroadcast !== null}
              ridersAsk={ridersAsk}
              // The count and Send alert while riding only (the 2026-10-28 audit, P6), and to a computer watching a broadcast.
              controls={riding || (rideBroadcast !== null && !rideBroadcast.leading && !goMode)}
              // The roles are offered to the ride's leader: one who planned it, or shares it; one following another's link is a Participant.
              leads={!(onShared && !onShared.own)}
              // The follower's join sheet and the dot question on one screen (Stephen 2026-10-30): the question waits for
              // the sheet while its connections are read, then asks with the route's buttons above it.
              askHeld={joinHeld && joinAsk === null}
              join={riding && joinAsk ? { ask: joinAsk, onAction: joinAction, onClose: closeJoin } : null}
              leaderRoute={rideBroadcast?.leading ? ((riding && rideView ? rideView.route : shown)?.geometry.coordinates as LonLat[] | undefined) : null}
            />
          )}
        </LiveRiderPoint>
      )}
      <PlanKeysDialog open={keysOpen && mode === "plan" && !riding} on={keysOn} onSwitch={switchKeys} onClose={() => setKeysOpen(false)} />
      <Once when={loadShown}>
        <LoadRouteDialog
          open={loadShown}
          onClose={() => setLoadOpen(null)}
          signedIn={me.signed_in}
          signIn={signInFromSave}
          tripsOn={me.long_trips}
          preset={preset}
          inGo={mode === "go"}
          onGpx={(choice, file) => {
            // The popup goes, and the file opens as Save & load's Open GPX… does, on the ride type and followed as chosen.
            gpxChoice.current = choice;
            setLoadOpen(null);
            dropGoWait();
            gpxOpener.current?.(file);
          }}
          onAdded={() => setMyRoutesVersion((v) => v + 1)}
          {...openFromList}
          onDraftSaved={(id) => {
            // Saved from the list while on screen: a ride on it no longer offers Save route.
            if (draftOpen.current?.id === id) draftOpen.current = null;
          }}
          onDraftDeleted={(id) => {
            if (draftOpen.current?.id === id) draftOpen.current = null;
          }}
        />
      </Once>
      {viewStop && (
        <StopCard stop={viewStop.stop} place={viewStop.place} pin={viewStop.pin} line={(shown?.geometry.coordinates ?? []) as LonLat[]} onClose={() => setViewStop(null)} />
      )}
      <StopNameDialog ask={stopAsk} onDone={stopNamed} onCancel={() => setStopAsk(null)} />
      <NoteDialog ask={noteAsk} onDone={noteDone} onRemove={noteRemoved} onCancel={() => setNoteAsk(null)} fallbackFocus={mapFocus} />
      <ResumeRideDialog
        open={leftAsk !== null && !carryOn && !riding && !roaming}
        destination={leftAsk && !leftAsk.loop ? (leftAsk.destination ?? namer.name(leftAsk.points[leftAsk.points.length - 1])?.name ?? null) : null}
        onResume={resumeLeft}
        busy={rideOpening === "resume"}
        onNotNow={dropLeft}
        onLater={() => setLeftAsk(null)}
      />
      <SameRideDialog open={sameRideAsk !== null} lead={sameRideAsk?.edited ? SAME_RIDE_EDITED_LEAD : undefined} onSame={() => answerSameRide(true)} onNew={() => answerSameRide(false)} onCancel={() => answerSameRide(null)} />
      <FullAccountDialog
        propose={roomAsk?.propose ?? null}
        onCancel={() => setRoomAsk(null)}
        onDelete={() => {
          const asked = roomAsk;
          setRoomAsk(null);
          if (!asked) return;
          void saveRoute(origin, { ...asked.body, make_room: asked.propose.id }).then((outcome) => {
            if (!outcome.ok) {
              announce(outcome.message || SAVE_FAILED());
              return;
            }
            setMyRoutesVersion((v) => v + 1);
            if (openSavedRoute.current?.id === asked.propose.id) openSavedRoute.current = null;
            savedNow(outcome.route, asked.body.tags, asked.body.fixed);
            announce(savedLine(asked.name, outcome.route));
            asked.onSaved?.();
          });
        }}
      />
      {iceFirst && iceFirst !== "checking" && (
        <IceFirstDialog
          why={iceFirst.why}
          onChoose={iceFirst.choose}
          onCancel={() => {
            dropIceFirst();
            announce(CANCELLED_SAID);
          }}
        />
      )}
      <StartOnComputerDialog
        open={computerAsk !== null}
        onBack={() => setComputerAsk(null)}
        onAnyway={() => {
          const asked = computerAsk;
          computerOk.current = true;
          rememberStartAnyway(tabSession());
          setComputerAsk(null);
          // Still inside the press, so Broadcast's share sheet may open.
          if (asked === "broadcast") broadcastRide();
          else if (asked === "qr") broadcastQr();
        }}
      />
      <Once when={qrAsk !== null}>
        <BroadcastQrDialog ask={qrAsk} onClose={() => setQrAsk(null)} />
      </Once>
      {/* With a ride's dots (RideGroup), the sheet is theirs: shown with the dot question, or alone. */}
      <BroadcastJoinDialog ask={riding && !rideGroupLine ? joinAsk : null} onAction={joinAction} onClose={closeJoin} />
      <ClosureDialog ask={closureAsk} onReroute={() => void closureReroute()} onAnyway={closureAnyway} onCancel={closureCancel} />
      <Once when={weatherSheetOpen}>
        <WeatherSheet
          open={weatherSheetOpen && !riding}
          hours={rideHours.hours}
          failed={rideHours.failed}
          points={sheetPoints}
          paceMs={sheetPace}
          alerts={weather?.alerts ?? NO_ALERTS}
          alertsUnchecked={!weather || weather.unchecked.includes("alerts")}
          plannedStartMs={startsMs}
          name={imported?.name ?? null}
          onClose={closeWeatherSheet}
        />
      </Once>
      <Once when={shareCardOpen && shareCardSource !== null && mode !== "go" && !riding}>
        <ShareCardDialog
          open={shareCardOpen && shareCardSource !== null && mode !== "go" && !riding}
          source={shareCardSource}
          settled={shareCardSettled}
          keepKey={JSON.stringify(keepFields(shareKeep))}
          makeLink={shareCardLink}
          onClose={() => setShareCardOpen(false)}
        />
      </Once>
      <GoSpotDialog
        request={spotOpen ? goSpot : null}
        lookup={spotLookup}
        fallbackName={(point) => namer.name(point)?.name}
        here={spotOpen ? lastHere() : null}
        rows={spotRows}
        onRoute={spotOnRoute}
        rack={spotRack ? { text: rideToRackText(spotRack), onPress: (heading) => rideToRack(spotRack, heading) } : null}
        onRouteHere={goRouteHere}
        onPick={(index) => pickSpot(index, true)}
        onRoadInfo={(point) => setRoadInfo({ point, origin: "spot" })}
        onClose={closeGoSpot}
        fallbackFocus={mapFocus}
      />
      <RoadInfoDialog
        request={roadInfo}
        massRide={massMap}
        hazards={massHazards}
        station={roadInfo ? stationNearSpot([...RAIL_STATIONS, ...transitStops.current()], rail, roadInfo.point, WMATA_SLUGS)?.station ?? null : null}
        rail={rail}
        stationClosed={railClosedReason}
        avoid={roadInfo ? avoidNearSpot(route, roadInfo.point) : null}
        junctionShown={roadInfo ? shownNear(route, roadInfo.point) : null}
        federal={roadInfo && federalShown(preset, true) ? federalAreaAt(roadInfo.point, federalData) : null}
        climb={roadInfo ? climbNearSpot(climbs.bySpot, roadInfo.point, climbsFrom) : null}
        onShowClimb={showClimbCard}
        trailMiles={trailMiles}
        onClose={closeRoadInfo}
        fallbackFocus={mapFocus}
        onStressChanged={(generation) => {
          // An instance admin changed a road (OWNER-DECISIONS 441h): the map asks for its tiles again.
          const map = mapRef.current;
          memory?.forget();
          if (map) refreshStressTiles(map, window.location.origin, generation);
        }}
        // Go with the rider's location as its start: Set as end is open before the plan has a point (2026-10-28).
        plan={{ count: points.length, loop: loopVias, startKnown: mode === "go" && goStart.kind === "here" }}
        // Its Add as stop (after a long press or a right-click) asks for the stop's name first (2026-10-24). In Go before
        // the plan has a point, Set as end routes there from the location, as Route here does.
        onPlace={(choice, point, asVia) =>
          choice === "end" && mode === "go" && points.length === 0 ? goRouteHere(point) : choice === "via" && !asVia ? askStopAt(point) : placeSpot(choice, point, asVia)
        }
        onRouteHere={mode === "go" ? goRouteHere : undefined}
        trailRider={trailRider}
        onAddNote={mode === "plan" ? addNoteAt : undefined}
        onSaveFavorite={me.signed_in ? (point) => void addFavoriteAt(point) : undefined}
      />
      {crosshairShown && (
        <div className="crosshair" aria-hidden="true" style={crosshairAt ? { left: crosshairAt.x, top: crosshairAt.y } : undefined} />
      )}
      {planBar && (
        <PlanEnglish value>
        <div
          className="plan-map-bar"
          {...planLanguageAttributes()}
          ref={planBarHeight}
          role="group"
          aria-label={t("Route and edits")}
          onFocus={() => (barFocused.current = true)}
          onBlur={(event) => {
            // A button of the bar taken away leaves no focus behind; a click on nothing in particular leaves it on
            // the page, with the button still there, and is not followed.
            if (event.relatedTarget || (event.target as Element).isConnected) barFocused.current = false;
          }}
        >
          {can.undo && (
            <button type="button" className="secondary plan-bar-small" data-history="undo" onClick={undo} aria-label={t("Undo")} title={t("Undo")} aria-keyshortcuts="Control+Z Meta+Z">
              <Icon name="undo" size={20} />
            </button>
          )}
          {can.redo && (
            <button type="button" className="secondary plan-bar-small" data-history="redo" onClick={redo} aria-label={t("Redo")} title={t("Redo")} aria-keyshortcuts="Control+Shift+Z Meta+Shift+Z Control+Y">
              <Icon name="redo" size={20} />
            </button>
          )}
          {barRoute && (
            <button
              type="button"
              className="plan-bar-route"
              aria-disabled={waitingNow ? true : undefined}
              onClick={() => {
                if (!waitingNow) pressRoute();
              }}
            >
              <Icon name="routes" size={20} />
              {waitingNow ? ROUTING_LABEL : routeNow.label}
            </button>
          )}
          {barSave && (
            <SaveRoute
              defaultName={saveProps?.defaultName ?? (() => "")}
              onSave={saveProps?.onSave ?? null}
              defaultTags={saveProps?.defaultTags}
              defaultFixed={saveProps?.defaultFixed}
              bar
              saveAnd={{
                share: (say) => sameRideFirst((secret) => void shareRoute(false, routeNav, secret, true).then(({ said, box }) => say(said, box))),
                shareNote: linkNote,
                garmin: (say) => sendToGarminRoute((made) => say(typeof made === "string" ? made : made.line)),
                wahoo: (say) => sendToWahooRoute((made) => say(typeof made === "string" ? made : made.line)),
              }}
              // Signed out, Save keeps the route on this device, with Sign in to sync beside what it says; no Download
              // GPX here, the route row's GPX is one press away (intuitiveness review, 2026-11-21).
              keepHere={!me.signed_in && keepShown ? keepForOffline : null}
              signIn={signInFromSave}
            />
          )}
          {barLoad && (
            <button type="button" className="secondary plan-bar-route plan-bar-load" aria-haspopup="dialog" onClick={() => setLoadOpen("plan")}>
              <Icon name="file" size={20} />
              {LOAD_ROUTE}
            </button>
          )}
          {/* Its description is the card's line on what a ride does (RoutePanel start-ride-hint). */}
          {barStart && shown && (
            <button type="button" ref={startRideRef} className="secondary plan-bar-route plan-bar-start" onClick={pressStart} aria-label={startWords(shown).join("")} aria-describedby="start-ride-hint" aria-busy={rideOpening === "start" || undefined} aria-disabled={rideOpening === "start" || undefined}>
              <Icon name="play" size={20} />
              {startWords(shown)[0]}
              <span className="plan-bar-wide">{startWords(shown)[1]}</span>
            </button>
          )}
          {manualOffered && (
            <button
              type="button"
              className="secondary plan-bar-small plan-bar-manual"
              aria-pressed={manual}
              aria-label={MANUAL_LABEL}
              title={MANUAL_TITLE}
              onClick={() => {
                // On a loop, manual mode turns the loop off: each tap is then the new end, joined by a straight line.
                if (!manual && loopVias) setDials(withLoop(dials, false));
                setManualOn(!manual);
                // Shown on the badge too, not only said (P10): the Loop box changed out of sight of the bar.
                setManualLoopOff(!manual && loopVias);
                announce(manual ? MANUAL_OFF_SAID : loopVias ? `${MANUAL_ON_SAID} ${MANUAL_LOOP_OFF}` : MANUAL_ON_SAID);
              }}
            >
              <Icon name="draw" size={20} />
            </button>
          )}
          {points.length > 0 && (
            <button type="button" className="secondary plan-bar-small" onClick={clearPlan} aria-label={t("Clear the plan")} title={CLEAR_LABEL}>
              <Icon name="trash" size={20} />
            </button>
          )}
          {manual && (
            <p className="plan-bar-manual-badge">
              <span>
                {MANUAL_BADGE}
                {manualLoopOff ? `. ${MANUAL_LOOP_OFF}` : ""}
              </span>
            </p>
          )}
        </div>
        </PlanEnglish>
      )}
      {!riding && !goMode && <PlanMapChips onFood={(chip) => openView("food", chip)} onWater={(chip) => openView("nearest", chip)} onPlaces={openPlaces} onReach={(chip) => openView("reach", chip)} />}
      {/* In Plan, Undo and Redo are in the plan's bar at the top of the map instead. */}
      {!riding && narrow && !planFirst && !goMode && (can.undo || can.redo) && (
        // On a phone the sheet may be hidden while the rider edits the map,
        // so Undo and Redo sit on the map there (and only there: one of each
        // per layout), each shown while it has something to give back.
        <div className="map-history">
          {can.undo && (
            <button type="button" data-history="undo" onClick={undo}>
              {t("Undo")}
            </button>
          )}
          {can.redo && (
            <button type="button" data-history="redo" onClick={redo}>
              {t("Redo")}
            </button>
          )}
        </div>
      )}
      {/* The mountain-bike trails' key on the map (the owner, 2026-10-19), while their layer draws. */}
      {/* Not in Go, which keeps its map clear (the owner: streamline Go); Layers holds the key there. */}
      {!riding && !goNow && <MtbMapKey drawn={stress === "available" && zoom !== null && zoom >= mtbMinZoom(routableLevel)} />}
      {/* The beta notice: a chip in the map's free bottom-left corner, only in a VITE_BETA=1 build; not in a ride or Roam. */}
      {!onBike && (
        <BetaChip
          enabled={isBetaBuild(import.meta.env.VITE_BETA)}
          reportUrl={betaReportUrl(import.meta.env.VITE_BETA_REPORT_URL)}
          feedback={<FeedbackBox details={detailsForFeedback} onSay={announce} />}
        />
      )}
      <p className="visually-hidden" role="status" aria-live="polite">
        {said.text}
        {said.count % 2 === 1 ? " " : ""}
      </p>
      {/* The route's live region: outside the panel, so it is heard while a bar sheet is open or the
          phone's sheet is hidden (a region in a hidden part of the page says nothing; the reviews' S1, S2). */}
      <div role="status" aria-live="polite" className="status-line visually-hidden">
        {status.kind === "loading" && slow && <p>{stillPlanningSaid(preset, dials)}</p>}
        {status.kind === "waiting" && <p>{announcement}</p>}
        {status.kind === "ok" && routeSaid && <p>{routeSaid}</p>}
      </div>
      {!riding && rideEnded && (
        <RideSummaryCard
          key={rideEnded.n}
          stats={rideEnded.stats}
          endedAt={rideEnded.at}
          note={rideEnded.note}
          favorite={endedFavorite(rideEnded.destination)}
          draft={
            rideEnded.draft && me.signed_in
              ? { name: rideEnded.draft.name, left: draftLeft(rideEnded.draft.expiresAt), ...draftSave, onSave: () => rideEnded.draft && saveEndedDraft(rideEnded.draft) }
              : null
          }
          destination={rideEnded.rebalance ? rideEnded.rebalance.dock : rideEnded.destination ? (namer.name(rideEnded.destination)?.name ?? null) : null}
          rebalance={rideEnded.rebalance ? { day: rideEnded.rebalance.day, onAnother: anotherRebalance } : null}
          onUndo={undoEndRide}
          onDone={finishRide}
          onReports={rideEndReports}
          origin={origin}
          goDefault={endedGoDefault}
          surveyPassed={me.signed_in && survey.spots && rideEnded.line ? spotsPassed(rideEnded.line, survey.spots) : []}
          onSurvey={(passed) => {
            setSurveyOpen(surveyRun(passed));
          }}
        />
      )}
      {riding && rideStart && (
        <RideMode
          key={rideStart.n}
          geoEnv={sim?.env ?? rideEnv}
          sim={sim}
          winter={!sim && winterHeld !== null}
          groupAlert={groupAlert}
          route={rideStart.route}
          points={rideStart.points}
          loop={rideStart.loop}
          preset={rideStart.preset}
          trip={rideStart.trip}
          resumedPast={rideStart.past ?? null}
          fromStation={rideStart.station ?? null}
          startFirst={rideStart.startFirst === true}
          resumedQuietly={rideStart.quiet === true}
          replans={rideStart.replans ?? null}
          knownClosures={rideStart.knownClosures}
          onRideRest={(riderAt, offAt) => rideRest(riderAt, true, false, offAt)}
          onRestReady={restReady}
          onTripCheck={tripCheck.current?.route === rideStart.route ? checkTrip : undefined}
          onNewPickup={newPickup}
          onNextLeg={tripStopsLeft.current ? nextLeg : undefined}
          dials={rideStart.dials}
          prefs={ridePrefs}
          onPrefs={changeRidePrefs}
          saveSettingsNow={saveSettingsNow}
          follow={follow}
          onFollow={setFollow}
          headingUp={headingUp}
          onHeadingUp={setHeadingUp}
          textSize={rideText}
          onTextSize={setRideText}
          onView={setRideView}
          onShowPlace={showOnRideMap}
          onEnd={sim ? endSim : endRide}
          resumeStats={resumeStats}
          water={ensureWater}
          food={foodNear}
          repair={ensureRepair}
          campsites={loadCampsitesToRide}
          racks={ensureRacks}
          onShowRack={showRideRack}
          geocode={detourGeocode}
          stopName={rideStopName}
          trailMiles={trailMiles}
          keepLastRide={!sim && installedApp()}
          fixed={rideStart.fixed}
          undockedAt={rideStart.undockedAt ?? null}
          onBroadcast={rideCanBroadcast ? broadcastFromRide : null}
          onBroadcastHold={rideCanBroadcast ? broadcastQrFromRide : null}
          passingOn={passesOn || !!rideStart.passOn}
          broadcasting={rideBroadcast?.leading === true}
          riders={rideCanBroadcast && rideBroadcast && rideGroupLine ? rideRiders : null}
          everyone={everyone}
          onRiders={rideCanBroadcast && rideGroupLine ? () => setRidersAsk((n) => n + 1) : null}
          keepLeft={rideStart.kept === true}
          startNote={rideStart.note}
          riderDots={rideDots}
          onSheetHeight={ridePanel.set}
          gpsMark={isBetaBuild(import.meta.env.VITE_BETA)}
        />
      )}
      {roaming && (
        <RoamMode
          getMap={getMap as () => RoamMap | null}
          groupAlert={groupAlert}
          prefs={ridePrefs}
          follow={follow}
          onFollow={setFollow}
          headingUp={headingUp}
          onHeadingUp={setHeadingUp}
          textSize={rideText}
          onTextSize={setRideText}
          preset={preset}
          dials={planDials}
          water={ensureWater}
          food={foodNear}
          repair={ensureRepair}
          campsites={loadCampsitesToRide}
          geocode={detourGeocode}
          onView={setRoamRider}
          onLettered={setRoamLettered}
          onShowPlace={showOnRideMap}
          onDetour={roamDetour}
          onEnd={endRoam}
          onLocationOff={roamLocationOff}
          onBroadcast={roamKeyless ? null : () => broadcastRoam()}
          onBroadcastHold={roamKeyless ? null : broadcastRoamQr}
          passingOn={roamBroadcast !== null && !roamBroadcast.leading}
          everyone={everyone}
          broadcasting={roamBroadcast?.leading === true}
        />
      )}
      {/* Hidden, not removed, during a ride: the planner keeps its state, and Sign in is out of reach (plan section 7). */}
      <RideGuard on={onBike}>
      <PlanEnglish value={!goMode}>
      <aside
        ref={panelRef}
        id="route-planner"
        tabIndex={-1}
        className={`panel ${panelOpen ? "open" : "closed"}${goMode ? ` go-panel go-${goSheet}` : ""}${planSheet ? ` plan-sheet plan-${planSheetSize}` : ""}${reviewing ? " review-panel" : ""}`}
        aria-label={t("Route planner")}
        {...(goMode ? {} : planLanguageAttributes())}
        hidden={onBike}
      >
        {planSheet ? (
          // Plan on a phone (P10): Go's handle, with the switch beside it, in place of the name, the version (in Settings,
          // About, and Help) and Hide planner (the handle's peek, which hides the planner as it did).
          <header className="panel-header plan-handle-row">
            <h1 ref={plannerHeadingRef} tabIndex={-1} className="visually-hidden">
              {PLANNER_TITLE}
            </h1>
            <SheetHandle size={planSheetSize} onSize={sizePlanSheet} controls="panel-body" expanded={panelOpen} />
            <ModeSwitch mode={mode} onChange={changeMode} className="panel-mode" modes={switchModes(canReview)} />
            {cardFolds && view === "planner" && <SheetTime route={shown} arriveMs={arriveMs} startsMs={startsMs} old={planEdited} />}
          </header>
        ) : (
        <header className="panel-header">
          {/* The version under the heading, not in it (lib/appVersion.ts): beside it, a phone's header overflowed. */}
          <div className="panel-title">
            <h1 ref={plannerHeadingRef} tabIndex={-1} className={goMode ? "visually-hidden" : undefined}>
              {PLANNER_TITLE}
            </h1>
            {APP_VERSION && !goMode && (
              <p className="app-version">
                <span aria-hidden="true">v{APP_VERSION}</span>
                <span className="visually-hidden">{versionShort()}</span>
              </p>
            )}
          </div>
          {/* The switch and Hide planner stay together: where they do not fit beside the name, they wrap as one row under it. */}
          <div className="panel-actions">
            {!goMode && <ModeSwitch mode={mode} onChange={changeMode} className="panel-mode" modes={switchModes(canReview)} />}
            <button
              type="button"
              hidden={goMode}
              className="panel-toggle"
              aria-expanded={panelOpen}
              aria-controls="panel-body"
              onClick={() => {
                // Hiding the panel only hides it; showing it always shows the planner, even if a sheet was
                // open when it was hidden (OWNER-DECISIONS 392).
                if (panelOpen) setPanelOpen(false);
                else {
                  setPanelOpen(true);
                  // The focus stays on this toggle; the heading focus is the Plan button's.
                  showPlanner(false);
                }
              }}
            >
              {panelOpen ? t("Hide planner") : t("Show planner")}
            </button>
          </div>
        </header>
        )}
        <div id="panel-body" className="panel-body" hidden={!panelOpen}>
          <AppStatusBar status={appStatus} offline={offlineLine({ offline: appStatus.offline && !shown?.phone_plan, routeShown: shown !== null, errorSaysIt: offlineError })} server={serverLine} />
          {/* On a computer the route card stays on every tab, and its caveat with it. */}
          {phoneRouteShown && !goMode && (!narrow || view === "planner") && <FallbackNote text={offlineLib?.OFFLINE_ROUTE_SAID ?? ""} />}
          {packOutOfDate && view === "planner" && !onBike && <RegionPackNotice />}
          {homeAsk && (
            <section className="home-offer" aria-labelledby="home-offer-heading">
              <h2 id="home-offer-heading" className="visually-hidden">
                {t("Home on this device")}
              </h2>
              <p>{homeAsk.question}</p>
              <div className="actions">
                <button type="button" onClick={() => answerHome(true)}>
                  {homeAsk.move}
                </button>
                <button type="button" className="secondary" onClick={() => answerHome(false)}>
                  {homeAsk.keep}
                </button>
              </div>
            </section>
          )}
          <div ref={panelBodyRef} className="panel-scroll">
            <div className="planner-view" hidden={view !== "planner"}>
              {goMode ? (
                <GoSheet
                  size={goSheet}
                  onSize={setGoSheet}
                  pointCount={points.length}
                  geoGate={geoGate}
                  searchBias={goSearchBias}
                  searchOrigin={goSearchOrigin}
                  onPick={goToPlace}
                  onTopPlace={goEarlyToPlace}
                  onWhereToFocus={goWarmFix}
                  whereToTyped={whereToTyped}
                  onWhereToTyped={() => setWhereToTyped(null)}
                  places={{
                    homeReady: myGo.home !== null,
                    home: myGo.home,
                    onHomePlace: (found) => setFirstHome(homeFromPlace(found)),
                    onClearHome: () => setHome(null),
                    homePicking: homePick,
                    onPickHome: pickHome,
                    signedIn: me.signed_in,
                    onHome: goHome,
                    favorites: favoritePlaces,
                    onFavoritesOpen: loadFavorites,
                    onFavorite: goFavorite,
                    onAddFavorite: (found, work) => addFavorite(favoriteFromPlace(found, work)),
                    onRemoveFavorite: removeFavorite,
                    onMoveFavorite: moveFavorite,
                    onFood: (chip) => openView("food", chip),
                    onWater: (chip) => openNearest("water", chip),
                    onRestroom: (chip) => openNearest("restroom", chip),
                    onMetro: (chip) => openNearest("metro", chip),
                    onRepair: openRepair,
                    onSights: openPlaces,
                    onSavedRoutes: () => {
                      goAsks.current += 1;
                      setLoadOpen("go");
                    },
                    onRoam: points.length === 0 && !isMassRide(preset) ? startRoam : null,
                  }}
                  rides={goRides}
                  notice={noticeShown}
                  fallback={phoneRouteShown && route ? (offlineLib?.fallbackSaid(route) ?? "") : null}
                  route={goRouteShown ? routeSection : null}
                  onUndo={goUndo}
                  onRedo={goRouteShown && can.redo ? redo : null}
                  onLeave={leaveRoute}
                  onStartHere={
                    points.length > 0 && goStart.kind !== "none"
                      ? () => {
                          commit([]);
                          announce(goStartSaid(0));
                        }
                      : undefined
                  }
                  startLine={goStartLine(goStart, points.length > 0 ? (namer.name(points[0])?.name ?? t("the point on the map")) : null, goStart.kind === "here" && here?.point === goStart.point ? here.accuracyM : 0)}
                  startMissing={goStart.kind === "none" && points.length === 0}
                  onStartPick={goStartPick}
                  startRoutes={(onRead) => <StartRoutes signedIn={me.signed_in} onRead={onRead} asks={goAsks} {...openFromList} />}
                  destinationWaiting={goPending.current !== null}
                />
              ) : reviewing ? (
                <ReviewMode
                  getMap={getMap}
                  announce={announce}
                  list={reviewList}
                  onList={setReviewList}
                  onStressChanged={(generation) => {
                    const map = mapRef.current;
                    memory?.forget();
                    if (map) refreshStressTiles(map, window.location.origin, generation);
                  }}
                  onHazardsChanged={() => setHazardsAsked((n) => n + 1)}
                />
              ) : (
                <>
                  {/* Route (the plan panel) after the points and the ride, above the route, as a form's button follows its
                      fields (Plan streamline, Stephen 2026-10-17); on a phone with a route, where the route comes first, on top. */}
                  {/* One flat keyed list, so a change of order moves the panel rather than remounting it. A computer's route
                      section has the key of a phone's part under the ride card, which holds the same folds: a phone turned
                      keeps them open, and the focus in them. */}
                  {routeFirst ? [planPanel, routeSection, rideCard, cardFolds && cloneElement(routeSection, { key: "route-more", part: "rest" })] : [rideCard, planPanel, narrow ? routeSection : cloneElement(routeSection, { key: "route-more" })]}
                </>
              )}
            </div>

            {/* The sheets stay in the page while hidden, so the opened GPX file and the switches keep their state. */}
            <LayersSheet
              {...{
                nav: sheetNav, massMap, stress, stressVisible, setStressVisible, showHighLanes, preset, federalOn,
                setFederalOn, federalStatus, federalData, points, waterPrefs, changeWaterPrefs, waterStatus,
                rail, setRail, showMtbTrails, showTopoLines, topoReady, climbsOn, changeClimbsOn, climbsFrom, changeClimbsFrom,
                goKey: mode === "go", views: massMap ? null : views,
                climbsStatus: climbs.status, climbsAlong, zoom, facilitiesShown, scenicDrawn: scenicShown(scenicOn, mode, massMap),
                placesOn, changePlacesOn, placesStatus: placesData === "unavailable" ? PLACES_UNAVAILABLE : Array.isArray(placesData) && placesData.length === 0 ? PLACES_NONE : "",
                campsites: { on: campsitesOn, onChange: changeCampsitesOn, status: campsitesOn && campsitesMissing ? CAMPSITES_UNAVAILABLE : "" },
                // Plan's alone (the brief: "not in Go"); null leaves the section out of Go's Layers.
                scenic: mode === "go" ? null : { on: scenicOn, onChange: changeScenicOn, status: scenicStatus(scenicOn, stress !== "unavailable", placesData ?? "loading") },
                // Intervals: Go and Plan, not the Mass Ride map, where it never draws.
                survey: massMap
                  ? null
                  : {
                      on: surveyOn,
                      onChange: changeSurveyOn,
                      status: surveyShown && survey.status === "unavailable" ? SURVEY_UNAVAILABLE : "",
                      // Go: the switch alone (one control per feature); the count and the list are Plan's.
                      count: !surveyShown || mode === "go" ? "" : me.signed_in ? (surveyMine ? surveyCountText(surveyMine.answered, surveyMine.count) : "") : SURVEY_SIGN_IN,
                      near: surveyShown && survey.spots && mode !== "go"
                        ? () => {
                            const c = getMap()?.getCenter();
                            return c && survey.spots ? spotsNear([c.lng, c.lat], survey.spots) : [];
                          }
                        : undefined,
                      spots: survey.spots,
                      onPick: pickSurveySpot,
                    },
                intervals: massMap ? null : { on: intervalsOn, onChange: changeIntervalsOn, status: intervalsStatusText(intervalsShown, intervals.status), minutes: intervalsMinutes, onMinutesChange: changeIntervalsMinutes },
                permits: mode === "go" ? null : { on: permitsOn, onChange: changePermitsOn },
                bikeshare: {
                  operators: docksOperators,
                  choices: docksChoices,
                  onChange: changeDocksChoices,
                  status: bikeshareRide || docksActive ? docksStatus(docksReport.answer, docksReport.asked, docksReport.zoom, docksActive) : "",
                },
              }}
            />
            <SuggestSheet nav={sheetNav} roadInfoAtCentre={roadInfoAtCentre} onReview={reviewOpener} />
            <GpxSheet
              {...{
                nav: sheetNav, shown, routedPoints, routedLoop, federalRoute, points, status, imported,
                openImported: openImportedChecked, refineImported, onFitting: setGpxFitting,
                // Load route's popup opens its file here; one that cannot be opened says why in Save & load.
                fileOpener: (open: (file: File) => void) => {
                  gpxOpener.current = open;
                },
                // Only a file from the popup opens the sheet to say why; one from the sheet says it there already.
                onOpenFailed: () => {
                  if (!gpxChoice.current) return;
                  gpxChoice.current = null;
                  openView("gpx", null);
                },
                onPick: () => {
                  gpxChoice.current = null;
                }, getMap, downloadRoute, sendToGarmin: sendToGarminRoute,
                // Only signed in: Send to Wahoo needs the account's connection, and is then shown only once connected.
                ...(me.signed_in ? { sendToWahoo: sendToWahooRoute } : {}),
                ...(mode === "go" ? {} : { downloadCourse: downloadCourseRoute }),
                // Snapping an opened track (lib/gpxMatch.ts) opens the plan along the snapped line: one edit, like the file.
                ...(mode === "go" ? {} : {
                  match: {
                    preset, trailsOff: trailsAreOff(preset, dials), assist: dials.assist === true, easyMtb: easyMtbOn(preset, dials), mtbLevel: fitTrailLevel(preset, dials), when: dials.when ?? null, onMatched: openImported,
                    ...(importBase.current && !importEdited ? { exact: importBase.current.exact === true, offer: iceUndo.current !== null, onExact: setFollowExact } : {}),
                  },
                }),
                // My routes: its own popup, a step in (Stephen, 2026-11-12), listed while there is any to list.
                onMyRoutes: myGoControls.signedIn || keepShown || anyKept() ? (opener: HTMLElement) => openView("routes", opener, true) : null,
                shareControls: gpxShareControls,
              }}
            />
            {/* My routes, opened from Save & load: saved and kept for offline, with a search (the owner, 2026-10-18); versions in Plan only. */}
            <RoutesSheet
              nav={sheetNav}
              routes={
                  <YourRoutes
                    signedIn={myGoControls.signedIn}
                    kept={{ shown: keepShown || anyKept(), version: keptVersion, onOpen: openKept, onSay: announce }}
                    myRoutes={{ ...{ version: myRoutesVersion, onOpen: openSaved, onExport: exportSaved, announce, sharedLinks: mode === "plan", onSharedChange: forgetSharedLine,
                      // The saved route on screen follows a rename, and is forgotten once deleted (the next save is new).
                      onRenamed: (id: number, name: string) => {
                        openSavedRoute.current = afterRename(openSavedRoute.current, id, name);
                      },
                      onDeleted: (id: number) => {
                        openSavedRoute.current = afterDelete(openSavedRoute.current, id);
                      },
                    }, versions: mode !== "go" }}
                  />
              }
            />
            <SettingsSheet
              {...{
                garminReturned: GARMIN_RETURNED,
                wahooReturned: WAHOO_RETURNED,
                feedbackDetails: detailsForFeedback,
                mapDataDay: mapDay,
                saveSettingsNow,
                rideText: { size: rideText, onChange: setRideText },
                // The rider and bike weight (OWNER-DECISIONS 313-318), in Settings (the owner, 2026-10-18).
                weight: {
                  saved: weight,
                  split: defaultSplit(dials.carrying),
                  onSave: (next: StoredWeight) => {
                    weightStore.current?.save(next);
                    setWeight(next);
                  },
                  onClear: () => {
                    weightStore.current?.clear();
                    setWeight(null);
                  },
                },
                nav: sheetNav, settingsHeadingRef, ridePrefs, changeRidePrefs, announce,
                linkNote, accessMode, toggleAccessMode, mode, myGo: myGoControls, menu,
                announcements: { level: announceLevel(announceChoice, mode), choose: chooseAnnounce },
                signInAvailable: me.sign_in,
              }}
            />
            <SheetFrame id="sheet-reach" title={SHEET_TITLES.reach} open={view === "reach" && !goMode && !riding} onBack={sheetNav.back} backLabel={sheetNav.backLabel("reach")}>
              <Once when={view === "reach"}>
                <ReachSheet
                  open={view === "reach" && !goMode && !riding}
                  getMap={getMap}
                  mapReady={mapReady}
                  points={points}
                  loop={loopVias}
                  preset={preset}
                  dials={dials}
                  runPaceKmh={paceKmh(runPace)}
                  view={reachView}
                  onView={setReachView}
                  home={myGo.home?.point ?? null}
                  onRideSettings={(opener) => openView("ride", opener, true)}
                />
              </Once>
            </SheetFrame>
            <NearestSheet nav={sheetNav}>
              <NearestFinder {...nearestProps} folded={false} />
            </NearestSheet>
            <FoodSheet nav={sheetNav}>{foodFinder}</FoodSheet>
            <RepairSheet
              nav={sheetNav}
              status={repairList?.said ?? ""}
              items={repairList?.items ?? null}
              at={new Date()}
              onPick={(item) => pickLettered(repairList?.items.indexOf(item) ?? -1)}
              onRide={(item) => goToLettered([item.place.lon, item.place.lat], repairTitle(item.place))}
            />
            <PlacesSheet
              nav={sheetNav}
              go={goMode}
              status={placesStatus}
              items={placesShown}
              total={placesAll?.length ?? 0}
              onMore={() => setPlacesCount((n) => n + PLACES_PAGE)}
              filter={placesFilter}
              onFilter={(next) => {
                setPlacesFilter(next);
                setPlacesCount(PLACES_PAGE);
              }}
              canAddStop={points.length >= 2}
              onShow={showSight}
              onShowAll={showAllLettered}
              onAddStop={addSightStop}
              onGoPick={(r) => pickLettered(placesShown?.indexOf(r) ?? -1)}
              onGoRide={(r) => goToLettered([r.place.lon, r.place.lat], r.place.name)}
            />
            {/* Go's Edit route: Plan's points, the one copy in the page while Go shows (Plan's panel holds it otherwise). */}
            <EditRouteSheet nav={sheetNav}>{goMode && view === "points" && sections.points}</EditRouteSheet>
            {/* A pick closes the popup (P3: it saved the Close press), back to the route and its totals. */}
            <RideSheet
              nav={sheetNav}
              preset={preset}
              dials={dials}
              onPick={pickRideAndClose}
              onPickOwn={pickOwnAndClose}
              goStartsOn={goDefault.current}
              onSettings={() => askSettings()}
            >
              {/* Go's Ride settings, a screen of its own over the popup; in Plan they are in the panel (one copy in the page). */}
              {goMode && sections.presets}
            </RideSheet>
          </div>

          {!goMode && <BottomBar view={view} onOpen={openSheet} buttonRef={(id, button) => (barButtons.current[id] = button)} />}
        </div>
      </aside>
      </PlanEnglish>
      </RideGuard>
    </div>
  );
}
