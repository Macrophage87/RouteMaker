// Moved out of App.tsx unchanged (UI-CLEANUP step 4, docs/DEVELOPMENT.md "The App.tsx split"): the same
// elements, in the same order, with App's state and handlers passed in under the names App gives them,
// so the DOM, the focus and every announcement are as they were. App.tsx keeps the state and the effects.
import type { RidingSpeedControl } from "../lib/ridingSpeed.ts";
import { useEffect, useRef, useState, type Dispatch, type ReactNode, type RefObject, type SetStateAction } from "react";
import { ACCESS_HELP, ACCESS_LABEL } from "../lib/accessMode.ts";
import { t } from "../lib/i18n.ts";
import { infoHelp } from "../lib/roadInfo.ts";
import { looksLikePhone } from "../lib/startOnComputer.ts";
import type { RouteResponse } from "../lib/api.ts";
import type { LonLat } from "../lib/geo.ts";
import { maxPointsFor } from "../lib/tripStops.ts";
import { YOUR_LOCATION } from "../lib/appMode.ts";
import { presetLabel, rideIdOf, runs, type PresetId } from "../lib/presets.ts";
import { DialsPanel, RideTypeSettings } from "../DialsPanel.tsx";
import { loopWay, loopWays, withLoopWay, type LoopView } from "../lib/loop.ts";
import { BEST_ORDER_LABEL } from "../lib/stopOrder.ts";
import { editingTips, emptyPlanHint, loneStartHint } from "../lib/pointText.ts";
import { RideTypePicker } from "../RideTypePicker.tsx";
import { TripSpeedInUse } from "./tripSpeed.ts";
import { offersTargetDistance, type Dials } from "../lib/dials.ts";
import { isMassRide } from "../lib/massCapacity.ts";
import { MASS_DC_ONLY } from "../lib/dcBoundary.ts";
import { PointsList } from "../lib/pointsList.ts";
import { usePointMover } from "../lib/pointMover.ts";
import { PlaceSearch } from "../PlaceSearch.tsx";
import { approximateHint, type Fix, type locateSupport } from "../lib/geolocation.ts";
import type { usePlaceNames } from "../usePlaceNames.ts";
import { pointRows, type Place, type PlaceChoice } from "../lib/geocode.ts";
import { VIA_MARKS, namePoints, pointNoted } from "../lib/pointKinds.ts";
import { SaveOwnRideType, ShareSettings } from "../SaveOwnRideType.tsx";
import { matchingOwn, useSettingsRequests, useOwnRideTypes } from "../lib/ownRideTypes.ts";
import { GoStartsOn, type GoDefault } from "../lib/rideTypeCards.ts";
import { RideSettings } from "../Sidebar.tsx";
import { Icon } from "../Icon.tsx";
import { searchLede } from "../lib/sidebar.ts";
import { settingsShort, settingsSummary, settingsSummarySpoken } from "../lib/rideSummary.ts";
import { InstallOffer } from "../InstallableApp.tsx";
import { IosLocationHelp } from "../IosLocationHelp.tsx";
import { planScoped } from "../lib/planScope.ts";

type PlaceNames = ReturnType<typeof usePlaceNames>;

