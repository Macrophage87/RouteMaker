/**
 * The ride type's sliders, the ride time and Cargo Bike's load, as one panel
 * section of its own (kept out of App.tsx, which another lane is changing).
 *
 * A slider moves freely while it is held and plans only when it is let go:
 * the pointer lifted, a key released, the focus gone. The scheduler folds
 * what arrives close together into one request (routeScheduler.ts), so a
 * rider pressing an arrow key ten times plans once, not ten times; the keys
 * also wait for a short rest before they count as let go (lib/settle.ts), so
 * a screen reader hears one route, not one for each step.
 *
 * A slider's name is its label alone, and its words are its value (its
 * aria-valuetext): read once each, not "Traffic Calmest: ..." and then the
 * same words again (a11y review of integrate-2). The note under it is its
 * description.
 */
import { InfoButton, SettingRow, SettingSelect } from "./SettingRow.tsx";
import { SPEED_LABEL, ownSpeedMph, speedSliderView, takesRiderSpeed, type RidingSpeedControl } from "./lib/ridingSpeed.ts";
import { createContext, useContext, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { onFoot, rideIdOf, runs, type PresetId } from "./lib/presets.ts";
import { AvoidStairsSwitch } from "./AvoidStairsSwitch.tsx";
import { RunPaceSelect } from "./RunPaceSelect.tsx";
import { RIDE_SIZE_DEFAULT, WHENS, fitRideSize, fitSharpTurnWeight, fitWaitWeight, offersAtvTrails, rideSizeOf, fitTurnSeconds, fitBendWeight, turnSecondsOf, waitWeightOf, type Dials, type When } from "./lib/dials.ts";
import {
  MTB_LEVEL_OPTIONS,
  MTB_PREFERRED_LEGEND,
  isMtb,
  mtbLevelOf,
  mtbPreferredClamped,
  mtbPreferredOf,
  withMtbPreferred,
} from "./lib/mtbMode.ts";
import { HARDEST_TRAIL_ABOUT, HARDEST_TRAIL_LABEL, hardestTrailView, ATV_TRAILS_ABOUT, ATV_TRAILS_INFO, ATV_TRAILS_LABEL, ATV_TRAILS_WAIT, RIDE_SIZE_LABEL, TURNS_LABEL, BENDS_LABEL, WAITS_LABEL, panelView, parseRunTarget, parseTarget, runHillsView, type SliderView, type SurfaceView, type TargetView } from "./lib/dialsPanel.ts";
import { useAtvTrailsWait } from "./lib/atvTrails.ts";
import { Debounce, KEY_SETTLE_MS } from "./lib/settle.ts";
import { RideSettingsOpen } from "./lib/sidebarParts.ts";
import { SURFACE_ABOUT, SURFACE_LABEL, withSurface } from "./lib/surface.ts";
import { t } from "./lib/i18n.ts";
import { defaultStart, fitStart, startBounds, startBox, startMs } from "./lib/startTime.ts";
import { Bullets } from "./lib/bullets.ts";
import { planScoped } from "./lib/planScope.ts";

/** Walk and Walk + 🚆🚌 in the sliders' place: a walk is planned on foot, not by traffic or hills. */
export const ON_FOOT_DIALS_NOTE = (): string => t("Walks keep to sidewalks, paths and crosswalks.");

interface Props {
  preset: PresetId;
  dials: Dials;
  onCommit: (dials: Dials) => void;
  /** What "Now" came to on the last route: one of the three settings. */
  resolvedWhen?: When | null;
  /** The rider's own riding speed (lib/ridingSpeed.ts): kept apart from the dials, never in the link. */
  ridingSpeed?: RidingSpeedControl;
  /** Leave out the Target distance dial (Plan's Loop by distance box is showing: one distance control). */
  hideTarget?: boolean;
  /** Offer Leave at, a day and start time (lib/startTime.ts): Plan only (the owner, 2026-11-13), not the docks' ride types. */
  startTime?: boolean;  /**
   * Offer Waiting at lights and stops and Turns at junctions (the owner, 2026-11-20): Plan's Ride settings popout only, so Go
   * keeps one control per feature.
   */
  stopsAndTurns?: boolean;
  /** At the foot of the Advanced fold (stopsAndTurns only): sharing ride settings (SaveOwnRideType.tsx). */
  advanced?: ReactNode;
  /** Offer Mountain Bike's ATV trails switch (the owner, 2026-12-24): Plan only, so Go stays simple. */
  atvTrails?: boolean;
}

/**
 * The Ride settings popup's compact rows (the owner, 2026-11-21: "See if you can scale it down so less scrolling"): a
 * slider's note goes behind its (i) instead of under it.
 */
const Compact = createContext(false);

export const Slider = planScoped(function Slider(props: {
  label: string;
  /** Names the slider for code that goes to it (Go's climb figure opens Hills, P3). */
  dial?: string;
  /** What its (i) is about, read in the button's name ("About traffic"). */
  about: string;
  view: SliderView;
  value: number;
  onDraft: (value: number) => void;
  /** Let go: `settle` for a key, which waits for the keys to rest. */
  onRelease: (settle: boolean) => void;
  /** A button in the place of the middle end, so the slider takes no more room; the focus then goes to the slider. */
  action?: { label: string; press: () => void };
}) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const nameId = `${id}-name`;
  const noteId = `${id}-note`;
  const saidId = `${id}-said`;
  const infoId = `${id}-info`;
  const [info, setInfo] = useState(false);
  const { view } = props;
  const [low, middle, high] = view.ends;
  const compact = useContext(Compact);
  // P10: one (i) per row, where there is more than the line shows: the note in full, then the detail. Compact, the
  // note itself goes behind the (i) too.
  const noteBehind = compact && Boolean(view.note) && !view.noteSaid;
  const more = Boolean(view.noteSaid || view.how || noteBehind);
  return (
    <div className="dial" data-dial={props.dial}>
      <div className="dial-head">
        <label htmlFor={id} className="dial-label">
          <span id={nameId}>{props.label}</span>
          <span className="dial-now" aria-hidden="true">
            {view.words}
          </span>
        </label>
        {more && <InfoButton open={info} onToggle={() => setInfo(!info)} controls={infoId} about={props.about} />}
      </div>
      <input
        ref={input}
        id={id}
        type="range"
        min={view.min}
        max={view.max}
        step={view.step ?? 5}
        value={view.scale ? view.scale.toSlider(props.value) : props.value}
        aria-labelledby={nameId}
        aria-valuetext={view.spoken ?? view.words}
        aria-describedby={view.noteSaid ? saidId : view.note ? noteId : undefined}
        disabled={view.disabled}
        onChange={(event) => {
          const position = Number(event.target.value);
          props.onDraft(view.scale ? view.scale.fromSlider(position) : position);
        }}
        onPointerUp={() => props.onRelease(false)}
        onKeyUp={() => props.onRelease(true)}
        onBlur={() => props.onRelease(false)}
      />
      <div className="dial-ends">
        <span aria-hidden="true">{low}</span>
        {props.action ? (
          <button
            type="button"
            className="link"
            aria-describedby={nameId}
            onClick={() => {
              props.action?.press();
              input.current?.focus();
            }}
          >
            {props.action.label}
          </button>
        ) : (
          <span aria-hidden="true">{middle}</span>
        )}
        <span aria-hidden="true">{high}</span>
      </div>
      {/* The short line is shown; where it is a short form, the full sentence (behind the (i)) is the one read. */}
      {view.note && !compact && (
        <p className="hint" id={noteId} aria-hidden={view.noteSaid ? "true" : undefined}>
          {view.note}
        </p>
      )}
      {more && (
        <DialInfo id={infoId} open={info}>
          {noteBehind && view.note && <Bullets id={noteId} text={view.note} />}
          {view.noteSaid && <Bullets id={saidId} text={view.noteSaid} />}
          {view.how && <Bullets text={view.how} />}
        </DialInfo>
      )}
    </div>
  );
});

