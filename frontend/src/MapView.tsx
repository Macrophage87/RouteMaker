import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  BARRIER_LEVELS,
  BARRIER_SOURCE,
  barrierCard,
  barrierFeatures,
  barrierIcon,
  barrierIconName,
  barrierLayer,
  barrierMarkName,
  barrierMarks,
  sameBarrier,
  type BarrierCard,
  type BarrierMark,
} from "./lib/barriers.ts";
import type { BarrierItem } from "./lib/api.ts";
import { vehicleBadge, type VehicleMark } from "./lib/nextVehicle.ts";
import { onBoardFeatures, type OnBoardPath } from "./lib/onBoard.ts";
import { followZoom } from "./lib/idleRecentre.ts";
import { FOLLOW_EASE_MS, PIP_CLASS, followGapMs, followMoveNeeded, mapPixelRatio, paceFrames, type FollowMove } from "./lib/followCamera.ts";
import { createPortal } from "react-dom";
import { attachFeatureHover } from "./featureHoverCard.ts";
import { attachTrailHighlight, withTrailHighlight } from "./lib/trailHighlight.ts";
import { climbHoverChart, climbHoverWords, trailHoverChart, trailHoverWords } from "./lib/featureHover.ts";
import { intervalAt, intervalEnds, intervalHoverChart, intervalHoverWords } from "./lib/intervalHover.ts";
import * as maplibregl from "maplibre-gl";
import type { DataDrivenPropertyValueSpecification, GeoJSONSource, Map as MapLibreMap, Marker, Popup } from "maplibre-gl";
import { Protocol } from "pmtiles";
// MapLibre 6 ships its worker as a separate module and finds it next to its own
// file by `import.meta.url`, which a bundle does not preserve; Vite builds it
// as an asset of its own here and the map is told where it is.
import maplibreWorkerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { MAX_BOUNDS_PAD, coverageEnvelope, haversineM, type LonLat } from "./lib/geo.ts";
import { loadRatedMap, routeArmsAt, ratedMapAsk, ratedMapCardBody, ratedMapDot, ratedMapName, ratedMapShown, type RatedMapJunction } from "./lib/ratedMap.ts";
import { constrainAbovePanel } from "./lib/coveredConstrain.ts";
import { AT_ZOOM } from "./lib/planHash.ts";
import { accuracyRing } from "./lib/geolocation.ts";
import { openingCentre } from "./lib/openingView.ts";
import {
  BASEMAP_SOURCE_ID,
  MAP_ATTRIBUTION,
  MASS_SOURCE_ID,
  OPENING_ZOOM,
  STRESS_SOURCE_ID,
  buildStyle,
  stressTileTemplate,
} from "./lib/mapStyle.ts";
import { mapDrawn } from "./lib/mapDrawn.ts";
import { bundledFace } from "./lib/mapGlyphs.ts";
import { mapGlyphRequest } from "./lib/mapGlyphAssets.ts";
import { fontStacks } from "./lib/corridor.ts";
import { baseMapRetry } from "./lib/baseMapRetry.ts";
import { basemapArchive, setCorridorStyle, sweepCorridor } from "./lib/corridorStore.ts";
import type { RouteResponse } from "./lib/api.ts";
import {
  ROUTE_BLUE,
  ROUTE_HALO_WIDTH,
  ROUTE_CASING_PLAIN,
  ROUTE_CASING_WIDTH,
  ROUTE_LINE_WIDTH,
  sectionFeatures,
} from "./lib/routeColours.ts";
import { ROAD_LABEL, ROAD_LABEL_LAYER_IDS, TRAIL_LABEL_LAYER_ID, accessibilityOn, closeIn, mtbTrailsOn, rideRoadLabelField, rideTrailLabelField, routableMtbLevel, stressOverlayLayers, subscribeHighStressLanes, subscribeMapLevelFilter, subscribeMtbTrails, subscribePalette, subscribeRoutableMtb, setDarkMap, darkMapOn } from "./stressStyle.js";
import { basemapLayers as flavourLayers, mapFlavourFor, repaintLightGround } from "./lib/mapFlavour.ts";
import { useStressStyle } from "./useStressStyle.ts";
import { useMapFlavour } from "./useMapFlavour.ts";
import { currentThemeChoice, themeIsDark } from "./lib/themeClock.ts";
import { GHOST_LAYER, GHOST_PAINT, withDarkPaint } from "./lib/darkPaint.ts";
import { CHOICE_CASING_LAYER, CHOICE_CASING_OPACITY, CHOICE_LINE_OPACITY } from "./lib/routeChoice.ts";
import { setRideDotsFlavour } from "./lib/rideDotsLayer.ts";
import { subscribeTopoLines, syncTopoLines, topoLinesOn, type TopoMap } from "./lib/topoLines.ts";
import {
  addStressOverlay,
  focusBackTarget,
  markerDeps,
  popupsOpen,
  pressGrab,
  featureCardPress,
  mtbTrailAt,
  mtbTrailPressed,
  zoomToMtbArea,
  mtbAreaPressFree,
  runClick,
  ROUTE_STRESS_SOURCE_ID,
  ROUTE_LANES_SOURCE_ID,
  routeLaneLayers,
  runHover,
  routeLineData,
  setRouteSections,
  setStressPalette,
  setStressVisibility,
  setStressWhen,
  onLaneSwitch,
  setStressFade,
  routeUnpavedLayer,
  routeAvoidLayer,
  routeDashLayers,
  routeHalfLayers,
  solidRouteFilter,
  setMassMode,
  setOverlayFade,
  setRideFocus,
  routeOverlayFade,
  setHazardData,
  ROUTE_CASING_OPACITY,
} from "./lib/mapGlue.ts";
import { focusFeatures, type LegFocus } from "./lib/legFocus.ts";
import { dragPreview, legOfSegment, nearestOnPath } from "./lib/lineEdit.ts";
import { LineGesture } from "./lib/lineGesture.ts";
import { PENN_COLOUR, RAIL_STATIONS, stationById } from "./lib/railData.ts";
import { ROUTE_NAME_LAYER_ID, addRouteNames, routeNameField, setRouteNames, type RouteNamesMap } from "./lib/routeNames.ts";
import { ROUTE_MILES_SOURCE_ID, applyMileSizes, applyMileUnits, routeMileFeatures, routeMileLayers } from "./lib/routeMiles.ts";
import { metricFirst, subscribeUnits } from "./lib/units.ts";
import type { BlazeNamesMap } from "./lib/blazeNames.ts";
import type { MtbAreaMap } from "./lib/mtbAreas.ts";
import { addRailStations, setRailFlavour, LABEL_FONT, RAIL_LAYERS, RIDE_STATION_NAME_SIZE, ROUTE_BOTTOM_LAYER, setRailVisibility, stationNamesTarget } from "./lib/railLayer.ts";
import { applyRideLabelOrder, climbsTarget, isNameLayer, raiseNames, type LabelHomes } from "./lib/rideLabelOrder.ts";
import { applyRideLabelSizes } from "./lib/rideLabelSize.ts";
import { ROUTE_DRAWN_GAPS_LAYER, ROUTE_LINE_LAYER, ROUTE_LINE_LAYERS, addRouteBand, addRouteTrails, setRouteTrails, type RouteTrailsMap } from "./lib/routeTrailLayers.ts";
import { ROUTE_HAZARD_ICON, ROUTE_HAZARD_SOURCE, routeHazardFeatures, routeHazardIcon, routeHazardLayer, routeHazardRepeatLayer } from "./lib/routeHazards.ts";
import { STEEP_GRADE_SOURCE, STEEP_ICONS, steepGradeFeatures, steepGradeIcon, steepGradeLayer, steepGradeRepeatLayer, steepIconName } from "./lib/steepGrades.ts";
import type { RailVisibility, Station, StationBadges, StationRole } from "./lib/railStations.ts";
import { attachRailInteraction, type StationFound } from "./railInteraction.ts";
import { failedTiles, stressProbe, type TileErrorEvent } from "./lib/stressProtocol.ts";
import federalLandUrl from "./federal-data/federal-land.json?url";
import { addRestrictedSites } from "./lib/restrictedSites.ts";
import { addDcMask } from "./lib/dcBoundary.ts";
import { addFederalLand, loadFederalLand, setFederalVisibility, type FederalData, type FederalMap } from "./lib/federalLand.ts";
import type { FederalStatus } from "./lib/federalLegend.ts";
import { attachFederalInteraction } from "./federalInteraction.ts";
import { addWaterRestrooms, setWaterPrefs, waterLayerBefore, WATER_SOURCE_ID, type WaterMap, type WaterPoint, type WaterPrefs } from "./lib/waterRestrooms.ts";
import { addBeaches, type BeachData, type BeachMap } from "./lib/beaches.ts";
import { attachWaterInteraction } from "./waterInteraction.ts";
import { MASS_LAYER_IDS, massLayerIds } from "./massStyle.js";
import { addClimbs, climbsUnder, CLIMBS_FROM_DEFAULT, CLIMBS_SOURCE_ID, feedClimbs, fedClimbs, setClimbsFrom, setClimbsOn, setTrailClimbs, subscribeHideBusy, type Climb, type ClimbCategory, type ClimbsMap } from "./lib/climbs.ts";
import { attachClimbInteraction } from "./climbInteraction.ts";
import { climbCardAfterClose } from "./lib/climbCard.ts";
import type { When } from "./lib/dials.ts";
import { END_GLYPH, START_GLYPH } from "./lib/pointText.ts";
import { STOP_EDIT, VIA_MARKS, kindSwitchLabel, markerLabels, rideStopLabel, stopPinName, type RideStopMark } from "./lib/pointKinds.ts";
import { LongPress, isInfoKey, liftOpenedInfo, repeatsInfoAsk, type InfoRequest } from "./lib/roadInfo.ts";
import { fetchMe } from "./lib/stressEditor.ts";
import { JUNCTION_SUGGEST_TEXT } from "./lib/junctionSuggest.ts";
import {
  BIKESHARE_CREDIT,
  WALK_CASING,
  WALK_CASING_WIDTH,
  WALK_COLOUR,
  WALK_DASH,
  WALK_LINE_WIDTH,
  bikeshareOf,
  dockMarkers,
  walkFeatures,
  routeWalkFeatures,
} from "./lib/bikeshare.ts";
import {
  RIDE_COLOUR,
  RIDE_LINE_WIDTH,
  TRANSIT_CASING,
  TRANSIT_CASING_WIDTH,
  onBoardPaint,
  TRANSIT_COLOUR,
  TRANSIT_DASH,
  TRANSIT_LINE_WIDTH,
  transitFeatures,
  transitAttribution,
  transitMarkers,
  transitOf,
  walkToTransit,
} from "./lib/transit.ts";
import { transitDocks } from "./lib/transitDocks.ts";
import { countdown, labelSide, mapLabel } from "./lib/departure.ts";
import { lightMarkerLabel, lightMarkerText, underControls, type LightMark } from "./lib/lightTimes.ts";
import {
  CARD_CLOSE_LABEL,
  cardName,
  cardTakesFocus,
  collapseCredits,
  escapeClosesCard,
  focusAfterClose,
  groupHolding,
  type CardOpener,
  junctionCardBody,
} from "./lib/junctionCard.ts";
import { wrapCredits } from "./lib/mapInfo.ts";
import { isPlainClick, rememberPlanForPage, tabSession } from "./lib/signIn.ts";
import {
  MAP_MAX_ZOOM,
  groupJunctions,
  junctionIconSvg,
  junctionItems,
  junctionsOnMap,
  ICON_PX,
  type JunctionGroup,
  type JunctionItem,
} from "./lib/intersectionMarkers.ts";
import { avoidItems, avoidMarkerName } from "./lib/avoidJunctions.ts";
import type { LetteredPlace } from "./lib/letteredPlaces.ts";
import type { StopActionFor } from "./lib/stopCard.ts";
import { stopCards } from "./app/mapOverlay.ts";
import { avoidMarkerSvg } from "./lib/avoidIcon.ts";
import {
  CLOSED_RED,
  WINTER_SLATE,
  CLOSURE_CARD_CLOSE,
  LANE_AMBER,
  closureCard,
  closureFeatures,
  drawnAtZoom,
  WINTER_MIN_ZOOM,
  closuresOf,
  closuresUnderNames,
  AREA_MOST,
  RIDE_BOX_KM,
  areaClosuresAsk,
  closuresNear,
  closuresKey,
  viewInside,
  markerItems,
  mergeClosures,
  loadAreaClosures,
  noticeCard,
  noticeListCard,
  noticesMarkerName,
  parkNoticesOf,
  atSameSpot,
  CLOSURE_JOIN_PX,
  CLOSURE_JOIN_STRONG_PX,
  CLOSURE_REGROUP_ZOOM,
  closureGroups,
  closureListCard,
  closuresMarkerName,
  type ClosureCard,
  type ClosureItem,
  type ClosureListCard,
} from "./lib/closureMap.ts";
import { ViaHold } from "./lib/viaHold.ts";
import { rideStopPin } from "./rideStopPin.ts";
import { lockStopPin } from "./lockedStopPin.ts";
import { STOP_LABEL_LAYER, STOP_LABEL_SOURCE, STOP_LABEL_SIZE, stopLabelFeatures, stopLabelLayer, type StopLabel } from "./lib/stopLabels.ts";
import { planLegLines, routeDrawnLines } from "./lib/planLegs.ts";
import { browserCompassEnv, browserCompassLifetime, watchCompassAwhile } from "./lib/compassHeading.ts";
import { t } from "./lib/i18n.ts";
import { onSharedTick } from "./lib/sharedTick.ts";
import { noteIcon, noteRideText, type RouteNote } from "./lib/routeNotes.ts";
import { iconArt, useIconStyle } from "./app/iconArt.tsx";
import { NOTE_ICON_WORDS, NOTE_KIND_WORDS, notePinLabel } from "./lib/routeNotesPlan.ts";


export type StressAvailability = "checking" | "available" | "unavailable";

/** The route as it can be dragged: its line, where each leg ends in it, and the points it was planned through. */
export interface LineEdit {
  path: LonLat[];
  ends: number[];
  points: LonLat[];
  /** The points the legs run between: `points`, and in a loop the start again (lineEdit.ts, legPoints). */
  legPoints: LonLat[];
  /**
   * Plan's straight lines before a route (lib/planLegs.ts planLegEdit): a drag drops a via, but a click is not one,
   * so a tap near a line still places the next point as ever.
   */
  dragOnly?: boolean;
}

/** Pixels on each side of the map that the panel covers. */
export interface Frame {
  top: number;
  bottom: number;
  left: number;
  right: number;
}

interface Props {
  points: LonLat[];
  /** The route's notes (lib/routeNotes.ts), drawn as signs; none drawn where null or absent. */
  routeNotes?: readonly RouteNote[] | null;
  /** A note's sign pressed (Plan): its index in `routeNotes`. Absent, the signs are images, not buttons. */
  onNotePress?: (index: number) => void;
  /** A spot to open at, at street level (`#at=lon,lat`, lib/planHash.ts atFromHash); else the usual view. */
  openAt?: LonLat | null;
  /** With no openAt: where the map opens, at the opening zoom (the rider's last location, lib/openingView.ts). */
  openNear?: LonLat | null;
  /** "Make it a loop" is on: the first point is the start and finish, the rest are stops (OWNER-DECISIONS 374). */
  loopVias?: boolean;
  route: RouteResponse | null;
  stale: boolean;
  /** v0.9.1, Plan's DC permits layer (lib/permitLayer.ts): draw the closures a permit allows; off by default. */
  permitsOn?: boolean;
  /** Plan mode (v0.7.0): the line before the last update, drawn dashed until the next change, or null. */
  ghost?: readonly LonLat[] | null;
  /**
   * Ride mode, off the route with the way back shown (no signal for a re-plan, Keep the planned route, a fixed
   * route): the nearest point of the planned line ahead, drawn as a dashed line from the rider to it. Null: none.
   */
  wayBackTo?: LonLat | null;
  /**
   * Plan (v0.10.0, lib/planLegs.ts): the legs drawn by hand (manual mode), and that the plan's legs show: a faint
   * straight line from each point to the next while there is no route for the points as they are, dashed where
   * drawn. Null shows none. The route's own drawn legs are dashed whatever this is.
   */
  planLegs?: readonly number[] | null;
  /** Plan: the light times on the route near dawn or dusk (lib/lightTimes.ts), each marked where the rider will be; null draws none. */
  lightMarks?: readonly LightMark[] | null;
  stressVisible: boolean;
  /** The ride time the overlay follows, for the roads closed to cars at set times (lib/rideTime.ts). */
  when: When;
  /** Screen space the panel covers, so a route is framed in what is left. */
  framePadding: () => Frame;
  /** The pixels at the map's bottom the panel hides (a phone's sheet), so the area's edge can come up above it. */
  coveredBelow?: () => number;
  onStressAvailability: (availability: StressAvailability) => void;
  onMapClick: (point: LonLat) => void;
  onMovePoint: (index: number, point: LonLat) => void;
  /**
   * The points stay where they are (Go, until Edit route is opened; lib/appMode.ts mapEditsLocked; Stephen 2026-11-20:
   * "stray clicks change the route too often"): no drag, no point menu, no double-click remove.
   */
  pointsLocked?: boolean;
  /** A locked pin pressed (pointsLocked): said, so the press is not met with silence (intuitiveness review, 2026-11-21). */
  onLockedPress?: () => void;
  /** The route line, when it is the current points' route and can be dragged; null otherwise. */
  lineEdit: LineEdit | null;
  /**
   * Go's routes to choose from that are not the one shown (lib/routeChoice.ts choiceFeatures): each drawn fainter in
   * its colour and named, and a press on one chooses it (`onPickRoute`). Empty or absent draws none.
   */
  choices?: object | null;
  /** The shown route's casing colour where it is not the rider's own route (lib/routeChoice.ts); else the route's own. */
  routeColour?: string | null;
  onPickRoute?: (index: number) => void;
  /** The line was dragged (or clicked) to `point` from leg `leg` of the route through `points`. */
  onLineDrop: (leg: number, point: LonLat, points: LonLat[]) => void;
  /**
   * Go: a press sets the destination (lib/appMode.ts goTapSetsEnd). A click on the line is onMapClick's, not a
   * via (a drag of it is still onLineDrop's), and a press on a feature card's layer, or one that only closes such
   * a card, is the card's alone (lib/mapGlue.ts featureCardPress). Plan: off.
   */
  pressSetsEnd?: boolean;
  /** Remove the point at `index` (a via's Remove on the map). */
  onRemovePoint: (index: number) => void;
  /** The point menu's "Make this a stop / a via point" (v0.7.0, lib/pointKinds.ts), for the point at `index`. */
  onSwitchKind?: (index: number) => void;
  /** A Ctrl+click (Cmd+click on a Mac) on the map: a stop there, its name asked first (2026-10-24). Absent: a click. */
  onStopAt?: (point: LonLat) => void;
  /** A stop's point menu's "Edit stop" (2026-10-24; one name since the 2026-12-13 review), for the point at `index`. */
  onRenameStop?: (index: number) => void;
  /** The stops' and the end's names, drawn beside their pins in Plan, Go and a ride (lib/stopLabels.ts); null draws none. */
  stopLabels?: readonly StopLabel[] | null;
  /** A locked route's stop pin tapped (Go, an opened link): its read-only card, for the point at `index`. */
  onStopPress?: (index: number, pin: HTMLElement) => void;
  /** The ride's stops still ahead, drawn while riding with their numbers and names (2026-10-24); null draws none. */
  rideStops?: readonly RideStopMark[] | null;
  /** A ride stop's pin pressed (Ride offers Mark done for it); without it the pins are pictures only. */
  /** `tapped`: a plain tap, not a hold (rideStopPin.ts): Ride says how to open the card instead. */
  onRideStop?: (stop: RideStopMark, pin?: HTMLElement, tapped?: boolean) => void;
  /**
   * In a ride with stops, the leg to the next stop (lib/legFocus.ts): drawn at full strength, the later legs and the part
   * ridden faded, and the stops after the next one's pin faded. Null or absent: the route drawn as it always is.
   */
  legFocus?: LegFocus | null;
  /** Changes when the markers must be put back on the points as they are. */
  markerReset: number;
  /** The accuracy circle of the rider's location while its point is in the plan (OWNER-DECISIONS 395), or null. */
  accuracy: { centre: LonLat; radiusM: number } | null;
  /** The junction the route summary's list asked the map to show (nonce: again), or null. */
  junctionFocus: { index: number; nonce: number } | null;
  /** The point on the route the elevation chart is reading (OWNER-DECISIONS 322), or null: a ringed marker, not in the tab order. */
  scrubPoint?: LonLat | null;
  /**
   * Ride mode (WEB-NAV-plan.md section 1): the rider's position, a "you" arrow distinct from the scrub ring
   * (drawn over the accuracy circle, which `accuracy` carries), or null outside a ride. With `follow` the map
   * centres on it at each fix (one easeTo, no continuous animation); a pan by hand calls `onFollowBroken`.
   * `headingUp` turns the map to the rider's heading (track-up, the default since v0.7.0; north-up until a
   * heading comes); north-up otherwise. The camera never moves the keyboard focus. While riding the route is not
   * re-framed when it changes (a re-plan).
   */
  rider?: { point: LonLat; headingDeg: number | null } | null;
  /**
   * Where the next train or bus is while the rider waits at a Metro or Metrobus boarding (v0.9.0,
   * lib/nextVehicle.ts): a labelled mark, its kind's badge on it, unlike the rider's arrow. Null: none.
   */
  nextVehicle?: VehicleMark | null;
  /**
   * The train or bus's way while the rider waits for it and rides it (Stephen, 2026-11-04: "if you can show the path
   * too"; lib/onBoard.ts onBoardPath): solid in the line's colour, a dot at each stop ahead, a ring at the stop to get
   * off. Null: none.
   */
  transitPath?: OnBoardPath | null;
  /** Go outside a ride (the owner, 2026-10-17): the location found, drawn as the ride's still dot; no camera work, and the route is framed as ever. */
  youDot?: LonLat | null;
  follow?: boolean;
  headingUp?: boolean;
  /** A ride: the street names larger (ROAD_LABEL.rideSize) and shortened (rideRoadLabelField). */
  rideLabels?: boolean;
  /** A ride whose cues go to the screen reader alone: the map is out of its reach (inert), so swiping goes cue card to side buttons. */
  screenReaderRide?: boolean;
  onFollowBroken?: () => void;
  /** The rider moved the map by hand during a ride (a pan, a pinch, a turn): the view is off the ride's own (lib/idleRecentre.ts). */
  onRiderMoved?: () => void;
  /** Changed: the follow camera goes back to the ride's own zoom at the next fix, as at a ride's start (lib/idleRecentre.ts). */
  followReset?: number;
  /** The ride's bottom panel's height in CSS pixels (RideMode onSheetHeight): changed (a graph of the road ahead, a note;
   *  Stephen 2026-11-03: "Make sure the map and arrow are moved up to compensate for less room on the bottom"), the
   *  follow camera puts the rider back in the open band at once, not at the next fix a rider stood at a light may not get. */
  ridePanelH?: number;
  onReady: (map: MapLibreMap) => void;
  onCanvasFocus: (focused: boolean) => void;
  /** Which rail stations show (the panel's toggles). */
  rail: RailVisibility;
  /** Why a station is closed all day with the toggles as they are, or null (railClosures.ts). */
  railClosedReason?: (station: Station) => string | null;
  /** A station's card opened: the rail status asked now if stale, answered as the closed words (App, railInteraction.ts). */
  railStatusNow?: () => Promise<((station: Station) => string | null) | null>;
  /** WMATA's badges on a station: an alert names it, an elevator there is out (railClosures.ts). */
  railBadges?: (station: Station) => StationBadges | null;
  /**
   * The map is coloured by carrying capacity, riders per minute, not by traffic stress
   * (OWNER-DECISIONS 325-327; massStyle.js): a Mass Ride on tiles that carry a capacity (App's
   * `massMap`). On an older table a Mass Ride keeps the stress layers, as its legend says.
   */
  massCapacity?: boolean;
  /** The ride type is Mass Ride: the grey outside the District shows (OWNER-DECISIONS 418), whatever the tiles. */
  massArea?: boolean;
  /** The approved rider-marked hazards (lib/massHazards.ts), a Mass Ride's only; null draws none (325). */
  massHazards?: object | null;
  /** Whether the federal-land shading is on (a Mass Ride's, lib/federalLand.ts federalShown). */
  federalVisible: boolean;
  /**
   * A Mass Ride's points on federal land (lib/federalStops.ts stopWarningShort, item 239): each
   * point's warning, or null; the marker gets a badge and says it in its name and title.
   */
  pointWarnings?: ReadonlyArray<string | null>;
  /** Whether to load the federal-land data even with the shading off: a Mass Ride's planner lists the points on it. */
  federalWanted?: boolean;
  onFederalStatus: (status: FederalStatus) => void;
  /** The federal-land data once it has come: App lists the plan's points on it (lib/federalLand.ts federalPoints). */
  onFederalData?: (data: FederalData) => void;
  /** The public water and restrooms (lib/waterRestrooms.ts), once App has loaded them; null before. */
  water?: readonly WaterPoint[] | null;
  /** The beaches and their tide-line paths (lib/beaches.ts), once App has loaded them; null before. Always shown. */
  beaches?: BeachData | null;
  /** The rider's switches for their layer (lib/waterRestrooms.ts WaterPrefs): on, basic toilets, untreated water. */
  waterPrefs?: WaterPrefs;
  /** The Climbs layer's climbs near the view (app/useClimbs.ts); null before the first are in. */
  climbs?: readonly Climb[] | null;
  /** The Climbs switch (454: off until turned on). */
  climbsOn?: boolean;
  /** "Show climbs from": the smallest category drawn (lib/climbs.ts climbShown). */
  climbsFrom?: ClimbCategory;
  /** The climb card's "Ride this climb" (lib/climbCard.ts). */
  onRideClimb?: (climb: Climb) => void;
  /** The road panel's "Climb details": open this climb's card with the focus in it; `n` changes for each ask. */
  climbCardRequest?: { climb: Climb; n: number } | null;
  /** A station's Start here / End here / Add as stop, with its bike entrance. */
  onStationPoint: (role: StationRole, point: LonLat, place: { name: string; label: string; tapped?: boolean }) => void;
  /** Go with no route yet: a station card's End here rides there from the rider's start (App's goTo). */
  stationEndFromHere?: boolean;
  /** The ride reaches places on foot (presets.ts, endsOnFoot): a station card's points are its nearest entrance. */
  stationOnFoot?: boolean;
  /** The transit stops' layer is on the map: the stops it draws now, for the road info panel's nearby station. */
  onTransitStops?: (stations: () => readonly Station[]) => void;
  /** Where the rider comes from, for that nearest entrance (App's walkFrom). */
  stationFrom?: (role: StationRole) => LonLat | null;
  /**
   * The road panel for a spot (OWNER-DECISIONS 441a; lib/roadInfo.ts): a right-click, a
   * long press on a phone, or I with the map focused (the map's centre).
   */
  onRoadInfo?: (request: InfoRequest) => void;
  /**
   * Drawn in a map control of its own under the zoom buttons (top right): App's "Map tools"
   * (OWNER-DECISIONS 450; MapTools.tsx), so it sits with the map's other controls, in their
   * Tab order, inside the map's region.
   */
  tools?: ReactNode;
  /** Plan's tips, in the Help panel under its guides button (lib/mapInfo.ts); null in Go and on a ride. */
  help?: ReactNode;
  /** The lettered places (lib/letteredPlaces.ts): the nearest or the food listed, each a button marker. */
  lettered?: readonly LetteredPlace[] | null;
  /** A stop card's Route here or Add as stop (lib/stopCard.ts), for the water and restrooms card. */
  stopActionFor?: StopActionFor;
  /** A lettered marker pressed: its index in the list. */
  onLettered?: (index: number) => void;
  /** The lettered place a row's Show on map picked: its marker stands out and above the others. */
  letteredShown?: number | null;
  /** Raised by a list's Show all on map: the markers are framed again, all of them in view. */
  letteredRefit?: number;
  /** A closure card's "Route through anyway" (true) or Undo (false), for this plan (lib/closureMap.ts). */
  onClosureBypass?: (item: ClosureItem, on: boolean) => void;
  /** Cargo and Tandem: the barriers this plan goes around (lib/barriers.ts), drawn hollow where off the route. */
  barrierAvoided?: readonly BarrierItem[];
  /** A barrier card's "Go around" (true) or Undo (false), for this plan (lib/barriers.ts). */
  onBarrierAvoid?: (item: BarrierItem, on: boolean) => void;
}