export interface PointsSectionProps {
  /** Plan's bike loop from a start and a distance (BikeLoopPicker), or null; it hides itself where it does not apply. */
  bikeLoop?: ReactNode;
  pointsHeadingRef: RefObject<HTMLHeadingElement | null>;
  pointsSearchRef: RefObject<HTMLDivElement | null>;
  points: LonLat[];
  loopVias: boolean;
  geoGate: PlaceNames["gate"];
  searchBias: () => LonLat | undefined;
  pickPlace: (found: Place, choice: PlaceChoice) => void;
  locateReady: ReturnType<typeof locateSupport>;
  locating: boolean;
  hereInPlan: boolean;
  here: Fix | null;
  locateMe: (choice?: PlaceChoice) => Promise<void>;
  loop: LoopView | null;
  loopHintId: string;
  commitDials: (next: Dials) => void;
  dials: Dials;
  accessMode: boolean;
  namer: PlaceNames["namer"];
  /** The points that are the rider's location (App's fromHere): named "Your location" in the list (edit-route redesign). */
  located: readonly LonLat[];
  removeAt: (index: number) => void;
  /**
   * Plan's "Exact spot" on a point's row (point `index`): one edit, so Undo takes it back (App.tsx toggleExact).
   * Undefined in Go, which has no box (one control per feature); a mark from Plan or a link is still sent there.
   */
  toggleExact?: (index: number) => void;
  /** Whether the last plan moved this point to the bike way or street beside it: its row offers Exact spot. */
  fronted?: (point: LonLat) => boolean;
  /** A stop (point `from`) dragged, or moved by a key, to stop `to`'s place: one edit (App.tsx reorderPoint). */
  reorderPoint: (from: number, to: number, by: "drag" | "key") => void;
  pointWarnings: (string | null)[];
  removeRefs: RefObject<Array<HTMLButtonElement | null>>;
  preset: PresetId;
  /** Mass Ride's "no point is on federal land" line, or nothing. */
  federalPlanner: ReactNode;
  reverseButton: RefObject<HTMLButtonElement | null>;
  reverse: () => void;
  reverseHint: string | null;
  orderShown: boolean;
  bestOrder: () => Promise<void>;
  orderFocused: RefObject<boolean>;
  ordering: boolean;
  /** Undo and Redo here: on a computer with no Plan's bar (which holds them in Plan: one set per layout, P10). */
  historyHere: boolean;
  undo: () => void;
  can: { undo: boolean; redo: boolean };
  redo: () => void;
  coverageShown: boolean;
  toggleAccessMode: (focusTools: boolean) => void;
  announce: (text: string) => void;
  notice: string | null;
  /**
   * Whether the notice line is a live region: not in Go's Edit route, where the app's own region says it already
   * (App noticeSaidElsewhere), so it is not said twice.
   */
  noticeLive: boolean;
  /** Plan: Swap shows only while it can act, and the tips are in the map's Help (PlanTips). Go's Edit route keeps both here. */
  plan: boolean;
  /** Go's Tips (the how-to, behind one button): open or not, and its body's id; App's state. */
  tips: boolean;
  setTips: Dispatch<SetStateAction<boolean>>;
  tipsId: string;
  /** Enter in the empty Add a stop box: Route, as the map bar's (Plan's alone; undefined in Go). */
  onEnterRoute?: () => void;
  /** On Plan's ride card (RideCard.tsx), whose top row is the section's shown heading: open, or folded away. */
  card?: "open" | "folded" | null;
}

/**
 * How the ride ends (OWNER-DECISIONS 388, 389: by the search, with no point placed too, not on Mass Ride), a three-way
 * choice since Stephen's pick of 2026-11-13: One way, Loop (back by a different way), or Out and back (the same way
 * back). It was the "Make it a loop" box. By the points, or in its own part of Plan's ride card (RideCard.tsx).
 */
export const LoopWays = planScoped(function LoopWays({ loop, loopHintId, preset, dials, commitDials }: Pick<PointsSectionProps, "loopHintId" | "preset" | "dials" | "commitDials"> & { loop: LoopView }) {
  return (
    <fieldset className="loop-ways" aria-describedby={loopHintId}>
      <legend className="visually-hidden">{t("How the ride ends")}</legend>
      {loopWays(preset).map(({ way, label }) => {
        const checked = loopWay(dials, loop.implied) === way;
        // A ride ending where it starts is a loop already: One way stays in the Tab order with the hint as its
        // reason (the a11y review's N6), and a press changes nothing.
        const stuck = loop.implied && way === "one-way";
        return (
          <label key={way} className={checked ? "loop-way chosen" : "loop-way"}>
            <input
              type="radio"
              name={`${loopHintId}-way`}
              checked={checked}
              aria-disabled={stuck || undefined}
              onChange={() => {
                if (stuck) return;
                commitDials(withLoopWay(dials, way, loop.implied));
              }}
            />
            <span>{label}</span>
          </label>
        );
      })}
    </fieldset>
  );
});

/**
 * The planner's Points section (UI-CLEANUP, the approved mockup's Plan): its heading with Swap and Loop (and Go's
 * Tips) beside it, the search, the points, and the point tools while editing. The nearest finder and
 * Find food moved to the map's Water and Food chips (their own sheets), and Bikeshare's stations to the
 * route's "Choose a station" fold.
 */