/**
 * Riding speed as a slider (the owner, 2026-11-21: "Maybe put speed on a slider too"), 6 to 30 mph, standing at the ride
 * type's default (the rider's, else its `own`) until moved. It moves freely while held and is set when let go, as the
 * other sliders plan. Moved off the default, its button takes the place of the default's name.
 */
const SpeedSlider = planScoped(function SpeedSlider({ speed, own }: { speed: RidingSpeedControl; own: number }) {
  const [draft, setDraft] = useState<number | null>(speed.mph);
  useEffect(() => setDraft(speed.mph), [speed.mph]);
  const settle = useRef<Debounce | null>(null);
  const save = speed.onSave;
  const commit = (value: number | null) => {
    if (value !== speed.mph) speed.onChange(value);
  };
  return (
    <Slider
      label={SPEED_LABEL()}
      dial="speed"
      about="riding speed"
      view={speedSliderView(draft, own, speed.saved)}
      value={draft ?? own}
      action={save && draft !== speed.saved ? { label: t("Make default for this ride type"), press: () => save(draft) } : undefined}
      onDraft={(position) => setDraft(position === own ? null : position)}
      onRelease={(keys) => {
        settle.current ??= new Debounce(KEY_SETTLE_MS);
        const value = draft;
        if (keys) settle.current.later(() => commit(value));
        else settle.current.now(() => commit(value));
      }}
    />
  );
});

/**
 * What a row's (i) opens (P10: one (i) per row, in Settings' style, in place of each detail disclosure): the
 * detail a description would be too long for (the a11y review's N1), read when opened, not on every focus. It
 * stays in the page while hidden, so a description that points into it is still read.
 */
const DialInfo = planScoped(function DialInfo({ id, open, children }: { id: string; open: boolean; children: ReactNode }) {
  return (
    <div id={id} className="hint setting-info dial-info" hidden={!open}>
      {children}
    </div>
  );
});