// One protocol for the page. MapLibre 4+ runs a custom protocol's handler on
// the page's own thread, so the archive's range requests carry this page as
// their Referer - which is what the edge's /basemap/* guard checks.
let protocolRegistered = false;
function registerPmtiles(): void {
  if (protocolRegistered) return;
  maplibregl.setWorkerUrl(maplibreWorkerUrl);
  const protocol = new Protocol();
  // The archive's source keeps a ride's corridor for dead spots (lib/corridor.ts, CorridorSource).
  protocol.add(basemapArchive);
  maplibregl.addProtocol("pmtiles", protocol.tile);
  protocolRegistered = true;
  // No ride survives a reload, so whatever an earlier page kept is cleared (WEB-NAV-plan.md section 6).
  sweepCorridor();
}

const ROUTE_SOURCE = "route";
const GHOST_SOURCE = "route-ghost";
const WAY_BACK_SOURCE = "ride-way-back";
const PLAN_LEGS_SOURCE = "plan-legs";
const ROUTE_DRAWN_SOURCE = "route-drawn";
/**
 * The plan lines' near-black on a white edge, and the drawn legs' dash (lib/planLegs.ts). Strong enough to read over
 * the stress overlay (Stephen 2026-10-20: "make the straight line more apparent"), with arrows for which way each runs.
 */
const PLAN_LEG_COLOUR = "#1f2937";
const PLAN_LEG_WIDTH = 4;
const DRAWN_DASH = [2, 1.5];
/** The arrow along the plan lines (and the route, lib/routeArrows.ts): its image's name and spacing in pixels. */
const PLAN_ARROW = "plan-leg-arrow";
const PLAN_ARROW_SPACING = 70;

/** A chevron pointing along the line (east, as a line symbol's icon is laid along its line), white-edged. */
function planArrowImage(ratio: number): { width: number; height: number; data: Uint8ClampedArray } | null {
  const size = Math.round(18 * ratio);
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const g = canvas.getContext("2d");
  if (!g) return null;
  g.lineCap = "round";
  g.lineJoin = "round";
  const chevron = () => {
    g.beginPath();
    g.moveTo(size * 0.32, size * 0.2);
    g.lineTo(size * 0.68, size * 0.5);
    g.lineTo(size * 0.32, size * 0.8);
    g.stroke();
  };
  g.strokeStyle = "#ffffff";
  g.lineWidth = size * 0.3;
  chevron();
  g.strokeStyle = PLAN_LEG_COLOUR;
  g.lineWidth = size * 0.14;
  chevron();
  return { width: size, height: size, data: g.getImageData(0, 0, size, size).data };
}
const CHOICE_SOURCE = "route-choice";
const NO_CHOICES = { type: "FeatureCollection", features: [] };

/** The ghost line's data: the old route's line, or nothing. */
function ghostData(line: readonly LonLat[] | null | undefined): object {
  return line && line.length >= 2
    ? { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: line.map((c) => [c[0], c[1]]) } }
    : { type: "FeatureCollection", features: [] };
}
/** The way back's dashed line: from the rider to the planned line, or nothing. */
/** A map scale not in the rider's units: accessibility mode hides it (styles.css, .scale-second). */
function markSecondScale(element: HTMLElement): void {
  element.classList.toggle("scale-second", (element.dataset.unit === "metric") !== metricFirst());
}

export function wayBackData(rider: LonLat | null | undefined, to: LonLat | null | undefined): object {
  return rider && to ? ghostData([rider, to]) : ghostData(null);
}
/** Plan's faint leg lines (lib/planLegs.ts): shown with no route, or a route greyed for a new plan. */
function planLegsData(props: Pick<Props, "points" | "planLegs" | "route" | "stale" | "loopVias">): object {
  return planLegLines(props.planLegs && (!props.route || props.stale) ? props.points : [], props.planLegs ?? [], props.loopVias === true);
}
/** The route's sections by traffic stress (lib/routeColours.ts). */
const ROUTE_STRESS_SOURCE = ROUTE_STRESS_SOURCE_ID;
/** The handle and the dashed preview of a drag of the line. */
const EDIT_SOURCE = "route-edit";
const ACCURACY_SOURCE = "location-accuracy";
/** The accuracy circle is drawn again once its center or its radius is this far off (meters); our default. */
const ACCURACY_REDRAW_M = 3;
/** Where a ride holds the rider while following track-up: two thirds of the way down the map the rider can see,
 *  between the cue card and the bottom panel or the screen's foot (v0.9.0, the owner, 2026-10-17). */
export const RIDER_AT = 2 / 3;
/** The ride's own zoom: the follow camera closes in to it as following starts, and goes back to it after the screen is left alone. */
export const FOLLOW_ZOOM = 16;
const NO_PADDING = { top: 0, bottom: 0, left: 0, right: 0 };
const reducedMotion = () => typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * The map's bearing as a CSS variable on the ride's and Roam's compass itself (styles.css .ride-compass), not the
 * document's root, so a turn restyles the needle alone, not the whole page each frame (the owner, 2026-11-01: battery
 * audit). Set at each turn and each fix, so a compass just shown has it; an unchanged value is not written again.
 */
function showBearing(map: MapLibreMap): void {
  const bearing = `${map.getBearing()}`;
  for (const compass of document.querySelectorAll<HTMLElement>(".ride-compass")) {
    if (compass.style.getPropertyValue("--map-bearing") !== bearing) compass.style.setProperty("--map-bearing", bearing);
  }
}

/** The follow camera's offset from the map's middle that puts the rider `at` down the open band. */
function riderOffset(container: HTMLElement, at: number): number {
  const box = container.getBoundingClientRect();
  const top = (document.querySelector(".ride .cue-card")?.getBoundingClientRect().bottom ?? box.top) - box.top;
  const bottom = (document.querySelector(".ride .ride-controls")?.getBoundingClientRect().top ?? box.bottom) - box.top;
  return Math.round(top + Math.max(0, bottom - top) * at - box.height / 2);
}
/** The closures in force at the ride (v0.7.0, lib/closureMap.ts). */
const CLOSURE_SOURCE = "closures";
/** The lines drawn: all but the winter closures, which wait for their zoom as their signs do (`drawnAtZoom`). */
const CLOSURE_SHOWN: maplibregl.ExpressionFilterSpecification = ["any", ["==", ["get", "near"], 0], [">=", ["zoom"], WINTER_MIN_ZOOM]];
/** The lowest of the street and trail names (the trails' are over the base map's labels since 2026-11-04): the climbs go under it. */
const lowestName = (map: maplibregl.Map) => map.getStyle().layers.map((layer) => layer.id).find(isNameLayer) ?? TRAIL_LABEL_LAYER_ID;
/** The names the closed stretches' lines go under: the major trails' and the streets'. */
const CLOSURE_NAME_LAYERS: readonly string[] = [TRAIL_LABEL_LAYER_ID, ...ROAD_LABEL_LAYER_IDS];
/** The lines they stay over though added over the trail names: the Mass Ride map's (massStyle.js), not its label. */
const CLOSURE_OVER_LINES: readonly string[] = massLayerIds().filter((id: string) => id !== MASS_LAYER_IDS.avoidLabel);
/** A failed ask for the view's closures waits this long before a move within it asks again. */
const CLOSURES_RETRY_MS = 15_000;
/** One with no answer after this long is taken as lost. */
const CLOSURES_LOST_MS = 30_000;
/** The closed stretches' lines under the street names (lib/closureMap.ts); left where they are while a ride lifts the names. */
const closuresUnder = (map: maplibregl.Map, lifted: boolean) => !lifted && closuresUnderNames(map, CLOSURE_NAME_LAYERS, CLOSURE_OVER_LINES);
// Bikeshare's walk legs (lib/bikeshare.ts): dotted, with the operator's source citation as the
// source's attribution, so the attribution control shows it exactly while a bikeshare plan's
// layer is visible and never otherwise (OWNER-DECISIONS 301).
const WALK_SOURCE = "bikeshare-walk";
// The walks at a route's ends where the ride stops short (`walk_in`): drawn as Bikeshare's walks are, from a
// source of their own, so Bikeshare's credit shows only with a Bikeshare plan.
const WALK_IN_SOURCE = "walk-in";
// A transit ride type's trip past its first ride (lib/transit.ts): Metro and bus dashed, walks
// dotted, the far end's ride solid and thin, with the schedule's source citation as the source's
// attribution, shown while the trip is (OWNER-DECISIONS 301).
const TRANSIT_SOURCE = "transit-trip";
const TRANSIT_LAYERS = ["transit-casing", "transit-ride", "transit-walk", "transit-line"];
// The train or bus the rider waits for or rides (lib/onBoard.ts onBoardPath), over the trip's dashed lines.
const ONBOARD_SOURCE = "onboard-path";
/** How far from the line's centre a mouse, or a finger, still grabs it. */
const MOUSE_HIT_PX = 8;
/** The line layer of Go's other routes to choose from, which a press is tested against (lib/routeChoice.ts). */
const CHOICE_LINE_LAYER = "route-choice-line";
const TOUCH_HIT_PX = 18;

// The stress overlay's layer ids, for a press on a mountain-bike trail's line (lib/mapGlue.ts mtbTrailPressed).
function overlayLayerIds(): string[] {
  return stressOverlayLayers(STRESS_SOURCE_ID).map((layer: { id: string }) => layer.id);
}
/** Near a marker, the marker is what the pointer is on, not the line. */
const MARKER_CLEAR_PX = 14;
/** After a drag, the click the browser may still send is not a new point. */
const CLICK_AFTER_DRAG_MS = 400;
/** The buzz when a held finger picks the line up. */
const PICK_UP_BUZZ_MS = 15;
/** One gesture can ask for the road panel twice (a phone's long press is also its contextmenu). */
const INFO_REPEAT_MS = 800;
/** A right-button press that moved this far rotated the map: its contextmenu is not a request. */
const RIGHT_DRAG_PX = 5;
/** The map's widest zoom. */
const MIN_ZOOM = 7;
/** How long an unanswered stress endpoint is left before it is asked again. */
const STRESS_RECHECK_MS = 60_000;

type EditFeature =
  | { type: "Feature"; properties: object; geometry: { type: "LineString"; coordinates: LonLat[] } }
  | { type: "Feature"; properties: object; geometry: { type: "Point"; coordinates: LonLat } };

/** The drag's handle (a point) and its preview (dashed lines), as map data. */
function editData(handle: LonLat | null, preview: LonLat[][]): { type: "FeatureCollection"; features: EditFeature[] } {
  const features: EditFeature[] = preview.map((coordinates) => ({
    type: "Feature",
    properties: {},
    geometry: { type: "LineString", coordinates },
  }));
  if (handle) features.push({ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: handle } });
  return { type: "FeatureCollection", features };
}

/** Is the route's extent already on screen, outside the panel? If not, the map moves to it. */
function routeInView(map: MapLibreMap, coordinates: LonLat[], padding: Frame): boolean {
  const canvas = map.getCanvas();
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  return coordinates.every((c) => {
    const p = map.project(c);
    return (
      p.x >= padding.left && p.x <= width - padding.right && p.y >= padding.top && p.y <= height - padding.bottom
    );
  });
}


function accuracyData(accuracy: { centre: LonLat; radiusM: number } | null) {
  return {
    type: "FeatureCollection" as const,
    features:
      accuracy && accuracy.radiusM > 0
        ? [
            {
              type: "Feature" as const,
              properties: {},
              geometry: { type: "Polygon" as const, coordinates: [accuracyRing(accuracy.centre, accuracy.radiusM)] },
            },
          ]
        : [],
  };
}

