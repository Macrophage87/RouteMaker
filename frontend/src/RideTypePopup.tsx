/**
 * Go's ride types in a popup (the owner, 2026-12-23: "simple and intuitive that should allow you to select the most
 * common types for commuting all on one page", "a popup with all the choices"; his pick of the mockups, "Combined").
 * The first view is the ways to get somewhere, on one screen; More rides has the rest, and Settings the sliders. A
 * press picks and closes. Types that make no sense where the trip starts are left out (lib/ridePlaces.ts), and the
 * tiles close up. The one in use always shows, chosen.
 *
 * Plan opens the same tiles (Stephen, 2026-12-24: "Why not just use the same ride types from Go. and then offer an info
 * option"): `plan` adds What each does, a tile for passengers, and what Go starts on.
 *
 * Loaded on first use (app/Sheets.tsx RideSheet, RideTypePicker.tsx), with its pictures and styles.
 */
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Icon } from "./Icon.tsx";
import { RideArt } from "./rideTypeArt.tsx";
import { CARRYINGS, type Dials } from "./lib/dials.ts";
import { FavoriteStar, toggleFromPicker, useFavoriteRides } from "./lib/favoriteRides.ts";
import { t } from "./lib/i18n.ts";
import { forgetRemovedOwn, matchingOwn, ownSetup, removeOwn, requestCreate, undoRemoveOwn, useOwnRideTypes, useRemovedOwn, type OwnRideType } from "./lib/ownRideTypes.ts";
import { PresetName } from "./lib/presetName.ts";
import { presetLabel, presetSummary, rideIdOf, rideOption, type PresetId, type RideId } from "./lib/presets.ts";
import { offered, useRidePlaces } from "./lib/ridePlaces.ts";
import { filterRideGroups, RideTypeSearch } from "./lib/rideTypeGroups.ts";
import { planScoped } from "./lib/planScope.ts";
import { GoStartsOn, ownSummary, RideTypeCards, type GoDefault } from "./lib/rideTypeCards.ts";
import "./rideTypePopup.css";

const BIG: readonly PresetId[] = ["default", "novice", "fast"];
const SMALL: readonly RideId[] = ["ebike", "cargo", "bikeshare", "bikeshare:ebike", "walk"];
const TRANSIT: readonly RideId[] = ["bike-transit", "bike-transit:ebike", "bikeshare-transit", "bikeshare-transit:ebike", "walk-transit"];
export const COMMUTE_RIDES: readonly RideId[] = [...BIG, ...SMALL, ...TRANSIT];
export const FUN_RIDES: readonly PresetId[] = ["road-bike", "gravel", "mountain-bike", "mountain-goat", "trailmaxxing", "tandem", "run"];
export const GROUP_RIDES: readonly RideId[] = ["group-ride", "mass-ride", "rebalance", "rebalance:ebike"];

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
type Choice = { id: RideId; own?: undefined; people?: boolean } | { own: OwnRideType; id: PresetId; people?: undefined };
const keyOf = (choice: Choice) => (choice.own ? `own:${choice.own.id}` : choice.people ? PASSENGERS : choice.id);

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

export interface PlanParts {
  /** What each ride type does shows, in place of the tiles. */
  info: boolean;
  onInfo: (info: boolean) => void;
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

  const tile = (choice: Choice, shape: string, words?: { name: string; said: string }, corner?: ReactNode, about?: string) => {
    const key = keyOf(choice);
    const on = key === inUse;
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
        {more ? t("Commute") : t("More rides")}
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
        {about("commute", t("Commute"), COMMUTE_RIDES)}
        {about("fun", t("Fun and training"), FUN_RIDES)}
        {about("groups", t("Groups and work"), GROUP_RIDES)}
      </div>
    );
  }

  if (!more) {
    const small = offered(SMALL, here);
    const transit = offered(TRANSIT, here);
    const shown = new Set<string>([...BIG, ...small, ...transit]);
    // The one in use wherever it belongs (or though it is left out here), then what Go starts on, then every starred one
    // (the owner, 2026-12-23: "add favorites on the first screen if picked").
    const extra: Choice[] = [];
    for (const key of [inUse, goStartsOn, ...favorites]) {
      const ownOne = own.find((o) => `own:${o.id}` === key);
      const choice: Choice | null = ownOne ? { own: ownOne, id: ownSetup(ownOne).preset } : key.startsWith("own:") ? null : key === PASSENGERS ? { id: "cargo", people: true } : { id: key as RideId };
      if (!choice || shown.has(key)) continue;
      if (key !== inUse && offered([choice.id], here).length === 0) continue;
      shown.add(key);
      extra.push(choice);
    }
    return (
      <div ref={scope} className="ride-popup">
        <ul className="ride-tiles" style={sharing(1 + rowsOf(small.length) + Math.ceil(extra.length / 2))}>
          {BIG.map((id) => tile({ id }, "third"))}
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
  const section = (name: string, heading: string, ids: readonly RideId[], last?: Choice) =>
    ids.length > 0 && (
      <section aria-labelledby={`ride-popup-${name}`} style={sharing(rowsOf(ids.length + (last ? 1 : 0)))}>
        <h3 id={`ride-popup-${name}`}>{heading}</h3>
        <ul className="ride-tiles">
          {ids.map((id, i) => tile({ id }, shapeOf(i, ids.length + (last ? 1 : 0)), undefined, star(id), presetSummary(rideOption(id)!)))}
          {last && tile(last, shapeOf(ids.length, ids.length + 1), undefined, undefined, passengers.hint)}
        </ul>
      </section>
    );
  const starred = offered(favorites.filter((id) => !COMMUTE_RIDES.includes(id)), here, ride);
  const rest = (ids: readonly RideId[]) => offered(ids, here, ride).filter((id) => !starred.includes(id));
  const found = offered(filterRideGroups(query).flatMap((group) => group.ids), here, ride);
  return (
    <div ref={scope} className="ride-popup more">
      {looking && <RideTypeSearch id="ride-sheet-search" query={query} onQuery={setQuery} count={found.length} />}
      {query.trim() !== "" ? (
        <RideTypeCards ids={found} preset={pressed} onPick={onPick} idPrefix="ride-sheet" passengers={withPassengers} favorites={favorites} onFavorite={(id) => toggleFromPicker(id, scope.current)} />
      ) : (
        <>
          {section("favorites", t("Favorites"), starred)}
          <MyRides own={own} tile={tile} onCreate={plan?.onCreate ?? requestCreate} />
          {section("fun", t("Fun and training"), rest(FUN_RIDES))}
          {section("groups", t("Groups and work"), rest(GROUP_RIDES), plan && { id: "cargo", people: true })}
          {plan?.go && <GoStartsOn go={plan.go} own={own} id="ride-types-go" />}
        </>
      )}
      {foot}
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