/**
 * An optional number the rider types, in US units (OWNER-DECISIONS 256, 264): it plans
 * when they leave the field or press Enter, never on each key, so a screen reader
 * hears one route. Empty is the default. An entry the planner will not take is said
 * in words under the field, and the field is marked invalid, not only coloured.
 *
 * The rule is said as well as shown (the a11y review's SF3): its paragraph is an
 * assertive live region that is always in the page, empty while the entry is fine,
 * so a screen reader speaks the rule when it is filled, whether the rider pressed
 * Enter (the focus stays in the field) or moved on with Tab. The same bad entry
 * twice is said twice (the trailing no-break space that alternates is not read).
 */
const NumberDial = planScoped(function NumberDial(props: {
  label: string;
  value: string;
  rule: string;
  hint: string;
  how?: string;
  /** What its (i) is about, read in the button's name. */
  about: string;
  parse: (text: string) => number | undefined | null;
  onCommit: (value: number | undefined) => void;
  /** One line (RideTypeSettings): the field beside its name, the hint behind the (i) with the detail. */
  line?: boolean;
}) {
  const id = useId();
  const hintId = `${id}-hint`;
  const ruleId = `${id}-rule`;
  const infoId = `${id}-info`;
  const [info, setInfo] = useState(false);
  const [text, setText] = useState(props.value);
  const [bad, setBad] = useState(0);
  useEffect(() => {
    setText(props.value);
    setBad(0);
  }, [props.value]);
  const commit = () => {
    const parsed = props.parse(text);
    if (parsed === null) {
      setBad((n) => n + 1);
      return;
    }
    setBad(0);
    if (props.parse(props.value) !== parsed) props.onCommit(parsed);
  };
  const input = (
    <input
      id={id}
      type="text"
      inputMode="decimal"
      value={text}
      placeholder={t("Default")}
      aria-describedby={bad ? `${hintId} ${ruleId}` : hintId}
      aria-invalid={bad > 0 || undefined}
      onChange={(event) => setText(event.target.value)}
      onBlur={commit}
      onKeyDown={(event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          commit();
        }
      }}
    />
  );
  const hint = (
    <p className="hint" id={hintId}>
      {props.hint}
    </p>
  );
  return (
    <div className="dial">
      <div className="dial-head">
        <label htmlFor={id} className="dial-label">
          <span>{props.label}</span>
        </label>
        {props.line && input}
        {props.how && <InfoButton open={info} onToggle={() => setInfo(!info)} controls={infoId} about={props.about} />}
      </div>
      {!props.line && input}
      {!props.line && hint}
      <p className={bad ? "notice dial-rule" : "dial-rule"} id={ruleId} aria-live="assertive">
        {bad ? `${props.rule}${bad % 2 === 0 ? "\u00a0" : ""}` : ""}
      </p>
      {props.how && (
        <DialInfo id={infoId} open={info}>
          {props.line && hint}
          <Bullets text={props.how} />
        </DialInfo>
      )}
    </div>
  );
});

/** What When changes, in full, behind its (i). */
const WHEN_HOW = (): string =>
  t("On weekends, roads closed to cars, such as Beach Drive in Montgomery County and Sligo Creek Parkway, plan as paths. With e-bike rules, on roads only, or on a mass ride, they count as paths in the breakdown only. Crossing a busy road counts more at rush hour, less on weekends and at night. Night is 9 PM to 7 AM, every day. Junction warnings say when the time changed them.");

/** Leave at, behind the same (i), in Plan only. */
const START_HOW = (): string => t("Leave at: plans with that day's closures, transit times and daylight.");

function whenLabel(when: When): string {
  return WHENS.find((option) => option.id === when)?.label ?? when;
}

/** The dials with one optional number set, or taken off the object where it is empty. */
function withField(dials: Dials, key: "targetDistanceM", value: number | undefined): Dials {
  const next: Dials = { ...dials };
  if (value === undefined) delete next[key];
  else next[key] = value;
  return next;
}

/** The dials with the rider's wait weight, taken off the object at the ride type's own (so the link stays as it was). */
export function withWaitWeight(dials: Dials, preset: PresetId, weight: number): Dials {
  const next: Dials = { ...dials };
  const fitted = fitWaitWeight(preset, weight);
  if (fitted === undefined) delete next.waitWeight;
  else next.waitWeight = fitted;
  return next;
}

/** The dials with a turn counted as `seconds`, in place of an older link's Fewer turns and Sharp turns. */
export function withTurnSeconds(dials: Dials, preset: PresetId, seconds: number): Dials {
  const { fewerTurns: _f, sharpTurnWeight: _s, turnSeconds: _t, ...next } = dials;
  const fitted = fitTurnSeconds(preset, seconds);
  return fitted === undefined ? next : { ...next, turnSeconds: fitted };
}

/** The dials with sharp bends weighed, off the object at 0. */
export function withBendWeight(dials: Dials, preset: PresetId, weight: number): Dials {
  const { bendWeight: _b, ...next } = dials;
  const fitted = fitBendWeight(preset, weight);
  return fitted === undefined ? next : { ...next, bendWeight: fitted };
}

/** The dials with ATV trails on, or taken off the object when off (absent is off). */
function withAtvTrails(dials: Dials, on: boolean): Dials {
  const next: Dials = { ...dials };
  if (on) next.atvTrails = true;
  else delete next.atvTrails;
  return next;
}