/** Short hint lines as bullets (P8), in place of one paragraph. */
const HintLines = planScoped(function HintLines({ lines }: { lines: readonly string[] }) {
  return (
    <ul className="hint info-bullets">
      {lines.map((line) => (
        <li key={line}>{line}</li>
      ))}
    </ul>
  );
});

interface TipsBodyProps {
  /** How many points the plan has: the start-up how-to with none. */
  points: number;
  loopVias: boolean;
  accessMode: boolean;
  coverageShown: boolean;
  toggleAccessMode: (focusTools: boolean) => void;
  announce: (text: string) => void;
  /** Opens the keyboard shortcuts' sheet (Plan only, on a computer); undefined: no entry. */
  onKeys?: () => void;
}

/** The how-to, the accessibility mode's switch and the install offer: Go's Tips, and Plan's in the map's Help. */
const TipsBody = planScoped(function TipsBody({ points, loopVias, accessMode, coverageShown, announce, children }: Omit<TipsBodyProps, "onKeys" | "toggleAccessMode"> & { children?: ReactNode }) {
  // A finger as the main pointer: the tips say tap and press and hold, not click (P8).
  const touch = looksLikePhone();
  return (
    <>
      {points === 0 && <p className="hint">{t("Bike routes in DC, Maryland, Delaware, Virginia, West Virginia, most of Pennsylvania, South Jersey and Southwest Florida. No sign-in needed.")}</p>}
      {/* The start-up how-to before any point; with points, how to change them (the correctness review's N5). */}
      {/* One short line each, the phone's gestures on a phone (P8: it was one 524-character paragraph). */}
      <HintLines lines={points > 0 ? editingTips(accessMode, touch) : emptyPlanHint(loopVias, accessMode, touch)} />
      {coverageShown && <p className="hint">{t("Gray areas are outside what RouteMaker covers.")}</p>}
      <HintLines lines={infoHelp(accessMode, false, touch)} />
      <p className="hint">{t(ACCESS_HELP)}</p>
      {children}
      <InstallOffer idBase="tips-install" compact onSay={announce} />
    </>
  );
});

const AccessToggle = planScoped(function AccessToggle({ accessMode, toggleAccessMode }: Pick<TipsBodyProps, "accessMode" | "toggleAccessMode">) {
  return (
    <button type="button" className="link access-toggle" aria-pressed={accessMode} onClick={() => toggleAccessMode(false)}>
      {t(ACCESS_LABEL)}
    </button>
  );
});

/**
 * Plan's tips, in the map's Help panel (MapView's `help`; lib/mapInfo.ts), under its guides button: closed, so Help is
 * no wall of text and the map's credits stay near, with the accessibility mode's switch and Plan's keys beside them.
 */
export const PlanTips = planScoped(function PlanTips({ toggleAccessMode, onKeys, ...props }: TipsBodyProps) {
  return (
    <div className="help-tips">
      <details>
        <summary>{t("Tips")}</summary>
        <TipsBody {...props} />
      </details>
      <AccessToggle accessMode={props.accessMode} toggleAccessMode={toggleAccessMode} />
      {/* Plan's keys (lib/planKeys.ts), on a computer: "?" opens the same sheet. */}
      {onKeys && !looksLikePhone() && (
        <button type="button" className="link plan-keys-open" aria-haspopup="dialog" onClick={onKeys}>
          {t("Keyboard shortcuts")}
        </button>
      )}
    </div>
  );
});

