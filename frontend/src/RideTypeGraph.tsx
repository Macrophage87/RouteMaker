/**
 * A setting's graph on Plan's ride type card, and how its numbers were got (Stephen, 2026-12-31: "pressing (i) on traffic
 * stress should show a graph that has the LTS on the X axis. There are 2 Y axes"). One stop for the keyboard, a slider:
 * a tap, the pointer or the arrow keys choose a bar, and the sentence over the graph says it.
 */
import { Fragment, useContext, useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Slider, withBendWeight, withTurnSeconds, withWaitWeight } from "./DialsPanel.tsx";
import { hillsGradePosition, seeksClimbs, turnSecondsOf, waitWeightOf, type Dials } from "./lib/dials.ts";
import { panelView, type SliderView } from "./lib/dialsPanel.ts";
import { formatRoughDistance, METRES_PER_MILE } from "./lib/format.ts";
import { t } from "./lib/i18n.ts";
import { planScoped } from "./lib/planScope.ts";
import type { PresetId } from "./lib/presets.ts";
import { calmUnit, entryOf, FIRST_PICK, graphNames, inUnits, lead, LEVELS, loadFigures, short, seekSources, sources, tagName, type Source, type GraphId, type RideFigures } from "./lib/rideFigures.ts";
import { rideFactors, SEEK_PER_PCT } from "./lib/ridePriorities.ts";
import { TripSpeedInUse } from "./app/tripSpeed.ts";
import { ROUTE_AVOID_MAGENTA } from "./lib/avoidColour.ts";
import { ACCESSIBILITY_PALETTE, currentPalette, currentTiers, halfStep } from "./stressStyle.js";

interface Figures {
  figures: RideFigures | null;
  failed: boolean;
  retry: () => void;
  /** The last that came, to keep showing while the next are on their way; null after a failure. */
  last: RideFigures | null;
  /** All that came so far. */
  seen: readonly RideFigures[];
}

/** The figures at these settings, asked for once each as they change; `failed` once an ask did not get through, until `retry`. */
export function useRideFigures(preset: PresetId, dials: Dials): Figures {
  const [tries, setTries] = useState(0);
  const trip = useContext(TripSpeedInUse);
  const settings = `${preset} ${JSON.stringify(dials)} ${trip?.ride} ${trip?.mph}`;
  const key = `${tries} ${settings}`;
  const kept = useRef(new Map<string, RideFigures>());
  const [got, setGot] = useState<{ key: string; figures: RideFigures | null; seen: RideFigures[] } | null>(null);
  useEffect(() => {
    const leaving = new AbortController();
    void Promise.resolve(kept.current.get(settings) ?? loadFigures(preset, dials, trip, leaving.signal)).then((figures) => {
      if (leaving.signal.aborted) return;
      if (figures) kept.current.set(settings, figures);
      setGot({ key, figures, seen: [...kept.current.values()] });
    });
    return () => leaving.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `key` is the ride type and its settings.
  }, [key]);
  const now = got?.key === key ? got : null;
  return { figures: now?.figures ?? null, failed: now !== null && now.figures === null, retry: () => setTries(tries + 1), last: got?.figures ?? null, seen: got?.seen ?? [] };
}

const bold = (said: string): ReactNode => said.split("**").map((part, i) => (i % 2 === 1 ? <b key={i}>{part}</b> : part));
const plain = (said: string) => said.replaceAll("**", "");

/** The height of a graph's axis: a round number at or over `most`, in at most five steps. */
function scale(most: number): { top: number; step: number } {
  const step = [0.25, 0.5, 1, 2, 2.5, 5, 10, 15, 20, 25, 50, 60, 100, 200].find((s) => most / s <= 4) ?? 500;
  return { top: Math.max(1, Math.ceil(most / step - 1e-9)) * step, step };
}

const valuesOf = (graph: GraphId, f: RideFigures) => (graph === "traffic" ? f.road : graph === "hills" ? f.climb : graph === "surface" ? f.surface : graph === "turns" ? f.turn : graph === "bends" ? f.bend : f.wait);
/** A steep climb's line runs off the top, rather than flatten the rest. */
const CLIMB_TOP = 12;

/** The axes' tops, one for every ride shown, so two graphs side by side read alike. */
export function topsOf(graph: GraphId, rides: readonly RideFigures[]): { left: number; right: number } {
  const left = Math.max(...rides.flatMap((f) => valuesOf(graph, f)));
  return { left: graph === "hills" ? Math.min(left, CLIMB_TOP) : left, right: inUnits(Math.max(...rides.flatMap((f) => f.junction))) };
}

