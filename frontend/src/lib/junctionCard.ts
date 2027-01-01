/**
 * Where the keyboard focus goes around a junction's card and its markers
 * (a11y review of integrate-2, 2.4.3; OWNER-DECISIONS 220: blind stokers plan
 * routes with their pilots, so the card has to be usable by a screen reader).
 * MapView.tsx does what these say; they are kept here so they are tested
 * without a DOM.
 *
 * - A card opened from the summary's list leaves the focus on the row: the
 *   row already says everything the card does, and taking the focus into the
 *   map would leave a keyboard rider about 28 stops from the list.
 * - A card opened from a marker takes the focus (its close button), and gives
 *   it back to the marker when it closes.
 * - Escape closes the card.
 * - After a group's zoom, the focus goes to the first member's new marker.
 */
import { movesList, ratedLines, streetViewLink, textLines, type JunctionGroup, type JunctionItem } from "./intersectionMarkers.ts";
import { t, tEs } from "./i18n.ts";

/** What opened the card: a marker on the map, or a row of the summary's list. */
export type CardOpener = "marker" | "list";

/**
 * Whether the card takes the focus as it opens: always, since it is a popup over the dimmed screen (MapView.tsx
 * asScreenCard) and a list row left with the focus sits behind it. Closing gives the focus back to the opener.
 */
export function cardTakesFocus(_opener: CardOpener): boolean {
  return true;
}

/**
 * Where the focus goes when the card closes: to what opened it, if the focus
 * was in the card or was lost with it (the page's body); otherwise it stays
 * where the rider put it (a click on the map, or a Tab out to the panel).
 */
export function focusAfterClose(opener: CardOpener, focusWasInCard: boolean, focusOnBody: boolean): CardOpener | null {
  return focusWasInCard || focusOnBody ? opener : null;
}

/**
 * Whether Escape closes the card: when one is open and the focus is in it, on
 * what opened it (a marker or a list row), or on the map or nowhere. Elsewhere
 * (a dialog of the panel, the search box) Escape is that control's own.
 */
export function escapeClosesCard(cardOpen: boolean, focusAt: "card" | "opener" | "map" | "body" | "other"): boolean {
  return cardOpen && focusAt !== "other";
}

/** The card's accessible name: "Very high stress junction, at 1.2 mi (2.0 km)". */
export function cardName(item: Pick<JunctionItem, "label" | "where"> & Partial<Pick<JunctionItem, "rated">>): string {
  const severity = item.label.split(":")[0];
  // A rated junction's title says what it is already: "Rated LTS 4 crossing, at 1.2 mi (2.0 km)".
  const where = `${item.where.charAt(0).toLowerCase()}${item.where.slice(1)}`;
  return item.rated ? `${severity}, ${where}` : tEs("{severity} junction, {where}", { severity, where });
}

/** The close button's name, for MapLibre's "Close popup". */
export const CARD_CLOSE_LABEL = tEs("Close junction card");

/** Which drawn group holds the junction at `index` (route order), or -1. */
export function groupHolding(groups: readonly Pick<JunctionGroup, "members">[], index: number): number {
  return groups.findIndex((group) => group.members.some((member) => member.index === index));
}

/**
 * The map's credits (a11y review of integrate-2, 2.4.11): MapLibre's compact
 * attribution opens expanded and closes only on the first drag. With the agency
 * credits it is 904 characters and covered about 68% of a 375 px phone's map,
 * junction markers and the card's close button included; and since it also holds
 * the map's info panel (lib/mapInfo.ts, Stephen 2026-10-19), it starts as the "i"
 * button (MapLibre's own collapsed state, which a tap opens) at every width, with
 * the OpenStreetMap credit beside it (styles.css), so the credit stays on screen.
 */

/** The few parts of the attribution control's element this touches. */
export interface CreditsElement {
  classList: { contains(name: string): boolean; remove(...names: string[]): void };
}

/** Collapse the credits as MapLibre's own first drag does; whether it did. */
export function collapseCredits(element: CreditsElement | null): boolean {
  if (!element) return false;
  if (!element.classList.contains("maplibregl-compact") || !element.classList.contains("maplibregl-compact-show")) return false;
  element.classList.remove("maplibregl-compact-show");
  return true;
}

/**
 * What a junction's card holds: its title, the reason, where it is, a rated junction's movements, its cost and how
 * to avoid it. A rated junction says this route's own movement, the others behind a fold (the owner, 2026-11-15: "that should tell us how stressful the junction is"). A Mass Ride's
 * junction with no major junction of the profile there has no cost line (junctionCorkText).
 */
export function junctionCardBody(item: JunctionItem): HTMLDivElement {
  const body = document.createElement("div");
  body.className = "junction-card";
  const title = document.createElement("strong");
  title.textContent = item.label.split(":")[0];
  const line = (text: string, className = "") => {
    const p = document.createElement("p");
    p.className = className;
    p.textContent = text;
    return p;
  };
  // What is crossed, then the control there: a line each.
  const reason = textLines(item.reason).map((text, i) => line(text, i === 1 ? "junction-card-control" : ""));
  const cost = item.costText ? textLines(item.costText).map((text) => line(text, "junction-card-cost")) : [];
  // This route's own movement in view; the others, with the cost, on a tap (Stephen 2026-12-27: "Simplicity should be
  // the default, unless people are intentionally going down the rabbit hole").
  const rated = item.rated ? ratedLines(item.rated) : [];
  const mine = rated.filter((move) => move.yours);
  const others = rated.filter((move) => !move.yours);
  let rest: HTMLElement[] = cost;
  if (mine.length && others.length) {
    const fold = document.createElement("details");
    fold.className = "junction-card-more";
    const summary = document.createElement("summary");
    summary.textContent = cost.length ? t("Other moves and cost") : t("Other moves");
    fold.append(summary, movesList(others), ...cost);
    rest = [fold];
  }
  const moves = rated.length ? [movesList(mine.length ? mine : others)] : [];
  body.append(title, ...reason, line(item.where, "junction-card-where"), streetViewLink([item.lon, item.lat]), ...moves, ...rest, line(tEs("Drag the route away to avoid it."), "hint"));
  return body;
}