export const PointsSection = planScoped(function PointsSection(props: PointsSectionProps) {
  const { bikeLoop, pointsHeadingRef, pointsSearchRef, points, loopVias, geoGate, searchBias, pickPlace, locateReady, locating, hereInPlan, here, locateMe, loop, loopHintId, commitDials, dials, accessMode, namer, located, removeAt, toggleExact, fronted, reorderPoint, pointWarnings, removeRefs, preset, federalPlanner, reverseButton, reverse, reverseHint, orderShown, bestOrder, orderFocused, ordering, historyHere, undo, can, redo, coverageShown, toggleAccessMode, announce, notice, noticeLive, plan, tips, setTips, tipsId, onEnterRoute, card } = props;
  const folded = card === "folded";
  const Heading = card ? "h3" : "h2";
  const massOnlyDc = isMassRide(preset) && <p className="hint mass-dc-only">{MASS_DC_ONLY}</p>;
  return (
    <section key="points" aria-labelledby="points-heading" className="points-section">
      <div id="points-body" className="points-body" hidden={folded}>
      <div className="section-head">
        <Heading id="points-heading" className={card ? "visually-hidden" : undefined} ref={pointsHeadingRef} tabIndex={-1}>
          {t("Points")}
        </Heading>
        <div className="section-tools">
          {/* Swap (Reverse), beside Points (the mockup). In a loop of a start and one stop there is nothing to reverse:
              Plan leaves it out, its reason still read below (and said by the R key). Go's is aria-disabled, not
              disabled: it stays in the Tab order with its reason as its description, and a press says the reason. */}
          {points.length >= 2 && !(plan && reverseHint) && (
            <button
              type="button"
              ref={reverseButton}
              className="secondary icon-button swap-points"
              onClick={reverse}
              aria-disabled={reverseHint ? true : undefined}
              aria-describedby={reverseHint ? "reverse-hint" : "swap-hint"}
            >
              <Icon name="swap" />
              <span>{t("Swap")}</span>
            </button>
          )}
          {/* On the ride card, its lower row has it. */}
          {loop && !card && <LoopWays loop={loop} loopHintId={loopHintId} preset={preset} dials={dials} commitDials={commitDials} />}
          {/* Undo and Redo, beside Swap and Loop (Plan streamline, Stephen 2026-10-17), where Plan's bar is not: in Plan
              the bar at the top of the map holds them on every layout, so there is one set (P10). */}
          {historyHere && (
            <button type="button" className="secondary icon-button" data-history="undo" onClick={undo} disabled={!can.undo} aria-keyshortcuts="Control+Z Meta+Z">
              {t("Undo")}
            </button>
          )}
          {historyHere && can.redo && (
            <button type="button" className="secondary icon-button" data-history="redo" onClick={redo} aria-keyshortcuts="Control+Shift+Z Meta+Shift+Z Control+Y">
              {t("Redo")}
            </button>
          )}
          {/* The how-to, behind Tips (P12). Plan's is in the map's Help. */}
          {!plan && (
            <button type="button" className="secondary icon-button tips-toggle" aria-expanded={tips} aria-controls={tipsId} onClick={() => setTips(!tips)}>
              <Icon name="info" />
              <span>{t("Tips")}</span>
            </button>
          )}
        </div>
      </div>
      {reverseHint && <p className={plan ? "visually-hidden" : "hint"} id="reverse-hint">{reverseHint}</p>}
      <span id="swap-hint" hidden>
        {t("Reverses the points: the end becomes the start.")}
      </span>
      {!plan && (
        <div id={tipsId} className="tips-body more-tips" hidden={!tips}>
          <TipsBody points={points.length} loopVias={loopVias} accessMode={accessMode} coverageShown={coverageShown} announce={announce}>
            <AccessToggle accessMode={accessMode} toggleAccessMode={toggleAccessMode} />
          </TipsBody>
        </div>
      )}
      {loop && (
        // The box's description, said and not shown: the map's lines show the way back to the start (Stephen
        // 2026-10-20: "it needs to be simpler, still a wall of text").
        <p className="visually-hidden loop-hint" id={loopHintId}>
          {loop.hint}
        </p>
      )}
      {/* Plan streamline (Stephen 2026-10-17): From, the points, To, and Add a stop with Best order beside it, each box
          with one job, in place of one search box and its Start / Destination / Stop choice. The boxes stay open with
          a route shown, so more stops can be added by search (Stephen 2026-10-14). */}
      <PointBoxes
        preset={preset}
        pointsSearchRef={pointsSearchRef}
        points={points}
        loopVias={loopVias}
        geoGate={geoGate}
        searchBias={searchBias}
        pickPlace={pickPlace}
        locateReady={locateReady}
        locating={locating}
        locateNote={hereInPlan && here ? approximateHint(here.accuracyM) : ""}
        locateMe={locateMe}
        accessMode={accessMode}
        namer={namer}
        located={located}
        removeAt={removeAt}
        toggleExact={toggleExact}
        fronted={fronted}
        reorderPoint={reorderPoint}
        pointWarnings={pointWarnings}
        removeRefs={removeRefs}
        orderShown={orderShown}
        bestOrder={bestOrder}
        orderFocused={orderFocused}
        ordering={ordering}
        onEnterRoute={onEnterRoute}
      />
      {/* What to do after the start, said where it plans and not shown (as the empty plan's line): the Points list and
          the map show it. In accessibility mode it shows, with its Map tools way in. */}
      {points.length === 1 && <p className={accessMode ? "hint" : "visually-hidden"}>{loneStartHint(loopVias, accessMode)}</p>}
      {bikeLoop}
      {/* Only when there is something to fix: a stop between the start and the end (the 2026-10-29 review). */}
      {/* Mass Ride planning covers DC only for now (OWNER-DECISIONS 418), in words beside the gray map. */}
      {!folded && massOnlyDc}
      {federalPlanner}
      </div>
      {/* Never folded away: where Mass Rides plan, a point's warning, and the notice under them. */}
      {folded && massOnlyDc}
      {folded &&
        pointWarnings.map(
          (warning, i) =>
            warning && (
              <p key={i} className="notice">
                {pointNoted(namePoints(points, VIA_MARKS.isVia, loopVias)[i], i, warning)}
              </p>
            ),
        )}
      {/* Always rendered, empty when there is no notice: a live region that is created already holding
          its text is often not spoken (VoiceOver with Safari, NVDA with Firefox). */}
      <p className={notice ? "notice" : "notice notice-empty"} role={noticeLive ? "status" : undefined}>
        {notice ?? ""}
      </p>
      <IosLocationHelp notice={notice} />
    </section>
  );
});