/** Each level's color on the map now, a half step in the accessibility colors as its lower level with blocks of the next. */
function levelFill(level: number, id: string): { fill: string; edge?: string; bands?: ReactNode } {
  const tiers = currentTiers();
  const tier = tiers.find((one: { tier: number }) => one.tier === Math.floor(level))!;
  if (level === 5) return currentPalette() === ACCESSIBILITY_PALETTE ? { fill: tier.color, edge: tier.casing } : { fill: ROUTE_AVOID_MAGENTA };
  if (level % 1 === 0) return { fill: tier.color };
  const half = halfStep(tier.tier, tiers)!;
  if (half.solid) return { fill: half.color };
  const stops: ReactNode[] = [];
  const add = (a: number, b: number, color: string) => stops.push(<stop key={`${a}a`} offset={a} stopColor={color} />, <stop key={`${b}b`} offset={b} stopColor={color} />);
  for (let n = 0; n < 5; n++) {
    const [a, b] = [n * 0.2, (n + 1) * 0.2];
    if (n % 2 === 0) add(a, b, half.line);
    else {
      const edge = half.outline ? 0.03 : 0;
      if (half.outline) add(a, a + edge, half.outline);
      add(a + edge, b - edge, half.color);
      if (half.outline) add(b - edge, b, half.outline);
    }
  }
  const at = `${id}-${level * 10}`;
  return { fill: `url(#${at})`, bands: <linearGradient key={at} id={at}>{stops}</linearGradient> };
}

interface ChartProps {
  graph: GraphId;
  figures: RideFigures;
  name: string;
  /** The ride's comfortable grade, percent (hills). */
  grade: number;
  at: number;
  onPick: (at: number) => void;
  tops: { left: number; right: number };
  /** Drawn narrower, its text as large, on a phone and side by side. */
  width: number;
}

