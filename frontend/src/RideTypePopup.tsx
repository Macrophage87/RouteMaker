/**
 * Go's ride types in a popup (the owner, 2026-12-23: "simple and intuitive that should allow you to select the most
 * common types for commuting all on one page", "a popup with all the choices"; his pick of the mockups, "Combined").
 * The first view is the ways to get somewhere, on one screen; More rides has the rest, and Settings the sliders. A
 * press picks and closes. Types that make no sense where the trip starts are left out (lib/ridePlaces.ts), and the
 * tiles close up. The one in use always shows, chosen.
 *
 * Plan opens the same tiles (Stephen, 2026-12-24: "Why not just use the same ride types from Go. and then offer an info
 * option"): `plan` adds What each does, a tile for passengers, and what Go starts on. Its first view is the rides people
 * plan ahead, the commute types a tap away under More rides (Stephen, 2026-12-28: "put the common planned riding types
 * front and center, but allow all of them"), and each tile has an (i) with what it weighs (RideTypeAbout).
 *
 * Loaded on first use (app/PopupSheets.tsx RideSheet, RideTypePicker.tsx), with its pictures and styles.
 */
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Icon } from "./Icon.tsx";
import { RideArt } from "./rideTypeArt.tsx";
import { CARRYINGS, type Dials } from "./lib/dials.ts";
import { FavoriteStar, toggleFromPicker, useFavoriteRides } from "./lib/favoriteRides.ts";
import { t } from "./lib/i18n.ts";
import { forgetRemovedOwn, matchingOwn, ownSetup, removeOwn, requestCreate, undoRemoveOwn, useOwnRideTypes, useRemovedOwn, type OwnRideType } from "./lib/ownRideTypes.ts";
import { PresetName } from "./lib/presetName.ts";
import { onFoot, partsOf, presetLabel, presetSaid, presetSummary, rideIdOf, rideOption, runs, RIDES, type PresetId, type RideId } from "./lib/presets.ts";
import { offered, useRidePlaces } from "./lib/ridePlaces.ts";
import { filterRideGroups, RideTypeSearch } from "./lib/rideTypeGroups.ts";
import { canAddTrails, rideFactors, rideSpecials, rideWays, wayName, type Way } from "./lib/ridePriorities.ts";
import { sign } from "./lib/stressLegend.ts";
import type { GraphId } from "./lib/rideFigures.ts";
import { RideTypeCompare, type CompareOption } from "./RideTypeCompare.tsx";
import { adjustable, RideSettingGraph, SeekClimbs } from "./RideTypeGraph.tsx";
import { InfoLines } from "./SettingRow.tsx";
import { planScoped } from "./lib/planScope.ts";
import { GoStartsOn, ownSummary, RideTypeCards, type GoDefault } from "./lib/rideTypeCards.ts";
import { MTB_LEVELS, MTB_TRAIL } from "./stressStyle.js";
import "./rideTypePopup.css";

const BIG: readonly PresetId[] = ["default", "novice", "fast"];
const SMALL: readonly RideId[] = ["ebike", "cargo", "bikeshare", "bikeshare:ebike", "walk"];
const TRANSIT: readonly RideId[] = ["bike-transit", "bike-transit:ebike", "bikeshare-transit", "bikeshare-transit:ebike", "walk-transit"];
export const COMMUTE_RIDES: readonly RideId[] = [...BIG, ...SMALL, ...TRANSIT];
export const FUN_RIDES: readonly PresetId[] = ["road-bike", "gravel", "mountain-bike", "mountain-goat", "trailmaxxing", "tandem", "run"];
export const GROUP_RIDES: readonly RideId[] = ["group-ride", "mass-ride", "rebalance", "rebalance:ebike"];

/** Plan's first view, in rows of three. Which ride types are the common planned ones is our default, unmeasured. */
export const PLANNED_RIDES: readonly PresetId[] = ["road-bike", "gravel", "mountain-bike", "default", "novice", "trailmaxxing", "mountain-goat", "group-ride", "ebike"];