/** The dials with a ride size, the default taken off the object (so the link stays as it was). */
function withRideSize(dials: Dials, riders: number): Dials {
  const next: Dials = { ...dials };
  const fitted = fitRideSize(riders);
  if (fitted === undefined || fitted === RIDE_SIZE_DEFAULT) delete next.rideSize;
  else next.rideSize = fitted;
  return next;
}

interface MtbClamp {
  said: string;
  key: string;
}
const mtbKeyOf = (preset: PresetId, dials: Dials): string => `${preset}:${mtbLevelOf(dials)}:${mtbPreferredOf(dials)}`;

/**
 * What lowering the hardest trail level did to the preferred one, said politely (never a silent clamp),
 * with the ride type and levels it was said of: a change from outside the panel (a link, a ride type, a
 * reset) clears it, so it never speaks of levels no longer shown.
 */
function useMtbClamp(preset: PresetId, dials: Dials): [string, (clamp: MtbClamp | null) => void] {
  const key = mtbKeyOf(preset, dials);
  const [clamp, setClamp] = useState<MtbClamp | null>(null);
  useEffect(() => {
    if (clamp && clamp.key !== key) setClamp(null);
  }, [key, clamp]);
  return [clamp?.key === key ? clamp.said : "", setClamp];
}

/**
 * The Surface picker (lib/surface.ts), or nothing on a ride type without one. `label` and `about` rename it where it
 * is Mountain Bike's hardest trail alone (lib/dialsPanel.ts hardestTrailView).
 */
const SurfaceRow = planScoped(function SurfaceRow({ preset, dials, view, onCommit, onClamp, label = SURFACE_LABEL(), about = SURFACE_ABOUT }: { preset: PresetId; dials: Dials; view: SurfaceView | null; onCommit: (dials: Dials) => void; onClamp: (clamp: MtbClamp | null) => void; label?: string; about?: string }) {
  const infoId = useId();
  if (!view) return null;
  return (
    <SettingRow
      infoId={infoId}
      about={about}
      className="surface"
      info={
        <ul className="setting-info-list">
          {view.info.map(([name, hint]) => (
            <li key={name}>{`${name}: ${hint}`}</li>
          ))}
        </ul>
      }
    >
      <SettingSelect
        label={label}
        value={view.value}
        options={view.options}
        onChange={(surface) => {
          const next = withSurface(preset, dials, surface);
          // Mountain Bike: a lower hardest level lowers the preferred one, said politely (never a silent clamp).
          const said = isMtb(preset) && next.mtbLevel !== 0 ? mtbPreferredClamped(dials, next) : null;
          onClamp(said ? { said, key: mtbKeyOf(preset, next) } : null);
          onCommit(next);
        }}
        describedBy={infoId}
      />
    </SettingRow>
  );
});

/**
 * The ride type's own settings, under its button on Plan's main page (the owner, 2027-01-01: "like for trailmaxxing
 * where there's a distance target, or mountain bike where there's a max riding level, include that in the main page"):
 * Target distance, Mountain Bike's hardest trail (Surface's trail choices), Mass Ride's size, Cargo's electric assist, and
 * last the riding speed (the owner, the same day: "add an anticipated riding speed to the planner interface"). The other
 * settings stay behind Adjust, whose screen still holds these too. Nothing for a ride type with none.
 */
export const RideTypeSettings = planScoped(function RideTypeSettings({ preset, dials, onCommit, hideTarget, ridingSpeed }: Pick<Props, "preset" | "dials" | "onCommit" | "hideTarget" | "ridingSpeed">) {
  const [riders, setRiders] = useState(rideSizeOf(dials));
  useEffect(() => setRiders(rideSizeOf(dials)), [dials]);
  const latest = useRef({ riders, dials, onCommit });
  latest.current = { riders, dials, onCommit };
  const keys = useRef(new Debounce(KEY_SETTLE_MS));
  useEffect(() => () => keys.current.cancel(), []);
  const commitRiders = () => {
    const now = latest.current;
    if (now.riders !== rideSizeOf(now.dials)) now.onCommit(withRideSize(now.dials, now.riders));
  };
  const [clampSaid, setClamp] = useMtbClamp(preset, dials);
  const view = panelView(preset, dials, withRideSize(dials, riders));
  const target = hideTarget ? null : view.target;
  // With Keep to roads on there is no trail to choose; the Ride settings line says "roads only".
  const mtb = isMtb(preset) && !dials.trailsOff;
  const speed = ridingSpeed && takesRiderSpeed(preset) ? ridingSpeed : null;
  if (!target && !mtb && !view.rideSize && !view.assistToggle && !speed) return null;
  return (
    <Compact.Provider value>
      <div className="dials ride-type-settings">
        {view.assistToggle && <AssistToggle dials={dials} onCommit={onCommit} />}
        {mtb && <SurfaceRow preset={preset} dials={dials} view={hardestTrailView(view.surface)} label={HARDEST_TRAIL_LABEL()} about={HARDEST_TRAIL_ABOUT} onCommit={onCommit} onClamp={setClamp} />}
        {mtb && (
          <p className="hint mtb-preferred-said" role="status">
            {clampSaid}
          </p>
        )}
        {view.rideSize && (
          <Slider
            label={RIDE_SIZE_LABEL()}
            about="ride size"
            view={view.rideSize}
            value={riders}
            onDraft={setRiders}
            onRelease={(settle) => (settle ? keys.current.later(commitRiders) : keys.current.now(commitRiders))}
          />
        )}
        {target && <TargetDial preset={preset} dials={dials} view={target} onCommit={onCommit} line />}
        {speed && <SpeedSlider key={rideIdOf(preset, dials)} speed={speed} own={ownSpeedMph(preset, dials.assist)} />}
      </div>
    </Compact.Provider>
  );
});