export function MapView(props: Props) {
  const container = useRef<HTMLDivElement>(null);
  // The map control App's Map tools is drawn into, once the map has made it.
  const [toolsHost, setToolsHost] = useState<HTMLElement | null>(null);
  const [helpHost, setHelpHost] = useState<HTMLElement | null>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  /** The street and trail names' homes while a ride has them lifted (lib/rideLabelOrder.ts); empty otherwise. */
  const labelHomes = useRef<LabelHomes>(new Map());
  const markers = useRef<Marker[]>([]);
  const popup = useRef<Popup | null>(null);
  // The route's junction markers (OWNER-DECISIONS 172) and the card one of them has open.
  const junctionMarkers = useRef<{ group: JunctionGroup; marker: Marker }[]>([]);
  // The route's junctions, which the markers are drawn from at each zoom.
  const junctionList = useRef<JunctionItem[]>([]);
  const junctionCard = useRef<Popup | null>(null);
  // The hover handle as last drawn (null: none), so an unchanged answer is
  // not drawn again; anything else that redraws the edit layer resets it.
  const hoverShown = useRef<LonLat | null>(null);
  // Where the focus was before a via's Remove took it, to go back to on Escape.
  const popupReturn = useRef<Element | null>(null);
  /** Close a via's Remove popup, if one is open; whether one was. */
  const closePopup = (returnFocus: boolean): boolean => {
    const open = popup.current;
    if (!open) return false;
    popup.current = null;
    open.remove();
    const back = popupReturn.current;
    popupReturn.current = null;
    if (returnFocus) {
      const usable = (element: Element) =>
        element instanceof HTMLElement && element.isConnected && element !== document.body;
      const target = focusBackTarget<Element>(back, usable, mapRef.current?.getCanvas() ?? null);
      if (target instanceof HTMLElement) target.focus();
    }
    return true;
  };
  /**
   * Open a junction's card (lib/junctionCard.ts): from a marker it takes the
   * focus and gives it back to the marker on close; from the list the focus
   * stays on the row. Escape closes it (onKey).
   */
  const openCard = (item: JunctionItem, opener: CardOpener) => {
    const map = mapRef.current;
    if (!map) return;
    const previous = junctionCard.current;
    junctionCard.current = null;
    previous?.remove();
    const card = showJunctionCard(map, item, cardTakesFocus(opener), (props.route?.geometry?.coordinates ?? []) as LonLat[]);
    junctionCard.current = card;
    // Whether the focus was in the card as it went: MapLibre takes the card
    // out of the page before it says "close".
    const element = card.getElement();
    let focusWasInCard = element.contains(document.activeElement);
    element.addEventListener("focusin", () => {
      focusWasInCard = true;
    });
    element.addEventListener("focusout", (event) => {
      const next = (event as FocusEvent).relatedTarget;
      focusWasInCard = next instanceof Node && element.contains(next);
    });
    card.on("close", () => {
      if (junctionCard.current === card) junctionCard.current = null;
      const active = document.activeElement;
      const back = focusAfterClose(opener, focusWasInCard, active === null || active === document.body);
      if (back === null) return;
      // Zoomed out past the markers, the junction's list row takes it instead.
      ((back === "marker" ? markerFor(item.index) : null) ?? rowFor(item.index))?.focus();
    });
    // A rider the settings allow may suggest a danger level for the junction (OWNER-DECISIONS 232): a
    // button at the card's foot opens the road panel on the junction with its suggestion form open
    // (SuggestJunction.tsx). The card closes first, giving the focus back to what opened it, which the
    // panel then gives it back to when it closes.
    void fetchMe(window.location.origin).then((me) => {
      if (!me.can_suggest || junctionCard.current !== card) return;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "secondary junction-card-suggest";
      button.textContent = JUNCTION_SUGGEST_TEXT;
      button.addEventListener("click", (event) => {
        event.stopPropagation();
        card.remove();
        callbacks.current.onRoadInfo?.({ point: [item.lon, item.lat], origin: "spot", junction: true });
      });
      card.getElement().querySelector(".junction-card")?.append(button);
    });
  };
  /** The marker now drawn for the junction at `index`; null when zoomed out past the markers. */
  const markerFor = (index: number): HTMLElement | null => {
    const drawn = junctionMarkers.current;
    const at = groupHolding(
      drawn.map((m) => m.group),
      index,
    );
    return at >= 0 ? drawn[at].marker.getElement() : null;
  };
  const loaded = useRef(false);
  /** The accuracy circle as last drawn (null: none). */
  const accuracyDrawn = useRef<Props["accuracy"]>(null);
  // The same as state, for the markers drawn from the route alone: a route that came first gets them at the load.
  const [mapLoaded, setMapLoaded] = useState(false);
  /** Set once the map has loaded: puts the federal-land layers in line with the prop. */
  const federalSync = useRef<(() => void) | null>(null);
  /** Set once the map has loaded: puts the water and restrooms layer in line with the props. */
  const waterSync = useRef<(() => void) | null>(null);
  const stopsSync = useRef<(() => void) | null>(null);
  // The transit stops' module once loaded (lib/transitStops.ts): the flavour change redraws its stops.
  const stopsModule = useRef<typeof import("./lib/transitStops.ts") | null>(null);
  /** Set once the map has loaded: adds the beaches when their data comes. */
  const beachSync = useRef<(() => void) | null>(null);
  /** Set once the map has loaded: puts the Climbs layer in line with the props. */
  const climbsSync = useRef<(() => void) | null>(null);
  /** Set once the map has loaded: opens a climb's card with the focus in it (the road panel's "Climb details"). */
  const climbCardOpener = useRef<((climb: Climb) => void) | null>(null);
  // The first route shown (a shared link, usually) is framed; after that the
  // map moves only when a route leaves the visible part of the map.
  const fitted = useRef(false);
  const callbacks = useRef(props);
  callbacks.current = props;
  /** The closures in force now in the map's view, route or no route (v0.12.0, lib/closureMap.ts). */
  const [areaClosures, setAreaClosures] = useState<ClosureItem[]>([]);
  const areaClosuresRef = useRef<ClosureItem[]>([]);
  areaClosuresRef.current = areaClosures;
  // The base map's flavour (lib/mapFlavour.ts; the owner, 2026-11-01: battery audit): the one it opens in, then kept
  // in line with the theme, a ride or Roam, and the light; the station icons' ring is drawn again for it.
  const [openedFlavour] = useState(() =>
    mapFlavourFor({ themeDark: themeIsDark(), onBike: props.rideLabels === true, now: Date.now(), alwaysLight: currentThemeChoice() === "light" }),
  );

  // The map itself, once.
  useEffect(() => {
    if (!container.current) return;
    registerPmtiles();
    const origin = window.location.origin;
    // The street names larger, darker and on a wider halo, so a stress line does not hide them (stressStyle.js, ROAD_LABEL).
    // In the flavour the map opens in, dark or light (lib/mapFlavour.ts; the owner, 2026-11-01: battery audit), set
    // before any overlay is added so each takes its colours for it; useMapFlavour keeps it after.
    setDarkMap(openedFlavour === "dark");
    const basemapLayers = flavourLayers(openedFlavour);
    const style = buildStyle(origin, basemapLayers, openedFlavour);
    // What Ride mode's corridor prefetch asks for besides the tiles: the style's glyphs and sprite.
    // The labels' faces come with the app (lib/mapGlyphs.ts), so a kept ride fetches no glyphs for them.
    setCorridorStyle(style.glyphs, style.sprite, fontStacks(style.layers).filter((stack) => !bundledFace(stack)), () => stressTileTemplate(origin));
    // How far the map pans: around every area the API serves (lib/geo.ts coverageEnvelope; App sets the areas and
    // the map's maxBounds again once GET /api/coverage answers), padded.
    const [west, south, east, north] = coverageEnvelope();
    const map = new maplibregl.Map({
      container: container.current,
      style: style as maplibregl.StyleSpecification,
      center: openingCentre(props.openAt, props.openNear),
      zoom: props.openAt ? AT_ZOOM : OPENING_ZOOM,
      minZoom: MIN_ZOOM,
      maxZoom: MAP_MAX_ZOOM,
      maxBounds: [
        [west - MAX_BOUNDS_PAD, south - MAX_BOUNDS_PAD],
        [east + MAX_BOUNDS_PAD, north + MAX_BOUNDS_PAD],
      ],
      // The bounds hold the middle of the part that shows, not the whole box (lib/coveredConstrain.ts).
      transformConstrain: (center, zoom) => {
        const box = container.current;
        const [w, s, e, n] = coverageEnvelope();
        const { center: next, zoom: z } = constrainAbovePanel(center, zoom, {
          bounds: [w - MAX_BOUNDS_PAD, s - MAX_BOUNDS_PAD, e + MAX_BOUNDS_PAD, n + MAX_BOUNDS_PAD],
          minZoom: MIN_ZOOM,
          maxZoom: MAP_MAX_ZOOM,
          height: box?.clientHeight ?? 0,
          covered: callbacks.current.coveredBelow?.() ?? 0,
          // Not yet set while the map is made: no padding, north up.
          padding: mapRef.current?.getPadding(),
          bearing: mapRef.current?.getBearing(),
        });
        return { center: new maplibregl.LngLat(next.lng, next.lat), zoom: z };
      },
      // Added below, so it can start collapsed.
      attributionControl: false,
      // The "i" opens the map's info panel (lib/mapInfo.ts), not only the credits: say so. It reads
      // "Help" on screen, so its name starts with that word.
      locale: {
        "AttributionControl.ToggleAttribution": t("Help: map info and credits"),
        "NavigationControl.ZoomIn": t("Zoom in"),
        "NavigationControl.ZoomOut": t("Zoom out"),
        "NavigationControl.ResetBearing": t("Drag to rotate map, click to reset north"),
      },
      cooperativeGestures: false,
      // Labels show at once, not faded in over frames after each move (the owner, 2026-11-01: battery audit), as the
      // share card's map does (app/shareCardRender.ts).
      fadeDuration: 0,
      // The labels' font comes with the app, not the base map (lib/mapGlyphs.ts).
      transformRequest: mapGlyphRequest,
    });
    mapRef.current = map;
    map.once("idle", mapDrawn);
    let disposed = false;
    map.addControl(new maplibregl.NavigationControl({ visualizePitch: false }), "top-right");
    // The compass only while the map is turned (intuitiveness review, 2026-11-21): one fewer button the rest of the time.
    // On above 5 degrees, off below 1 (no flicker as a heading-up ride crosses north); kept while it has the focus, so
    // pressing it does not drop the focus on the page (the PR review).
    const markTurned = () => {
      const box = map.getContainer();
      const turn = Math.max(Math.abs(map.getBearing()), map.getPitch());
      const focused = box.querySelector(".maplibregl-ctrl-compass") === document.activeElement;
      if (turn > 5) box.classList.add("map-turned");
      else if (turn < 1 && !focused) box.classList.remove("map-turned");
    };
    map.on("rotate", markTurned);
    map.on("pitch", markTurned);
    markTurned();
    container.current.querySelector(".maplibregl-ctrl-compass")?.addEventListener("blur", markTurned);
    // Map tools, under the zoom buttons (OWNER-DECISIONS 450): an empty control React fills.
    const toolsControl = document.createElement("div");
    toolsControl.className = "maplibregl-ctrl map-tools-ctrl";
    map.addControl({ onAdd: () => toolsControl, onRemove: () => toolsControl.remove() }, "top-right");
    setToolsHost(toolsControl);
    // One entry, OpenStreetMap first (mapStyle.ts says why). Added before the scales, so it is the
    // bottom of the corner's stack. It starts as the "i" button with the OpenStreetMap credit beside it,
    // as MapLibre's own first drag leaves it (lib/junctionCard.ts collapseCredits).
    map.addControl(new maplibregl.AttributionControl({ compact: true, customAttribution: MAP_ATTRIBUTION }), "bottom-right");
    const credits = container.current.querySelector<HTMLElement>(".maplibregl-ctrl-attrib");
    collapseCredits(credits);
    // The info panel (lib/mapInfo.ts) goes over the credits in one scrolling body. Its own element, not an
    // attribution entry, so a source's credit (the contours') never sorts above it.
    wrapCredits(credits);
    setHelpHost(credits?.querySelector<HTMLElement>(".map-info-tips") ?? null);
    credits?.addEventListener("click", (e) => {
      const link = (e.target as Element).closest?.('a[href^="/about/"]');
      if (link && isPlainClick(e)) rememberPlanForPage(tabSession(), window.location.hash);
    });
    // Both scales, miles and feet over kilometres and metres (OWNER-DECISIONS 85):
    // a bottom corner stacks its controls upwards, so the one added last is on top.
    // The rider's other unit is marked: accessibility mode shows one scale, in the rider's units (intuitiveness review,
    // 2026-11-21: the two enlarged boxes hid the End pin).
    const scale = (unit: "metric" | "imperial") => {
      const control = new maplibregl.ScaleControl({ unit });
      return {
        onAdd: (m: maplibregl.Map) => {
          const element = control.onAdd(m);
          element.dataset.unit = unit;
          markSecondScale(element);
          return element;
        },
        onRemove: () => control.onRemove(),
      };
    };
    map.addControl(scale("metric"), "bottom-right");
    map.addControl(scale("imperial"), "bottom-right");
    const canvas = map.getCanvas();
    canvas.setAttribute(
      "aria-label",
      t("Map. Use arrow keys to pan and plus or minus to zoom. Press I for what is known about the road at the center."),
    );
    canvas.setAttribute("aria-keyshortcuts", "I");
    // The crosshair is for the keys, which act at the map's centre: a tap or click focuses the map too, and shows none.
    canvas.addEventListener("focus", () => callbacks.current.onCanvasFocus(canvas.matches(":focus-visible")));
    canvas.addEventListener("keydown", () => callbacks.current.onCanvasFocus(true));
    canvas.addEventListener("blur", () => callbacks.current.onCanvasFocus(false));

    // The style package can name an icon the pinned sprite sheet predates
    // (basemaps-assets is pinned by commit in scripts/fetch_basemap.sh). A
    // blank stand-in keeps the label and quiets the console.
    map.setMissingStyleImageResolver((id) => {
      if (!map.hasImage(id)) map.addImage(id, { width: 1, height: 1, data: new Uint8Array(4) });
    });

    // Dragging the route line (lineEdit.ts, lineGesture.ts). The handle and
    // the preview are map layers; the gesture follows the pointer on the
    // window, so a drag that leaves the map still ends.
    const showEdit = (handle: LonLat | null, preview: LonLat[][] = []) => {
      hoverShown.current = preview.length === 0 ? handle : null;
      (map.getSource(EDIT_SOURCE) as GeoJSONSource | undefined)?.setData(editData(handle, preview));
    };
    // The rail stations' hover card and tap card (railInteraction.ts), once
    // their layers are on the map.
    let rail: ReturnType<typeof attachRailInteraction> | null = null;
    // The transit layer's other systems (lib/transitStops.ts, loaded when a rail switch is first on).
    let stops: { station(id: string): Station | undefined; stations(): Station[]; sync(): void } | null = null;
    let federal: ReturnType<typeof attachFederalInteraction> | null = null;
    let federalLoading = false;
    let water: ReturnType<typeof attachWaterInteraction> | null = null;
    let waterById = new Map<string, WaterPoint>();
    /** Add the water and restrooms layer when its data has come, then show or hide it with the switch. */
    const syncWater = () => {
      const prefs = callbacks.current.waterPrefs ?? { on: false, basic: true, untreated: true };
      if (map.getSource(WATER_SOURCE_ID)) {
        setWaterPrefs(map as unknown as WaterMap, prefs);
        water?.close();
        return;
      }
      const data = callbacks.current.water;
      if (!data || data.length === 0) return;
      waterById = new Map(data.map((p) => [p.id, p]));
      // Over the stress overlay, the stations and the route's line, under the route's names and marks
      // (waterLayerBefore): a restroom a few feet off the path is not hidden under the ride's wide line.
      const order = map.getStyle().layers.map((layer) => layer.id);
      addWaterRestrooms(map as unknown as WaterMap, data, prefs, iconPixelRatio(), waterLayerBefore(order, ROUTE_LINE_LAYERS));
    };
    let climbCard: ReturnType<typeof attachClimbInteraction> | null = null;
    /** True for the rest of the click that closed a climb card, so no water or federal card opens under it. */
    let climbClosing = false;
    let climbById = new Map<string, Climb>();
    /** What the climbs' sources hold (lib/climbs.ts fedClimbs): fed again only when one of these changes. */
    let climbsFed: { data: readonly Climb[] | null | undefined; on: boolean; from: ClimbCategory } | null = null;
    /** Add the Climbs layer when its data has come, then show or hide it with the switch, holding only the climbs shown. */
    const syncClimbs = () => {
      const on = callbacks.current.climbsOn === true;
      const from = callbacks.current.climbsFrom ?? CLIMBS_FROM_DEFAULT;
      const data = callbacks.current.climbs;
      if (map.getSource(CLIMBS_SOURCE_ID)) {
        setClimbsOn(map as unknown as ClimbsMap, on);
        setClimbsFrom(map as unknown as ClimbsMap, from);
        // More climbs near the view as the map moves: an open card stays.
        const moved = climbsFed !== null && climbsFed.data !== data && climbsFed.on === on && climbsFed.from === from;
        if (!climbsFed || climbsFed.data !== data || climbsFed.on !== on || climbsFed.from !== from) {
          const fed = fedClimbs(data ?? [], on, from);
          feedClimbs(map as unknown as ClimbsMap, fed);
          climbById = new Map(fed.map((c) => [c.id, c]));
          climbsFed = { data, on, from };
        }
        if (!moved) climbCard?.close();
        return;
      }
      if (!data || data.length === 0) return;
      climbsFed = { data, on, from };
      climbById = new Map(fedClimbs(data, on, from).map((c) => [c.id, c]));
      // Under the street names, so a name is never drawn under a climb's dashes or summit (the owner, 2026-10-20:
      // "The climb dots go over the road name"): the names are placed first and a summit gives way to one, as two
      // summits give way to each other. Under the route, the water and the stations too. Without the names, the route.
      // The major trails' names too (stressStyle.js, TRAIL_LABEL), over the base map's labels: under the lowest name of
      // all. In a ride the names are lifted over the route (lib/rideLabelOrder.ts): the climbs go under the route, and
      // under the names once home.
      const underNames = climbsTarget(map.getStyle().layers.map((layer) => layer.id), labelHomes.current);
      addClimbs(map as unknown as ClimbsMap, data, on, iconPixelRatio(), underNames, from);
    };
    const anyPopupOpen = () => popupsOpen(popup.current, rail, map.getContainer());
    /** Bring the federal-land layers in line with props.federalVisible, loading the data the first time. */
    const syncFederal = () => {
      const visible = callbacks.current.federalVisible;
      if (map.getSource("federal-land")) {
        setFederalVisibility(map, visible);
        if (!visible) federal?.close();
        return;
      }
      if (!(visible || callbacks.current.federalWanted) || federalLoading) return;
      federalLoading = true;
      callbacks.current.onFederalStatus("loading");
      void loadFederalLand(federalLandUrl).then((data) => {
        federalLoading = false;
        if (disposed) return;
        if (!data) {
          callbacks.current.onFederalStatus("unavailable");
          return;
        }
        addFederalLand(map as unknown as FederalMap, data, callbacks.current.federalVisible, STRESS_SOURCE_ID);
        callbacks.current.onFederalStatus("ready");
        callbacks.current.onFederalData?.(data);
      });
    };
    /** The station under a pointer at `point` on the canvas, if any. */
    const stationAt = (point: { x: number; y: number }): StationFound | null => rail?.stationAt(point) ?? null;
    /** The leg and the spot on the line under a pointer at `point`, if it is on the line. */
    const lineAt = (point: { x: number; y: number }, tolerance: number) => {
      const edit = callbacks.current.lineEdit;
      if (!edit) return null;
      const { lng, lat } = map.unproject([point.x, point.y]);
      const near = nearestOnPath(edit.path, [lng, lat]);
      if (!near) return null;
      const at = map.project(near.point);
      if (Math.hypot(at.x - point.x, at.y - point.y) > tolerance) return null;
      for (const p of edit.points) {
        const marker = map.project(p);
        if (Math.hypot(marker.x - at.x, marker.y - at.y) < MARKER_CLEAR_PX) return null;
      }
      const leg = legOfSegment(edit.ends, near.segment);
      return { leg, at: near.point, points: edit.points, legPoints: edit.legPoints };
    };
    let grabbed: { leg: number; at: LonLat; points: LonLat[]; legPoints: LonLat[] } | null = null;
    let panStopped = false;
    let clickSuppressedUntil = 0;
    /** Go's other route to choose (lib/routeChoice.ts) under a pointer at `point`, if any. */
    const choiceLineAt = (point: { x: number; y: number }, pad: number) => {
      if (!callbacks.current.onPickRoute || !map.getLayer(CHOICE_LINE_LAYER)) return undefined;
      const box: [[number, number], [number, number]] = [
        [point.x - pad, point.y - pad],
        [point.x + pad, point.y + pad],
      ];
      return map.queryRenderedFeatures(box, { layers: [CHOICE_LINE_LAYER] })[0];
    };
    /** Whether a press (or the pointer) at `point` is free for a trail area's badge (lib/mapGlue.ts mtbAreaPressFree). */
    const mtbAreaFreeAt = (point: { x: number; y: number }, under: { station: unknown; line: unknown }, goPress: boolean, pad: number) =>
      mtbAreaPressFree({
        station: under.station !== null,
        line: under.line !== null,
        goPress,
        popupOpen: anyPopupOpen(),
        afterDrag: performance.now() < clickSuppressedUntil,
        featureCard: featureCardPress([water, stopCards(map)], point) !== null,
        choiceLine: choiceLineAt(point, pad) !== undefined,
        routeFade: routeOverlayFade(callbacks.current.route),
      });
    const gesture = new LineGesture({
      onPickUp: () => {
        // A held finger: the map stops panning under it, and the handle and
        // the preview show where the line was picked up, with a short buzz
        // where the phone has one (Android; iOS Safari has no vibrate).
        try {
          navigator.vibrate?.(PICK_UP_BUZZ_MS);
        } catch {
          // A browser that refuses is no reason to stop the drag.
        }
        panStopped = true;
        map.dragPan.disable();
        map.touchZoomRotate.disable();
        if (grabbed) showEdit(grabbed.at, dragPreview(grabbed.legPoints, grabbed.leg, grabbed.at));
      },
    });
    const endDrag = () => {
      showEdit(null);
      canvas.style.cursor = "";
      if (panStopped) {
        panStopped = false;
        map.dragPan.enable();
        map.touchZoomRotate.enable();
      }
    };
    const local = (clientX: number, clientY: number) => {
      const box = canvas.getBoundingClientRect();
      return { x: clientX - box.left, y: clientY - box.top };
    };
    const lonLatAt = (point: { x: number; y: number }): LonLat => {
      const { lng, lat } = map.unproject([point.x, point.y]);
      return [lng, lat];
    };
    const follow = (point: { x: number; y: number }): boolean => {
      if (!grabbed || gesture.move(point.x, point.y) !== "drag") return false;
      const cursor = lonLatAt(point);
      showEdit(cursor, dragPreview(grabbed.legPoints, grabbed.leg, cursor));
      canvas.style.cursor = "grabbing";
      return true;
    };
    /** The press ended at `point`, or was called off (null). */
    const finish = (point: { x: number; y: number } | null) => {
      const wasDragging = gesture.dragging;
      const result = point ? gesture.release() : "none";
      gesture.cancel();
      const drop = grabbed;
      grabbed = null;
      endDrag();
      if (wasDragging) clickSuppressedUntil = performance.now() + CLICK_AFTER_DRAG_MS;
      if (result === "drop" && drop && point) callbacks.current.onLineDrop(drop.leg, lonLatAt(point), drop.points);
    };

    // The road panel (OWNER-DECISIONS 441a): a right-click, or a finger held still on the
    // map off the route line (which a held finger picks up instead). The long press
    // never prevents a default, so the map pans and pinches under it as ever; a drift,
    // a second finger or the finger lifting calls it off.
    let infoAt = 0;
    // When the finger on the map went down, for its lift (liftOpenedInfo); null with no map touch.
    let touchDownAt: number | null = null;
    const openInfo = (point: { x: number; y: number }, origin: InfoRequest["origin"]) => {
      const now = performance.now();
      if (repeatsInfoAsk(origin, now, infoAt, INFO_REPEAT_MS)) return;
      if (origin === "spot") {
        infoAt = now;
        // The finger's lift (or the right button's) is not also a tap that adds a point.
        clickSuppressedUntil = now + INFO_REPEAT_MS;
      }
      callbacks.current.onRoadInfo?.({ point: lonLatAt(point), origin });
    };
    const longPress = new LongPress((at) => openInfo(at, "spot"));
    // Where the right button went down, while it is held; and a contextmenu that came
    // with the press (macOS and Linux send it then, Windows on release), waiting for the
    // release to show whether the press was a click or a drag that rotated the map.
    let rightDown: { x: number; y: number } | null = null;
    let menuWaiting = false;
    // Whether the last right press, released, moved (a rotation): Windows sends its
    // contextmenu after the release.
    let rightMoved = false;
    const onRightDown = (event: MouseEvent) => {
      if (event.button !== 2) return;
      rightDown = local(event.clientX, event.clientY);
      rightMoved = false;
      menuWaiting = false;
    };
    const onRightUp = (event: MouseEvent) => {
      if (event.button !== 2 || !rightDown) return;
      const from = rightDown;
      rightDown = null;
      const at = local(event.clientX, event.clientY);
      rightMoved = Math.hypot(from.x - at.x, from.y - at.y) > RIGHT_DRAG_PX;
      if (!menuWaiting) return;
      menuWaiting = false;
      if (!rightMoved) openInfo(from, "spot");
    };

    // Hovering: a handle on the line where a press would grab it, or a
    // station's hover card where a click would open its card - one or the
    // other, as pointerTarget (mapGlue.ts) decides for the press and click.
    let hoverFrame = 0;
    let hoverPoint: { x: number; y: number } | null = null;
    // The climbs' and the trails' hover card (featureHoverCard.ts), as the stations' own.
    // A trail's hover card also lights up the section its profile and rating are of (lib/trailHighlight.ts), until the
    // card goes or moves to another feature.
    const { card: featureHover, lightUp } = withTrailHighlight(attachFeatureHover(map));
    const detachHighlight = attachTrailHighlight(map);
    // Mouse only: a tap's compatibility mousemove (after its touch pointerdown) shows no hover card.
    let mousePointer = true;
    const onPointer = (event: PointerEvent) => {
      mousePointer = event.pointerType === "mouse";
    };
    canvas.addEventListener("pointerdown", onPointer);
    canvas.addEventListener("pointermove", onPointer);
    map.on("mousemove", (event) => {
      if (gesture.active) {
        featureHover.hide();
        return;
      }
      hoverPoint = event.originalEvent.target === canvas ? event.point : null;
      if (hoverFrame) return;
      hoverFrame = requestAnimationFrame(() => {
        hoverFrame = 0;
        if (gesture.active) return;
        const under = hoverPoint
          ? { station: stationAt(hoverPoint), line: lineAt(hoverPoint, MOUSE_HIT_PX) }
          : { station: null, line: null };
        // A climb, else a mountain-bike trail, a click would open (the click's own tests, below, in its order): the
        // pointing hand, and its hover card as a station's (the owner, 2026-10-20: "Add the hover to climbs too";
        // "Basically they would work sort of like how our metros do now.").
        const free = mousePointer && hoverPoint !== null && !under.station && !anyPopupOpen() && !climbCard?.open();
        const climb =
          free && hoverPoint && !water?.hits(hoverPoint)
            ? (climbCard?.climbAt(hoverPoint, callbacks.current.pressSetsEnd === true || !under.line) ?? null)
            : null;
        const trail =
          free && hoverPoint && climb === null && !under.line && featureCardPress([water, stopCards(map)], hoverPoint) === null
            ? mtbTrailAt(map, hoverPoint, MOUSE_HIT_PX, overlayLayerIds())
            : null;
        // An interval stretch last (the owner, 2026-11-18: "a mouseover with elevation profile ... distance and a rough
        // estimate of interval time"): hover only, a click still plans or opens what is under it.
        const interval =
          free && hoverPoint && climb === null && trail === null && !under.line ? intervalAt(map, hoverPoint, MOUSE_HIT_PX) : null;
        if (climb && hoverPoint) {
          const { lng, lat } = map.unproject([hoverPoint.x, hoverPoint.y]);
          featureHover.show(climbHoverWords(climb), [lng, lat], climbHoverChart(climb));
        } else if (trail) {
          const words = trailHoverWords(trail.properties, trail.way);
          featureHover.show(words, trail.point, trailHoverChart(window.location.origin, trail.point, lightUp(words.key)));
        } else if (interval && hoverPoint) {
          const { lng, lat } = map.unproject([hoverPoint.x, hoverPoint.y]);
          const p = interval.properties;
          featureHover.show(intervalHoverWords(p), [lng, lat], intervalHoverChart(String(p.id), intervalEnds(p)));
        } else featureHover.hide();
        runHover(under, anyPopupOpen(), { handle: hoverShown.current, cursor: canvas.style.cursor }, {
          drawHandle: (at) => showEdit(at as LonLat | null),
          stationHover: (station, lineHint) => rail?.showHover(station, lineHint),
          setCursor: (cursor) => {
            canvas.style.cursor = cursor;
          },
        }, trail !== null || climb !== null || interval !== null || (free && hoverPoint !== null && zoomToMtbArea(map, hoverPoint, MOUSE_HIT_PX) && mtbAreaFreeAt(hoverPoint, under, false, MOUSE_HIT_PX)));
      });
    });
    const onCanvasLeave = () => {
      hoverPoint = null;
      rail?.showHover(null);
      featureHover.hide();
      if (!gesture.active) endDrag();
    };
    canvas.addEventListener("mouseleave", onCanvasLeave);
    map.on("mousedown", (event) => {
      if (event.originalEvent.button !== 0 || event.originalEvent.target !== canvas) return;
      const hit = grabAt(event.point, MOUSE_HIT_PX);
      if (!hit) return;
      // The map does not pan: this press is the line's.
      event.preventDefault();
      grabbed = hit;
      gesture.press("mouse", event.point.x, event.point.y);
    });
    /**
     * The line under a press at `point`, if the press is the line's: near the
     * line, a station included (it becomes the station's click if it does not
     * become a drag), and not while a popup is open (the click only closes it).
     */
    const grabAt = (point: { x: number; y: number }, tolerance: number) =>
      pressGrab({ station: stationAt(point), line: lineAt(point, tolerance) }, anyPopupOpen());
    const onMouseMove = (event: MouseEvent) => {
      if (gesture.active) follow(local(event.clientX, event.clientY));
    };
    const onMouseUp = (event: MouseEvent) => {
      if (gesture.active) finish(local(event.clientX, event.clientY));
    };
    map.on("touchstart", (event) => {
      if (event.points.length !== 1) {
        // A second finger is a pinch, never a drag of the line nor a long press.
        longPress.cancel();
        if (gesture.active) finish(null);
        return;
      }
      if (event.originalEvent.target !== canvas) return;
      touchDownAt = performance.now();
      const hit = grabAt(event.point, TOUCH_HIT_PX);
      if (!hit) {
        // Off the line: a finger held here opens the road panel.
        if (!anyPopupOpen()) {
          longPress.press(event.point.x, event.point.y);
          watchTouchMoves(true);
        }
        return;
      }
      grabbed = hit;
      gesture.press("touch", event.point.x, event.point.y);
      watchTouchMoves(true);
    });
    const onTouchMove = (event: TouchEvent) => {
      if (longPress.pending) {
        const touch = event.touches[0];
        if (event.touches.length !== 1 || !touch) longPress.cancel();
        else {
          const at = local(touch.clientX, touch.clientY);
          longPress.move(at.x, at.y);
        }
      }
      if (!gesture.active) return;
      if (event.touches.length !== 1) {
        finish(null);
        return;
      }
      const touch = event.touches[0];
      if (follow(local(touch.clientX, touch.clientY))) event.preventDefault();
    };
    const onTouchEnd = (event: TouchEvent) => {
      // The lift of a press that opened the road panel (its long press or contextmenu) sends no click: it
      // would press the panel's button now under the finger (Set as start, say) and close it.
      if (event.type === "touchend" && liftOpenedInfo(touchDownAt, infoAt)) event.preventDefault();
      touchDownAt = null;
      longPress.cancel();
      watchTouchMoves(false);
      if (!gesture.active) return;
      const touch = event.changedTouches[0];
      finish(event.type === "touchend" && touch ? local(touch.clientX, touch.clientY) : null);
    };
    const onKey = (event: KeyboardEvent) => {
      // I, on the focused map: the road at the map's centre (the crosshair shows it).
      if (event.target === canvas && isInfoKey(event)) {
        event.preventDefault();
        const box = canvas.getBoundingClientRect();
        openInfo({ x: box.width / 2, y: box.height / 2 }, "centre");
        return;
      }
      // An Escape a sheet or dialog has handled already is not also the map's (review a11y-10).
      if (event.key !== "Escape" || event.defaultPrevented) return;
      // Escape calls off a drag; otherwise it closes a via's Remove, and the
      // focus goes back where it was; otherwise a junction's card, likewise.
      if (gesture.active) finish(null);
      else if (closePopup(true)) event.preventDefault();
      else if (escapeClosesCard(junctionCard.current !== null, focusPlace(junctionCard.current, map))) {
        event.preventDefault();
        junctionCard.current?.remove();
      }
    };
    // A long press on a phone also asks for the browser's context menu; on the map
    // itself the menu is the road panel's (a right-click, or a phone's long press,
    // whichever comes first; openInfo takes one of the two).
    const onContextMenu = (event: MouseEvent) => {
      if (gesture.active) {
        event.preventDefault();
        return;
      }
      if (event.target !== canvas) return;
      event.preventDefault();
      longPress.cancel();
      if (rightDown) {
        // Sent with the press (macOS, Linux): the release decides (onRightUp).
        menuWaiting = true;
        return;
      }
      // A right-button drag rotated the map; its contextmenu at the end is not a request.
      const moved = rightMoved;
      rightMoved = false;
      if (moved) return;
      openInfo(local(event.clientX, event.clientY), "spot");
    };
    window.addEventListener("mousemove", onMouseMove);
    window.addEventListener("mouseup", onMouseUp);
    window.addEventListener("mouseup", onRightUp);
    // The page's touch moves, not passive (a line drag holds the map still), only while a line drag or a
    // long press is under way: otherwise every scroll and pan of the page would wait on it (review fe-perf-4).
    let watchingTouch = false;
    function watchTouchMoves(on: boolean) {
      if (on === watchingTouch) return;
      watchingTouch = on;
      if (on) window.addEventListener("touchmove", onTouchMove, { passive: false });
      else window.removeEventListener("touchmove", onTouchMove);
    }
    window.addEventListener("touchend", onTouchEnd);
    window.addEventListener("touchcancel", onTouchEnd);
    window.addEventListener("keydown", onKey);
    canvas.addEventListener("contextmenu", onContextMenu);
    canvas.addEventListener("mousedown", onRightDown);

    map.on("click", (event) => {
      // Whatever the click opens or closes, the hover card is not left over it.
      featureHover.hide();
      // A click on a station opens its card, and a click on the line puts
      // the via in the leg clicked, as a drag does; anywhere else it is
      // addPoint's (the leg it lengthens least). A click while a via's Remove
      // or a station's card is open only closes it, or opens the station
      // clicked (mapGlue.ts mapClickAction).
      const touch = (event.originalEvent as PointerEvent).pointerType === "touch";
      const onCanvas = event.originalEvent.target === canvas;
      const under = onCanvas
        ? {
            station: stationAt(event.point),
            line: callbacks.current.lineEdit?.dragOnly ? null : lineAt(event.point, touch ? TOUCH_HIT_PX : MOUSE_HIT_PX),
          }
        : { station: null, line: null };
      const point: LonLat = [event.lngLat.lng, event.lngLat.lat];
      const goPress = callbacks.current.pressSetsEnd === true;
      // A climb (climbInteraction.ts): its card, never also a point or (in Go) the destination. Its summit
      // marker or its line, in Plan as in Go since the owner's "You should also be able to select and click on
      // climbs too" (2026-10-19), except where the planned route's line is under the press in Plan (a via, as
      // ever). A station and a water or restroom icon keep their own cards. The click after its card
      // is open only closes it (no other card opens under it), or opens the card of another climb pressed.
      if (climbCard?.open()) {
        const shownId = climbCard.shown();
        climbCard.close();
        climbClosing = true;
        window.setTimeout(() => (climbClosing = false), 0);
        // A press on the climb already shown only closes its card; on another climb, opens that one's.
        const next = climbCardAfterClose(shownId, onCanvas && !under.station && !water?.hits(event.point) ? climbCard.climbAt(event.point, goPress || !under.line) : null);
        if (next) climbCard.openCard(next);
        return;
      }
      if (onCanvas && !under.station && !anyPopupOpen() && !water?.hits(event.point) && performance.now() >= clickSuppressedUntil) {
        const climb = climbCard?.climbAt(event.point, goPress || !under.line);
        if (climb) {
          climbCard?.openCard(climb);
          return;
        }
      }
      // A trail area's badge, zoomed out (the owner, 2026-12-20: "put an icon where the trails are, so people can zoom
      // to them"): the map eases in to where the trails draw, and the press does nothing else.
      // Not a press on a card's feature, Go's other route or the planned route, nor on a badge faded under a route
      // (lib/mapGlue.ts mtbAreaPressFree).
      if (
        onCanvas &&
        mtbAreaFreeAt(event.point, under, goPress, touch ? TOUCH_HIT_PX : MOUSE_HIT_PX) &&
        zoomToMtbArea(map, event.point, touch ? TOUCH_HIT_PX : MOUSE_HIT_PX, (to) => map.easeTo({ ...to, duration: reducedMotion() ? 0 : 600 }))
      )
        return;
      // A mountain-bike trail's line, while one is drawn (the owner, 2026-10-19: "Basically make them
      // clickable."): the road panel for that trail, with its surface and the like and Route through this trail,
      // never also a point or (in Go) the destination. The route's own line keeps its press (a via in Plan), and
      // a press nearer a road's line than a trail's is the road's (lib/mapGlue.ts mtbTrailPressed).
      const trailAt =
        onCanvas &&
        !under.station &&
        !(under.line && !goPress) &&
        !anyPopupOpen() &&
        featureCardPress([water, stopCards(map)], event.point) === null &&
        performance.now() >= clickSuppressedUntil
          ? mtbTrailPressed(map, event.point, touch ? TOUCH_HIT_PX : MOUSE_HIT_PX, overlayLayerIds())
          : null;
      if (trailAt) {
        callbacks.current.onRoadInfo?.({ point: trailAt, origin: "spot", trail: true });
        return;
      }
      // Go: read before the cards' own click handlers (attached after this one) open or close them. A stop's card
      // (water, restrooms, food, places, repair; lib/stopCard.ts) offers its own Route here or Add as stop, so a
      // press on one is the card's in Plan too (Stephen 2026-10-19: "don't auto route").
      const stops = [water, stopCards(map)];
      const forCard = featureCardPress(goPress ? [...stops, climbCard, federal] : stops, event.point) !== null;
      // Go's other routes to choose from (lib/routeChoice.ts): a press on one chooses it. Not a press on the route
      // shown (they share its ends and often more), on a station, a card's feature, or the click that ends a drag.
      const pick = callbacks.current.onPickRoute;
      if (pick && onCanvas && !under.station && !under.line && !forCard && !anyPopupOpen() && performance.now() >= clickSuppressedUntil) {
        const index = choiceLineAt(event.point, touch ? TOUCH_HIT_PX : MOUSE_HIT_PX)?.properties?.index;
        if (typeof index === "number") {
          pick(index);
          return;
        }
      }
      // A Ctrl+click (Cmd+click on a Mac) off the line and the cards: a stop, its name asked first (Stephen
      // 2026-10-24: "Control clicking ... should create a stop"; a plain click makes a via point). A Mac's
      // Ctrl+click is its right-click, the road panel, whose Add as stop asks the same.
      const modified = (event.originalEvent as MouseEvent).ctrlKey || (event.originalEvent as MouseEvent).metaKey;
      const stopAt = callbacks.current.onStopAt;
      if (modified && stopAt && onCanvas && !under.station && !forCard && !anyPopupOpen() && performance.now() >= clickSuppressedUntil) {
        stopAt(point);
        return;
      }
      runClick(under, { popupOpen: anyPopupOpen() || forCard, afterDrag: performance.now() < clickSuppressedUntil, lineTapIsPoint: goPress }, {
        closePopups: () => {
          closePopup(false);
          rail?.closeCard();
        },
        openCard: (station) => rail?.openCard(station),
        lineDrop: (hit) => callbacks.current.onLineDrop(hit.leg, point, hit.points),
        addPoint: () => callbacks.current.onMapClick(point),
      });
    });

    // Under the base map's labels and the route, over its roads, in the
    // order stressOverlayLayers gives: every casing under every tier.
    const addStress = () => {
      // The mode before the layers, so they are added drawn for it (stressStyle.js, massRide).
      setMassMode(null, callbacks.current.massCapacity === true, callbacks.current.when, callbacks.current.stressVisible, callbacks.current.massArea === true);
      const added = addStressOverlay(map, origin, callbacks.current.stressVisible, callbacks.current.when);
      // The hazards that came before the overlay's source did (a Mass Ride opened from a link).
      if (added) setHazardData(map, callbacks.current.massHazards ?? null);
      // A route already up fades the road colours it is drawn over (an overlay that came after the route).
      if (added) setOverlayFade(map, routeOverlayFade(callbacks.current.route));
      // Climbs that came first are under the names, as syncClimbs puts them when the names are there.
      if (added) climbsUnder(map, lowestName(map));
      // Closures drawn first go under the trail names it brings, as they went under the street names.
      if (added) closuresUnder(map, labelHomes.current.size > 0);
      return added;
    };

    // Ask the endpoint; if it does not answer, say so and ask again later, so
    // one bad minute does not take the overlay away for the whole visit
    // (stressProtocol.ts, stressProbe).
    // A tile that failed while the server was down is asked for again once it is back, by place
    // (stressProtocol.ts, failedTiles).
    const failedStress = failedTiles(map, [STRESS_SOURCE_ID, MASS_SOURCE_ID]);
    const stressCheck = stressProbe(origin, STRESS_RECHECK_MS, {
      add: addStress,
      report: (availability) => callbacks.current.onStressAvailability(availability),
      reload: () => failedStress.retry(),
      disposed: () => disposed,
    });
    // Back in view or online (a phone that slept or changed networks): check now if tiles failed.
    const failedBase = baseMapRetry(map, BASEMAP_SOURCE_ID);
    const wakeTiles = () => {
      if (document.visibilityState === "hidden") return;
      stressCheck.wake();
      failedBase.wake();
    };
    document.addEventListener("visibilitychange", wakeTiles);
    window.addEventListener("online", wakeTiles);
    /** The closed sites' feed (lib/restrictedFeed.ts), once the map and it have loaded. */
    let restrictedFeed: { dispose(): void } | null = null;

    // A pan or zoom that got under way is not a long press.
    map.on("movestart", () => longPress.cancel());
    // The map's bearing as a CSS variable, for the ride's compass (showBearing): no React render per frame.
    const bearingVar = () => showBearing(map);
    bearingVar();
    map.on("rotate", bearingVar);

    map.on("load", () => {
      loaded.current = true;
      setMapLoaded(true);
      // The grey outside the District, shown in Mass Ride mode only (OWNER-DECISIONS 418; lib/dcBoundary.ts):
      // over the base map, under its labels, the overlays and the route.
      addDcMask(map, callbacks.current.massArea === true, new Set(stressOverlayLayers(STRESS_SOURCE_ID).map((l: { id: string }) => l.id)));
      // The closed sites (military areas, secure federal campuses, closed refuge land; lib/restrictedSites.ts): washed,
      // hatched and named, under the labels and the overlays. Always on: a map style, not a layer to choose.
      // Only the sites near the view, from the zoom they show at (lib/restrictedFeed.ts).
      addRestrictedSites(map, darkMapOn(), new Set(stressOverlayLayers(STRESS_SOURCE_ID).map((l: { id: string }) => l.id)));
      const feedSites = (): void =>
        void import("./lib/restrictedFeed.ts").then(
          ({ restrictedSitesFeed }) => {
            if (disposed) return;
            const sites = restrictedSitesFeed(map);
            restrictedFeed = sites;
            map.on("move", sites.update);
          },
          () => map.once("moveend", feedSites),
        );
      feedSites();
      // Plan mode's ghost (v0.7.0, lib/planFirst.ts): the route before the last update, dashed, under the route.
      map.addSource(GHOST_SOURCE, { type: "geojson", data: ghostData(callbacks.current.ghost) });
      map.addLayer(withDarkPaint({ id: GHOST_LAYER, type: "line", source: GHOST_SOURCE, layout: { "line-join": "round", "line-cap": "butt" }, paint: GHOST_PAINT }) as never);
      // Ride mode's way back to the planned line (off the route with no signal, Keep the planned route, a fixed route):
      // a dashed line from the rider to the nearest point of the line ahead, white-edged so it reads over the stress lines.
      map.addSource(WAY_BACK_SOURCE, { type: "geojson", data: wayBackData(callbacks.current.rider?.point, callbacks.current.wayBackTo) as never });
      map.addLayer({
        id: "ride-way-back-casing",
        type: "line",
        source: WAY_BACK_SOURCE,
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": "#ffffff", "line-width": 6, "line-opacity": 0.9 },
      });
      map.addLayer({
        id: "ride-way-back",
        type: "line",
        source: WAY_BACK_SOURCE,
        layout: { "line-join": "round", "line-cap": "butt" },
        paint: { "line-color": PLAN_LEG_COLOUR, "line-width": 3, "line-dasharray": [2, 1.5] },
      });
      // Plan's legs as planned (v0.10.0, lib/planLegs.ts): straight lines between the points until the route comes,
      // solid where it will be routed, dashed where drawn by hand, on a white edge, with arrows the way each leg runs;
      // a loop's closing leg back to the start too. Under the route. A drag on one adds a via (planLegEdit).
      map.addSource(PLAN_LEGS_SOURCE, { type: "geojson", data: planLegsData(callbacks.current) as never });
      map.addLayer({
        id: "plan-legs-casing",
        type: "line",
        source: PLAN_LEGS_SOURCE,
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": "#ffffff", "line-width": closeIn(PLAN_LEG_WIDTH + 4) },
      });
      map.addLayer({
        id: "plan-legs-routed",
        type: "line",
        source: PLAN_LEGS_SOURCE,
        filter: ["!", ["get", "drawn"]],
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": PLAN_LEG_COLOUR, "line-width": closeIn(PLAN_LEG_WIDTH) },
      });
      map.addLayer({
        id: "plan-legs-drawn",
        type: "line",
        source: PLAN_LEGS_SOURCE,
        filter: ["get", "drawn"],
        layout: { "line-join": "round", "line-cap": "butt" },
        paint: { "line-color": PLAN_LEG_COLOUR, "line-width": closeIn(PLAN_LEG_WIDTH), "line-dasharray": DRAWN_DASH },
      });
      const arrow = planArrowImage(iconPixelRatio());
      if (arrow && !map.hasImage(PLAN_ARROW)) map.addImage(PLAN_ARROW, arrow, { pixelRatio: iconPixelRatio() });
      map.addLayer({
        id: "plan-legs-arrows",
        type: "symbol",
        source: PLAN_LEGS_SOURCE,
        layout: {
          "symbol-placement": "line",
          "symbol-spacing": PLAN_ARROW_SPACING,
          "icon-image": PLAN_ARROW,
          "icon-allow-overlap": true,
          "icon-ignore-placement": true,
          "icon-rotation-alignment": "map",
        },
      });
      // Go's other routes to choose from (lib/routeChoice.ts): under the route, fainter, each in its colour on a
      // white edge so it reads over the roads; a press on one chooses it (the click handler above).
      map.addSource(CHOICE_SOURCE, { type: "geojson", data: (callbacks.current.choices ?? NO_CHOICES) as never });
      // Its edge solid on the dark map (lib/darkPaint.ts; the owner, 2026-11-01: battery audit).
      map.addLayer(
        withDarkPaint({
          id: CHOICE_CASING_LAYER,
          type: "line",
          source: CHOICE_SOURCE,
          filter: ["==", ["geometry-type"], "LineString"],
          layout: { "line-join": "round", "line-cap": "round" },
          paint: { "line-color": "#ffffff", "line-width": closeIn(10), "line-opacity": CHOICE_CASING_OPACITY },
        }) as never,
      );
      map.addLayer({
        id: CHOICE_LINE_LAYER,
        type: "line",
        source: CHOICE_SOURCE,
        filter: ["==", ["geometry-type"], "LineString"],
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": ["get", "color"], "line-width": closeIn(6), "line-opacity": CHOICE_LINE_OPACITY },
      });
      map.addSource(ROUTE_SOURCE, { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      map.addLayer({
        id: "route-casing",
        type: "line",
        source: ROUTE_SOURCE,
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": ROUTE_CASING_PLAIN, "line-width": closeIn(ROUTE_CASING_WIDTH), "line-opacity": ROUTE_CASING_OPACITY },
      });
      // The route's corridor: a white band inside a wider casing, so a route drawn in the map's own
      // colours reads over the roads (routeColours.ts, routeCorridorPaint). Shown by setRouteSections.
      // On a blazed trail the band is in the blaze's color (lib/routeTrailLayers.ts).
      addRouteBand(map as unknown as RouteTrailsMap, ROUTE_SOURCE, callbacks.current.route ?? null, Boolean(callbacks.current.stale));
      // The route in its traffic stress, between the casing and the line: one
      // feature per section, each in its class's colour. The line itself
      // stays, drawn in the route's blue only when there are no sections (an
      // older API); it is also what the stale dimming and the rail and
      // reference layers are placed against, and the pointer's hit test is
      // made against the route's geometry, not against any layer, so a
      // second line layer changes nothing about grabbing or dragging it.
      // The protected and painted lanes the route rides: the map's rails either side of the section, in the white
      // band (lib/mapGlue.ts, routeLaneLayers; the owner, 2026-11-01). Filled by setRouteSections.
      map.addSource(ROUTE_LANES_SOURCE_ID, { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      for (const layer of routeLaneLayers()) map.addLayer(layer as never);
      map.addSource(ROUTE_STRESS_SOURCE, { type: "geojson", data: sectionFeatures(null) });
      // A one-pixel halo under each section, dark or white by class, so the
      // section is 3:1 from what touches it (lib/routeColours.ts, ROUTE_HALO_PATH).
      // The near-black ring outside the halo of a two-tone LTS 3 or LTS 4 section (OWNER-DECISIONS 371).
      // Butt caps (the re-check's NT3): a round cap showed a pixel of near-black past a ringed
      // section's end, under the next section's narrower halo.
      map.addLayer({
        id: "route-ring",
        type: "line",
        source: ROUTE_STRESS_SOURCE,
        layout: { "line-join": "round", "line-cap": "butt" },
        paint: { "line-color": ["get", "ring"], "line-width": closeIn(["coalesce", ["get", "ringWidth"], 0]), "line-opacity": 0 },
      });
      map.addLayer({
        id: "route-halo",
        type: "line",
        source: ROUTE_STRESS_SOURCE,
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": ["get", "halo"], "line-width": closeIn(["coalesce", ["get", "haloWidth"], ROUTE_HALO_WIDTH]), "line-opacity": 0 },
      });
      map.addLayer({
        id: "route-stress",
        type: "line",
        source: ROUTE_STRESS_SOURCE,
        layout: { "line-join": "round", "line-cap": "round" },
        filter: solidRouteFilter() as never,
        paint: { "line-color": ["get", "color"], "line-width": closeIn(["coalesce", ["get", "width"], ROUTE_LINE_WIDTH]) },
      });
      // A Mass Ride's dashed sections (the cue besides colour, OWNER-DECISIONS 327).
      for (const layer of routeDashLayers()) map.addLayer(layer as never);
      // The dotted mark over an unpaved section, in its halo colour (OWNER-DECISIONS 302):
      // brown is not the only thing that says unpaved.
      map.addLayer(routeUnpavedLayer(ROUTE_STRESS_SOURCE) as never);
      // The white dash-dot over a paved Avoid section (397): magenta is not the only thing that says Avoid.
      map.addLayer(routeAvoidLayer(ROUTE_STRESS_SOURCE) as never);
      // A half step's dash in the colour-blind-friendly palette (the owner, 2026-10-31: "keep dashes with the same rules").
      for (const layer of routeHalfLayers(ROUTE_STRESS_SOURCE)) map.addLayer(layer as never);
      map.addLayer({
        id: ROUTE_LINE_LAYER,
        type: "line",
        source: ROUTE_SOURCE,
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": ROUTE_BLUE, "line-width": closeIn(ROUTE_LINE_WIDTH) },
      });
      // The route's legs drawn by hand (manual mode, v0.10.0, lib/planLegs.ts): white gaps over the line, so they
      // read dashed beside the routed legs' solid line. Not while the route is greyed for a new plan.
      map.addSource(ROUTE_DRAWN_SOURCE, { type: "geojson", data: routeDrawnLines(null, 0) as never });
      map.addLayer({
        id: ROUTE_DRAWN_GAPS_LAYER,
        type: "line",
        source: ROUTE_DRAWN_SOURCE,
        layout: { "line-join": "round", "line-cap": "butt" },
        paint: { "line-color": "#ffffff", "line-width": closeIn(ROUTE_LINE_WIDTH + 1), "line-dasharray": [1.2, 1.2] },
      });
      // Mountain-bike trails on the route in their trail's colour, with the map's trail signs (lib/routeTrailLayers.ts).
      addRouteTrails(map as unknown as RouteTrailsMap, callbacks.current.route ?? null, Boolean(callbacks.current.stale));
      // The route's own street and path names, along its line (lib/routeNames.ts; the owner, 2026-10-25).
      addRouteNames(map as unknown as RouteNamesMap, callbacks.current.route, Boolean(callbacks.current.stale), Boolean(callbacks.current.rideLabels));
      // The stops' names beside their pins (lib/stopLabels.ts; Stephen 2026-12-13).
      map.addSource(STOP_LABEL_SOURCE, { type: "geojson", data: stopLabelFeatures(callbacks.current.stopLabels) as never });
      map.addLayer(withDarkPaint(stopLabelLayer(Boolean(callbacks.current.rideLabels))) as never);
      // A dot every mile (kilometre in metric), the number in a larger one every fifth (lib/routeMiles.ts; the owner, 2026-11-06).
      map.addSource(ROUTE_MILES_SOURCE_ID, { type: "geojson", data: routeMileFeatures(callbacks.current.stale ? null : (callbacks.current.route ?? null)) as never });
      for (const layer of routeMileLayers(ROUTE_MILES_SOURCE_ID, Boolean(callbacks.current.rideLabels))) map.addLayer(layer as never);
      // The known hazards the route rides (v0.10.0, lib/routeHazards.ts): dark circles over the route only.
      if (!map.hasImage(ROUTE_HAZARD_ICON)) {
        const { pixelRatio: ratio, ...icon } = routeHazardIcon(iconPixelRatio());
        map.addImage(ROUTE_HAZARD_ICON, icon, { pixelRatio: ratio });
      }
      map.addSource(ROUTE_HAZARD_SOURCE, { type: "geojson", data: routeHazardFeatures(callbacks.current.route ?? null) });
      map.addLayer(routeHazardLayer() as never);
      map.addLayer(routeHazardRepeatLayer() as never);
      // Steep grades on a Mass Ride, Novice, Cargo, Tandem or E-bike ride (v0.12.5, v0.28.0, lib/steepGrades.ts): orange and red squares, the ramp
      // rising or falling as the rider meets it, over the route only.
      for (const { level, direction } of STEEP_ICONS) {
        const name = steepIconName(level, direction);
        if (map.hasImage(name)) continue;
        const { pixelRatio: ratio, ...icon } = steepGradeIcon(level, direction, iconPixelRatio());
        map.addImage(name, icon, { pixelRatio: ratio });
      }
      map.addSource(STEEP_GRADE_SOURCE, { type: "geojson", data: steepGradeFeatures(callbacks.current.stale ? null : (callbacks.current.route ?? null)) as never });
      map.addLayer(steepGradeLayer() as never);
      map.addLayer(steepGradeRepeatLayer() as never);
      // The barriers on a Cargo or Tandem route (lib/barriers.ts; the owner, 2026-11-12: "Make those noticeable on the
      // map"): red octagons where a cargo bike or tandem cannot pass, amber for the rest, over the route only.
      for (const level of BARRIER_LEVELS) {
        const name = barrierIconName(level);
        if (map.hasImage(name)) continue;
        const { pixelRatio: ratio, ...icon } = barrierIcon(level, iconPixelRatio());
        map.addImage(name, icon, { pixelRatio: ratio });
      }
      map.addSource(BARRIER_SOURCE, { type: "geojson", data: barrierFeatures(callbacks.current.stale ? null : (callbacks.current.route ?? null), callbacks.current.barrierAvoided ?? []) as never });
      map.addLayer(barrierLayer() as never);
      // The other routes' names, over the route so a name where they part is not hidden under it.
      map.addLayer({
        id: "route-choice-name",
        type: "symbol",
        source: CHOICE_SOURCE,
        filter: ["==", ["geometry-type"], "Point"],
        layout: {
          "text-field": ["get", "name"],
          "text-font": [LABEL_FONT],
          // The street names' size and halo (the owner, 2026-10-21: "All into stret name style").
          "text-size": 15,
          "text-anchor": "bottom",
          "text-offset": [0, -0.6],
          "text-max-width": 16,
          "text-allow-overlap": true,
        },
        paint: { "text-color": ["get", "color"], "text-halo-color": "#ffffff", "text-halo-width": 3.5 },
      });
      // Closures in force at the ride (v0.7.0, lib/closureMap.ts). A white casing, then red (closed) or amber (bike
      // lane blocked); dashed where it "may still apply". Their markers (buttons) carry the names and open the cards.
      // The lines go under the street names (closuresUnderNames, 2026-10-26), so a name is read over the amber; that is
      // under the route too, whose own line shows where it goes through, with the closure's marker over it.
      map.addSource(CLOSURE_SOURCE, {
        type: "geojson",
        data: closureFeatures(
          mergeClosures(
            callbacks.current.route && !callbacks.current.stale ? closuresOf(callbacks.current.route, callbacks.current.permitsOn) : [],
            areaClosuresRef.current,
            callbacks.current.permitsOn,
          ),
        ),
      });
      map.addLayer({
        id: "closure-casing",
        type: "line",
        source: CLOSURE_SOURCE,
        filter: CLOSURE_SHOWN,
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": "#ffffff", "line-width": closeIn(9) },
      });
      map.addLayer({
        id: "closure-line",
        type: "line",
        source: CLOSURE_SOURCE,
        filter: ["all", CLOSURE_SHOWN, ["==", ["get", "maybe"], 0]],
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": ["match", ["get", "severity"], "amber", LANE_AMBER, CLOSED_RED], "line-width": closeIn(5) },
      });
      map.addLayer({
        id: "closure-line-maybe",
        type: "line",
        source: CLOSURE_SOURCE,
        filter: ["==", ["get", "maybe"], 1],
        layout: { "line-join": "round", "line-cap": "butt" },
        paint: { "line-color": ["match", ["get", "severity"], "amber", LANE_AMBER, CLOSED_RED], "line-width": closeIn(5), "line-dasharray": [2, 1.2] },
      });
      closuresUnder(map, labelHomes.current.size > 0);
      // Under the route (before its casing), so the circle's tint never covers the line.
      accuracyDrawn.current = callbacks.current.accuracy;
      map.addSource(ACCURACY_SOURCE, { type: "geojson", data: accuracyData(accuracyDrawn.current) });
      map.addLayer({
        id: "location-accuracy-fill",
        type: "fill",
        source: ACCURACY_SOURCE,
        paint: { "fill-color": "#1d4ed8", "fill-opacity": 0.12 },
      }, "route-casing");
      map.addLayer({
        id: "location-accuracy-line",
        type: "line",
        source: ACCURACY_SOURCE,
        paint: { "line-color": "#1d4ed8", "line-width": 1.5, "line-opacity": 0.6 },
      }, "route-casing");
      map.addSource(WALK_SOURCE, { type: "geojson", data: walkFeatures(null), attribution: BIKESHARE_CREDIT });
      map.addLayer({
        id: "bikeshare-walk-casing",
        type: "line",
        source: WALK_SOURCE,
        layout: { "line-join": "round", "line-cap": "round", visibility: "none" },
        paint: { "line-color": WALK_CASING, "line-width": WALK_CASING_WIDTH, "line-opacity": 0.95 },
      });
      map.addLayer({
        id: "bikeshare-walk",
        type: "line",
        source: WALK_SOURCE,
        layout: { "line-join": "round", "line-cap": "round", visibility: "none" },
        paint: { "line-color": WALK_COLOUR, "line-width": WALK_LINE_WIDTH, "line-dasharray": WALK_DASH },
      });
      map.addSource(WALK_IN_SOURCE, { type: "geojson", data: routeWalkFeatures(null) });
      map.addLayer({
        id: "walk-in-casing",
        type: "line",
        source: WALK_IN_SOURCE,
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": WALK_CASING, "line-width": WALK_CASING_WIDTH, "line-opacity": 0.95 },
      });
      map.addLayer({
        id: "walk-in",
        type: "line",
        source: WALK_IN_SOURCE,
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": WALK_COLOUR, "line-width": WALK_LINE_WIDTH, "line-dasharray": WALK_DASH },
      });
      syncBikeshare(map, callbacks.current.route);
      // The attribution is the plan's own credits (WMATA's, MDOT MTA's, or both), set by syncTransit.
      map.addSource(TRANSIT_SOURCE, { type: "geojson", data: transitFeatures(null), attribution: "" });
      map.addLayer({
        id: "transit-casing",
        type: "line",
        source: TRANSIT_SOURCE,
        layout: { "line-join": "round", "line-cap": "round", visibility: "none" },
        paint: { "line-color": TRANSIT_CASING, "line-width": TRANSIT_CASING_WIDTH, "line-opacity": 0.95 },
      });
      map.addLayer({
        id: "transit-ride",
        type: "line",
        source: TRANSIT_SOURCE,
        filter: ["==", ["get", "draw"], "ride"],
        layout: { "line-join": "round", "line-cap": "round", visibility: "none" },
        paint: { "line-color": RIDE_COLOUR, "line-width": RIDE_LINE_WIDTH },
      });
      map.addLayer({
        id: "transit-walk",
        type: "line",
        source: TRANSIT_SOURCE,
        filter: ["==", ["get", "draw"], "walk"],
        layout: { "line-join": "round", "line-cap": "round", visibility: "none" },
        paint: { "line-color": WALK_COLOUR, "line-width": WALK_LINE_WIDTH, "line-dasharray": WALK_DASH },
      });
      map.addLayer({
        id: "transit-line",
        type: "line",
        source: TRANSIT_SOURCE,
        filter: ["==", ["get", "draw"], "transit"],
        layout: { "line-join": "round", "line-cap": "butt", visibility: "none" },
        paint: { "line-color": TRANSIT_COLOUR, "line-width": TRANSIT_LINE_WIDTH, "line-dasharray": TRANSIT_DASH },
      });
      syncTransit(map, callbacks.current.route);
      map.addSource(ONBOARD_SOURCE, { type: "geojson", data: onBoardFeatures(null) });
      map.addLayer({
        id: "onboard-casing",
        type: "line",
        source: ONBOARD_SOURCE,
        filter: ["==", ["geometry-type"], "LineString"],
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": onBoardPaint(openedFlavour === "dark").casing, "line-width": ONBOARD_LINE_WIDTH + 4 },
      });
      map.addLayer({
        id: "onboard-line",
        type: "line",
        source: ONBOARD_SOURCE,
        filter: ["==", ["geometry-type"], "LineString"],
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": ["get", "colour"], "line-width": ONBOARD_LINE_WIDTH },
      });
      map.addLayer({
        id: "onboard-stops",
        type: "circle",
        source: ONBOARD_SOURCE,
        filter: ["==", ["geometry-type"], "Point"],
        paint: {
          // Each stop a white dot ringed in the line's colour (dark on the light map, onBoardPaint); the stop to get off
          // larger, filled with it.
          "circle-radius": ["case", ["get", "off"], 8, 4.5],
          "circle-color": ["case", ["get", "off"], ["get", "colour"], "#ffffff"],
          "circle-stroke-color": onBoardPaint(openedFlavour === "dark").stopRing as never,
          "circle-stroke-width": 3,
        },
      });
      // A bus's stop to get off named on the line (a station's name is on the base map already).
      map.addLayer({
        id: "onboard-off-name",
        type: "symbol",
        source: ONBOARD_SOURCE,
        filter: ["all", ["==", ["geometry-type"], "Point"], ["get", "off"], ["get", "bus"]],
        layout: {
          "text-field": ["get", "name"],
          "text-font": [LABEL_FONT],
          "text-size": RIDE_STATION_NAME_SIZE,
          "text-anchor": "top",
          "text-offset": [0, 0.9],
          "text-max-width": 12,
          "text-allow-overlap": true,
        },
        paint: { "text-color": "#111827", "text-halo-color": "#ffffff", "text-halo-width": 3 },
      });
      syncOnBoard(map, callbacks.current.transitPath ?? null);
      map.addSource(EDIT_SOURCE, { type: "geojson", data: editData(null, []) });
      map.addLayer({
        id: "route-edit-preview",
        type: "line",
        source: EDIT_SOURCE,
        filter: ["==", ["geometry-type"], "LineString"],
        layout: { "line-cap": "round" },
        paint: { "line-color": "#1d4ed8", "line-width": 3, "line-opacity": 0.75, "line-dasharray": [2, 1.5] },
      });
      map.addLayer({
        id: "route-edit-handle",
        type: "circle",
        source: EDIT_SOURCE,
        filter: ["==", ["geometry-type"], "Point"],
        paint: {
          "circle-radius": 7,
          "circle-color": "#ffffff",
          "circle-stroke-color": "#1d4ed8",
          "circle-stroke-width": 3,
        },
      });
      // Over the base map and the stress overlay, under the route and the
      // drag's handle and preview (railLayer.ts).
      // Left off, with a console warning, if a fixture no longer fits (railFixtures.ts).
      if (RAIL_STATIONS.length > 0) {
        addRailStations(map, RAIL_STATIONS, callbacks.current.rail, PENN_COLOUR, iconPixelRatio(), (station) =>
          Boolean(callbacks.current.railClosedReason?.(station)),
          (station) => callbacks.current.railBadges?.(station) ?? null,
        );
      }
      // Fetched the first time either rail switch is on (the toggles' effect calls this), and not added to a map since removed.
      stopsSync.current = () => {
        const { metro, marc } = callbacks.current.rail;
        if (!(metro || marc)) return;
        stopsSync.current = null;
        void import("./lib/transitStops.ts").then((m) => {
          if (mapRef.current !== map) return;
          stopsModule.current = m;
          stops = m.attachTransitStops(map, { rail: () => callbacks.current.rail, stations: RAIL_STATIONS });
          stopsSync.current = stops.sync;
          // The road info panel's nearby station includes the stops drawn now (App's stationNearSpot).
          callbacks.current.onTransitStops?.(stops.stations);
        });
      };
      stopsSync.current();
      rail = attachRailInteraction(map, {
        station: (id) => stationById(id) ?? stops?.station(id),
        stations: RAIL_STATIONS,
        pennColour: PENN_COLOUR,
        visibility: () => callbacks.current.rail,
        closedReason: (station) => callbacks.current.railClosedReason?.(station) ?? null,
        statusNow: () => callbacks.current.railStatusNow?.() ?? Promise.resolve(null),
        pointCount: () => callbacks.current.points.length,
        loop: () => callbacks.current.loopVias === true,
        onStationPoint: (role, point, place) => callbacks.current.onStationPoint(role, point, place),
        endFromHere: () => callbacks.current.stationEndFromHere === true,
        onFoot: () => callbacks.current.stationOnFoot === true,
        from: (role) => callbacks.current.stationFrom?.(role) ?? null,
        framePadding: () => callbacks.current.framePadding(),
        reducedMotion,
      });
      // The federal-land shading, for a Mass Ride (lib/federalLand.ts): fetched
      // the first time it is shown, under the stress overlay and the route.
      // The water and restrooms card first, so a tap on a fountain on federal land shows the fountain's.
      water = attachWaterInteraction(map, {
        visible: () => callbacks.current.waterPrefs?.on === true,
        otherPopupOpen: () => anyPopupOpen() || climbClosing,
        point: (id) => waterById.get(id),
        actionFor: (point, name) => callbacks.current.stopActionFor?.(point, name) ?? null,
      });
      waterSync.current = () => syncWater();
      syncWater();
      // The beaches, shaded, and their tide-line paths (lib/beaches.ts): over the stress overlay, under the route.
      beachSync.current = () => {
        const data = callbacks.current.beaches;
        if (data) addBeaches(map as unknown as BeachMap, data, ROUTE_BOTTOM_LAYER);
      };
      beachSync.current();
      climbCard = attachClimbInteraction(map, {
        visible: () => callbacks.current.climbsOn === true,
        climb: (id) => climbById.get(id),
        onRide: (c) => callbacks.current.onRideClimb?.(c),
      });
      climbCardOpener.current = (c) => climbCard?.openCard(c, true);
      climbsSync.current = () => syncClimbs();
      syncClimbs();
      federal = attachFederalInteraction(map, {
        visible: () => callbacks.current.federalVisible,
        otherPopupOpen: () => anyPopupOpen() || water?.open() === true || climbCard?.open() === true || climbClosing,
      });
      federalSync.current = () => syncFederal();
      syncFederal();
      syncRoute(map, callbacks.current, fitted);
      callbacks.current.onReady(map);
      callbacks.current.onStressAvailability("checking");
      void stressCheck.probe();
    });

    map.on("error", (event) => {
      // A stress (or Mass Ride) tile that failed after the endpoint had answered: check the
      // endpoint again rather than trusting one tile's failure either way, and
      // if it answers, ask for the tiles again (stressProbe's reload).
      if (failedStress.add(event as TileErrorEvent)) stressCheck.later(5_000);
      failedBase.add(event as TileErrorEvent);
      // MapLibre says "load" and "idle" only as it draws, and a failure asks for no drawing: with no signal the map
      // waited, no route on it, until the rider moved it, and Mass Ride's capacities waited for a base map asked for
      // again in vain (lib/mapGlue.ts watchForCapacity). A source's failure alone, once loaded: one of drawing itself
      // would come again with each frame.
      if (!loaded.current || (event as TileErrorEvent).sourceId) map.triggerRepaint();
    });

    return () => {
      disposed = true;
      featureHover.hide();
      detachHighlight();
      canvas.removeEventListener("pointerdown", onPointer);
      canvas.removeEventListener("pointermove", onPointer);
      rail?.close();
      federal?.detach();
      federalSync.current = null;
      water?.detach();
      waterSync.current = null;
      beachSync.current = null;
      climbCard?.detach();
      climbsSync.current = null;
      climbCardOpener.current = null;
      stressCheck.cancel();
      failedBase.stop();
      document.removeEventListener("visibilitychange", wakeTiles);
      window.removeEventListener("online", wakeTiles);
      restrictedFeed?.dispose();
      if (hoverFrame) cancelAnimationFrame(hoverFrame);
      gesture.cancel();
      longPress.cancel();
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("mouseup", onMouseUp);
      window.removeEventListener("mouseup", onRightUp);
      window.removeEventListener("touchmove", onTouchMove);
      window.removeEventListener("touchend", onTouchEnd);
      window.removeEventListener("touchcancel", onTouchEnd);
      window.removeEventListener("keydown", onKey);
      canvas.removeEventListener("mouseleave", onCanvasLeave);
      canvas.removeEventListener("contextmenu", onContextMenu);
      canvas.removeEventListener("mousedown", onRightDown);
      closePopup(false);
      loaded.current = false;
      setMapLoaded(false);
      markers.current.forEach((m) => m.remove());
      markers.current = [];
      mapRef.current = null;
      setToolsHost(null);
      setHelpHost(null);
      map.remove();
    };
  }, []);

  // The stops' icons (2026-11-10), so a changed one draws the pins again; and how icons are drawn (Settings).
  const iconStyle = useIconStyle();
  const stopIconsKey = props.points.map((p) => VIA_MARKS.iconOf(p) ?? "").join(",");
  // Markers follow the point list (and go back to it on markerReset).
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    markers.current.forEach((m) => m.remove());
    // An undo (Ctrl+Z) while a via's Remove has the focus rebuilds the
    // markers under it: the focus goes back as Escape would send it, not to
    // the page's body.
    const focusInPopup = popup.current?.getElement().contains(document.activeElement) ?? false;
    closePopup(focusInPopup);
    // Each point's label by its kind (v0.7.0): a stop numbered among the stops, a via point a hollow ring.
    const labels = markerLabels(props.points, VIA_MARKS.isVia, props.loopVias === true);
    markers.current = props.points.map((point, index) => {
      const { text, name, kind } = labels[index];
      // Stops and via points (between the ends) have the point menu; "via" was a stop's older name.
      const via = kind === "via" || kind === "through";
      const element = document.createElement("div");
      const warning = props.pointWarnings?.[index] ?? null;
      element.className = `pin pin-${via ? "via" : kind}${kind === "through" ? " pin-through" : ""}${warning ? " pin-federal" : ""}`;
      // The start and the end show a glyph (a play triangle, a stop square), a stop its number.
      if (kind === "start") element.innerHTML = START_GLYPH;
      else if (kind === "end") element.innerHTML = END_GLYPH;
      else element.textContent = text;
      // A stop's icon (2026-11-10) beside its number; its name says the stop as before.
      const stopIcon = kind === "via" ? VIA_MARKS.iconOf(point) : undefined;
      if (stopIcon) {
        const badge = document.createElement("span");
        badge.className = "pin-icon";
        badge.append(iconArt(stopIcon, iconStyle));
        element.append(badge);
      }
      element.setAttribute("role", "img");
      // The warning ends with its own full stop. A stop's icon (2026-11-10) is said after its name.
      const shown = stopIcon ? `${name}, ${NOTE_ICON_WORDS[stopIcon]}` : name;
      const named = warning ? `${shown}. ${warning}` : shown;
      const said = warning ? named : `${shown}.`;
      // The name and warning only, and the keyboard's way to remove a via: a pin takes no focus, so
      // dragging and clicking are the title's, for a pointer (review a11y-8).
      const locked = props.pointsLocked === true;
      element.setAttribute("aria-label", via && !locked ? t("{said} Remove it from the Points list.", { said }) : said);
      // A locked route's stop opens its card (Go, an opened link; Stephen 2026-12-13), a key as well as a tap (lockedStopPin.ts).
      const card = locked && kind === "via" && callbacks.current.onStopPress ? { name: stopPinName(named), open: () => callbacks.current.onStopPress?.(index, element) } : null;
      if (locked) lockStopPin(element, () => callbacks.current.onLockedPress?.(), card);
      if (!card) element.title = locked
        ? t("{name} - open Edit route to change it", { name: named })
        : via
          ? t("{name} - drag to move; click, right-click or long-press for Remove; double-click to remove", { name: named })
          : t("{name} - drag to move", { name: named });
      const marker = new maplibregl.Marker({ element, draggable: !locked, anchor: "center" })
        .setLngLat(point)
        .addTo(map);
      // The browser's click at the end of a drag of the marker is not a click on it.
      let dragged = false;
      marker.on("dragstart", () => {
        dragged = true;
        closePopup(false);
      });
      marker.on("dragend", () => {
        setTimeout(() => {
          dragged = false;
        }, 0);
        const { lng, lat } = marker.getLngLat();
        callbacks.current.onMovePoint(index, [lng, lat]);
      });
      const offerRemove = () => {
        // A via's click offers Remove beside it: a real button, so a finger
        // can use it as well as a mouse.
        // Where the focus goes back to on Escape: from a second via's click,
        // still wherever it was before the first.
        const returnTo = popup.current ? popupReturn.current : document.activeElement;
        closePopup(false);
        popupReturn.current = returnTo;
        const button = document.createElement("button");
        button.type = "button";
        button.className = "via-remove";
        button.textContent = t("Remove");
        button.setAttribute("aria-label", t("Remove {name}", { name: name.toLowerCase() }));
        button.addEventListener("click", (clicked) => {
          clicked.stopPropagation();
          closePopup(true);
          callbacks.current.onRemovePoint(index);
        });
        const items = [button];
        // --- v0.7.0 "Via points vs stops": the point menu's one switch between a stop and a via point. ---
        const switchLabel = kind === "through" ? kindSwitchLabel("via") : kindSwitchLabel("stop");
        if (switchLabel && callbacks.current.onSwitchKind) {
          const switcher = document.createElement("button");
          switcher.type = "button";
          switcher.className = "via-remove point-kind";
          switcher.textContent = switchLabel;
          switcher.addEventListener("click", (clicked) => {
            clicked.stopPropagation();
            closePopup(true);
            callbacks.current.onSwitchKind?.(index);
          });
          items.push(switcher);
        }
        // A stop's name (2026-10-24): given or changed here; a via point has none.
        if (kind === "via" && callbacks.current.onRenameStop) {
          const renamer = document.createElement("button");
          renamer.type = "button";
          renamer.className = "via-remove point-kind";
          renamer.textContent = STOP_EDIT;
          renamer.addEventListener("click", (clicked) => {
            clicked.stopPropagation();
            closePopup(true);
            callbacks.current.onRenameStop?.(index);
          });
          items.push(renamer);
        }
        // A real menu (a screen reader hears "menu, 2 items"): the arrows move between its items.
        const menu = document.createElement("div");
        menu.className = "point-menu";
        menu.setAttribute("role", "menu");
        menu.setAttribute("aria-label", name);
        for (const item of items) {
          item.setAttribute("role", "menuitem");
          menu.append(item);
        }
        menu.addEventListener("keydown", (key) => {
          const at = items.indexOf(document.activeElement as HTMLButtonElement);
          const to =
            key.key === "ArrowDown" || key.key === "ArrowRight" ? (at + 1) % items.length
            : key.key === "ArrowUp" || key.key === "ArrowLeft" ? (at - 1 + items.length) % items.length
            : key.key === "Home" ? 0
            : key.key === "End" ? items.length - 1
            : null;
          if (to === null) return;
          key.preventDefault();
          items[to].focus();
        });
        // --- end v0.7.0 ---
        // Not closed by MapLibre on a map click: the map's click handler
        // closes it, so that the same click does not also add a point.
        popup.current = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 14, className: "via-popup" })
          .setLngLat(marker.getLngLat())
          .setDOMContent(menu)
          .addTo(map);
        button.focus();
      };
      element.addEventListener("click", (event) => {
        // A click on a marker is not a click on the map: without this it
        // would also add a via point under the marker.
        event.stopPropagation();
        if (!via || dragged || locked) return;
        offerRemove();
      });
      if (via && !locked) {
        // A double-click removes it at once, and is not the map's zoom.
        element.addEventListener("dblclick", (event) => {
          event.stopPropagation();
          event.preventDefault();
          closePopup(true);
          callbacks.current.onRemovePoint(index);
        });
        // A right-click, or a long press (Stephen 2026-10-13), offers Remove as a click does, and is not
        // the road panel's: one more press removes it, so a finger that rested before a drag loses nothing.
        // Android's long press arrives as a contextmenu; iOS sends none, so a held touch that has not moved
        // is timed here (lib/viaHold.ts). Offering Remove twice (both on Android) shows it once.
        element.addEventListener("contextmenu", (event) => {
          event.stopPropagation();
          event.preventDefault();
          if (dragged) return;
          hold.cancel();
          offerRemove();
        });
        const hold = new ViaHold(() => {
          if (!dragged) offerRemove();
        });
        element.addEventListener("touchstart", (event) => hold.start(event.touches), { passive: true });
        element.addEventListener("touchmove", (event) => hold.move(event.touches), { passive: true });
        element.addEventListener("touchend", () => hold.cancel());
        element.addEventListener("touchcancel", () => hold.cancel());
        marker.on("dragstart", () => hold.cancel());
      } else {
        // The start's and the end's right-click is not the map's (nor the browser's menu) either (v0.7.0).
        element.addEventListener("contextmenu", (event) => {
          event.preventDefault();
          event.stopPropagation();
        });
      }
      return marker;
    });
  }, [...markerDeps(props.points, props.markerReset, props.loopVias, props.pointWarnings), stopIconsKey, iconStyle, props.pointsLocked, !!props.onStopPress]);

  // The stops' names (lib/stopLabels.ts), as the points or their names change.
  const stopLabelsKey = (props.stopLabels ?? []).map((l) => `${l.point.join(",")}|${l.name}`).join(";");
  useEffect(() => {
    const source = mapRef.current?.getSource(STOP_LABEL_SOURCE) as { setData?: (data: unknown) => void } | undefined;
    source?.setData?.(stopLabelFeatures(callbacks.current.stopLabels));
  }, [stopLabelsKey]);

  // The ride's stops still ahead (2026-10-24): each stop's numbered pin and its name, anchored at the pin; via points
  // only shape the route, so they are not drawn. Said by name to a screen reader as an image; with onRideStop the pin is
  // a button that opens the stop's card when held (Stephen 2026-12-13: RideStopCard.tsx; rideStopPin.ts), the name beside
  // it still not pressable.
  const rideStopMarkers = useRef<Marker[]>([]);
  // With a leg in focus (lib/legFocus.ts), the next stop's pin (the first) stands out and the later ones fade.
  const stopsFocused = !!props.legFocus;
  const rideStopsKey = `${stopsFocused}:` + (props.rideStops ?? []).map((s) => `${s.point.join(",")}|${s.number}|${s.name ?? ""}`).join(";");
  useEffect(() => {
    const map = mapRef.current;
    rideStopMarkers.current.forEach((m) => m.remove());
    rideStopMarkers.current = [];
    if (!map || !props.rideStops) return;
    const pressable = !!callbacks.current.onRideStop;
    rideStopMarkers.current = props.rideStops.map((stop, i) => {
      const { text, said } = rideStopLabel(stop);
      const element = document.createElement("div");
      element.className = !stopsFocused ? "ride-stop" : i === 0 ? "ride-stop ride-stop-next" : "ride-stop ride-stop-later";
      const pin = pressable ? rideStopPin(text, stopPinName(said), (held) => callbacks.current.onRideStop?.(stop, held), undefined, undefined, () => callbacks.current.onRideStop?.(stop, undefined, true)) : document.createElement("span");
      if (!pressable) {
        pin.className = "pin pin-via";
        pin.textContent = text;
        element.setAttribute("role", "img");
        element.setAttribute("aria-label", `${said}.`);
        pin.setAttribute("aria-hidden", "true");
      }
      element.append(pin);
      // Its name is the stops' label layer's (lib/stopLabels.ts), placed clear of the street names.
      return new maplibregl.Marker({ element, anchor: "center" }).setLngLat(stop.point).addTo(map);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rideStopsKey, !!props.onRideStop]);

  // The route's notes (lib/routeNotes.ts; 2026-11-10): each its chosen icon, on a yellow disc for a caution and a white
  // one ringed blue for a point of interest (the words say which to a screen reader). In
  // Plan each is a button that opens the note to change or remove it; elsewhere an image named by its words.
  const noteMarkers = useRef<Marker[]>([]);
  const onNotePress = useRef(props.onNotePress);
  onNotePress.current = props.onNotePress;
  const pressable = !!props.onNotePress;
  const notesKey = (props.routeNotes ?? []).map((n) => `${n.at.join(",")}|${n.kind}|${n.icon ?? ""}|${n.text}`).join(";");
  useEffect(() => {
    const map = mapRef.current;
    noteMarkers.current.forEach((m) => m.remove());
    noteMarkers.current = [];
    if (!map || !props.routeNotes) return;
    noteMarkers.current = props.routeNotes.map((note, index) => {
      const element = document.createElement(pressable ? "button" : "div");
      element.className = `route-note route-note-${note.kind}`;
      if (pressable) {
        (element as HTMLButtonElement).type = "button";
        element.setAttribute("aria-label", notePinLabel(note));
        element.title = `${NOTE_KIND_WORDS[note.kind]}: ${note.text}`;
        element.addEventListener("click", (event) => {
          event.stopPropagation();
          onNotePress.current?.(index);
        });
      } else {
        element.setAttribute("role", "img");
        element.setAttribute("aria-label", noteRideText(note));
      }
      const sign = document.createElement("span");
      sign.className = "route-note-sign";
      sign.append(iconArt(noteIcon(note), iconStyle));
      sign.setAttribute("aria-hidden", "true");
      element.append(sign);
      return new maplibregl.Marker({ element, anchor: "center" }).setLngLat(note.at).addTo(map);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [notesKey, pressable, iconStyle]);

  // The route line.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded.current) return;
    syncRoute(map, callbacks.current, fitted);
  }, [props.route, props.stale, props.routeColour, props.legFocus?.fromM, props.legFocus?.toM]);

  // Go's other routes to choose from (lib/routeChoice.ts).
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded.current) return;
    (map.getSource(CHOICE_SOURCE) as GeoJSONSource | undefined)?.setData((props.choices ?? NO_CHOICES) as never);
  }, [props.choices]);

  // Plan's legs as planned, while there is no route for the points as they are (v0.10.0).
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded.current) return;
    (map.getSource(PLAN_LEGS_SOURCE) as GeoJSONSource | undefined)?.setData(planLegsData(props) as never);
  }, [props.points, props.planLegs, props.route, props.stale, props.loopVias]);

  // Plan mode's ghost of the route before the last update (v0.7.0).
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded.current) return;
    (map.getSource(GHOST_SOURCE) as GeoJSONSource | undefined)?.setData(ghostData(props.ghost));
  }, [props.ghost]);

  // Ride mode's way back to the planned line, moved with the rider at each fix.
  const wayBackRider = props.wayBackTo ? (props.rider?.point ?? null) : null;
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded.current) return;
    (map.getSource(WAY_BACK_SOURCE) as GeoJSONSource | undefined)?.setData(wayBackData(wayBackRider, props.wayBackTo) as never);
  }, [wayBackRider, props.wayBackTo]);

  // A bikeshare plan's walk legs and the docks it uses (and a transit trip's share bike's docks). The markers are not buttons, since they
  // do nothing when pressed: each is an image with its whole text equivalent as its name, and
  // the route panel lists the same steps.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded.current) return;
    syncBikeshare(map, props.route);
    const drawn = [...dockMarkers(bikeshareOf(props.route)), ...transitDocks(props.route)].map((dock) => {
      const element = document.createElement("div");
      element.className = `dock-marker dock-${dock.role}`;
      element.setAttribute("role", "img");
      element.setAttribute("aria-label", dock.label);
      element.innerHTML = `${dockWheelSvg()}<span class="dock-badge" aria-hidden="true">${dock.badge}</span>`;
      // A click on a marker is not a click on the map: it must not add a via point.
      element.addEventListener("click", (event) => event.stopPropagation());
      return new maplibregl.Marker({ element, anchor: "center" }).setLngLat([dock.lon, dock.lat]).addTo(map);
    });
    return () => drawn.forEach((marker) => marker.remove());
  }, [props.route, mapLoaded]);

  // A transit trip's lines past its first ride, and a text marker on each Metro and bus step, so the
  // dashed line is named in words as well as drawn (not buttons: they do nothing when pressed).
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded.current) return;
    syncTransit(map, props.route);
    const drawn = transitMarkers(transitOf(props.route)).map((stop) => {
      const element = document.createElement("div");
      element.className = "transit-marker";
      element.setAttribute("role", "img");
      element.setAttribute("aria-label", stop.label);
      const badge = document.createElement("span");
      badge.setAttribute("aria-hidden", "true");
      badge.textContent = stop.badge;
      element.appendChild(badge);
      element.addEventListener("click", (event) => event.stopPropagation());
      return new maplibregl.Marker({ element, anchor: "center" }).setLngLat([stop.lon, stop.lat]).addTo(map);
    });
    return () => drawn.forEach((marker) => marker.remove());
  }, [props.route, mapLoaded]);

  // The light times on the route (lib/lightTimes.ts): sunset and the end of civil twilight, or civil dawn
  // and sunrise, each where the rider will be then. A text label, named for a screen reader (the route
  // summary's line says the same); not a button, so not in the Tab order, and it lets the map's clicks
  // through (styles.css). A marker still shown is moved and renamed in place, not drawn again.
  const lightDrawn = useRef(new Map<string, maplibregl.Marker>());
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded.current) return;
    const drawn = lightDrawn.current;
    const wanted = (props.lightMarks ?? []).filter((mark) => mark.where === "during" && mark.point);
    for (const [kind, marker] of drawn) {
      if (!wanted.some((mark) => mark.kind === kind)) {
        marker.remove();
        drawn.delete(kind);
      }
    }
    for (const mark of wanted) {
      let marker = drawn.get(mark.kind);
      if (!marker) {
        const element = document.createElement("div");
        element.className = "light-marker";
        element.dataset.kind = mark.kind;
        element.setAttribute("role", "img");
        const text = document.createElement("span");
        text.setAttribute("aria-hidden", "true");
        element.appendChild(text);
        marker = new maplibregl.Marker({ element, anchor: "bottom", offset: [0, -6] }).setLngLat(mark.point as LonLat).addTo(map);
        drawn.set(mark.kind, marker);
      }
      marker.setLngLat(mark.point as LonLat);
      const element = marker.getElement();
      element.setAttribute("aria-label", lightMarkerLabel(mark));
      (element.firstChild as HTMLElement).textContent = lightMarkerText(mark);
    }
    // Not drawn where it would sit under the map's controls (the scale bar at the bottom right); it stays named.
    const clear = () => {
      const controls = Array.from(map.getContainer().querySelectorAll(".maplibregl-ctrl"), (c) => c.getBoundingClientRect());
      for (const marker of drawn.values()) {
        const element = marker.getElement();
        element.classList.toggle("under-controls", underControls((element.firstChild as HTMLElement).getBoundingClientRect(), controls));
      }
    };
    clear();
    map.on("move", clear);
    return () => {
      map.off("move", clear);
    };
  }, [props.lightMarks, mapLoaded]);
  useEffect(() => {
    const drawn = lightDrawn.current;
    return () => {
      drawn.forEach((marker) => marker.remove());
      drawn.clear();
    };
  }, []);

  // An infrequent departure's label at the boarding stop (lib/departure.ts): "MARC 7:42 am · 6 min
  // spare", and, when cutting it close, the countdown to it. Hidden from screen readers (the panel
  // says the same, and its milestones are announced there), so it is never a live region; it changes
  // by text only, no animation. It sits above the stop, or below when the start or end marker is near.
  useEffect(() => {
    const map = mapRef.current;
    const departure = transitOf(props.route)?.departure;
    if (!map || !loaded.current || !departure?.point) return;
    const element = document.createElement("div");
    element.className = "departure-label";
    element.setAttribute("aria-hidden", "true");
    const text = document.createElement("span");
    element.appendChild(text);
    const leaving = departure;
    const board = departure.point;
    let marker: maplibregl.Marker | null = null;
    let side: "above" | "below" | null = null;
    const place = () => {
      const points = callbacks.current.points;
      const ends = points.length > 0 ? [points[0], points[points.length - 1]] : [];
      const want = labelSide(
        map.project(board),
        ends.map((end) => map.project(end)),
      );
      if (want === side && marker) return;
      side = want;
      element.dataset.side = side;
      marker?.remove();
      // A new marker sets its own anchor class on the element; the old one's goes.
      element.className = "departure-label";
      marker = new maplibregl.Marker({ element, anchor: side === "above" ? "bottom" : "top", offset: [0, side === "above" ? -14 : 14] })
        .setLngLat(board)
        .addTo(map);
      tick();
    };
    function tick() {
      const now = Date.now();
      const riding = Boolean(callbacks.current.rideLabels);
      const label = mapLabel(leaving, now, riding);
      if (text.textContent !== label) text.textContent = label;
      const state = countdown(leaving, now, riding);
      element.classList.toggle("close", state.close && !state.missed);
      element.classList.toggle("missed", state.missed);
    }
    place();
    const timer = window.setInterval(tick, 1000);
    map.on("zoomend", place);
    return () => {
      window.clearInterval(timer);
      map.off("zoomend", place);
      marker?.remove();
    };
  }, [props.route, mapLoaded]);

  // After the map is made (its effect is above), so the hook finds it.
  // The tunnel check reads the rider's last fix and the route ahead (lib/tunnelDark.ts).
  const riderSpot = () => ({ at: callbacks.current.rider?.point ?? null, line: (callbacks.current.route?.geometry.coordinates as LonLat[] | undefined) ?? null });
  // A new point is a new fix: the tunnel check runs on those only (lib/tunnelDark.ts tunnelCheckWait).
  useMapFlavour(mapRef, loaded, props.rideLabels === true, openedFlavour, riderSpot, props.rider?.point ?? null, (dark) => {
    if (!mapRef.current) return;
    setRailFlavour(mapRef.current, RAIL_STATIONS, PENN_COLOUR, iconPixelRatio(), dark);
    stopsModule.current?.setStopsFlavour(mapRef.current, iconPixelRatio(), dark);
    // The group ride's two-minute rings (lib/rideDotsLayer.ts), drawn at the same pixel ratio as RideGroup adds them.
    setRideDotsFlavour(mapRef.current, iconPixelRatio(), dark);
    // The train or bus path's casing and its stops' rings (lib/transit.ts onBoardPaint).
    const onBoard = onBoardPaint(dark);
    if (mapRef.current.getLayer("onboard-casing")) mapRef.current.setPaintProperty("onboard-casing", "line-color", onBoard.casing);
    if (mapRef.current.getLayer("onboard-stops")) mapRef.current.setPaintProperty("onboard-stops", "circle-stroke-color", onBoard.stopRing as never);
  });

  // The accessibility switch (or the system's request for more contrast):
  // the overlay's layers and the route's sections are painted again in place.
  // The legend and the stress bar are React and follow by useStressStyle.
  useEffect(
    () =>
      subscribePalette(() => {
        const map = mapRef.current;
        if (!map || !loaded.current) return;
        setStressPalette(map, callbacks.current.when);
        waterSync.current?.();
        repaintLightGround(map);
        applyMileSizes(map, Boolean(callbacks.current.rideLabels));
        syncArrows(map, callbacks.current);
        setRouteSections(map, callbacks.current.route, callbacks.current.stale, callbacks.current.routeColour ?? undefined, callbacks.current.legFocus ?? null);
      }),
    [],
  );

  // Units switched during a ride (lib/units.ts, switchUnitsInRide): the mile markers go to kilometres, or back, at once.
  useEffect(
    () =>
      subscribeUnits(() => {
        const map = mapRef.current;
        if (!map) return;
        if (loaded.current) {
          applyMileUnits(map, callbacks.current.stale ? null : (callbacks.current.route ?? null));
          syncArrows(map, callbacks.current);
        }
        map.getContainer().querySelectorAll<HTMLElement>(".maplibregl-ctrl-scale[data-unit]").forEach(markSecondScale);
      }),
    [],
  );

  // Mass Ride: the map is coloured by capacity, and the stress colours and rails give way (OWNER-DECISIONS 325).
  useEffect(() => {
    setMassMode(
      loaded.current ? mapRef.current : null,
      props.massCapacity === true,
      callbacks.current.when,
      callbacks.current.stressVisible,
      props.massArea === true,
    );
  }, [props.massCapacity, props.massArea]);

  // The rider-marked hazards' side rails (massStyle.js hazardLayers): a Mass Ride's only (325).
  useEffect(() => {
    setHazardData(mapRef.current, props.massHazards ?? null);
  }, [props.massHazards]);

  // The "Show bike lanes on high-stress roads" switch (OWNER-DECISIONS 275):
  // the rails' filters are set again in place, from the same tiles.
  useEffect(
    () =>
      subscribeHighStressLanes(() => {
        onLaneSwitch(mapRef.current, loaded.current, callbacks.current.when);
        // The route's lane marks follow the switch too (routeLaneMarks).
        if (mapRef.current && loaded.current) setRouteSections(mapRef.current, callbacks.current.route, callbacks.current.stale, callbacks.current.routeColour ?? undefined, callbacks.current.legFocus ?? null);
      }),
    [],
  );

  // The Mountain Bike ride type's level (slice 6): the trails up to it draw as routable, the harder ones
  // keep the not-for-routes look; the filters are set again in place, as for the lanes switch.
  useEffect(
    () =>
      subscribeRoutableMtb(() => {
        const map = mapRef.current;
        onLaneSwitch(map, loaded.current, callbacks.current.when);
        // Its shared ATV trails show with the trail layer off too (lib/mapGlue.ts overlayLayerShown).
        if (map && loaded.current) setStressVisibility(map, callbacks.current.stressVisible);
        // A trail difficulty faded from Layers fades in the routable layers too, for the trails they now draw.
        setStressFade(mapRef.current, loaded.current, routeOverlayFade(callbacks.current.route));
      }),
    [],
  );

  // A level, facility or trail difficulty faded or shown again from a map key (stressStyle.js, mapLevelFilter): the
  // overlay's opacities are set again in place (lib/mapGlue.ts setStressFade), with the fade under the route showing
  // and the ride's busy fade kept. The route's own line is never faded.
  useEffect(() => subscribeMapLevelFilter(() => setStressFade(mapRef.current, loaded.current, routeOverlayFade(callbacks.current.route))), []);

  // The "Mountain-bike trails" layer (OWNER-DECISIONS 454): shown or hidden in place, from the same tiles.
  useEffect(
    () =>
      subscribeMtbTrails(() => {
        const map = mapRef.current;
        if (map && loaded.current) setStressVisibility(map, callbacks.current.stressVisible);
        // Which trails the layer draws depends on the switch in Mountain Bike (stressStyle.js stressFilters, `mtbLayer`).
        onLaneSwitch(map, loaded.current, callbacks.current.when);
      }),
    [],
  );

  // The trail areas' badges zoomed out (stressStyle.js MTB_AREA, lib/mtbAreas.ts): worked out again as the map comes to
  // rest, and when the units change (their length says miles or kilometres).
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    // Loaded after the first screen (lib/sizeBudgetPlugin.mjs): until then no badge shows, and with no signal none does.
    let stop = () => {};
    let gone = false;
    void import("./lib/mtbAreas.ts")
      .then(({ syncMtbAreas }) => {
        if (gone) return;
        const areas = syncMtbAreas(map as unknown as MtbAreaMap);
        const offUnits = subscribeUnits(areas.mark);
        areas.mark();
        stop = () => {
          offUnits();
          areas.stop();
        };
      })
      .catch(() => {});
    return () => {
      gone = true;
      stop();
    };
  }, []);

  // The base map's trail names in their blaze (lib/blazeNames.ts), loaded after the first screen as the badges.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    let stop = () => {};
    let gone = false;
    void import("./lib/blazeNames.ts")
      .then(({ syncBlazeNames }) => {
        if (!gone) stop = syncBlazeNames(map as unknown as BlazeNamesMap);
      })
      .catch(() => {});
    return () => {
      gone = true;
      stop();
    };
  }, []);

  // The "Topo lines" layer (OWNER-DECISIONS 454; lib/topoLines.ts): added the first time it is shown,
  // then shown or hidden in place. Its own listener on "load" runs after the one above that sets `loaded`.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const sync = () => {
      if (loaded.current) syncTopoLines(map as unknown as TopoMap, topoLinesOn());
    };
    map.on("load", sync);
    sync();
    const stop = subscribeTopoLines(sync);
    return () => {
      stop();
      map.off("load", sync);
    };
  }, []);

  // The route's stressful junctions: orange and red warning markers on the line,
  // a click on one showing why (OWNER-DECISIONS 172). They go while the route
  // is being planned again, as the line's own colours dim.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    junctionCard.current?.remove();
    junctionCard.current = null;
    junctionMarkers.current.forEach(({ marker }) => marker.remove());
    junctionMarkers.current = [];
    junctionList.current = [];
    if (!props.route || props.stale) return;
    junctionList.current = junctionsOnMap(junctionItems(props.route));
    const draw = () => {
      // A marker with the focus (a zoom by keyboard from it) hands it to its junction's new marker.
      const focused = junctionMarkers.current.find(({ marker }) => marker.getElement() === document.activeElement);
      const wanted = focused ? focused.group.members[0].index : null;
      junctionMarkers.current.forEach(({ marker }) => marker.remove());
      // One marker for each junction, none when zoomed out (lib/intersectionMarkers.ts MARKERS_FROM_ZOOM).
      junctionMarkers.current = groupJunctions(junctionList.current, map.getZoom()).map((group) => {
        const [item] = group.members;
        const element = document.createElement("button");
        element.type = "button";
        element.className = `junction-marker junction-${group.severity}`;
        element.dataset.junctionIndex = String(item.index);
        element.innerHTML = junctionIconSvg(item, ICON_PX);
        // The name alone: a title as well was read a second time, as the
        // description (a11y review, int-2).
        element.setAttribute("aria-label", item.label);
        const marker = new maplibregl.Marker({ element, anchor: "center" }).setLngLat([item.lon, item.lat]).addTo(map);
        element.addEventListener("click", (event) => {
          // A click on a marker is not a click on the map: it must not add a via point.
          event.stopPropagation();
          openCard(item, "marker");
        });
        element.addEventListener("dblclick", (event) => event.stopPropagation());
        return { group, marker };
      });
      // Zoomed out past the markers, the focus goes to the junction's list row, not the page's body.
      if (wanted !== null) (markerFor(wanted) ?? rowFor(wanted))?.focus();
    };
    draw();
    map.on("zoomend", draw);
    return () => {
      map.off("zoomend", draw);
    };
  }, [props.route, props.stale]);

  // The Avoid-rated junctions the route passes (OWNER-DECISIONS 307-310): the skull and
  // crossbones on a ringed disc, drawn above the warning markers and larger than them. An
  // image whose name is the rating, the reason and the plea (309; the owner, 2026-10-10:
  // "this is a really bad idea, please reconsider"), never the glyph's; the list and the
  // description say the same in text. A button, as the junction markers are, so Tab reaches
  // it: a click, a tap, Enter or Space opens the road panel on the junction, which leads
  // with its warning ("Yes, also when clicking on the intersection"), and the focus comes
  // back to it when the panel closes. The I key or "Road info at map center" does the same.
  const avoidMarkers = useRef<Marker[]>([]);
  useEffect(() => {
    const map = mapRef.current;
    avoidMarkers.current.forEach((marker) => marker.remove());
    avoidMarkers.current = [];
    if (!map || !props.route || props.stale) return;
    avoidMarkers.current = avoidItems(props.route).map((item) => {
      const element = document.createElement("button");
      element.type = "button";
      element.className = "avoid-marker";
      // The name alone, as the junction markers (a title as well is read twice).
      element.setAttribute("aria-label", avoidMarkerName(item));
      element.setAttribute("aria-haspopup", "dialog");
      element.innerHTML = avoidMarkerSvg();
      element.addEventListener("click", (event) => {
        // A click on a marker is not a click on the map: it must not add a via point.
        event.stopPropagation();
        callbacks.current.onRoadInfo?.({ point: [item.lon, item.lat], origin: "spot" });
      });
      element.addEventListener("dblclick", (event) => event.stopPropagation());
      return new maplibregl.Marker({ element, anchor: "center" }).setLngLat([item.lon, item.lat]).addTo(map);
    });
  }, [props.route, props.stale]);

  // The barriers on a Cargo or Tandem route as buttons (lib/barriers.ts; the owner, 2026-11-13: "Put the bollard on the
  // map, and offer them a go around."). The layer draws each mark and its name; over each sits a clear button that Tab
  // reaches and a screen reader names, which opens its card: what it is, what is known of it, and "Go around" or Undo.
  const barrierButtons = useRef<Marker[]>([]);
  const barrierPopup = useRef<Popup | null>(null);
  // The barrier whose card is open, kept open across a new route while that barrier is still marked (Go's quick route
  // swapped for the full plan must not close it); and the barrier whose Go around or Undo was pressed, whose new
  // button takes the focus once the marks are drawn again.
  const barrierOpen = useRef<BarrierItem | null>(null);
  const barrierFocus = useRef<BarrierItem | null>(null);
  useEffect(() => {
    const map = mapRef.current;
    const wasOpen = barrierPopup.current ? barrierOpen.current : null;
    barrierPopup.current?.remove();
    barrierPopup.current = null;
    barrierButtons.current.forEach((marker) => marker.remove());
    barrierButtons.current = [];
    if (!map) return;
    const route = props.stale ? null : (props.route ?? null);
    const avoided = props.barrierAvoided ?? [];
    (map.getSource(BARRIER_SOURCE) as GeoJSONSource | undefined)?.setData(barrierFeatures(route, avoided) as never);
    const open = (mark: BarrierMark, element: HTMLButtonElement) => {
      barrierPopup.current?.remove();
      // No button where nothing would take it (a ride: its route is planned from the dials it started with).
      const card = barrierCard(mark.item, mark.avoided, mark.onRoute);
      const shown = callbacks.current.onBarrierAvoid ? card : { ...card, action: null };
      const popup = showBarrierCard(map, [mark.item.lon, mark.item.lat], shown, (avoid) => {
        barrierFocus.current = mark.item;
        popup.remove();
        callbacks.current.onBarrierAvoid?.(mark.item, avoid);
      });
      barrierPopup.current = popup;
      barrierOpen.current = mark.item;
      const cardElement = popup.getElement();
      popup.on("close", () => {
        if (barrierPopup.current === popup) barrierPopup.current = null;
        const active = document.activeElement;
        if (element.isConnected && (!active || active === document.body || cardElement.contains(active))) element.focus();
      });
    };
    for (const mark of barrierMarks(route, avoided)) {
      const element = document.createElement("button");
      element.type = "button";
      element.className = "barrier-button";
      element.setAttribute("aria-label", barrierMarkName(mark.item));
      element.setAttribute("aria-haspopup", "dialog");
      element.addEventListener("dblclick", (event) => event.stopPropagation());
      element.addEventListener("click", (event) => {
        // A press on a mark is not a press on the map: it must not add a point.
        event.stopPropagation();
        open(mark, element);
      });
      barrierButtons.current.push(new maplibregl.Marker({ element, anchor: "center" }).setLngLat([mark.item.lon, mark.item.lat]).addTo(map));
      if (wasOpen && sameBarrier(wasOpen, mark.item)) open(mark, element);
      else if (barrierFocus.current && sameBarrier(barrierFocus.current, mark.item)) {
        barrierFocus.current = null;
        element.focus();
      }
    }
  }, [props.route, props.stale, props.barrierAvoided]);

  // Closures on the map (v0.7.0, lib/closureMap.ts): in Go and Plan, every ride type, no layer switch. Each closure a
  // button marker (a barrier for a closed stretch, amber for a blocked bike lane, a small mark on the line for one the
  // rider routes through), each NPS alert a park marker; Tab reaches them, and their names say what each is. A press,
  // Enter or Space opens the card, which takes the focus and gives it back on close; Escape closes it.
  const closureMarkers = useRef<Marker[]>([]);
  const closurePopup = useRef<Popup | null>(null);
  // The view's closures (v0.12.0): asked after the map settles and every few minutes while the page is in front, so a
  // closure past its end date leaves the map; nothing is asked zoomed out below zoom 12 (AREA_MIN_ZOOM).
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    let controller: AbortController | null = null;
    let settle = 0;
    type Box = { west: number; south: number; east: number; north: number };
    let asked: Box | null = null;
    // The box on its way, or the one that failed, not asked again before `retryAt`: a slow or failing link is not
    // asked at each fix.
    let pending: Box | null = null;
    let retryAt = 0;
    // The last answer, wider than the view in a ride, and the box around the view that its drawn part was cut to.
    let held: ClosureItem[] = [];
    let drawnFor: Box | null = null;
    let rideKm = RIDE_BOX_KM;
    let shown = "";
    const viewNow = (): Box => {
      const b = map.getBounds();
      return { west: b.getWest(), south: b.getSouth(), east: b.getEast(), north: b.getNorth() };
    };
    const drawNear = () => {
      drawnFor = areaClosuresAsk(viewNow(), map.getZoom())?.box ?? drawnFor;
      const items = drawnFor ? closuresNear(held, drawnFor) : held;
      // The same closures as drawn: the markers, and any open card, are left as they are.
      const key = closuresKey(items);
      if (key === shown) return;
      shown = key;
      setAreaClosures(items);
    };
    const refresh = async (force: boolean) => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      const view = viewNow();
      const km = callbacks.current.rideLabels ? rideKm : 0;
      const ask = areaClosuresAsk(view, map.getZoom(), props.permitsOn, km);
      // A small move (the ride's follow camera, a nudge) stays inside what was asked: nothing more is asked, and an
      // open card stays open.
      if (!force && ask && viewInside(view, asked)) {
        if (!viewInside(view, drawnFor)) drawNear();
        return;
      }
      if (!force && ask && viewInside(view, pending) && Date.now() < retryAt) return;
      controller?.abort();
      pending = null;
      if (!ask) {
        asked = null;
        if (shown !== "") {
          shown = "";
          setAreaClosures([]);
        }
        return;
      }
      const mine = new AbortController();
      controller = mine;
      pending = ask.box;
      retryAt = Date.now() + CLOSURES_LOST_MS;
      const items = await loadAreaClosures(ask.path, mine.signal);
      if (mine.signal.aborted) return;
      if (!items) {
        // Offline or refused: the last closures stay drawn until the next ask.
        retryAt = Date.now() + CLOSURES_RETRY_MS;
        return;
      }
      if (km && items.length >= AREA_MOST) {
        // Cut short, so some near the rider may be missing: a smaller box, down to the usual one, for the rest of the ride.
        // These are drawn meanwhile.
        rideKm = km > 3 ? km / 2 : 0;
        held = items;
        drawNear();
        return refresh(true);
      }
      pending = null;
      asked = ask.box;
      held = items;
      drawNear();
    };
    const onMove = () => {
      window.clearTimeout(settle);
      settle = window.setTimeout(() => void refresh(false), 400);
    };
    const onVisible = () => {
      if (document.visibilityState !== "hidden") void refresh(true);
    };
    map.on("moveend", onMove);
    document.addEventListener("visibilitychange", onVisible);
    // On the page's shared 5-minute boundaries (AREA_POLL_MS), with the weather and rail checks, so the radio wakes once
    // (the owner, 2026-11-01: battery audit); none while hidden, and onVisible asks again on return.
    const offPoll = onSharedTick(() => void refresh(true));
    void refresh(true);
    return () => {
      controller?.abort();
      window.clearTimeout(settle);
      offPoll();
      map.off("moveend", onMove);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [props.permitsOn]);
  // The rated junctions on the plain map (lib/ratedMap.ts): small colour dots at the two closest zooms only (the owner,
  // 2026-11-20; signals whatever their level from the first, 2026-12-11), asked after the map settles there; each a button that opens a card of its movements. A planned
  // route's own junction markers stand for the dots at their spots.
  const [ratedMap, setRatedMap] = useState<RatedMapJunction[]>([]);
  const ratedMarkers = useRef<Marker[]>([]);
  const ratedPopup = useRef<Popup | null>(null);
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    let controller: AbortController | null = null;
    let settle = 0;
    let asked: { west: number; south: number; east: number; north: number } | null = null;
    let askedEvery = false;
    const refresh = async () => {
      const b = map.getBounds();
      const view = { west: b.getWest(), south: b.getSouth(), east: b.getEast(), north: b.getNorth() };
      const ask = ratedMapAsk(view, map.getZoom());
      // Zoomed in to the closest or back out of it: asked again, with or without the quiet junctions.
      if (ask && ask.every === askedEvery && viewInside(view, asked)) return;
      controller?.abort();
      if (!ask) {
        if (asked) setRatedMap([]);
        asked = null;
        return;
      }
      const mine = new AbortController();
      controller = mine;
      const found = await loadRatedMap(ask.path, mine.signal);
      if (!found || mine.signal.aborted) return;
      // A box cut short kept the dots nearest its middle, the view's: the next move asks again rather than trust the
      // padding (the owner, 2026-12-11: "The dots appear sporadically").
      asked = found.cut ? view : ask.box;
      askedEvery = ask.every;
      setRatedMap(found.junctions);
    };
    const onMove = () => {
      window.clearTimeout(settle);
      settle = window.setTimeout(() => void refresh(), 400);
    };
    map.on("moveend", onMove);
    void refresh();
    return () => {
      controller?.abort();
      window.clearTimeout(settle);
      map.off("moveend", onMove);
    };
  }, []);
  useEffect(() => {
    const map = mapRef.current;
    ratedPopup.current?.remove();
    ratedPopup.current = null;
    ratedMarkers.current.forEach((marker) => marker.remove());
    ratedMarkers.current = [];
    if (!map) return;
    const planned = props.route && !props.stale ? props.route : null;
    const spot = (item: { lon: number; lat: number }): LonLat => [item.lon, item.lat];
    const marked = planned ? junctionItems(planned) : [];
    // The drawn markers stand for the dots at their spots; a marked junction past the map's most keeps its plain dot.
    const onRoute = junctionsOnMap(marked).map(spot);
    // A Mass Ride's markers are the busy roads' own tiers, not the rated movements: its dots stay as on the plain map.
    const line = planned && planned.preset !== "mass-ride" ? (planned.geometry?.coordinates ?? []) : [];
    for (const junction of ratedMapShown(ratedMap, onRoute, line, marked.map(spot))) {
      const element = ratedMapDot(junction);
      element.addEventListener("click", (event) => {
        // A click on a dot is not a click on the map: it must not add a point.
        event.stopPropagation();
        ratedPopup.current?.remove();
        // The focus is taken below, once the card has its name (as showJunctionCard does).
        const body = ratedMapCardBody(junction);
        // The drawing and what the rating rests on, asked as the card opens (lib/junctionFacts.ts). The route's own
        // way in is picked and the movement it makes from there drawn bold, read from the line's way in and out.
        const factsAsk = new AbortController();
        const routeArms = junction.routeMove ? routeArmsAt(line as LonLat[], [junction.lon, junction.lat]) : null;
        // Loaded on demand: the drawing and its strings stay out of the first load (size budget).
        void import("./lib/junctionFacts.ts").then((m) => m.attachJunctionFacts(body, junction, junction.moves, junction.routeMove === "left" ? "left" : null, factsAsk.signal, undefined, routeArms));
        const popup = new maplibregl.Popup({ closeButton: true, closeOnClick: true, focusAfterOpen: false, offset: 10, className: "junction-popup junction-popup-plain" })
          .setLngLat([junction.lon, junction.lat])
          .setDOMContent(body)
          .addTo(map);
        ratedPopup.current = popup;
        asScreenCard(popup, map);
        const card = popup.getElement();
        card.setAttribute("role", "dialog");
        card.setAttribute("aria-label", ratedMapName(junction));
        const close = card.querySelector<HTMLButtonElement>(".maplibregl-popup-close-button");
        close?.setAttribute("aria-label", CARD_CLOSE_LABEL);
        close?.focus();
        // Escape closes it, as it does the closure card (showClosureCard).
        card.addEventListener("keydown", (key) => {
          if (key.key === "Escape") {
            key.stopPropagation();
            popup.remove();
          }
        });
        popup.on("close", () => {
          factsAsk.abort();
          if (ratedPopup.current === popup) ratedPopup.current = null;
          const active = document.activeElement;
          if (element.isConnected && (!active || active === document.body || card.contains(active))) element.focus();
        });
      });
      ratedMarkers.current.push(new maplibregl.Marker({ element, anchor: "center" }).setLngLat([junction.lon, junction.lat]).addTo(map));
    }
  }, [ratedMap, props.route, props.stale]);
  useEffect(() => {
    const map = mapRef.current;
    closurePopup.current?.remove();
    closurePopup.current = null;
    closureMarkers.current.forEach((marker) => marker.remove());
    closureMarkers.current = [];
    if (!map) return;
    const items = mergeClosures(props.route && !props.stale ? closuresOf(props.route, props.permitsOn) : [], areaClosures, props.permitsOn);
    const source = map.getSource(CLOSURE_SOURCE) as GeoJSONSource | undefined;
    source?.setData(closureFeatures(items));
    // `group`: the closures the card is for, in its order (a list card's entries); [] for a park's notices.
    const open = (opener: HTMLButtonElement, at: LonLat, card: ClosureCard | ClosureListCard, group: readonly ClosureItem[]) => {
      closurePopup.current?.remove();
      const popup = showClosureCard(map, at, card, (bypass, index) => {
        popup.remove();
        const item = group[index];
        if (item) callbacks.current.onClosureBypass?.(item, bypass);
      });
      closurePopup.current = popup;
      // Held now: MapLibre drops the card's element before it says "close", so getElement() is undefined there,
      // and a throw from this handler in the effect's clean-up above blanked the whole page.
      const element = popup.getElement();
      popup.on("close", () => {
        if (closurePopup.current === popup) closurePopup.current = null;
        const active = document.activeElement;
        // The sign may have joined another, or parted, while the card was open.
        const back = opener.isConnected ? opener : signFor(group.map((i) => i.id));
        if (!active || active === document.body || element.contains(active)) back.focus();
      });
    };
    // `count`: markers on one spot are one (P11), with their count shown on it.
    const button = (className: string, name: string, svg: string, count = 1) => {
      const element = document.createElement("button");
      element.type = "button";
      element.className = className;
      element.setAttribute("aria-label", name);
      element.setAttribute("aria-haspopup", "dialog");
      element.innerHTML = svg;
      if (count > 1) {
        const badge = document.createElement("span");
        badge.className = "closure-count";
        badge.setAttribute("aria-hidden", "true");
        badge.textContent = String(count);
        element.append(badge);
      }
      element.addEventListener("dblclick", (event) => event.stopPropagation());
      return element;
    };
    // Signs that would overlap are one with their count (lib/closureMap.ts closureGroups), grouped again as the zoom
    // changes. A group that stays the same keeps its marker, so nothing blinks, and an open card stays open.
    const signs = new Map<string, Marker>();
    const signOf = (id: string) => [...signs].find(([key]) => key.split("\n").includes(id))?.[1].getElement();
    // The sign to focus for these closures; the map where all are zoomed out of sight (winter closures).
    const signFor = (ids: string[]) => ids.map(signOf).find((sign) => sign) ?? map.getCanvas();
    const shownItems = markerItems(items);
    let drawnAt = NaN;
    const drawSigns = () => {
      drawnAt = map.getZoom();
      const strong = accessibilityOn();
      map.getContainer().classList.toggle("strong-marks", strong);
      const groups = new Map(
        closureGroups(shownItems.filter((item) => drawnAtZoom(item, drawnAt)), drawnAt, strong ? CLOSURE_JOIN_STRONG_PX : CLOSURE_JOIN_PX).map((group) => [group.map((i) => i.id).join("\n"), group]),
      );
      let focused: string[] | null = null;
      for (const [key, marker] of signs) {
        if (groups.has(key)) continue;
        if (marker.getElement() === document.activeElement) focused = key.split("\n");
        marker.remove();
        signs.delete(key);
      }
      for (const [key, group] of groups) {
        if (signs.has(key)) continue;
        // The worst is first, and its sign is the group's: red over amber, in force over a potential one or one routed through.
        const item = group[0];
        const possible = item.effect === "possible";
        const element = button(
          `closure-marker closure-${item.bypassed ? "bypassed" : item.severity}${possible ? " closure-possible" : item.winter ? " closure-winter" : ""}`,
          closuresMarkerName(group),
          item.bypassed ? bypassedMarkSvg() : possible ? possibleBarrierSvg(item.severity) : item.winter ? winterClosedSvg() : barrierSvg(item.severity),
          group.length,
        );
        element.addEventListener("click", (event) => {
          // A click on a marker is not a click on the map: it must not add a point.
          event.stopPropagation();
          open(element, item.point, group.length > 1 ? closureListCard(group) : closureCard(item), group);
        });
        signs.set(key, new maplibregl.Marker({ element, anchor: "center" }).setLngLat(item.point).addTo(map));
      }
      // A keyboard rider on a sign that joined or parted goes on from the one that has its closure now.
      if (focused) signFor(focused).focus();
    };
    const onZoom = () => {
      const zoom = map.getZoom();
      if (!(Math.abs(zoom - drawnAt) < CLOSURE_REGROUP_ZOOM) || zoom >= WINTER_MIN_ZOOM !== drawnAt >= WINTER_MIN_ZOOM) drawSigns();
    };
    drawSigns();
    map.on("zoom", onZoom);
    const offPalette = subscribePalette(drawSigns);
    const parks = props.route && !props.stale ? parkNoticesOf(props.route) : [];
    for (const group of atSameSpot(parks, (notice) => notice.point ?? [0, 0])) {
      const point = group[0].point;
      if (!point) continue;
      const element = button("closure-marker closure-park", noticesMarkerName(group), parkNoticeSvg(), group.length);
      element.addEventListener("click", (event) => {
        event.stopPropagation();
        open(element, point, group.length > 1 ? noticeListCard(group) : noticeCard(group[0]), []);
      });
      closureMarkers.current.push(new maplibregl.Marker({ element, anchor: "center" }).setLngLat(point).addTo(map));
    }
    return () => {
      map.off("zoom", onZoom);
      offPalette();
      signs.forEach((marker) => marker.remove());
    };
  }, [props.route, props.stale, props.permitsOn, areaClosures]);

  // The train or bus's path (lib/onBoard.ts onBoardPath), redrawn as the stops go by.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded.current) return;
    syncOnBoard(map, props.transitPath ?? null);
  }, [props.transitPath]);

  // Where the next train or bus is (v0.9.0): a mark named in words ("Next bus: Bus 52 is 0.8 mi away (1.3 km), 3
  // stops back (Data: WMATA, live)"), not a button (it does nothing when pressed); moved in place at each answer.
  const vehicleMarker = useRef<Marker | null>(null);
  useEffect(() => {
    const map = mapRef.current;
    const mark = props.nextVehicle ?? null;
    if (!map || !mark) {
      vehicleMarker.current?.remove();
      vehicleMarker.current = null;
      return;
    }
    if (!vehicleMarker.current) {
      const element = document.createElement("div");
      element.setAttribute("role", "img");
      const badge = document.createElement("span");
      badge.setAttribute("aria-hidden", "true");
      element.appendChild(badge);
      element.addEventListener("click", (event) => event.stopPropagation());
      vehicleMarker.current = new maplibregl.Marker({ element, anchor: "center" }).setLngLat(mark.point).addTo(map);
    } else {
      vehicleMarker.current.setLngLat(mark.point);
    }
    const element = vehicleMarker.current.getElement();
    element.className = `next-vehicle-marker next-vehicle-${mark.kind}`;
    element.setAttribute("aria-label", mark.label);
    const badge = element.firstElementChild;
    if (badge) badge.textContent = vehicleBadge(mark.kind);
  }, [props.nextVehicle]);
  useEffect(
    () => () => {
      vehicleMarker.current?.remove();
    },
    [],
  );

  // The lettered places (the owner, 2026-10-11 21:04 UTC): each a real button in a pin, its letter on it and its
  // name the letter, the place and how far; a press picks it as the list's row would.
  const letteredMarkers = useRef<Marker[]>([]);
  useEffect(() => {
    const map = mapRef.current;
    letteredMarkers.current.forEach((marker) => marker.remove());
    letteredMarkers.current = [];
    if (!map || !props.lettered) return;
    letteredMarkers.current = props.lettered.map((place, index) => {
      const element = document.createElement("button");
      element.type = "button";
      element.className = "lettered-marker";
      element.setAttribute("aria-label", place.name);
      if (place.label) {
        // Named (Stephen 2026-10-29: "Named, not lettered", "With names in a bubble"): the place's name in a
        // bubble whose tail points at the spot; its accessible name still says the letter its key picks.
        element.classList.add("named-marker");
        const bubble = document.createElement("span");
        bubble.className = "named-bubble";
        bubble.setAttribute("aria-hidden", "true");
        bubble.textContent = place.label;
        element.append(bubble);
      } else {
        const pin = document.createElement("span");
        pin.className = "lettered-pin";
        pin.setAttribute("aria-hidden", "true");
        const letter = document.createElement("span");
        letter.className = "lettered-letter";
        letter.textContent = place.letter;
        pin.append(letter);
        element.append(pin);
      }
      element.addEventListener("click", (event) => {
        // A click on a marker is not a click on the map: it must not add a point.
        event.stopPropagation();
        callbacks.current.onLettered?.(index);
      });
      element.addEventListener("dblclick", (event) => event.stopPropagation());
      return new maplibregl.Marker({ element, anchor: "bottom" }).setLngLat(place.point);
    });
    // Added last to first, so where names overlap the list's first (the nearest, or the least detour) is on top.
    [...letteredMarkers.current].reverse().forEach((marker) => marker.addTo(map));
    // Bring them into view in the part of the map the panel does not cover (App's framePadding: above a phone's
    // sheet as it is now, not a guess at half the map; the 2026-10-28 audit, P7: "pins hide under the sheet"). Room
    // above each pin's point for the pin itself, and at least 120 px of map between the paddings. Not while a ride's
    // camera follows the rider (its Detour list, 2026-10-28): the next fix would take the map straight back; a row's
    // Show on map frames its place instead.
    if (!callbacks.current.follow) frameLettered(map, props.lettered);
  }, [props.lettered]);
  // The row's Show on map: that marker stands out, above its neighbours.
  useEffect(() => {
    letteredMarkers.current.forEach((marker, index) => marker.getElement().classList.toggle("is-shown", index === props.letteredShown));
  }, [props.lettered, props.letteredShown]);
  // Show all on map: the same framing again, after the rider has moved the map or a row's Show on map zoomed in.
  useEffect(() => {
    const map = mapRef.current;
    if (map && props.lettered && props.letteredRefit) frameLettered(map, props.lettered);
    // Only on the press.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.letteredRefit]);
  function frameLettered(map: MapLibreMap, lettered: readonly LetteredPlace[]) {
    if (lettered.length > 0) {
      const lons = lettered.map((place) => place.point[0]);
      const lats = lettered.map((place) => place.point[1]);
      const height = map.getContainer().clientHeight;
      const width = map.getContainer().clientWidth;
      const frame = callbacks.current.framePadding();
      // A phone's top bar and Go's Roam button take about the top 115 px; a pin stands 40 px over its point.
      const top = Math.max(frame.top, width < 721 ? 155 : 80);
      const bottom = Math.max(40, Math.min(frame.bottom, height - top - 120));
      // A name's bubble reaches up to 80 px either side of its point (styles.css .named-bubble).
      const side = lettered.some((place) => place.label) ? 90 : 50;
      const left = Math.max(side, Math.min(frame.left, width - 170));
      const right = Math.max(side, Math.min(frame.right, width - left - 120));
      map.fitBounds(
        [
          [Math.min(...lons), Math.min(...lats)],
          [Math.max(...lons), Math.max(...lats)],
        ],
        // Named places close in further (to street level), so names a block apart do not sit on each other.
        { padding: { top, left, right, bottom }, maxZoom: side > 50 ? 18 : 16, duration: 400 },
      );
    }
  }

  // A click on the summary's list: take the map there and say why.
  useEffect(() => {
    const map = mapRef.current;
    const focus = props.junctionFocus;
    if (!map || !focus) return;
    const found = junctionList.current.find((item) => item.index === focus.index);
    if (!found) return;
    // Centred in the part of the map the panel does not cover, so on a phone
    // the card is not under the sheet.
    map.easeTo({
      center: [found.lon, found.lat],
      zoom: Math.max(map.getZoom(), 15),
      duration: 500,
      padding: callbacks.current.framePadding(),
    });
    openCard(found, "list");
  }, [props.junctionFocus]);

  // A route that can no longer be dragged (it is being planned again) takes
  // its hover handle with it.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded.current || props.lineEdit) return;
    (map.getSource(EDIT_SOURCE) as GeoJSONSource | undefined)?.setData(editData(null, []));
    hoverShown.current = null;
    // The hover's pointer cursor goes with its handle (an undo made while
    // hovering the line would otherwise leave it).
    map.getCanvas().style.cursor = "";
  }, [props.lineEdit]);

  // The accuracy circle of "Use my location" (drawn only; the marker is the point). Each draw redraws the whole map, so
  // a fix a second at one spot draws nothing until the circle is ACCURACY_REDRAW_M off the one drawn.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded.current) return;
    const was = accuracyDrawn.current;
    const now = props.accuracy;
    // Only for a circle in place of a circle: one that comes or goes is always drawn.
    const both = was && now && was.radiusM > 0 && now.radiusM > 0;
    if (both && haversineM(was.centre, now.centre) < ACCURACY_REDRAW_M && Math.abs(was.radiusM - now.radiusM) < ACCURACY_REDRAW_M) return;
    accuracyDrawn.current = now;
    (map.getSource(ACCURACY_SOURCE) as GeoJSONSource | undefined)?.setData(accuracyData(props.accuracy));
  }, [props.accuracy?.centre, props.accuracy?.radiusM]);

  // The overlay toggle.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded.current || !map.getSource(STRESS_SOURCE_ID)) return;
    setStressVisibility(map, props.stressVisible);
  }, [props.stressVisible]);

  // The ride time: a road closed to cars at set times is a path in them.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded.current || !map.getSource(STRESS_SOURCE_ID)) return;
    setStressWhen(map, props.when);
  }, [props.when]);

  // The elevation chart's scrub marker (OWNER-DECISIONS 322): a ring with a cross, so it is a shape and not a
  // colour, over the route; aria-hidden, because the chart says where it is in words. It stays on the screen.
  const scrubMarker = useRef<Marker | null>(null);
  useEffect(() => {
    const map = mapRef.current;
    const point = props.scrubPoint ?? null;
    if (!map) return;
    if (point === null) {
      scrubMarker.current?.remove();
      scrubMarker.current = null;
      return;
    }
    if (!scrubMarker.current) {
      const element = document.createElement("div");
      element.className = "scrub-marker";
      element.setAttribute("aria-hidden", "true");
      scrubMarker.current = new maplibregl.Marker({ element, anchor: "center" }).setLngLat(point).addTo(map);
    } else {
      scrubMarker.current.setLngLat(point);
    }
    if (!map.getBounds().contains(point)) map.easeTo({ center: point, duration: 250, padding: callbacks.current.framePadding() });
  }, [props.scrubPoint]);

  // Ride mode's "you" marker and the follow camera.
  const riderMarker = useRef<Marker | null>(null);
  const following = useRef(false);
  // The zoom the follow camera last asked for, until the rider zooms by hand: a fix while the camera is still easing in
  // goes on to it, not to the zoom the map has part way (a Go ride started at the overview's zoom: fixes a second or
  // less apart cut the close-in short and kept that zoom; the owner, 2026-12-03).
  const cameraZoom = useRef<number | null>(null);
  const resetSeen = useRef(props.followReset);
  // The phone's compass until the ride's first GPS heading (lib/compassHeading.ts, the owner, 2026-10-26): track-up
  // turns to the way the phone faces before the rider moves, then GPS takes over for the rest of the ride.
  const compassDeg = useRef<number | null>(null);
  const gpsHeadingSeen = useRef(false);
  const stopCompass = useRef<(() => void) | null>(null);
  const compassMovedAt = useRef(0);
  const riding = !!props.rider;
  // In the app's corner window (RidePip.tsx) the map is hidden: the camera waits, and catches up in one jump after it.
  const [corner, setCorner] = useState(false);
  const cameraBehind = useRef(false);
  useEffect(() => {
    if (!riding) return;
    const look = () => setCorner(document.documentElement.classList.contains(PIP_CLASS));
    const watch = new MutationObserver(look);
    watch.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    look();
    return () => {
      watch.disconnect();
      setCorner(false);
    };
  }, [riding]);
  useEffect(() => {
    if (!riding || !props.headingUp || gpsHeadingSeen.current) return;
    stopCompass.current = watchCompassAwhile(browserCompassEnv(), (deg) => {
      compassDeg.current = deg;
      const map = mapRef.current;
      const now = callbacks.current;
      const rider = now.rider ?? null;
      // Only while the camera follows track-up; a map moved by hand stays where the rider put it.
      if (!map || !rider || !now.follow || !now.headingUp || !following.current || gpsHeadingSeen.current) return;
      // Not over the follow camera's own move (its close-in zoom would stop part way) nor under a pinch; the next fix
      // takes the compass's heading then. With reduced motion asked for, a jump at most once a second.
      if (map.isMoving()) return;
      if (document.documentElement.classList.contains(PIP_CLASS)) return;
      const still = reducedMotion();
      const at = Date.now();
      if (still && at - compassMovedAt.current < 1_000) return;
      compassMovedAt.current = at;
      const ahead = riderOffset(map.getContainer(), RIDER_AT);
      map.easeTo({ center: rider.point, bearing: deg, offset: [0, ahead], padding: NO_PADDING, duration: still ? 0 : 200 });
      // Stopped 2 minutes on, or once the page is hidden, with no GPS heading yet (the owner, 2026-11-01: battery
      // audit): the last heading it gave stays the map's until GPS has one.
    }, browserCompassLifetime());
    return () => {
      stopCompass.current?.();
      stopCompass.current = null;
      compassDeg.current = null;
    };
  }, [riding, props.headingUp]);
  useEffect(() => {
    const map = mapRef.current;
    const rider = props.rider ?? null;
    if (!map) return;
    if (rider === null) {
      gpsHeadingSeen.current = false;
      riderMarker.current?.remove();
      riderMarker.current = null;
      // The ride over: a map turned to the rider's heading (track-up, the default) is north-up again.
      if (following.current && map.getBearing() !== 0) map.easeTo({ bearing: 0, padding: NO_PADDING, duration: 0 });
      following.current = false;
      cameraZoom.current = null;
      // A reset still waiting for a fix ends with the ride; the next starts as rides do.
      resetSeen.current = props.followReset;
      return;
    }
    if (!riderMarker.current) {
      const element = document.createElement("div");
      element.className = "rider-marker";
      // The ride's own words say where the rider is (Where am I?); the arrow is for the eye.
      element.setAttribute("aria-hidden", "true");
      riderMarker.current = new maplibregl.Marker({ element, anchor: "center", rotationAlignment: "map", pitchAlignment: "map" })
        .setLngLat(rider.point)
        .addTo(map);
    } else {
      riderMarker.current.setLngLat(rider.point);
    }
    // A compass shown since the last turn (a ride from Roam's detour) gets the bearing the map has.
    showBearing(map);
    if (rider.headingDeg !== null && !gpsHeadingSeen.current) {
      // Moving: GPS has the heading from now on, and the compass stops.
      gpsHeadingSeen.current = true;
      stopCompass.current?.();
      stopCompass.current = null;
      compassDeg.current = null;
    }
    riderMarker.current.setRotation(rider.headingDeg ?? 0);
    riderMarker.current.getElement().classList.toggle("rider-marker-still", rider.headingDeg === null);
    if (!props.follow) {
      following.current = false;
      cameraZoom.current = null;
      // North up chosen (the compass or the settings' switch) while the map is not following: it turns north at once.
      if (!props.headingUp && map.getBearing() !== 0) map.easeTo({ bearing: 0, padding: NO_PADDING, duration: reducedMotion() ? 0 : 300 });
      return;
    }
    if (corner) {
      cameraBehind.current = true;
      return;
    }
    const back = cameraBehind.current;
    cameraBehind.current = false;
    // Track-up: the rider's heading; with none yet, the way the phone faces (the compass, above) or else north-up,
    // and with none for now (stopped at a light), the bearing the map has, so it does not swing north and back.
    const bearing =
      props.headingUp && rider.headingDeg !== null
        ? rider.headingDeg
        : props.headingUp && compassDeg.current !== null
          ? compassDeg.current
          : props.headingUp && following.current
            ? map.getBearing()
            : 0;
    // Close in once as following starts; a pinch out after that is kept (it does not stop following). Back on the
    // rider after the screen was left alone (followReset), the ride's own zoom.
    const reset = props.followReset !== resetSeen.current;
    resetSeen.current = props.followReset;
    const zoom = followZoom(reset, following.current, cameraZoom.current ?? map.getZoom(), FOLLOW_ZOOM);
    cameraZoom.current = zoom;
    const first = !following.current;
    following.current = true;
    // A moving map once a second is too much for some: with reduced motion asked for, it jumps.
    const still = reducedMotion() || back;
    // Track-up, the rider sits about two thirds of the way down the map, so more of the road ahead shows (the owner,
    // 2026-10-17: "You care more about what's ahead of you than behind"); north-up, ahead is any way, so centred in the
    // open band (with Large text the card covers half the map, 2026-10-20).
    // Padding left by the planner's framing (a junction or the chart's scrub) is cleared, so the offset is from the middle.
    const ahead = riderOffset(map.getContainer(), props.headingUp ? RIDER_AT : 1 / 2);
    // A move that would not show is skipped, so a rider stood at a light does not redraw the map every fix (the
    // owner, 2026-11-01: battery audit; lib/followCamera.ts). The marker above has moved already.
    const box = map.getContainer();
    const padding = map.getPadding();
    const onScreen = map.project(rider.point);
    const move: FollowMove = {
      riderPx: [onScreen.x, onScreen.y],
      targetPx: [box.clientWidth / 2, box.clientHeight / 2 + ahead],
      bearingNow: map.getBearing(),
      bearingWant: bearing,
      zoomNow: map.getZoom(),
      zoomWant: zoom,
      first: first || reset || back,
      unsettled: map.isMoving() || padding.top !== 0 || padding.bottom !== 0 || padding.left !== 0 || padding.right !== 0,
    };
    if (!followMoveNeeded(move)) return;
    // A small move is drawn in as many frames as it needs, not at every refresh of the screen.
    const gapMs = still ? 0 : followGapMs(move);
    if (gapMs > 0) paceFrames(map, gapMs);
    map.easeTo({ center: rider.point, bearing, zoom, offset: [0, ahead], padding: NO_PADDING, duration: still ? 0 : FOLLOW_EASE_MS });
  }, [props.rider, props.follow, props.headingUp, props.followReset, props.ridePanelH, corner]);

  // A ride or Roam (rideLabels: App's onBike) draws the map at a pixel ratio of at most 2, and its end gives the
  // screen's own back (the owner, 2026-11-01: battery audit; lib/followCamera.ts). The icons keep their own ratio
  // (iconPixelRatio), which MapLibre scales to the map's, so they stay their size.
  const onBike = Boolean(props.rideLabels);
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (map.getPixelRatio() !== mapPixelRatio(window.devicePixelRatio, onBike)) map.setPixelRatio(mapPixelRatio(window.devicePixelRatio, onBike));
  }, [onBike]);

  // In a ride the street names are larger and shortened ("R St NW"), to be read at a glance (the owner, 2026-10-20),
  // and go back after. `look`: the accessibility switch, turned with the map open, sizes every name again.
  const look = useStressStyle();
  type LabelField = DataDrivenPropertyValueSpecification<string>;
  const baseLabelField = useRef<Record<string, LabelField>>({});
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const ride = Boolean(props.rideLabels);
    // The ride's size too with the accessibility switch (lib/rideLabelSize.ts).
    const large = ride || accessibilityOn();
    // Set as soon as the layers exist: isStyleLoaded() is false while any tile loads, which is most of a ride.
    const apply = () => {
      const ids = ROAD_LABEL_LAYER_IDS.filter((id) => map.getLayer(id));
      for (const id of ids) {
        map.setLayoutProperty(id, "text-size", large ? ROAD_LABEL.rideSize : ROAD_LABEL.size);
        if (ride) {
          baseLabelField.current[id] ??= map.getLayoutProperty(id, "text-field") as LabelField;
          map.setLayoutProperty(id, "text-field", rideRoadLabelField(baseLabelField.current[id]) as LabelField);
        } else if (baseLabelField.current[id] !== undefined) {
          map.setLayoutProperty(id, "text-field", baseLabelField.current[id]);
        }
      }
      // The major trails' names, the same size and shortened alike; with the switch too, so they find room.
      if (map.getLayer(TRAIL_LABEL_LAYER_ID)) {
        map.setLayoutProperty(TRAIL_LABEL_LAYER_ID, "text-size", large ? ROAD_LABEL.rideSize : ROAD_LABEL.size);
        map.setLayoutProperty(TRAIL_LABEL_LAYER_ID, "text-field", (large ? rideTrailLabelField() : ["get", "trail_name"]) as LabelField);
      }
      // The route's own names alike (lib/routeNames.ts).
      if (map.getLayer(ROUTE_NAME_LAYER_ID)) {
        map.setLayoutProperty(ROUTE_NAME_LAYER_ID, "text-size", large ? ROAD_LABEL.rideSize : ROAD_LABEL.size);
        map.setLayoutProperty(ROUTE_NAME_LAYER_ID, "text-field", routeNameField(ride) as LabelField);
      }
      if (map.getLayer(STOP_LABEL_LAYER)) map.setLayoutProperty(STOP_LABEL_LAYER, "text-size", large ? ROAD_LABEL.rideSize : STOP_LABEL_SIZE);
      // The mile markers, larger in a ride (lib/routeMiles.ts).
      applyMileSizes(map, ride);
      // The trail names come with the stress overlay, after the base map's: keep listening until both are set.
      return ids.length > 0 && Boolean(map.getLayer(TRAIL_LABEL_LAYER_ID));
    };
    const onStyle = () => {
      if (apply()) map.off("styledata", onStyle);
    };
    if (!apply()) map.on("styledata", onStyle);
    return () => {
      map.off("styledata", onStyle);
    };
  }, [props.rideLabels, look]);
  const routeShown = Boolean(props.route);
  // The station names, larger than the street names (lib/rideLabelSize.ts), over every other layer
  // but the hazard marks, ride dots and Review's layers (the stops' names just under them) (the owner, 2026-10-20: "Text should be on top in most cases"),
  // so no pin, line or route hides one; the markers are DOM and stay above. Layers come and go (water, climbs, the route, a style reload), so this listens throughout.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const apply = () => {
      if (!map.getLayer(RAIL_LAYERS.names)) return;
      const move = stationNamesTarget(map.getLayersOrder());
      if (move) map.moveLayer(RAIL_LAYERS.names, move.before);
      // The stops' names (lib/stopLabels.ts) just under them, over the route's own names and the rest, so they show.
      const order = map.getLayersOrder();
      if (map.getLayer(STOP_LABEL_LAYER) && order[order.indexOf(RAIL_LAYERS.names) - 1] !== STOP_LABEL_LAYER) map.moveLayer(STOP_LABEL_LAYER, RAIL_LAYERS.names);
      // The towns' and trails' names ahead of the water and repair icons, but never over a route (lib/rideLabelOrder.ts).
      if (!props.rideLabels && labelHomes.current.size === 0) raiseNames(map, routeShown, map.getZoom());
    };
    apply();
    map.on("styledata", apply);
    map.on("zoomend", apply);
    return () => {
      map.off("styledata", apply);
      map.off("zoomend", apply);
    };
  }, [props.rideLabels, routeShown]);
  // The map's smaller labels (grades, mile markers, mountain-bike trail names, climbs, stations) larger in a ride by the street
  // names' share, and every name with the accessibility switch (lib/rideLabelSize.ts), each back to its own size after. They come and go (the route, the trail
  // layers, a style reload), so this listens throughout, as the station names do.
  const baseLabelSize = useRef<Record<string, unknown>>({});
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const riding = Boolean(props.rideLabels);
    const apply = () => applyRideLabelSizes(map, riding, baseLabelSize.current);
    apply();
    map.on("styledata", apply);
    return () => {
      map.off("styledata", apply);
    };
  }, [props.rideLabels, look]);
  // In a ride every street is named: the street and trail names go up under the station names, so a shop's name or
  // icon, a place name or a water icon gives way to them, and back after (lib/rideLabelOrder.ts). Layers come and go
  // (the route, water, a style reload), so this listens throughout, as the station names do.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const riding = Boolean(props.rideLabels);
    // Climbs added during the ride went under the route: home, they go back under the names, as syncClimbs puts them;
    // closures added (or trail names come) during it go under the names too.
    const apply = () => applyRideLabelOrder(map, riding, labelHomes.current, () => closuresUnder(map, false));
    apply();
    if (!riding) return;
    map.on("styledata", apply);
    return () => {
      map.off("styledata", apply);
    };
  }, [props.rideLabels]);
  // In a ride the route and the way come first (lib/mapGlue.ts, setRideFocus): busy roads fade.
  useEffect(() => {
    const map = mapRef.current;
    if (map) setRideFocus(map, Boolean(props.rideLabels), callbacks.current.route);
  }, [props.rideLabels]);
  // A ride starts with the map's Help panel closed (the v0.10.1 end review): left open from planning, it covered the
  // rider's dot. The Help button opens it again.
  useEffect(() => {
    if (!props.rideLabels) return;
    collapseCredits(container.current?.querySelector<HTMLElement>(".maplibregl-ctrl-attrib") ?? null);
  }, [props.rideLabels]);
  useEffect(() => () => void riderMarker.current?.remove(), []);
  // Go's "you" dot: a marker only (aria-hidden: Go's start line says where the rider is).
  const youMarker = useRef<Marker | null>(null);
  useEffect(() => {
    const map = mapRef.current;
    const point = props.youDot ?? null;
    if (!map || point === null) {
      youMarker.current?.remove();
      youMarker.current = null;
      return;
    }
    if (!youMarker.current) {
      const element = document.createElement("div");
      element.className = "rider-marker rider-marker-still";
      element.setAttribute("aria-hidden", "true");
      youMarker.current = new maplibregl.Marker({ element, anchor: "center" }).setLngLat(point).addTo(map);
    } else youMarker.current.setLngLat(point);
  }, [props.youDot]);
  useEffect(() => () => void youMarker.current?.remove(), []);

  // A pan or a turn of the map by hand pauses following (Where am I? resumes it). MapLibre's start events
  // carry the DOM event only when the rider made the move, not for the camera's own easeTo.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !props.follow) return;
    const broken = (event: { originalEvent?: unknown }) => {
      if (event.originalEvent) callbacks.current.onFollowBroken?.();
    };
    // A zoom by hand (a pinch, the wheel, the + and - buttons) is the rider's: the next fix keeps the map's zoom.
    const zoomed = (event: { originalEvent?: unknown }) => {
      if (event.originalEvent) cameraZoom.current = null;
    };
    map.on("dragstart", broken);
    map.on("rotatestart", broken);
    map.on("zoom", zoomed);
    return () => {
      map.off("dragstart", broken);
      map.off("rotatestart", broken);
      map.off("zoom", zoomed);
    };
  }, [props.follow]);

  // Any move by hand during a ride, a pinch too, is heard, so a screen left alone goes back to the rider (lib/idleRecentre.ts).
  const onRide = !!props.rider;
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !onRide) return;
    const moved = (event: { originalEvent?: unknown }) => {
      if (event.originalEvent) callbacks.current.onRiderMoved?.();
    };
    map.on("movestart", moved);
    map.on("rotatestart", moved);
    map.on("pitchstart", moved);
    return () => {
      map.off("movestart", moved);
      map.off("rotatestart", moved);
      map.off("pitchstart", moved);
    };
  }, [onRide]);

  // The rail stations' toggles.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded.current) return;
    setRailVisibility(
      map,
      RAIL_STATIONS,
      props.rail,
      (station) => Boolean(props.railClosedReason?.(station)),
      (station) => props.railBadges?.(station) ?? null,
    );
    stopsSync.current?.();
  }, [props.rail.metro, props.rail.marc, props.railClosedReason, props.railBadges]);

  // The federal-land shading: on for a Mass Ride, off for any other ride type.
  useEffect(() => {
    federalSync.current?.();
  }, [props.federalVisible, props.federalWanted]);

  // The water and restrooms layer: its data when it comes, and the switch.
  useEffect(() => {
    waterSync.current?.();
  }, [props.water, props.waterPrefs]);

  // The beaches: added once their data comes.
  useEffect(() => {
    beachSync.current?.();
  }, [props.beaches]);

  // The Climbs layer: its data when it comes, and the switch.
  useEffect(() => {
    climbsSync.current?.();
  }, [props.climbs, props.climbsOn, props.climbsFrom]);
  // And "Hide climbs on busy roads" (lib/climbs.ts), set again in place.
  useEffect(() => subscribeHideBusy(() => climbsSync.current?.()), []);
  // Climbs on mountain-bike trails show while the map draws the trails (lib/climbs.ts trailClimbs).
  useEffect(() => {
    const sync = () => setTrailClimbs(mtbTrailsOn() || routableMtbLevel() !== null);
    sync();
    const offTrails = subscribeMtbTrails(sync);
    const offRoutable = subscribeRoutableMtb(sync);
    return () => {
      offTrails();
      offRoutable();
    };
  }, []);

  // The road panel's "Climb details": the climb's card, with the focus in it.
  useEffect(() => {
    if (props.climbCardRequest) climbCardOpener.current?.(props.climbCardRequest.climb);
  }, [props.climbCardRequest]);

  return (
    <>
      <div ref={container} className="map" role="region" aria-label={t("Map")} inert={props.screenReaderRide || undefined} />
      {toolsHost && props.tools ? createPortal(props.tools, toolsHost) : null}
      {helpHost && props.help ? createPortal(props.help, helpHost) : null}
    </>
  );
}