const Chart = planScoped(function Chart({ graph, figures: f, name, grade, at, onPick, tops, width: W }: ChartProps) {
  const id = useId().replace(/\W/g, "");
  const names = graphNames(graph);
  const traffic = graph === "traffic";
  const [H, T, B, L, R] = [traffic ? 266 : 250, traffic ? 46 : 30, 46, 44, traffic ? 50 : 14];
  const [plotW, plotH] = [W - L - R, H - T - B];
  const y = (value: number, top: number) => T + plotH - (plotH * Math.min(value, top)) / top;
  const left = scale(tops.left);
  const right = scale(tops.right || 1);
  const hills = graph === "hills";
  const step = plotW / (names.length - (hills ? 1 : 0));
  const x0 = hills ? L - step / 2 : L;
  const middle = (i: number) => x0 + step * (i + 0.5);
  const unit = graph === "turns" || graph === "bends" || graph === "waits" ? "s" : "×";
  const ticks = ({ top, step: by }: { top: number; step: number }) => Array.from({ length: Math.round(top / by) + 1 }, (_, i) => i * by);
  const values = valuesOf(graph, f);
  const junctions = f.junction.map((value, i) => `${middle(i)},${y(inUnits(value), right.top)}`).join(" ");
  const line = (of: number[]) => of.map((value, i) => `${middle(i)},${T + plotH - (plotH * value) / left.top}`).join(" ");
  const fills = traffic ? LEVELS.map((level) => levelFill(level, id)) : [];
  const onKeyDown = (event: KeyboardEvent) => {
    const by = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[event.key];
    const to = by ? at + by : event.key === "Home" ? 0 : event.key === "End" ? names.length - 1 : null;
    if (to === null) return;
    event.preventDefault();
    onPick(Math.max(0, Math.min(names.length - 1, to)));
  };
  return (
    <svg
      className="ride-graph"
      viewBox={`0 0 ${W} ${H}`}
      direction="ltr"
      role="slider"
      tabIndex={0}
      aria-label={name}
      aria-valuemin={0}
      aria-valuemax={names.length - 1}
      aria-valuenow={at}
      aria-valuetext={plain(lead(graph, f, at))}
      onKeyDown={onKeyDown}
    >
      <defs>
        {fills.map(({ bands }) => bands)}
        {hills && <clipPath id={`${id}-plot`}><rect x={L} y={T - 6} width={plotW} height={plotH + 6} /></clipPath>}
      </defs>
      <rect className="ride-graph-at" x={x0 + step * at} y={T - 6} width={step} height={plotH + 30} rx={6} />
      {ticks(left).map((value) => (
        <g key={value}>
          <line x1={L} x2={W - R} y1={y(value, left.top)} y2={y(value, left.top)} />
          <text x={L - 7} y={y(value, left.top) + 4} textAnchor="end">{`${value}${unit}`}</text>
        </g>
      ))}
      {hills && (
        <>
          <rect className="ride-graph-easy" x={L} y={T} width={middle(Math.min(grade, names.length - 1)) - L} height={plotH} />
          <text x={L + 6} y={T + 14}>{t("Comfortable")}</text>
          <polyline className="ride-graph-time" clipPath={`url(#${id}-plot)`} points={line(f.climb_time)} />
          <polyline className="ride-graph-line" clipPath={`url(#${id}-plot)`} points={line(f.climb)} />
        </>
      )}
      {!hills &&
        values.map((value, i) => {
          const wide = traffic ? step - 8 : step * 0.6;
          const x = middle(i) - wide / 2;
          return (
            <g key={names[i]}>
              <rect className={traffic ? "ride-graph-level" : "ride-graph-bar"} x={x} y={y(value, left.top)} width={wide} height={T + plotH - y(value, left.top)} rx={3} style={traffic ? { fill: fills[i].fill, ...(fills[i].edge && { stroke: fills[i].edge, strokeWidth: 2.5, strokeOpacity: 1 }) } : undefined} />
              {!traffic && <text className="ride-graph-value" x={middle(i)} y={y(value, left.top) - 6} textAnchor="middle">{`${short(value)}${unit}`}</text>}
            </g>
          );
        })}
      {names.map((label, i) => (hills && i % 2 === 1 ? null : <text key={label} x={middle(i)} y={H - 26} textAnchor="middle">{label}</text>))}
      {traffic && (
        <>
          {ticks(right).map((value) => <text key={value} x={W - R + 7} y={y(value, right.top) + 4}>{value}</text>)}
          <polyline className="ride-graph-halo" points={junctions} />
          <polyline className="ride-graph-junctions" points={junctions} />
          {f.junction.map((value, i) => <circle key={names[i]} cx={middle(i)} cy={y(inUnits(value), right.top)} r={5} />)}
          {LEVELS.map((level, i) => entryOf(f, i) > 0 && <text key={level} className="ride-graph-value" x={middle(i)} y={y(f.road[i], left.top) - 7} textAnchor="middle">{level === 5 && W > 400 ? `+${short(inUnits(entryOf(f, i)))}` : "+"}</text>)}
          <text x={6} y={14}>{t("Calm miles per mile")}</text>
          <text x={W} y={14} textAnchor="end">{`${t("Per junction")}, ${calmUnit()}`}</text>
        </>
      )}
      {!traffic && <text x={6} y={14}>{hills ? t("Flat miles per mile") : graph === "surface" ? t("Paved miles per mile") : t("Seconds counted")}</text>}
      {(traffic || hills || graph === "bends") && <text x={L + plotW / 2} y={H - 6} textAnchor="middle">{traffic ? t("Traffic stress (LTS)") : graph === "bends" ? t("Radius of the bend") : t("Grade, over a half-mile climb")}</text>}
      {names.map((label, i) => (
        <rect key={label} className="ride-graph-hit" x={x0 + step * i} y={T - 6} width={step} height={plotH + 34} onPointerMove={() => i !== at && onPick(i)} onClick={() => onPick(i)} />
      ))}
    </svg>
  );
});

/** What the marks are, once over the graphs. */
export const GraphKey = planScoped(function GraphKey({ graph }: { graph: GraphId }) {
  if (graph !== "traffic" && graph !== "hills") return null;
  const traffic = graph === "traffic";
  return (
    <ul role="list" className="ride-graph-key">
      <li><i className={traffic ? "levels" : "line"} aria-hidden="true">{traffic && [2, 3, 4].map((level) => <b key={level} style={{ background: levelFill(level, "").fill }} />)}</i>{traffic ? t("A mile of road (left)") : t("What it counts as")}</li>
      <li><i className={traffic ? "dots" : "time"} aria-hidden="true" />{traffic ? t("A junction (right)") : t("Time alone")}</li>
      {traffic && <li><b aria-hidden="true">+</b>{t("Each time you enter the road")}</li>}
    </ul>
  );
});