const AssistToggle = planScoped(function AssistToggle({ dials, onCommit }: Pick<Props, "dials" | "onCommit">) {
  return (
    <label className="toggle">
      <input type="checkbox" checked={dials.assist} onChange={(event) => onCommit({ ...dials, assist: event.target.checked })} />
      {t("Electric assist")}
    </label>
  );
});

const TargetDial = planScoped(function TargetDial({ preset, dials, view, onCommit, line }: Pick<Props, "preset" | "dials" | "onCommit"> & { view: TargetView; line?: boolean }) {
  return (
    <NumberDial
      key={preset}
      label={view.label}
      value={view.value}
      rule={view.rule}
      hint={view.hint}
      how={view.how}
      about="target distance"
      parse={runs(preset) ? parseRunTarget : parseTarget}
      onCommit={(targetDistanceM) => onCommit(withField(dials, "targetDistanceM", targetDistanceM))}
      line={line}
    />
  );
});

export const DialsPanel = planScoped(function DialsPanel({ preset, dials, onCommit, resolvedWhen, ridingSpeed, hideTarget, startTime, stopsAndTurns, advanced, atvTrails }: Props) {
  const [draft, setDraft] = useState(dials);
  useEffect(() => setDraft(dials), [dials]);
  // The latest of each, for a release that runs after the keys rest.
  const latest = useRef({ draft, dials, onCommit });
  latest.current = { draft, dials, onCommit };
  const keys = useRef(new Debounce(KEY_SETTLE_MS));
  useEffect(() => () => keys.current.cancel(), []);
  const commitDraft = () => {
    const { draft: now, dials: was, onCommit: commit } = latest.current;
    if (now.stress !== was.stress || now.hills !== was.hills || now.rideSize !== was.rideSize || now.waitWeight !== was.waitWeight || now.turnSeconds !== was.turnSeconds || now.bendWeight !== was.bendWeight || now.fewerTurns !== was.fewerTurns || now.sharpTurnWeight !== was.sharpTurnWeight) commit(now);
  };
  const release = (settle: boolean) => {
    if (settle) keys.current.later(commitDraft);
    else keys.current.now(commitDraft);
  };
  const view = panelView(preset, dials, draft);
  const trailsOffHintId = useId();
  const whenInfoId = useId();
  const trailsOffInfoId = useId();
  // Each row's (i) opens and closes on its own, as Settings' rows do.
  const [whenInfo, setWhenInfo] = useState(false);
  const startId = useId();
  // The day and time last chosen, so Leave at picked again after Now comes back to it.
  const [lastStart, setLastStart] = useState<string | undefined>(dials.startAt);
  const startSet = Boolean(startTime && dials.startAt);
  // A time typed that cannot be planned yet (past, or half typed): shown as typed, with its hint, until it can.
  const [startDraft, setStartDraft] = useState<string | undefined>(undefined);
  const startHintId = useId();
  const [trailsOffInfo, setTrailsOffInfo] = useState(false);
  const atvInfoId = useId();
  const [atvInfo, setAtvInfo] = useState(false);
  // Mountain Bike's trails are in use: not with no trails (Surface's Gravel or Paved only) or Keep to roads on.
  const mtbTrails = isMtb(preset) && dials.mtbLevel !== 0 && dials.paved !== true && !dials.trailsOff;
  const atvShown = atvTrails === true && offersAtvTrails(preset) && mtbTrails;
  const settingsOpen = useContext(RideSettingsOpen);
  const atvWaitId = useId();
  const atvWait = useAtvTrailsWait(atvShown && settingsOpen);
  const mtbPreferredHintId = useId();
  const [mtbClampSaid, setMtbClamp] = useMtbClamp(preset, dials);
  const advancedSet =
    fitWaitWeight(preset, dials.waitWeight) !== undefined ||
    fitSharpTurnWeight(preset, dials.sharpTurnWeight) !== undefined ||
    dials.fewerTurns === true ||
    fitTurnSeconds(preset, dials.turnSeconds) !== undefined ||
    fitBendWeight(preset, dials.bendWeight) !== undefined ||
    (view.trailsOff.checked && !view.trailsOff.locked) ||
    (ridingSpeed?.mph ?? null) !== null;
  // Once open, React never closes it: a setting put back to the ride type's own (Keep to roads unticked, waits back to
  // 1x) would otherwise drop the `open` attribute, fold it shut under the rider's finger and lose the keyboard focus.
  const advancedOpened = useRef(false);
  if (advancedSet) advancedOpened.current = true;
  return (
    <Compact.Provider value={stopsAndTurns === true}>
    <section className="dials" aria-labelledby="dials-heading">
      {/* Inside the Ride line's settings (Sidebar.tsx RideSettings), which is the h2. In the order of the
          sidebar redesign (OWNER-DECISIONS 312): Traffic and Hills, When, target distance, weight, keep to
          roads (OWNER-DECISIONS 463, 463b), avoid gravel; "Make it a loop" moved to the Points section (OWNER-DECISIONS 388). Every control and its behaviour is as before. */}
      {/* Shown on the Ride settings line that opens it (edit-route redesign); kept for a screen reader's heading list. */}
      <h3 id="dials-heading" className="visually-hidden">
        {t("Ride settings")}
      </h3>
      {view.assistToggle && <AssistToggle dials={dials} onCommit={onCommit} />}
      {view.assistNote && (
        <Bullets className="hint" text={t("E-bike rules, a little faster. Hills still count. With a strong motor, move Hills toward Fastest.")} />
      )}
      {/* Walk and Walk + 🚆🚌 (2026-11-02) ride nothing: no traffic or hills to set, said once in their place. Run
          (2026-11-02) has no traffic either: its hills, its pace and Avoid stairs. */}
      {onFoot(preset) ? (
        <>
          {/* Stairs are walked unless the rider says (Stephen, 2026-11-02: "make that a clear option"): the same switch as
              Settings', and turning it plans again (App.tsx, AVOID_STAIRS_EVENT). */}
          <AvoidStairsSwitch idBase="dials-avoid-stairs" />
          <p className="hint on-foot-dials">{ON_FOOT_DIALS_NOTE()}</p>
        </>
      ) : !runs(preset) ? (
        <>
        <Slider
          label={t("Traffic")}
          about="traffic"
          view={view.traffic}
          value={draft.stress}
          onDraft={(stress) => setDraft({ ...draft, stress })}
          onRelease={release}
        />
        {view.warning && (
          <p className="notice traffic-tolerant" role="note">
            {view.warning}
          </p>
        )}
        <Slider
          label={t("Hills")}
          dial="hills"
          about="hills"
          view={view.hills}
          value={draft.hills}
          onDraft={(hills) => setDraft({ ...draft, hills })}
          onRelease={release}
        />
        </>
      ) : (
        <>
          {/* Run (2026-11-02): no traffic slider; its hills in words, its pace, and Avoid stairs. */}
          <Slider
            label={t("Hills")}
            dial="hills"
            about="hills"
            view={runHillsView(draft.hills)}
            value={Math.min(draft.hills, 0)}
            onDraft={(hills) => setDraft({ ...draft, hills })}
            onRelease={release}
          />
          <RunPaceSelect idBase="dials-run-pace" />
          <AvoidStairsSwitch idBase="dials-avoid-stairs" />
        </>
      )}
      {/* Mass Ride's "Anticipated ride size" (PLAN items 128, 129, 139): the corker load's group length. */}
      {view.rideSize && (
        <Slider
          label={RIDE_SIZE_LABEL()}
          about="ride size"
          view={view.rideSize}
          value={rideSizeOf(draft)}
          onDraft={(riders) => setDraft(withRideSize(draft, riders))}
          onRelease={release}
        />
      )}
      {/* Surface (the owner, 2026-11-21: "paved only, gravel, easy MTB, and then MTB2-4 as max"; "People here can and
          should be able to adjust to anything"): one picker; Keep to roads (under Advanced, which opens
          when it is on) wins over its trail choices. On Mountain Bike it is the hardest trail level too; its preferred
          level follows it. */}
      <SurfaceRow preset={preset} dials={dials} view={view.surface} onCommit={onCommit} onClamp={setMtbClamp} />
      {isMtb(preset) && mtbTrails && (
        // The preferred level (the second pass): the same four levels, those above the hardest level
        // disabled (the preferred level is never above it), and a polite status when a lower hardest
        // level lowered it.
        <fieldset className="mtb-level mtb-preferred" aria-describedby={mtbPreferredHintId}>
          <legend>{MTB_PREFERRED_LEGEND()}</legend>
          {MTB_LEVEL_OPTIONS.map((option) => (
            <label key={option.level} className="toggle">
              <input
                type="radio"
                name="mtb-preferred"
                value={option.level}
                checked={mtbPreferredOf(dials) === option.level}
                disabled={option.level > mtbLevelOf(dials)}
                onChange={() => {
                  setMtbClamp(null);
                  onCommit(withMtbPreferred(dials, option.level));
                }}
              />
              <span>
                {option.label}
                {option.level > mtbLevelOf(dials) && <span className="visually-hidden">{t(" (above your hardest level)")}</span>}
              </span>
            </label>
          ))}
          <p className="hint" id={mtbPreferredHintId}>
            {t("This level comes first, then a level easier or harder. It can't be above your hardest level.")}
          </p>
          <p className="hint mtb-preferred-said" role="status">
            {mtbClampSaid}
          </p>
        </fieldset>
      )}
      {/* ATV trails (the owner, 2026-12-24: "Have a switch, by default off to add atv trails too"): Mountain Bike's
          alone, in Plan alone, while its trails are in use. One line behind its (i). */}
      {atvShown && (
        <div className="dial atv-trails">
          <div className="dial-head">
            <label className="toggle">
              <input
                type="checkbox"
                checked={dials.atvTrails === true}
                aria-describedby={atvWait ? `${atvWaitId} ${atvInfoId}` : atvInfoId}
                onChange={(event) => onCommit(withAtvTrails(dials, event.target.checked))}
              />
              {ATV_TRAILS_LABEL()}
            </label>
            <InfoButton open={atvInfo} onToggle={() => setAtvInfo(!atvInfo)} controls={atvInfoId} about={ATV_TRAILS_ABOUT} />
          </div>
          {atvWait && (
            <p className="hint" id={atvWaitId}>
              {ATV_TRAILS_WAIT()}
            </p>
          )}
          <DialInfo id={atvInfoId} open={atvInfo}>
            {ATV_TRAILS_INFO()}
          </DialInfo>
        </div>
      )}
      <fieldset className="when">
        {/* A dropdown (the owner, 2026-11-21: "When is better as a dropdown"): one line, not six radio buttons. No
            legend: the dropdown's own label names it, heard once (release review of #1385). */}
        <label className="when-pick">
          <span>{t("When")}</span>
          <select
            value={startSet ? "start" : (dials.when ?? "")}
            onChange={(event) => {
              const value = event.currentTarget.value;
              if (value === "") return onCommit({ ...dials, when: null, startAt: undefined });
              if (value === "start") {
                const now = Date.now();
                return onCommit({ ...dials, when: null, startAt: fitStart(lastStart, now) ?? defaultStart(now) });
              }
              onCommit({ ...dials, when: value as When, startAt: undefined });
            }}
          >
            <option value="">
              {t("Now")}
              {dials.when === null && !startSet && resolvedWhen ? ` (${whenLabel(resolvedWhen)})` : ""}
            </option>
            {startTime && (
              <option value="start">
                {t("Leave at")}
                {startSet && resolvedWhen ? ` (${whenLabel(resolvedWhen)})` : ""}
              </option>
            )}
            {WHENS.map((option) => (
              <option key={option.id} value={option.id}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        {startSet && (
          <div className="start-time">
            <label htmlFor={startId}>{t("Day and start time")}</label>
            <input
              id={startId}
              type="datetime-local"
              step={300}
              {...startBounds(Date.now())}
              value={startDraft ?? startBox(dials.startAt)}
              aria-invalid={startDraft !== undefined}
              aria-describedby={startDraft !== undefined ? startHintId : undefined}
              onChange={(event) => {
                // What is typed shows as typed; only a whole, real time within the year ahead is planned, so a day
                // changed before its time (passing through the past) is not put back.
                const typed = event.currentTarget.value;
                const next = fitStart(typed, Date.now());
                if (!next) {
                  setStartDraft(typed);
                  return;
                }
                setStartDraft(undefined);
                if (startMs(next) === startMs(dials.startAt)) return;
                setLastStart(next);
                onCommit({ ...dials, when: null, startAt: next });
              }}
              onBlur={() => setStartDraft(undefined)}
            />
            {startDraft !== undefined && (
              <p id={startHintId} className="hint">
                {t("Pick a time from now to a year ahead.")}
              </p>
            )}
          </div>
        )}
        {/* One line, the rest behind its (i) (Plan streamline, Stephen 2026-10-17; P10, one (i) per row). */}
        <div className="dial-head">
          {/* About riding: not said on foot (Walk keeps When for Walk + transit's timetable). */}
          {!onFoot(preset) && !runs(preset) && <p className="hint">{t("On weekends, roads closed to cars count as paths.")}</p>}
          <InfoButton open={whenInfo} onToggle={() => setWhenInfo(!whenInfo)} controls={whenInfoId} about="when" />
        </div>
        <DialInfo id={whenInfoId} open={whenInfo}>
          <Bullets text={startTime ? `${START_HOW()} ${WHEN_HOW()}` : WHEN_HOW()} />
        </DialInfo>
      </fieldset>
      {view.target && !hideTarget && <TargetDial preset={preset} dials={dials} view={view.target} onCommit={onCommit} />}
      {/* The rest behind one Advanced fold in the Ride settings screen (intuitiveness review, Stephen 2026-11-21: the
          four a rider changes most, Traffic, Hills, Surface and When, first; speed, waits, turns and Keep to roads a
          tap away), with sharing ride settings at its foot. Under the line (no screen) they stay as they were. */}
      {stopsAndTurns ? (
        // Open where something in it is set away from the ride type's own (a link's waits, Keep to roads), so what is
        // planning the route is never hidden (review of the intuitiveness PR); else folded.
        <details className="fold dials-advanced" open={advancedOpened.current || undefined}>
          <summary>{t("Advanced")}</summary>
          <div className="fold-body">
      {/* The rider's own speed, under Hills (the owner, 2026-10-27: "Some people who ride much faster than the
          defaults would like to be able to override the speed as an advanced feature", "next to hill speed or max
          grade"). Not on a ride type that keeps its own pace (Mass Ride, a share bike). */}
      {ridingSpeed && takesRiderSpeed(preset) && <SpeedSlider key={rideIdOf(preset, dials)} speed={ridingSpeed} own={ownSpeedMph(preset, dials.assist)} />}
      {/* Stops and turns (the owner, 2026-11-20), in the Ride settings popup (Plan and Go): how much a wait counts, then a turn. */}
      {stopsAndTurns && view.waits && (
        <Slider
          label={WAITS_LABEL()}
          dial="waits"
          about="waiting"
          view={view.waits}
          value={waitWeightOf(preset, draft)}
          onDraft={(weight) => setDraft(withWaitWeight(draft, preset, weight))}
          onRelease={release}
        />
      )}
      {stopsAndTurns && view.turns && (
        <Slider
          label={TURNS_LABEL()}
          dial="turns"
          about="turns at junctions"
          view={view.turns}
          value={turnSecondsOf(preset, draft)}
          onDraft={(seconds) => setDraft(withTurnSeconds(draft, preset, seconds))}
          onRelease={release}
        />
      )}
      {stopsAndTurns && view.bends && (
        <Slider
          label={BENDS_LABEL()}
          dial="bends"
          about="sharp bends"
          view={view.bends}
          value={draft.bendWeight ?? 0}
          onDraft={(weight) => setDraft(withBendWeight(draft, preset, weight))}
          onRelease={release}
        />
      )}
      {/* The rider and bike weight is in Settings (the owner, 2026-10-18: "somewhere hidden, and probably belongs in settings"). */}
      {/* Roads, not trails: a riding choice, which a walk does not take. */}
      {!onFoot(preset) && !runs(preset) && (
        <div className="dial trails-off">
          <div className="dial-head">
            <label className="toggle">
              {/* aria-disabled, not disabled, when always on (Mass Ride): it stays in the Tab order with its
                  reason in its description, and a press changes nothing (as the loop box does). */}
              <input
                type="checkbox"
                checked={view.trailsOff.checked}
                aria-disabled={view.trailsOff.locked || undefined}
                aria-describedby={trailsOffHintId}
                onChange={(event) => {
                  if (view.trailsOff.locked) return;
                  onCommit({ ...dials, trailsOff: event.target.checked });
                }}
              />
              {view.trailsOff.label}
            </label>
            <InfoButton open={trailsOffInfo} onToggle={() => setTrailsOffInfo(!trailsOffInfo)} controls={trailsOffInfoId} about={view.trailsOff.howAbout} />
          </div>
          <p className="hint" id={trailsOffHintId}>
            {view.trailsOff.hint}
          </p>
          <DialInfo id={trailsOffInfoId} open={trailsOffInfo}>
            <Bullets text={view.trailsOff.how} />
          </DialInfo>
        </div>
      )}
            {advanced}
          </div>
        </details>
      ) : (
        <>
      {/* The rider's own speed, under Hills (the owner, 2026-10-27: "Some people who ride much faster than the
          defaults would like to be able to override the speed as an advanced feature", "next to hill speed or max
          grade"). Not on a ride type that keeps its own pace (Mass Ride, a share bike). */}
      {ridingSpeed && takesRiderSpeed(preset) && <SpeedSlider key={rideIdOf(preset, dials)} speed={ridingSpeed} own={ownSpeedMph(preset, dials.assist)} />}
      {/* The rider and bike weight is in Settings (the owner, 2026-10-18: "somewhere hidden, and probably belongs in settings"). */}
      {/* Roads, not trails: a riding choice, which a walk does not take. */}
      {!onFoot(preset) && !runs(preset) && (
        <div className="dial trails-off">
          <div className="dial-head">
            <label className="toggle">
              {/* aria-disabled, not disabled, when always on (Mass Ride): it stays in the Tab order with its
                  reason in its description, and a press changes nothing (as the loop box does). */}
              <input
                type="checkbox"
                checked={view.trailsOff.checked}
                aria-disabled={view.trailsOff.locked || undefined}
                aria-describedby={trailsOffHintId}
                onChange={(event) => {
                  if (view.trailsOff.locked) return;
                  onCommit({ ...dials, trailsOff: event.target.checked });
                }}
              />
              {view.trailsOff.label}
            </label>
            <InfoButton open={trailsOffInfo} onToggle={() => setTrailsOffInfo(!trailsOffInfo)} controls={trailsOffInfoId} about={view.trailsOff.howAbout} />
          </div>
          <p className="hint" id={trailsOffHintId}>
            {view.trailsOff.hint}
          </p>
          <DialInfo id={trailsOffInfoId} open={trailsOffInfo}>
            <Bullets text={view.trailsOff.how} />
          </DialInfo>
        </div>
      )}
        </>
      )}
      {view.reset && (
        <button type="button" className="link" onClick={() => view.reset && onCommit(view.reset)}>
          {t("Back to this ride type's settings")}
        </button>
      )}
    </section>
    </Compact.Provider>
  );
});