type PointBoxesProps = Pick<
  PointsSectionProps,
  | "preset"
  | "pointsSearchRef"
  | "points"
  | "loopVias"
  | "geoGate"
  | "searchBias"
  | "pickPlace"
  | "locateReady"
  | "locating"
  | "locateMe"
  | "accessMode"
  | "namer"
  | "located"
  | "removeAt"
  | "toggleExact"
  | "fronted"
  | "reorderPoint"
  | "pointWarnings"
  | "removeRefs"
  | "orderShown"
  | "bestOrder"
  | "orderFocused"
  | "ordering"
  | "onEnterRoute"
> & {
  /** What "Use my location" adds under its button once a point is the rider's location (approximate), or "". */
  locateNote: string;
};

/**
 * Plan's points as a form (Plan streamline, Stephen 2026-10-17): From, the points (each start and destination with
 * Change), To, and Add a stop with Best order beside it; each box has one job, in place of one search box and its
 * Start / Destination / Stop choice. It keeps which point a Change opened a box for; App keeps the plan.
 */
const PointBoxes = planScoped(function PointBoxes(props: PointBoxesProps) {
  const { preset, pointsSearchRef, points, loopVias, geoGate, searchBias, pickPlace, locateReady, locating, locateNote, locateMe, accessMode, namer, located, removeAt, toggleExact, fronted, reorderPoint, pointWarnings, removeRefs, orderShown, bestOrder, orderFocused, ordering, onEnterRoute } = props;
  // Each stop's grip (lib/pointMover.ts): drag, the arrows, or a press for Up and Down. Only the stops move, as with
  // Best order: the start and the end stay, and a via point goes with the stop it leads to (App.tsx reorderPoint).
  const slots = namePoints(points, VIA_MARKS.isVia, loopVias).flatMap((n, i) => (n.role === "stop" ? [i] : []));
  const mover = usePointMover(slots, (from, to, by) => reorderPoint(slots[from], slots[to], by), points);
  // A point that is the rider's location is named so, as Go's route card names it, not by its coordinates.
  const names = {
    name: (point: LonLat) => (located.includes(point) ? { name: YOUR_LOCATION, label: YOUR_LOCATION } : namer.name(point)),
  };
  // The point a "Change" opened a box for (the start or the destination), until a pick, Escape or a removal.
  const [changing, setChanging] = useState<"from" | "to" | null>(null);
  const boxRefs = { from: useRef<HTMLInputElement | null>(null), to: useRef<HTMLInputElement | null>(null), add: useRef<HTMLInputElement | null>(null) };
  useEffect(() => {
    if (changing) boxRefs[changing].current?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the refs are stable
  }, [changing]);
  // A pick puts its box away (From once there is a start, To once there is a destination): the focus goes on to the
  // next box shown, as a form's does, so a keyboard or screen reader is not left on the page.
  const afterPick = useRef<"from" | "to" | "add" | null>(null);
  const hasEnd = !loopVias && points.length >= 2;
  useEffect(() => {
    // The point being changed went (Remove, Undo, Clear): its box goes with it.
    if ((changing === "from" && points.length === 0) || (changing === "to" && !hasEnd)) setChanging(null);
  }, [changing, points.length, hasEnd]);
  const showFrom = points.length === 0 || changing === "from";
  const showTo = !showFrom && !loopVias && (points.length === 1 || changing === "to");
  const showAdd = !showFrom && !showTo && (loopVias ? points.length >= 1 : points.length >= 2);
  useEffect(() => {
    const from = afterPick.current;
    if (from === null) return;
    afterPick.current = null;
    const active = document.activeElement;
    if (active && active !== document.body && active.isConnected) return;
    const next = showTo ? boxRefs.to : showAdd ? boxRefs.add : showFrom ? boxRefs.from : null;
    next?.current?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per pick, after the plan it made
  }, [points]);
  const full = points.length >= maxPointsFor(preset);
  const placeName = (index: number) => (points[index] ? (names.name(points[index])?.name ?? "a point on the map") : undefined);
  const search = (variant: "from" | "to" | "add") => (
    <PlaceSearch
      key={variant}
      variant={variant}
      pointCount={points.length}
      loop={loopVias}
      full={full}
      gate={geoGate}
      bias={searchBias}
      // Places found nearest the start first, with their distances (P2); none before there is a start.
      origin={() => points[0]}
      current={variant === "from" && changing === "from" ? placeName(0) : variant === "to" && changing === "to" ? placeName(points.length - 1) : undefined}
      inputRef={boxRefs[variant]}
      onEmptyEnter={variant === "add" ? onEnterRoute : undefined}
      onDismiss={
        variant === changing
          ? () => {
              // Escape on the empty box puts it away; the focus goes back to that point's row (its Remove).
              const index = variant === "from" ? 0 : points.length - 1;
              setChanging(null);
              window.setTimeout(() => removeRefs.current[index]?.focus(), 0);
            }
          : undefined
      }
      onPick={(place, choice) => {
        setChanging(null);
        afterPick.current = variant;
        pickPlace(place, choice);
      }}
      // "Use my location" beside the box a plan needs (From and To); Add a stop has "Your location" in its list. An
      // empty plan's From too: a phone's sheet shows it, and "Start at current location" (PlanPanel) is below the screen.
      locate={{
        support: locateReady,
        busy: locating,
        note: locateNote,
        listOnly: variant === "add",
        onLocate: (choice) => {
          setChanging(null);
          afterPick.current = variant;
          void locateMe(choice);
        },
      }}
    />
  );
  // A Change opens its box in that point's row (edit-route redesign, Stephen 2026-10-18), not above the list.
  const editing = changing === "from" && points.length > 0 ? 0 : changing === "to" && hasEnd ? points.length - 1 : null;
  return (
    <div id="points-search" ref={pointsSearchRef} className="points-controls plan-points">
      {showFrom && editing === null && search("from")}
      {points.length === 0 ? (
        // Shown in accessibility mode (its Map tools way in); otherwise it is in the map's info panel (lib/mapInfo.ts,
        // Stephen 2026-10-19), and a screen reader still hears it here, where it plans. Not shown for a loop either,
        // now that Plan starts as one (Stephen 2026-10-20: "it needs to be simpler").
        <p className={accessMode ? "hint" : "visually-hidden"}>{searchLede(loopVias, accessMode)}</p>
      ) : (
        <PointsList
          rows={pointRows(points, names, loopVias, VIA_MARKS.isVia)}
          onRemove={removeAt}
          warnings={pointWarnings}
          mover={mover}
          slots={slots}
          exact={toggleExact ? { isExact: (index) => VIA_MARKS.isExact(points[index]), shown: (index) => VIA_MARKS.isExact(points[index]) || !!fronted?.(points[index]), onToggle: toggleExact } : null}
          removeRef={(index, button) => {
            removeRefs.current[index] = button;
          }}
          // A second press puts the box away again (as Escape in the empty box does).
          onChange={(index) => setChanging((now) => (now === (index === 0 ? "from" : "to") ? null : index === 0 ? "from" : "to"))}
          changeable={(index) => index === 0 || (!loopVias && index === points.length - 1 && points.length >= 2)}
          editor={
            editing === null
              ? null
              : {
                  index: editing,
                  node: (
                    <div className="point-editor">
                      {search(changing === "from" ? "from" : "to")}
                      {/* The way out on a touch screen (Escape on a keyboard): the row's place and Remove come back. */}
                      <button
                        type="button"
                        className="link point-cancel"
                        onClick={() => {
                          setChanging(null);
                          window.setTimeout(() => removeRefs.current[editing]?.focus(), 0);
                        }}
                      >
                        {t("Cancel")}
                      </button>
                    </div>
                  ),
                }
          }
        />
      )}
      {showTo && editing === null && search("to")}
      {showAdd && (
        <div className="add-stop-row">
          {/* A full plan: the reason in place of the box, whose pick could add nothing (Best order still works). */}
          {full ? <p className="hint">{t("The route is full. Remove a point to add a stop.")}</p> : search("add")}
          {/* Best order (OWNER-DECISIONS 449), beside Add a stop (Stephen 2026-10-17), with two or more stops to order;
              aria-disabled while the order is found (the focus stays on it, a press says it is still working),
              with the same label, so the row does not reflow under a finger. */}
          {orderShown && (
            <button
              type="button"
              className="secondary best-order"
              onClick={() => void bestOrder()}
              onFocus={() => (orderFocused.current = true)}
              onBlur={(event) => {
                // Only a move to another element clears the mark: a blur from the button's own removal
                // has none, so App's effect moves the focus (and only if it is on nothing).
                if (event.relatedTarget) orderFocused.current = false;
              }}
              aria-disabled={ordering ? true : undefined}
            >
              {BEST_ORDER_LABEL}
            </button>
          )}
        </div>
      )}
    </div>
  );
});