const Sources = planScoped(function Sources({ list }: { list: readonly Source[] }) {
  return (
    <ul role="list" className="ride-graph-sources">
      {list.map(({ tag, name, line, cites }) => (
        <li key={name}>
          <span className={`ride-graph-tag ${tag}`}>{tagName(tag)}</span>
          <span>
            <strong>{name}.</strong> {line}
            {cites?.map((cite) => (
              <Fragment key={cite.url}>
                {" "}
                <a href={cite.url} target="_blank" rel="noopener noreferrer">
                  {cite.name}
                  <span className="visually-hidden"> {t("(opens in a new tab)")}</span>
                </a>
              </Fragment>
            ))}
          </span>
        </li>
      ))}
    </ul>
  );
});

export interface GraphedRide {
  name: string;
  preset: PresetId;
  dials: Dials;
}

/** One ride's graph with its sentence and sources; `folded` puts the sources behind a press (Compare). */
export const RideGraph = planScoped(function RideGraph({ graph, ride, figures, tops, at, onPick, folded }: { graph: GraphId; ride: GraphedRide; figures: RideFigures; tops: { left: number; right: number }; at: number; onPick: (at: number) => void; folded?: boolean }) {
  const factor = rideFactors(ride.preset, ride.dials).find((one) => one.id === graph)!;
  const list = <Sources list={sources(graph, figures, ride.preset, ride.dials, factor.share)} />;
  const phone = window.matchMedia("(max-width: 520px)").matches;
  return (
    <div>
      <p className={folded ? "ride-graph-said folded" : "ride-graph-said"}>{bold(lead(graph, figures, at))}</p>
      <Chart graph={graph} figures={figures} name={t("Graph: {name}", { name: `${factor.name}, ${ride.name}` })} grade={hillsGradePosition(ride.dials.hills)} at={at} onPick={onPick} tops={tops} width={phone ? 340 : folded ? 410 : 500} />
      {folded ? (
        <details>
          <summary>{t("How we got these")}</summary>
          {list}
        </details>
      ) : (
        <>
          <h3>{t("How we got these")}</h3>
          {list}
        </>
      )}
    </div>
  );
});

/** While the figures are on their way, and where they did not come. */
export const GraphWait = planScoped(function GraphWait({ failed, onRetry }: { failed: boolean; onRetry: () => void }) {
  return (
    <div className="ride-graph-wait">
      <p role="status">{failed ? t("Couldn't load the graph. It needs a connection.") : t("Loading the graph…")}</p>
      {failed && <button type="button" onClick={onRetry}>{t("Try again")}</button>}
    </div>
  );
});

/** A setting whose graph has something to move: not Smooth pavement, nor a ride type's fixed turns and waits. */
export function adjustable(graph: GraphId, preset: PresetId, dials: Dials): boolean {
  const view = panelView(preset, dials);
  return graph === "traffic" || graph === "hills" || (graph === "turns" && view.turns !== null) || (graph === "bends" && view.bends !== null) || (graph === "waits" && view.waits !== null);
}

/** The last step of Mountain Goat's hills setting before it seeks climbs (lib/ridePriorities.ts hills). */
const TOLERATE_TO = -5;

/** The setting itself, moved here to see its graph change (Stephen, 2027-01-01: "Let people adjust the weight and adjust the chart to match those settings"). */
const Adjust = planScoped(function Adjust({ graph, preset, dials, onDials }: { graph: GraphId; preset: PresetId; dials: Dials; onDials: (dials: Dials) => void }) {
  const view = panelView(preset, dials);
  const { name, value } = rideFactors(preset, dials).find((one) => one.id === graph)!;
  // The graph and the lines under it say what the slider's own note would.
  const slider = (label: string, of: SliderView, at: number, set: (value: number) => Dials, words = of.words) => (
    <Slider label={label} about={label} view={{ ...of, words, note: undefined, noteSaid: undefined, how: undefined }} value={at} onDraft={(to) => onDials(set(to))} onRelease={() => {}} />
  );
  const hills: SliderView = seeksClimbs(preset) ? { ...view.hills, max: TOLERATE_TO, ends: [view.hills.ends[0], "", `${hillsGradePosition(TOLERATE_TO)}%`] } : view.hills;
  return (
    <div className="dials ride-setting-dials">
      {graph === "traffic" && slider(name, view.traffic, dials.stress, (stress) => ({ ...dials, stress }), value)}
      {graph === "traffic" && view.warning && (
        <p className="notice traffic-tolerant" role="note">
          {view.warning}
        </p>
      )}
      {graph === "hills" && slider(name, hills, dials.hills, (to) => ({ ...dials, hills: to }), value)}
      {graph === "waits" && view.waits && slider(name, view.waits, waitWeightOf(preset, dials), (weight) => withWaitWeight(dials, preset, weight), value)}
      {graph === "bends" && view.bends && slider(name, view.bends, dials.bendWeight ?? 0, (weight) => withBendWeight(dials, preset, weight), value)}
      {graph === "turns" && view.turns && slider(name, view.turns, turnSecondsOf(preset, dials), (seconds) => withTurnSeconds(dials, preset, seconds), value)}
    </div>
  );
});