/** The summary list's row for the junction at `index`. */
function rowFor(index: number): HTMLElement | null {
  return document.querySelector<HTMLElement>(`.junction-item[data-junction-index="${index}"]`);
}

/** Where the focus is, for Escape and the junction card (lib/junctionCard.ts escapeClosesCard). */
function focusPlace(card: Popup | null, map: MapLibreMap): "card" | "opener" | "map" | "body" | "other" {
  const active = document.activeElement;
  if (active === null || active === document.body) return "body";
  if (card?.getElement().contains(active)) return "card";
  if (active.matches(".junction-marker, .junction-item")) return "opener";
  if (active === map.getCanvas()) return "map";
  return "other";
}

/**
 * A junction's card (both kinds) is a popup on the screen, not a callout on its dot (the owner, 2026-12-11: "It also
 * pops up weird on a phone, make it a popup rather than a highlight"): grown up from the dot, its top went under Go's
 * bar on a phone, and off the top of the window on a computer when the dot was mid-map. Moved out of the map's own
 * stacking context (styles.css .map) so it can sit over the bars and the sheet, and placed in the middle of the screen
 * (styles.css .junction-popup-screen). Its close button, Escape and a tap on the map close it as before.
 */
function asScreenCard(popup: Popup, map: MapLibreMap): void {
  const element = popup.getElement();
  element.classList.add("junction-popup-screen");
  element.setAttribute("aria-modal", "true");
  map.getContainer().parentElement?.append(element);
  // The dimmed screen around the card is the card's own backdrop: a tap there closes the card and goes no further, so
  // it never adds a point or sets a destination on the map below.
  element.addEventListener("click", (event) => {
    if (event.target === element) popup.remove();
  });
  // Tab stays in the card while it is open, as in any popup.
  element.addEventListener("keydown", (event) => {
    if (event.key !== "Tab") return;
    const stops = [...element.querySelectorAll<HTMLElement>("button, a[href], summary, [tabindex]:not([tabindex='-1'])")].filter((stop) => stop.getClientRects().length > 0);
    if (stops.length === 0) return;
    const first = stops[0];
    const last = stops[stops.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  });
}

/**
 * The card a junction marker opens: its reason, and the way to avoid it. A
 * dialog named for the junction, so a screen reader says what it is rather
 * than "Close popup, button".
 */
function showJunctionCard(map: MapLibreMap, item: JunctionItem, takeFocus: boolean, line: readonly LonLat[] = []): Popup {
  const body = junctionCardBody(item);
  // A rated junction's drawing and what its rating rests on, the route's own movement bold (lib/junctionFacts.ts).
  const factsAsk = new AbortController();
  // The route's own way in picked and its maneuver bold, read from its line.
  if (item.rated) {
    const rated = item.rated;
    const arms = routeArmsAt(line, [item.lon, item.lat]);
    // The spot alone: the item's own control is the planner's for this route's movement, not the junction's sign.
    void import("./lib/junctionFacts.ts").then((m) => m.attachJunctionFacts(body, { lon: item.lon, lat: item.lat }, rated.moves, rated.move, factsAsk.signal, undefined, arms));
  }
  const card = new maplibregl.Popup({
    closeButton: true,
    closeOnClick: true,
    // Taken below, if at all, once the card has its name.
    focusAfterOpen: false,
    offset: 16,
    className: `junction-popup junction-popup-${item.severity}`,
  })
    .setLngLat([item.lon, item.lat])
    .setDOMContent(body)
    .addTo(map);
  asScreenCard(card, map);
  const element = card.getElement();
  element.setAttribute("role", "dialog");
  element.setAttribute("aria-label", cardName(item));
  const close = element.querySelector<HTMLButtonElement>(".maplibregl-popup-close-button");
  close?.setAttribute("aria-label", CARD_CLOSE_LABEL);
  if (takeFocus) close?.focus();
  card.on("close", () => {
    factsAsk.abort();
  });
  return card;
}

/**
 * A closure's card (v0.7.0, lib/closureMap.ts closureCard): what is closed, when it applies, the delay on this
 * route, the source named and linked, and "Route through anyway" or Undo. A dialog named for the closure; its close
 * button takes the focus, and Escape closes it. A list card (markers on one spot, P11) holds each card in a list,
 * under one heading.
 */
function showClosureCard(map: MapLibreMap, at: LonLat, card: ClosureCard | ClosureListCard, onAction: (bypass: boolean, index: number) => void): Popup {
  const body = document.createElement("div");
  body.className = "closure-card";
  let named: string;
  if ("entries" in card) {
    const heading = document.createElement("strong");
    heading.textContent = card.heading;
    const list = document.createElement("ul");
    list.className = "closure-card-list";
    card.entries.forEach((entry, index) => {
      const row = document.createElement("li");
      row.append(...closureCardParts(entry, card.entryHeadings, (bypass) => onAction(bypass, index)));
      list.append(row);
    });
    body.append(heading, list);
    named = card.heading;
  } else {
    body.append(...closureCardParts(card, true, (bypass) => onAction(bypass, 0)));
    named = card.what ? `${card.heading}: ${card.what}` : card.heading;
  }
  const popup = new maplibregl.Popup({ closeButton: true, closeOnClick: true, focusAfterOpen: false, offset: 16, className: "closure-popup" })
    .setLngLat(at)
    .setDOMContent(body)
    .addTo(map);
  const element = popup.getElement();
  element.setAttribute("role", "dialog");
  element.setAttribute("aria-label", named);
  element.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.stopPropagation();
      popup.remove();
    }
  });
  const close = element.querySelector<HTMLButtonElement>(".maplibregl-popup-close-button");
  close?.setAttribute("aria-label", CLOSURE_CARD_CLOSE);
  close?.focus();
  return popup;
}