export interface RideSectionProps {
  preset: PresetId;
  dials: Dials;
  choosePreset: (id: PresetId, next: Dials) => void;
  commitDials: (next: Dials) => void;
  /** The route shown (its resolved "now"), or null. */
  route: RouteResponse | null;
  /** Plan: the ride type's own button, first. Go's popup lists the ride types itself (RideTypePopup.tsx). */
  typeCard: boolean;
  /** The rider's riding speed in whole mph, or null for the ride type's own (lib/ridingSpeed.ts). */
  ridingSpeed?: RidingSpeedControl;
  /** Leave out the Target distance dial: Plan's Loop by distance box is the distance control then (BikeLoopPicker). */
  hideTarget?: boolean;
  /** Offer Leave at, a day and start time (lib/startTime.ts): Plan only. */
  startTime?: boolean;
  /** Offer Mountain Bike's ATV trails switch (the owner, 2026-12-24): Plan only, so Go stays simple. */
  atvTrails?: boolean;
  /**
   * Plan and Go (the owner, 2026-11-20: "Have it pop out to all ride parameters"; 2026-11-21: "just have the same control
   * popout for both"): Adjust opens every ride setting in a popup, with Waiting at lights and stops and Turns at
   * junctions among them. Without it, the settings open under the line, without those two.
   */
  popout?: boolean;
  /** What Go starts on: the ride type list's "Go starts on" select (lib/rideTypeCards.ts GoStartsOn). */
  go?: GoDefault;
  /** False while the section is out of sight (Go's Ride sheet closed): the popup closes with it. */
  shown?: boolean;
  /** Done (and a save) also does this: Go closes its Ride sheet, so one press lands back on the route. */
  onDone?: () => void;
  /** The page's status line: Create custom's "Saved as …", as its screen closes. */
  onSaid?: (text: string) => void;
  /** Go: the ride type popup's Settings, or the climb figure (at the Hills slider), asks for the settings. */
  ask?: { n: number; dial?: string };
  /** At the end of the settings (Go's Start ride). */
  end?: ReactNode;
  /** Plan on a phone, a setting changed since the route was drawn: Done reads Update route (lib/sidebarParts.ts RideSettings). */
  onUpdate?: (() => void) | null;
  /** Plans the route shown again, after Use this in the ride types (RideTypePicker.tsx); null with none planned. */
  onReroute?: ((id: PresetId, dials: Dials) => void) | null;
  /** On Plan's ride card (RideCard.tsx): the two buttons are its parts, in a few words. */
  card?: boolean;
}