/** Under "With transit", what carries the rider there: its short name, and the whole of it for a screen reader. */
const WITH_TRANSIT: Partial<Record<RideId, () => { name: string; said: string }>> = {
  "bike-transit": () => ({ name: t("My bike"), said: t("My bike with transit") }),
  "bike-transit:ebike": () => ({ name: t("My e-bike"), said: t("My e-bike with transit") }),
  "bikeshare-transit": () => ({ name: t("Bikeshare"), said: t("Bikeshare with transit") }),
  "bikeshare-transit:ebike": () => ({ name: t("Bikeshare e-bike"), said: t("Bikeshare e-bike with transit") }),
  "walk-transit": () => ({ name: t("Walk"), said: t("Walk with transit") }),
};

/** A tile's name, a word such as "e-bike" kept whole at a line's end. */
const whole = (name: string): ReactNode => name.split(/(\S+-\S+)/).map((part, i) => (i % 2 === 1 ? <span key={i} className="ride-tile-word">{part}</span> : part));

/** Cargo with passengers: a tile of its own in Plan. */
const PASSENGERS = "cargo:people";
export type Choice = { id: RideId; own?: undefined; people?: boolean } | { own: OwnRideType; id: PresetId; people?: undefined };
const keyOf = (choice: Choice) => (choice.own ? `own:${choice.own.id}` : choice.people ? PASSENGERS : choice.id);

/** A tile's name in words. */
const saidOf = (choice: Choice) => (choice.own ? choice.own.name : choice.people ? CARRYINGS.find((load) => load.id === "people")!.label : (WITH_TRANSIT[choice.id]?.().said ?? presetSaid(choice.id)));

/** Compare is for ride types with the same settings: not a walk's or a run's. */
const comparable = (preset: PresetId) => !onFoot(preset) && !runs(preset);
/** The rider's own ride types, then every other. */
const compareOptions = (own: readonly OwnRideType[]): CompareOption[] =>
  [...own.map((one): Choice => ({ own: one, id: ownSetup(one).preset })), ...RIDES.map(({ id }): Choice => ({ id })), { id: "cargo", people: true } as Choice]
    .filter(({ id }) => comparable(partsOf(id).preset))
    .map((choice) => ({ key: keyOf(choice), name: saidOf(choice), choice }));

/** How many of `n` tiles sit two across, for no gap in the rows of three. */
const halvesOf = (n: number) => (n % 3 === 0 ? 0 : n % 3 === 2 ? 2 : 4);

/** The first view: the rows of two first, so a bike and its e-bike sit side by side, then three across. */
function firstShape(i: number, n: number): string {
  return n === 1 ? "whole" : i < halvesOf(n) ? "half" : "third";
}

/** Three across; what is left over makes the last one or two rows two across, and one alone takes its row. */
function shapeOf(i: number, n: number): string {
  return n === 1 ? "whole" : i >= n - halvesOf(n) ? "half" : "third";
}

/** Its rows' share of the window's height, so every tile is as tall (rideTypePopup.css; the owner, 2026-12-25: "Larger
 * buttons are helpful, especially for use in the winter"). */
const sharing = (rows: number) => ({ "--rows": rows }) as CSSProperties;
const rowsOf = (n: number) => Math.ceil(n / 3);

export interface RideTypePopupProps {
  preset: PresetId;
  dials: Dials;
  onPick: (id: RideId) => void;
  onPickOwn: (own: OwnRideType) => void;
  /** What Go starts on: a ride type's id (an e-bike one's too) or "own:<id>" (lib/rideTypeCards.ts GoDefault). */
  goStartsOn: string;
  open: boolean;
  /** More rides shows, in place of the first view. */
  more: boolean;
  onMore: (more: boolean) => void;
  /** More rides' search box is open. */
  searching: boolean;
  onSettings?: () => void;
  /** Plan's popup, not Go's. */
  plan?: PlanParts;
}