/** One closure's lines (its heading, unless a list's shared one says it), and its button. A "" line is not drawn. */
function closureCardParts(card: ClosureCard, withHeading: boolean, onAction: (bypass: boolean) => void): HTMLElement[] {
  const parts: HTMLElement[] = [];
  if (withHeading) {
    const heading = document.createElement("strong");
    heading.textContent = card.heading;
    parts.push(heading);
  }
  const line = (text: string, className = "", tag = "p") => {
    if (!text) return;
    const element = document.createElement(tag);
    element.className = className;
    element.textContent = text;
    parts.push(element);
  };
  line(card.what, "", withHeading ? "p" : "strong");
  line(card.when);
  // A notice's text is the agency's own paragraph: not in bold.
  line(card.effect, card.notice ? "" : "closure-card-effect");
  const source = document.createElement("p");
  source.className = "closure-card-source";
  if (card.source.url) {
    const link = document.createElement("a");
    link.href = card.source.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = card.source.name;
    source.append(link);
  } else {
    source.textContent = card.source.name;
  }
  parts.push(source);
  if (card.action) {
    const action = card.action;
    const press = document.createElement("button");
    press.type = "button";
    press.className = "secondary closure-card-action";
    press.textContent = action.label;
    press.addEventListener("click", (event) => {
      event.stopPropagation();
      onAction(action.bypass);
    });
    parts.push(press);
  }
  return parts;
}