/**
 * The ride type's button, which opens the ride types at once, and the Ride settings line, which opens every dial
 * (OWNER-DECISIONS 312; edit-route redesign, Stephen 2026-10-18: one press to the ride types, not Edit then Change).
 */
export const RideSection = planScoped(function RideSection(props: RideSectionProps) {
  const { preset, dials, choosePreset, commitDials, route, typeCard, ridingSpeed, hideTarget, startTime, atvTrails, popout, shown, go, onDone, onSaid, ask, end, onUpdate, onReroute, card } = props;
  const ownList = useOwnRideTypes().list;
  // The rider's own ride type this is, if any (lib/ownRideTypes.ts): the popup is named for it.
  const matching = matchingOwn(ownList, preset, dials);
  const opens = useSettingsRequests();
  const presetsSection = typeCard ? (
    <TripSpeedInUse.Provider key="presets" value={ridingSpeed ? { ride: rideIdOf(preset, dials), mph: ridingSpeed.mph } : null}>
      <RideTypePicker preset={preset} dials={dials} onChoose={choosePreset} onReroute={onReroute} go={go} card={card} />
    </TripSpeedInUse.Provider>
  ) : null;
  // The ride type's own settings, under its button; not on the folded ride card, whose parts are one row.
  const upFront = typeCard && !card;
  // Shown there, the target distance is not said again as a chip.
  const said = upFront && !hideTarget && (runs(preset) || offersTargetDistance(preset, dials.stress)) ? { ...dials, targetDistanceM: undefined } : dials;
  const typePart = (
    <>
      {presetsSection}
      {upFront && <RideTypeSettings preset={preset} dials={dials} onCommit={commitDials} hideTarget={hideTarget} ridingSpeed={ridingSpeed} />}
    </>
  );
  return (
    <RideSettings key="presets" summary={settingsSummary(preset, said)} spoken={settingsSummarySpoken(preset, said)} typeCard={typePart} popout={popout ? { title: t("Ride settings: {type}", { type: matching ? matching.name : presetLabel(rideIdOf(preset, dials)) }), shown, openSignal: opens, onDone, ask, end, onUpdate, short: card ? settingsShort(preset, dials) : undefined } : undefined}>
      {/* Create custom's name first, then the settings it names (intuitiveness review, Stephen 2026-11-21). */}
      {popout && <SaveOwnRideType preset={preset} dials={dials} matching={matching} create onSaid={onSaid} />}
      <DialsPanel
        preset={preset}
        dials={dials}
        onCommit={commitDials}
        resolvedWhen={route?.dials?.when ?? null}
        ridingSpeed={ridingSpeed}
        hideTarget={hideTarget}
        startTime={startTime}
        atvTrails={atvTrails}
        stopsAndTurns={popout}
        advanced={popout ? <ShareSettings preset={preset} dials={dials} matching={matching} onLoad={choosePreset} /> : undefined}
      />
      {/* Go's settings (the owner's pick, 2026-12-23); in Plan it ends the ride type dialog's More rides. */}
      {ask && go && <GoStartsOn go={go} own={ownList} id="ride-settings-go" />}
      {popout && <SaveOwnRideType preset={preset} dials={dials} matching={matching} />}
    </RideSettings>
  );
});