export type Deeper = GraphId | "compare";

export interface PlanParts {
  /** What each ride type does shows, in place of the tiles. */
  info: boolean;
  onInfo: (info: boolean) => void;
  /** The tile whose (i) is open: what it weighs shows, in place of the tiles. */
  asked: Choice | null;
  onAsk: (choice: Choice | null, said?: string) => void;
  /** A setting's graph or Compare shows, in place of what it weighs. */
  deeper: Deeper | null;
  onDeeper: (deeper: Deeper, title: string) => void;
  /** The ride type and dials that Use this would give: the one in use as the rider has it set, and what was moved over a graph. */
  setupOf: (choice: Choice) => { preset: PresetId; dials: Dials };
  /** A setting of the ride type asked about, moved over its graph. */
  onDials: (dials: Dials) => void;
  onUse: (choice: Choice) => void;
  /** Change settings: picks it, and opens Ride settings on it. */
  onAdjust: (choice: Choice) => void;
  onPassengers: () => void;
  /** Create, once the popup has closed. */
  onCreate: () => void;
  go?: GoDefault;
}

export const RideTypePopup = planScoped(function RideTypePopup({ preset, dials, onPick, onPickOwn, goStartsOn, open, more, onMore, searching, onSettings, plan }: RideTypePopupProps) {
  const here = useRidePlaces(open);
  const favorites = useFavoriteRides();
  const own = useOwnRideTypes().list;
  const mine = matchingOwn(own, preset, dials);
  const ride = rideIdOf(preset, dials);
  const passengers = CARRYINGS.find((load) => load.id === "people")!;
  const inUse = mine ? `own:${mine.id}` : plan && dials.carrying === "people" ? PASSENGERS : ride;
  // For the cards: the built-in type in use, if it is one, and passengers beside Cargo.
  const pressed = inUse === ride ? ride : ("" as RideId);
  const withPassengers = plan && { on: inUse === PASSENGERS, onPick: plan.onPassengers };
  const scope = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState("");
  const looking = more && searching;
  useEffect(() => {
    if (!looking) setQuery("");
    else scope.current?.querySelector("input")?.focus();
  }, [looking]);
  // Plan's opens on the one in use, as its list did.
  const inPlan = plan !== undefined;
  useEffect(() => {
    if (inPlan && open) scope.current?.querySelector<HTMLElement>('.ride-tile[aria-pressed="true"]')?.focus();
  }, [inPlan, open]);

  // Back from a tile's (i): the focus to that (i) again.
  const asked = plan?.asked ?? null;
  const last = useRef<string | null>(null);
  useEffect(() => {
    if (asked) last.current = keyOf(asked);
    else if (last.current) {
      document.getElementById(`ride-tile-info-${last.current}`)?.focus();
      last.current = null;
    }
  }, [asked]);

  const tile = (choice: Choice, shape: string, words?: { name: string; said: string }, corner?: ReactNode, about?: string) => {
    const key = keyOf(choice);
    const on = key === inUse;
    const said = saidOf(choice);
    return (
      <li key={key} className={`ride-tile-at ${shape}`}>
        <button
          type="button"
          className="ride-tile"
          aria-pressed={on}
          aria-label={words?.said}
          aria-describedby={about ? `ride-tile-${key}` : undefined}
          onClick={() => (choice.own ? onPickOwn(choice.own) : choice.people ? plan?.onPassengers() : onPick(choice.id))}
        >
          <RideArt id={choice.id} mine={!!choice.own} />
          <span className="ride-tile-name">{choice.own ? choice.own.name : choice.people ? passengers.label : words ? whole(words.name) : rideOption(choice.id)?.spoken ? <PresetName id={choice.id} /> : whole(presetLabel(choice.id))}</span>
          {on && (
            <span className="ride-tile-tick" aria-hidden="true">
              <Icon name="check" size={14} />
            </span>
          )}
        </button>
        {about && (
          <span id={`ride-tile-${key}`} hidden>
            {about}
          </span>
        )}
        {corner}
        {plan && (
          <button type="button" id={`ride-tile-info-${key}`} className="info-tip" aria-label={t("About {about}", { about: said })} onClick={() => plan.onAsk(choice, said)}>
            <Icon name="info" size={18} />
          </button>
        )}
      </li>
    );
  };

  const foot = (
    <div className="ride-popup-foot">
      <button type="button" onClick={() => onMore(!more)}>
        {more && (
          <span className="ride-popup-back">
            <Icon name="chev" size={18} />
          </span>
        )}
        {!more ? t("More rides") : plan ? t("Ride type") : t("Commute")}
        {!more && (
          <span className="ride-popup-next">
            <Icon name="chev" size={18} />
          </span>
        )}
      </button>
      {plan ? (
        <button type="button" onClick={() => plan.onInfo(true)}>
          <Icon name="info" size={18} />
          {t("What each does")}
        </button>
      ) : (
        <button type="button" aria-haspopup="dialog" onClick={onSettings}>
          <Icon name="gear" size={18} />
          {t("Settings")}
        </button>
      )}
    </div>
  );

  // Back from a graph or Compare: the focus to the button that opened it.
  const deeper = plan?.deeper ?? null;
  const lastDeeper = useRef<Deeper | null>(null);
  useEffect(() => {
    if (!deeper && asked && lastDeeper.current) document.getElementById(`ride-deeper-${lastDeeper.current}`)?.focus();
    lastDeeper.current = deeper;
  }, [deeper, asked]);

  if (plan?.asked) {
    const choice = plan.asked;
    const setup = plan.setupOf(choice);
    if (deeper === "compare") {
      const key = keyOf(choice);
      return (
        <div className="ride-popup">
          <RideTypeCompare options={compareOptions(own)} start={[key, key !== inUse && comparable(preset) ? inUse : key === "road-bike" ? "default" : "road-bike"]} setupOf={plan.setupOf} onUse={plan.onUse} />
        </div>
      );
    }
    if (deeper) {
      return (
        <div className="ride-popup">
          {deeper === "hills" && rideFactors(setup.preset, setup.dials).some((one) => one.climbs) ? (
            <SeekClimbs dials={setup.dials} onDials={plan.onDials} />
          ) : (
            <RideSettingGraph key={deeper} graph={deeper} ride={{ name: saidOf(choice), ...setup }} onDials={plan.onDials} />
          )}
          {adjustable(deeper, setup.preset, setup.dials) && (
            <div className="ride-about-foot">
              <button type="button" className="ride-about-use" onClick={() => plan.onUse(choice)}>
                {t("Use this")}
              </button>
            </div>
          )}
        </div>
      );
    }
    return (
      <div className="ride-popup">
        <RideTypeAbout choice={choice} {...setup} onGraph={plan.onDeeper} />
        <div className="ride-about-foot">
          <button type="button" className="ride-about-use" onClick={() => plan.onUse(choice)}>
            {t("Use this")}
          </button>
          <button type="button" onClick={() => plan.onAsk(null)}>
            {t("Back")}
          </button>
          {comparable(setup.preset) && (
            <button type="button" id="ride-deeper-compare" className="ride-compare-open" onClick={() => plan.onDeeper("compare", t("Compare ride types"))}>
              {t("Compare")}
            </button>
          )}
          {!onFoot(setup.preset) && (
            <button type="button" onClick={() => plan.onAdjust(choice)}>
              {t("Change settings")}
            </button>
          )}
        </div>
      </div>
    );
  }

  if (plan?.info) {
    const about = (name: string, heading: string, ids: readonly RideId[]) => {
      const list = offered(ids, here, ride);
      return (
        list.length > 0 && (
          <section aria-labelledby={`ride-info-${name}`}>
            <h3 id={`ride-info-${name}`}>{heading}</h3>
            <RideTypeCards ids={list} preset={pressed} onPick={onPick} idPrefix="ride-info" full passengers={withPassengers} />
          </section>
        )
      );
    };
    return (
      <div ref={scope} className="ride-popup ride-info">
        {about("fun", t("Fun and training"), FUN_RIDES)}
        {about("groups", t("Groups and work"), GROUP_RIDES)}
        {about("commute", t("Commute"), COMMUTE_RIDES)}
      </div>
    );
  }

  if (!more) {
    const big = plan ? PLANNED_RIDES : BIG;
    const small = plan ? [] : offered(SMALL, here);
    const transit = plan ? [] : offered(TRANSIT, here);
    const shown = new Set<string>([...big, ...small, ...transit]);
    // The one in use wherever it belongs (or though it is left out here), then (in Go) what Go starts on, then every starred one
    // (the owner, 2026-12-23: "add favorites on the first screen if picked").
    const extra: Choice[] = [];
    for (const key of [inUse, ...(plan ? [] : [goStartsOn]), ...favorites]) {
      const ownOne = own.find((o) => `own:${o.id}` === key);
      const choice: Choice | null = ownOne ? { own: ownOne, id: ownSetup(ownOne).preset } : key.startsWith("own:") ? null : key === PASSENGERS ? { id: "cargo", people: true } : { id: key as RideId };
      if (!choice || shown.has(key)) continue;
      if (key !== inUse && offered([choice.id], here).length === 0) continue;
      shown.add(key);
      extra.push(choice);
    }
    return (
      <div ref={scope} className={plan ? "ride-popup plan" : "ride-popup"}>
        <ul className="ride-tiles" style={sharing(rowsOf(big.length) + rowsOf(small.length) + Math.ceil(extra.length / 2))}>
          {big.map((id) => tile({ id }, "third"))}
          {small.map((id, i) => tile({ id }, firstShape(i, small.length)))}
          {extra.map((choice, i) => tile(choice, extra.length % 2 === 1 && i === extra.length - 1 ? "whole" : "half"))}
        </ul>
        {transit.length > 0 && (
          <section aria-labelledby="ride-popup-transit" style={sharing(rowsOf(transit.length))}>
            <h3 id="ride-popup-transit">
              {t("With transit")}
              <span className="ride-popup-modes" aria-hidden="true">
                {here.rail && <i>🚆</i>}
                {here.bus && <i>🚌</i>}
              </span>
            </h3>
            <ul className="ride-tiles">{transit.map((id, i) => tile({ id }, firstShape(i, transit.length), WITH_TRANSIT[id]?.()))}</ul>
          </section>
        )}
        {foot}
      </div>
    );
  }

  const star = (id: RideId) => <FavoriteStar id={id} on={favorites.includes(id)} onToggle={(which) => toggleFromPicker(which, scope.current)} />;
  const section = (name: string, heading: string, ids: readonly RideId[], last?: Choice, words?: typeof WITH_TRANSIT) =>
    ids.length > 0 && (
      <section aria-labelledby={`ride-popup-${name}`} style={sharing(rowsOf(ids.length + (last ? 1 : 0)))}>
        <h3 id={`ride-popup-${name}`}>{heading}</h3>
        <ul className="ride-tiles">
          {ids.map((id, i) => tile({ id }, shapeOf(i, ids.length + (last ? 1 : 0)), words?.[id]?.(), star(id), presetSummary(rideOption(id)!)))}
          {last && tile(last, shapeOf(ids.length, ids.length + 1), undefined, undefined, passengers.hint)}
        </ul>
      </section>
    );
  const first: readonly RideId[] = plan ? PLANNED_RIDES : COMMUTE_RIDES;
  const starred = offered(favorites.filter((id) => !first.includes(id)), here, ride);
  const rest = (ids: readonly RideId[]) => offered(ids, here, ride).filter((id) => !first.includes(id) && !starred.includes(id));
  const found = offered(filterRideGroups(query).flatMap((group) => group.ids), here, ride);
  return (
    <div ref={scope} className={plan ? "ride-popup more plan" : "ride-popup more"}>
      {looking && <RideTypeSearch id="ride-sheet-search" query={query} onQuery={setQuery} count={found.length} />}
      {query.trim() !== "" ? (
        <RideTypeCards ids={found} preset={pressed} onPick={onPick} idPrefix="ride-sheet" passengers={withPassengers} favorites={favorites} onFavorite={(id) => toggleFromPicker(id, scope.current)} />
      ) : (
        <>
          {section("favorites", t("Favorites"), starred)}
          <MyRides own={own} tile={tile} onCreate={plan?.onCreate ?? requestCreate} />
          {section("fun", t("Fun and training"), rest(FUN_RIDES))}
          {section("groups", t("Groups and work"), rest(GROUP_RIDES))}
          {plan && section("commute", t("Commute"), rest([...BIG, ...SMALL]), { id: "cargo", people: true })}
          {plan && section("transit", t("With transit"), rest(TRANSIT), undefined, WITH_TRANSIT)}
          {plan?.go && <GoStartsOn go={plan.go} own={own} id="ride-types-go" />}
        </>
      )}
      {foot}
    </div>
  );
});

