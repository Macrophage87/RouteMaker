/**
 * A trail's blaze in the directions (Stephen, 2026-12-21: "Add colored blazes for directions"): a stretch on a blazed
 * trail carries `blaze` (the API's DescriptionEntry.blaze; core/trail_blazes.py), and Go's steps and Ride's turn card
 * show a small painted blaze right after the trail's name, in the map's shade of it (stressStyle.js BLAZE_LABEL, light
 * or dark with the theme). A chip, not the name in the color: white and yellow on the light card and black on the dark
 * one fall under 3:1 as text, so the name keeps its own color and the chip's white edge and dark rim carry the contrast
 * (3:1 or more on either card, blazeChip.css). Named for screen readers ("Red blaze"); the words and voice are unchanged.
 */
import type { CSSProperties, ReactNode } from "react";
import { wayWords } from "./lib/navigate.ts";
import { BLAZE_LABEL } from "./stressStyle.js";
import { t } from "./lib/i18n.ts";
import "./blazeChip.css";

type Blaze = keyof typeof BLAZE_LABEL.light;

/** Each blaze's name, said for the chip. */
const BLAZE_NAMES: Record<Blaze, () => string> = {
  red: () => t("Red blaze"),
  orange: () => t("Orange blaze"),
  yellow: () => t("Yellow blaze"),
  green: () => t("Green blaze"),
  blue: () => t("Blue blaze"),
  purple: () => t("Purple blaze"),
  white: () => t("White blaze"),
  black: () => t("Black blaze"),
  brown: () => t("Brown blaze"),
  pink: () => t("Pink blaze"),
};

/** The blaze when it is one the map draws; null for none or a word it does not know (an older or newer server). */
export function knownBlaze(blaze: string | null | undefined): Blaze | null {
  return blaze && Object.hasOwn(BLAZE_NAMES, blaze) ? (blaze as Blaze) : null;
}

/** The blaze's name for a screen reader ("Red blaze"); empty for none. */
export function blazeName(blaze: string | null | undefined): string {
  const known = knownBlaze(blaze);
  return known ? BLAZE_NAMES[known]() : "";
}

/** The painted blaze: a small upright mark in the blaze's shade, named for screen readers. Nothing for no blaze. */
export function BlazeChip({ blaze }: { blaze: string | null | undefined }) {
  const known = knownBlaze(blaze);
  if (!known) return null;
  const style = { "--blaze-light": BLAZE_LABEL.light[known], "--blaze-dark": BLAZE_LABEL.dark[known] } as CSSProperties;
  return <span className="blaze-chip" role="img" aria-label={BLAZE_NAMES[known]()} data-blaze={known} style={style} />;
}

/**
 * `words` with the blaze chip right after `street` where they name it (the turn card's "Left onto Rock Creek Trl": the
 * name as shortened there, its spaces kept as the card keeps them); `words` alone with no blaze, or where they do not
 * name the street (a chip beside another name would mislead).
 */
export function withBlaze(words: string, street: string | null | undefined, blaze: string | null | undefined, shorten: (text: string) => string = (s) => s): ReactNode {
  if (!knownBlaze(blaze)) return words;
  const plain = words.replace(/\u00a0/g, " ");
  const name = street ? shorten(street).replace(/\u00a0/g, " ").replace(/\.$/, "") : "";
  // The API's own word for a way ("Unnamed Trail") is said in the rider's language, capitalized where it starts the line.
  const way = street ? wayWords(street) : "";
  const shown = [name, way, way.charAt(0).toLocaleUpperCase() + way.slice(1)].find((n) => n && plain.includes(n));
  if (!shown) return words;
  const end = plain.lastIndexOf(shown) + shown.length;
  return (
    <>
      {words.slice(0, end)}
      <BlazeChip blaze={blaze} />
      {words.slice(end)}
    </>
  );
}