/**
 * A barrier's card (lib/barriers.ts barrierCard): its name, what is known of it, and "Go around" or Undo where it has
 * one. A dialog named for the barrier; its close button takes the focus, and Escape closes it.
 */
function showBarrierCard(map: MapLibreMap, at: LonLat, card: BarrierCard, onAction: (avoid: boolean) => void): Popup {
  const body = document.createElement("div");
  body.className = "closure-card barrier-card";
  const heading = document.createElement("strong");
  heading.textContent = card.heading;
  const text = document.createElement("p");
  text.textContent = card.text;
  body.append(heading, text);
  if (card.action) {
    const action = card.action;
    const press = document.createElement("button");
    press.type = "button";
    press.className = "secondary closure-card-action";
    press.textContent = action.label;
    press.addEventListener("click", (event) => {
      event.stopPropagation();
      onAction(action.avoid);
    });
    body.append(press);
  }
  const popup = new maplibregl.Popup({ closeButton: true, closeOnClick: true, focusAfterOpen: false, offset: 16, className: "closure-popup" })
    .setLngLat(at)
    .setDOMContent(body)
    .addTo(map);
  const element = popup.getElement();
  element.setAttribute("role", "dialog");
  element.setAttribute("aria-label", `${card.heading}: ${card.text}`);
  element.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.stopPropagation();
      popup.remove();
    }
  });
  const close = element.querySelector<HTMLButtonElement>(".maplibregl-popup-close-button");
  close?.setAttribute("aria-label", t("Close"));
  close?.focus();
  return popup;
}