/** What a way looks like: a trail's sign as on the map, and a road, a paved path and a gravel one drawn from above. */
function WayIcon({ way }: { way: Way }) {
  return (
    <svg className="ride-way-icon" viewBox="-20 -14 40 28" width="40" height="28" aria-hidden="true">
      {way === "road" ? (
        <>
          <path d="M-7-13H7L15 13H-15Z" fill="#4b5563" stroke="#9ca3af" strokeWidth="1.5" />
          <path d="M0-11V11" stroke="#fde047" strokeWidth="2.2" strokeDasharray="5 4" />
        </>
      ) : way === "path" || way === "gravel" ? (
        <>
          <rect x="-19" y="-13" width="38" height="26" rx="6" fill="#4d8b52" />
          <path d="M-8 14C-8 4 6 4 6-14" fill="none" stroke={way === "path" ? "#e5e7eb" : "#c8a878"} strokeWidth="11" />
          {way === "gravel" && <path d="M-9 9h.1M-5 6h.1M-4 1h.1M1 2h.1M2-4h.1M7-6h.1M5-10h.1M-7 12h.1" stroke="#6b4f2c" strokeWidth="2.4" strokeLinecap="round" />}
        </>
      ) : way === "unrated" ? (
        sign("ring", MTB_TRAIL.color, 0, 0, true)
      ) : (
        sign(MTB_LEVELS[way - 1].sign, MTB_LEVELS[way - 1].color, 0, 0, true)
      )}
    </svg>
  );
}

