/**
 * Go's More ride types as cards (Stephen, 2026-10-15: "instead have a popout that has all these
 * options and explains things more"): each ride type a card with its name and one short sentence
 * (PresetOption.summary), the gist first; Plan's What each does shows the longer description.
 *
 * Each card is one button (with onFavorite, a star toggle beside it: lib/favoriteRides.ts FavoriteStar). Its name is the ride type's name (aria-labelledby, so the emoji of a
 * transit name are not read: PresetName); its sentence is its description (aria-describedby).
 * The ride type in use is pressed (aria-pressed), so it is said as well as shown. A
 * createElement component, so a test renders it (node's runner reads .ts, not .tsx).
 */
import { createElement as h, type ReactElement } from "react";
import { RIDES, presetDescription, presetLabel, presetSaid, presetSummary, rideIdOf, rideOption, type RideId } from "./presets.ts";
import { PresetName } from "./presetName.ts";
import { FavoriteStar } from "./favoriteRides.ts";
import { t } from "./i18n.ts";
import { CARRYINGS } from "./dials.ts";
import { ownSetup, type OwnRideType } from "./ownRideTypes.ts";
import { makesSense, useRidePlaces } from "./ridePlaces.ts";
import { sentences } from "./sentences.ts";
import { rideSummaryParts } from "./rideSummary.ts";
import { planScoped } from "../lib/planScope.ts";

/**
 * Go's default, from the ride type list (the owner, 2026-11-21: "make a button in the ride type list that will make it
 * the default for go"; since 2026-12-12 one "Go starts on" select, GoStartsOn). `key` is a ride type's id,
 * "default", or "own:<id>" for one of the rider's own; `current` is Go's now.
 */
export interface GoDefault {
  current: string;
  onSet: (key: string) => void;
}

/** One of the rider's own in a line: its ride type, then what its sliders set ("Direct · balanced traffic · waits count 3x"). */
export function ownSummary(own: OwnRideType): string {
  const { preset, dials } = ownSetup(own);
  return [presetLabel(rideIdOf(preset, dials)), ...rideSummaryParts(preset, dials).slice(1).filter((part) => part !== t("now"))].join(" · ");
}

/** Mass Ride is never Go's (Settings' Primary Go method leaves it out too). */
export const takesGoDefault = (key: string) => key !== "mass-ride";

/**
 * What Go starts on, once for all ride types (the owner, 2026-12-12: "The extra spot for make go's default
 * is making things more spread out"): a labeled select, "Go starts on", in place of a button under every card. Default,
 * then each built-in ride type Go can take (not Mass Ride), then the rider's own under "My ride types".
 */
export const GoStartsOn = planScoped(function GoStartsOn({ go, own, id }: { go: GoDefault; own: readonly OwnRideType[]; id: string }): ReactElement {
  const option = (value: string, words: string) => h("option", { key: value, value }, words);
  // Only what makes sense at the trip's start, and always the one chosen (lib/ridePlaces.ts).
  const here = useRidePlaces();
  const mine = own.filter((o) => takesGoDefault(ownSetup(o).preset));
  return h(
    "div",
    { className: "go-starts-on" },
    h("label", { htmlFor: id }, t("Go starts on")),
    h(
      "select",
      { id, value: go.current, onChange: (event: { currentTarget: HTMLSelectElement }) => go.onSet(event.currentTarget.value) },
      option("default", presetSaid("default")),
      RIDES.filter((p) => p.id !== "default" && takesGoDefault(p.id) && (p.id === go.current || makesSense(p.id, here))).map((p) => option(p.id, presetSaid(p.id))),
      mine.length > 0 ? h("optgroup", { label: t("My ride types") }, mine.map((o) => option(`own:${o.id}`, o.name))) : null,
    ),
  );
});

export const RideTypeCards = planScoped(function RideTypeCards({
  ids,
  preset,
  onPick,
  idPrefix,
  favorites,
  onFavorite,
  full,
  passengers,
}: {
  ids: readonly RideId[];
  preset: RideId;
  onPick: (id: RideId) => void;
  /** Makes the name and sentence ids unique in the page. */
  idPrefix: string;
  /** The rider's favorites: with onFavorite, each card has its star (lib/favoriteRides.ts). */
  favorites?: readonly RideId[];
  onFavorite?: (id: RideId) => void;
  /** The whole description, a line each (Plan's What each does), in place of the few words. */
  full?: boolean;
  /** Plan's: Cargo with passengers, a card of its own after Cargo. */
  passengers?: { on: boolean; onPick: () => void };
}): ReactElement {
  const load = CARRYINGS.find((c) => c.id === "people")!;
  return h(
    "ul",
    { className: "ride-type-cards ride-sheet-cards" },
    ids.flatMap((id) => {
      const option = rideOption(id);
      const current = id === preset;
      const nameId = `${idPrefix}-${id}-name`;
      const aboutId = `${idPrefix}-${id}-about`;
      const card = h(
        "li",
        { key: id, className: `ride-type-card${current ? " current" : ""}${onFavorite ? " has-fav" : ""}` },
        h(
          "button",
          {
            type: "button",
            "aria-pressed": current,
            "aria-labelledby": nameId,
            "aria-describedby": aboutId,
            onClick: () => onPick(id),
          },
          h("strong", { id: nameId }, h(PresetName, { id })),
          option && full
            ? h("span", { id: aboutId, className: "hint hint-lines" }, sentences(presetDescription(option)).map((line) => h("span", { key: line }, line, " ")))
            : h("span", { id: aboutId, className: "hint" }, option ? presetSummary(option) : ""),
        ),
        onFavorite ? h(FavoriteStar, { id, on: favorites?.includes(id) ?? false, onToggle: onFavorite }) : null,
      );
      if (id !== "cargo" || !passengers) return [card];
      return [
        card,
        h(
          "li",
          { key: "passengers", className: `ride-type-card${passengers.on ? " current" : ""}` },
          h(
            "button",
            { type: "button", "aria-pressed": passengers.on, "aria-labelledby": `${idPrefix}-passengers-name`, "aria-describedby": `${idPrefix}-passengers-about`, onClick: passengers.onPick },
            h("strong", { id: `${idPrefix}-passengers-name` }, load.label),
            h("span", { id: `${idPrefix}-passengers-about`, className: "hint" }, load.hint),
          ),
        ),
      ];
    }),
  );
});