/** A road barrier: a striped board on two legs, red for a closure, amber for a blocked bike lane. */
function barrierSvg(severity: "red" | "amber"): string {
  const colour = severity === "amber" ? LANE_AMBER : CLOSED_RED;
  return (
    '<svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true" focusable="false">' +
    `<circle cx="14" cy="14" r="13" fill="#ffffff" stroke="${colour}" stroke-width="2"/>` +
    `<rect x="5" y="9" width="18" height="7" rx="1" fill="${colour}"/>` +
    '<path d="M8 9l-3 7M13 9l-3 7M18 9l-3 7M23 9l-3 7" stroke="#ffffff" stroke-width="2"/>' +
    `<path d="M8 16v6M20 16v6" stroke="${colour}" stroke-width="2"/>` +
    "</svg>"
  );
}

/** Closed for winter: a snowflake over the barrier's board, in slate, so its shape and not only its color tells it apart. */
function winterClosedSvg(): string {
  const arm = '<path d="M0 0V-7M-2.2 -6L0 -4L2.2 -6"/>';
  return (
    '<svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true" focusable="false">' +
    `<circle cx="14" cy="14" r="13" fill="#ffffff" stroke="${WINTER_SLATE}" stroke-width="2"/>` +
    `<g transform="translate(14 10.8)" stroke="${WINTER_SLATE}" stroke-width="1.6" stroke-linecap="round" fill="none">` +
    [0, 60, 120, 180, 240, 300].map((deg) => `<g transform="rotate(${deg})">${arm}</g>`).join("") +
    "</g>" +
    `<rect x="7" y="19.4" width="14" height="4" rx="1" fill="${WINTER_SLATE}"/>` +
    '<path d="M11 19.4l-2 4M15 19.4l-2 4M19 19.4l-2 4" stroke="#ffffff" stroke-width="1.4"/>' +
    "</svg>"
  );
}