/** What a ride type weighs, a card per factor, and what it does besides (lib/ridePriorities.ts). */
const RideTypeAbout = planScoped(function RideTypeAbout({ choice, preset, dials, onGraph }: { choice: Choice; preset: PresetId; dials: Dials; onGraph: PlanParts["onDeeper"] }) {
  const factors = rideFactors(preset, dials);
  const specials = rideSpecials(preset, dials);
  const ways = rideWays(preset, dials);
  return (
    <div className="ride-about">
      <div className="ride-about-top">
        <RideArt id={choice.id} mine={!!choice.own} />
        <p>{choice.own ? ownSummary(choice.own) : choice.people ? CARRYINGS.find((load) => load.id === "people")!.hint : presetSummary(rideOption(choice.id)!)}</p>
      </div>
      {ways.length > 0 && (
        <section className="ride-ways" aria-labelledby="ride-ways">
          <h3 id="ride-ways">{runs(preset) ? t("Runs on") : t("Rides on")}</h3>
          <ul role="list">
            {ways.map((way) => (
              <li key={way}>
                <WayIcon way={way} />
                {wayName(way)}
              </li>
            ))}
          </ul>
          {canAddTrails(preset, dials) && <p className="hint">{t("Add easy and unrated MTB trails in Change settings.")}</p>}
        </section>
      )}
      {factors.length > 0 && (
        <ul role="list" className="ride-factors" aria-label={t("What it weighs")}>
          {factors.map(({ id, graph, name, value, share, line, climbs }) => (
            <li key={name} className={climbs ? "ride-factor-climbs graphed" : graph && "graphed"}>
              <strong>{name}</strong>
              {value && <span className="ride-factor-value">{value}</span>}
              <span className="ride-factor-bar" aria-hidden="true">
                <i style={{ width: `${share * 100}%` }} />
              </span>
              <span className="hint">{line}</span>
              {(graph || climbs) && (
                <button type="button" id={`ride-deeper-${id}`} className="info-tip" aria-label={t("About {about}", { about: name })} onClick={() => onGraph(id as GraphId, value && !adjustable(id as GraphId, preset, dials) ? `${name}: ${value}` : name)}>
                  <Icon name="info" size={18} />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {specials.length > 0 && (
        <section className="ride-specials" aria-labelledby="ride-specials">
          <h3 id="ride-specials">{t("Also")}</h3>
          <InfoLines className="info-bullets" lines={specials} />
        </section>
      )}
    </div>
  );
});

/** The rider's own ride types (lib/ownRideTypes.ts), each with Remove, and Create. */
const MyRides = planScoped(function MyRides({ own, tile, onCreate }: { own: readonly OwnRideType[]; onCreate: () => void; tile: (choice: Choice, shape: string, words: undefined, corner: ReactNode, about: string) => ReactNode }) {
  const removed = useRemovedOwn();
  const list = useRef<HTMLUListElement>(null);
  useEffect(() => forgetRemovedOwn, []);
  const count = own.length + 1;
  const remove = (one: OwnRideType, at: number) => {
    removeOwn(one.id);
    // The tile goes: the focus to the one that takes its place (Create, after the last), not lost to the page.
    requestAnimationFrame(() => list.current?.querySelectorAll<HTMLElement>(".ride-tile")[at]?.focus());
  };
  return (
    <section aria-labelledby="ride-popup-mine" style={sharing(own.length > 0 ? rowsOf(count) : 0)}>
      <h3 id="ride-popup-mine">{t("Mine")}</h3>
      {/* Always in the page, so it is heard. */}
      <p className="hint own-ride-removed" role="status">
        {removed && (
          <>
            {t("Removed {name}.", { name: removed.own.name })}{" "}
            <button type="button" className="link" onClick={undoRemoveOwn}>
              {t("Undo")}
            </button>
          </>
        )}
      </p>
      <ul ref={list} className="ride-tiles">
        {own.map((one, i) =>
          tile(
            { own: one, id: ownSetup(one).preset },
            shapeOf(i, count),
            undefined,
            <button type="button" className="ride-fav" aria-label={t("Remove {name}", { name: one.name })} onClick={() => remove(one, i)}>
              <Icon name="trash" size={18} />
            </button>,
            ownSummary(one),
          ),
        )}
        <li className={`ride-tile-at ${count === 1 ? "flat whole" : shapeOf(count - 1, count)}`}>
          <button type="button" className="ride-tile ride-tile-new" onClick={onCreate}>
            <span className="ride-art" aria-hidden="true">
              <Icon name="plus" size={30} />
            </span>
            <span className="ride-tile-name">{t("Create")}</span>
          </button>
        </li>
      </ul>
    </section>
  );
});