/** How long a slider rests before its figures are asked for, so a drag asks a few times, not at every step. Our default. */
const REST_MS = 120;

/** The most extra distance climb seeking may add, percent (core/presets.py seek_distance_ratio). */
const SEEK_MOST_PCT = 50;
/** The trip its sentence and bars are for, miles: each step of the slider adds a whole one. */
const TRIP = 20;

/** The (i) on Mountain Goat's Seeking climbs: how much farther it may go (Stephen, 2027-01-01: "yes, add it"). */
export const SeekClimbs = planScoped(function SeekClimbs({ dials, onDials }: { dials: Dials; onDials: (dials: Dials) => void }) {
  const pct = Math.round(dials.hills / SEEK_PER_PCT);
  const most = TRIP * (1 + pct / 100);
  const far = (miles: number) => formatRoughDistance(miles * METRES_PER_MILE);
  const view: SliderView = {
    min: 0,
    max: SEEK_MOST_PCT,
    scale: { toSlider: () => pct, fromSlider: (to) => to * SEEK_PER_PCT },
    words: pct === 0 ? t("None") : t("Up to {n}%", { n: pct }),
    ends: ["0%", "", `${SEEK_MOST_PCT}%`],
    disabled: false,
  };
  const bar = (name: string, length: number) => (
    <div>
      <span>{name}</span>
      <i style={{ width: `${(length / (TRIP * (1 + SEEK_MOST_PCT / 100))) * 100}%` }} />
    </div>
  );
  return (
    <div className="ride-setting">
      {dials.stress === 100 ? (
        <p className="notice" role="note">{`${t("Climbs only choose between equally calm routes.")} ${t("Lower Avoiding traffic to go farther for climbs.")}`}</p>
      ) : (
        <>
          <div className="dials ride-setting-dials">
            <Slider label={t("Extra distance")} about={t("Extra distance")} view={view} value={dials.hills} onDraft={(hills) => onDials({ ...dials, hills })} onRelease={() => {}} />
          </div>
          <p className="ride-seek-said">{bold(pct === 0 ? t("Adds no distance to find climbs.") : t("{n} can become **{most}**.", { n: far(TRIP), most: far(most) }))}</p>
          <div className="ride-seek-bars" aria-hidden="true">
            {bar(t("Direct"), TRIP)}
            {bar(t("With climbs"), most)}
          </div>
        </>
      )}
      <h3>{t("How it chooses")}</h3>
      <Sources list={seekSources(dials)} />
    </div>
  );
});

/** The (i) on one setting. */
export const RideSettingGraph = planScoped(function RideSettingGraph({ graph, ride, onDials }: { graph: GraphId; ride: GraphedRide; onDials: (dials: Dials) => void }) {
  const { preset, dials } = ride;
  const [rested, setRested] = useState(dials);
  const settings = JSON.stringify(dials);
  useEffect(() => {
    const rest = setTimeout(() => setRested(JSON.parse(settings) as Dials), REST_MS);
    return () => clearTimeout(rest);
  }, [settings]);
  const { figures, failed, retry, last, seen } = useRideFigures(preset, rested);
  const [at, setAt] = useState(FIRST_PICK[graph]);
  const shown = figures ?? last;
  return (
    <div className="ride-setting">
      {adjustable(graph, preset, dials) && <Adjust graph={graph} preset={preset} dials={dials} onDials={onDials} />}
      {shown ? (
        <div className="ride-graph-now" aria-busy={!figures}>
          <GraphKey graph={graph} />
          {/* The axis only grows, so going back and forth is seen in the graph and not in its axis. */}
          <RideGraph graph={graph} ride={ride} figures={shown} tops={topsOf(graph, seen)} at={at} onPick={setAt} />
        </div>
      ) : (
        <GraphWait failed={failed} onRetry={retry} />
      )}
    </div>
  );
});