/**
 * A potential closure (a permit or planned work that may close the road some day in its window): the same barrier,
 * but on a dashed ring with a question mark, so it never reads as a closure in force (Stephen, 2026-11-01).
 */
function possibleBarrierSvg(severity: "red" | "amber"): string {
  const colour = severity === "amber" ? LANE_AMBER : CLOSED_RED;
  return (
    '<svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true" focusable="false">' +
    `<circle cx="14" cy="14" r="12.5" fill="#ffffff" stroke="${colour}" stroke-width="2" stroke-dasharray="4 3"/>` +
    `<rect x="4.5" y="11" width="12" height="6" rx="1" fill="${colour}"/>` +
    '<path d="M8 11l-2.5 6M12 11l-2.5 6M16 11l-2 5" stroke="#ffffff" stroke-width="1.6"/>' +
    `<path d="M7.5 17v4.5M14 17v4.5" stroke="${colour}" stroke-width="2"/>` +
    `<text x="20.5" y="17" text-anchor="middle" font-size="10" font-weight="700" font-family="Atkinson Hyperlegible, sans-serif" fill="${colour}">?</text>` +
    "</svg>"
  );
}

/** A closure the rider routes through: a small ringed bar on the line. */
function bypassedMarkSvg(): string {
  return (
    '<svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true" focusable="false">' +
    `<circle cx="9" cy="9" r="8" fill="#ffffff" stroke="${CLOSED_RED}" stroke-width="2"/>` +
    `<rect x="4" y="7.5" width="10" height="3" fill="${CLOSED_RED}"/>` +
    "</svg>"
  );
}

/** A park's "check before you go": an exclamation mark on a dark green disc. */
function parkNoticeSvg(): string {
  return (
    '<svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true" focusable="false">' +
    '<circle cx="13" cy="13" r="12" fill="#1b5e20" stroke="#ffffff" stroke-width="2"/>' +
    '<path d="M13 6v9" stroke="#ffffff" stroke-width="3" stroke-linecap="round"/>' +
    '<circle cx="13" cy="19.5" r="1.8" fill="#ffffff"/>' +
    "</svg>"
  );
}

/** A wheel: a plain circle with spokes, no operator's mark. */
function dockWheelSvg(): string {
  return (
    '<svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true" focusable="false">' +
    '<circle cx="13" cy="13" r="11" fill="#ffffff" stroke="#1f1f1f" stroke-width="2.5"/>' +
    '<circle cx="13" cy="13" r="2" fill="#1f1f1f"/>' +
    '<path d="M13 4v18M4 13h18M6.6 6.6l12.8 12.8M19.4 6.6L6.6 19.4" stroke="#1f1f1f" stroke-width="1.2" fill="none"/>' +
    "</svg>"
  );
}

/** The walk legs on the map, and the layers' visibility, which is what shows the source citation. */
function syncBikeshare(map: MapLibreMap, route: RouteResponse | null): void {
  const source = map.getSource(WALK_SOURCE) as GeoJSONSource | undefined;
  if (!source) return;
  const plan = bikeshareOf(route);
  source.setData(walkFeatures(plan));
  const visibility = plan ? "visible" : "none";
  for (const id of ["bikeshare-walk-casing", "bikeshare-walk"]) {
    if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", visibility);
  }
  const walkIn = map.getSource(WALK_IN_SOURCE) as GeoJSONSource | undefined;
  walkIn?.setData(plan ? routeWalkFeatures(null) : routeWalkFeatures(route));
}

/** A transit trip's lines on the map, and the layers' visibility, which is what shows the source citation. */
function syncTransit(map: MapLibreMap, route: RouteResponse | null): void {
  const source = map.getSource(TRANSIT_SOURCE) as GeoJSONSource | undefined;
  if (!source) return;
  const plan = transitOf(route);
  // The systems this trip uses, cited while its lines show (OWNER-DECISIONS 301); the control
  // reads a source's attribution when the style changes, which the visibility below does.
  (source as unknown as { attribution?: string }).attribution = transitAttribution(plan);
  source.setData(transitFeatures(plan, walkToTransit(route) ? (route?.geometry.coordinates as LonLat[]) : null));
  const visibility = plan ? "visible" : "none";
  for (const id of TRANSIT_LAYERS) {
    if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", visibility);
  }
}

/** The line under the train or bus's path: a little wider than the trip's dashed lines, so it reads as the one now. */
const ONBOARD_LINE_WIDTH = 6;

function syncOnBoard(map: MapLibreMap, path: OnBoardPath | null): void {
  (map.getSource(ONBOARD_SOURCE) as GeoJSONSource | undefined)?.setData(onBoardFeatures(path) as never);
}

/** Station icons are drawn for the screen's pixel density, whole numbers only. */
function iconPixelRatio(): number {
  return Math.min(3, Math.max(1, Math.ceil(window.devicePixelRatio || 1)));
}

/** Which way the route runs (lib/routeArrows.ts; the owner, 2026-12-24), loaded with the first route; the last call's route stays. */
function syncArrows(map: MapLibreMap, { stale, route, legFocus }: Props): void {
  if (route || map.getSource("route-arrows")) void import("./lib/routeArrows.ts").then((it) => it.setRouteArrows(map as never, stale ? null : route, legFocus)).catch(() => {});
}

function syncRoute(map: MapLibreMap, props: Props, fitted: { current: boolean }): void {
  const { route, stale } = props;
  const source = map.getSource(ROUTE_SOURCE) as GeoJSONSource | undefined;
  if (!source) return;
  // The route, and a transit trip's later rides drawn in its colours (lib/mapGlue.ts, routeLineData).
  // In a ride with stops, the leg to the next stop at full strength and the rest faded (lib/legFocus.ts).
  const focus = stale || !route || transitOf(route) ? null : (props.legFocus ?? null);
  const line = (route?.geometry.coordinates ?? []) as LonLat[];
  source.setData(focusFeatures(routeLineData(route) as never, line, focus) as never);
  setRouteSections(map, route, stale, props.routeColour ?? undefined, focus);
  (map.getSource(ROUTE_DRAWN_SOURCE) as GeoJSONSource | undefined)?.setData(routeDrawnLines(stale ? null : route, props.points.length) as never);
  (map.getSource(ROUTE_HAZARD_SOURCE) as GeoJSONSource | undefined)?.setData(routeHazardFeatures(stale ? null : route) as never);
  setRouteTrails(map as unknown as RouteTrailsMap, route, Boolean(stale), focus);
  (map.getSource(STEEP_GRADE_SOURCE) as GeoJSONSource | undefined)?.setData(steepGradeFeatures(stale ? null : route) as never);
  (map.getSource(BARRIER_SOURCE) as GeoJSONSource | undefined)?.setData(barrierFeatures(stale ? null : route, props.barrierAvoided ?? []) as never);
  setRouteNames(map as unknown as RouteNamesMap, route, stale);
  (map.getSource(ROUTE_MILES_SOURCE_ID) as GeoJSONSource | undefined)?.setData(routeMileFeatures(stale ? null : route) as never);
  syncArrows(map, props);
  // A ride's camera follows the rider; a re-planned route is not framed over it.
  if (!route || stale || route.geometry.coordinates.length < 2 || props.rider) return;
  const padding = props.framePadding();
  // A transit trip's line is its first ride: the whole trip is framed, its transit and later rides too (the 2026-11-12
  // backlog: only the first leg was in view).
  const framed: LonLat[] = [...route.geometry.coordinates, ...(transitOf(route)?.steps ?? []).flatMap((step) => step.coordinates as LonLat[])];
  if (fitted.current && routeInView(map, framed, padding)) return;
  fitted.current = true;
  const bounds = new maplibregl.LngLatBounds();
  framed.forEach((c) => bounds.extend(c));
  map.fitBounds(bounds, { padding, maxZoom: 15, duration: 600 });
}
