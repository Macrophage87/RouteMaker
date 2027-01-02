/**
 * A stop's card (Stephen 2026-10-19: "when pressing on food or other stops provide information on what's there
 * including a link to the website if available. Then offer a route/detour here", and "don't auto route"): a press
 * on a food, sight, repair, water or restroom point, or on a lettered pin, opens this card and never routes by
 * itself. Most important first: the name, what it is and whether it is open, how far; then the one action and the
 * website. The action is Ride here before there is a route and Add as stop (the detour) with one: Ride here, as the
 * Eat and Water lists name the same action (the 2026-10-29 review: the card said Route here, untranslated).
 */
import type { LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import { hoursText } from "./openingHours.ts";
import type { Zone } from "./zones.ts";
import type { SightPlace } from "./places.ts";

export const ROUTE_HERE = t("Ride here");
export const ADD_AS_STOP = t("Add as stop");
/** A ferry's crossing (lib/ferries.ts): two stops and the line between, so not "a stop". */
export const ADD_TO_ROUTE = t("Add to route");

export interface StopAction {
  text: typeof ROUTE_HERE | typeof ADD_AS_STOP | typeof ADD_TO_ROUTE;
  run(): void;
}

/** What a stop's card offers for `point`, named `name`; null when it offers nothing (a ride under way). */
export type StopActionFor = (point: LonLat, name: string) => StopAction | null;

/** A link out of the app: what it says, what a screen reader says, and where it goes. */
export interface CardLink {
  text: string;
  label: string;
  href: string;
}

export interface StopCardWords {
  /** The name, first and bold. */
  title: string;
  /** What's there, open now, how far: one short line each. */
  lines: readonly string[];
  /** A place to see's brief description, after the first line; English, whatever the app's language. */
  about?: string;
  /** The place's own website, where OSM has one. */
  website?: string | null;
  /** A place to see's links, in place of `website` (`sightLinks`). */
  links?: readonly CardLink[];
  /** What a card adds of its own under the lines (a ghost bike's summary and news links, lib/ghostBikes.ts). */
  more?: HTMLElement;
}

/**
 * "Open now · closes 10 PM." where the mapped hours can be read at `at`, else the hours cleaned up ("Hours: Mon–Fri
 * 9 AM–5 PM."; lib/openingHours.ts); nothing with no hours mapped.
 */
export function openNowText(hours: string | undefined, at: Date, zone?: Zone): string | null {
  return hours ? `${hoursText(hours, at, zone)}.` : null;
}

/** A website only if it is a web address (http or https): mapped text is never followed as a script or an app link. */
export function safeWebsite(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.href : null;
  } catch {
    return null;
  }
}

function websiteLinks(name: string, url: string | null | undefined): CardLink[] {
  const href = safeWebsite(url);
  return href ? [{ text: t("Website"), label: t("Website: {place} (opens in a new tab)", { place: name }), href }] : [];
}

/**
 * Where to read more about a place to see (Stephen 2026-12-26: "Add links to more information for all the
 * attractions"): its website and its Wikipedia article, or with neither a web search for its name and town, which
 * says nothing about the rider.
 */
export function sightLinks({ name, website, article, town }: SightPlace): CardLink[] {
  const links = websiteLinks(name, website);
  if (article) links.push({ text: t("Wikipedia"), label: t("Wikipedia: {place} (opens in a new tab)", { place: name }), href: `https://en.wikipedia.org/wiki/${encodeURIComponent(article.replace(/ /g, "_"))}` });
  if (!links.length) links.push({ text: t("Search the web"), label: t("Search the web: {place} (opens in a new tab)", { place: name }), href: `https://duckduckgo.com/?q=${encodeURIComponent(town ? `${name} ${town}` : name)}` });
  return links;
}

/** A description from our data, which is in English whatever the app's language (also lib/ghostBikes.ts). */
export function aboutElement(text: string): HTMLElement {
  const p = document.createElement("p");
  p.lang = "en";
  p.textContent = text;
  return p;
}

/**
 * The card as DOM: the words, then a row with the action (a button; `done` runs first, to close the card) and the
 * links (each opens in a new tab and says so to a screen reader).
 */
export function stopCardElement(words: StopCardWords, action: StopAction | null, done: () => void): HTMLElement {
  const body = document.createElement("div");
  body.className = "place-card";
  const title = document.createElement("strong");
  title.textContent = words.title;
  body.appendChild(title);
  words.lines.forEach((line, i) => {
    const p = document.createElement("p");
    p.textContent = line;
    body.appendChild(p);
    if (i === 0 && words.about) body.appendChild(aboutElement(words.about));
  });
  if (words.more) body.appendChild(words.more);
  const links = words.links ?? websiteLinks(words.title, words.website);
  if (!action && !links.length) return body;
  const row = document.createElement("div");
  row.className = "station-actions place-card-actions";
  if (action) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = action.text;
    button.setAttribute("aria-label", `${action.text}: ${words.title}`);
    button.addEventListener("click", () => {
      done();
      action.run();
    });
    row.appendChild(button);
  }
  for (const link of links) {
    const a = document.createElement("a");
    a.href = link.href;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.className = "food-web";
    a.textContent = link.text;
    a.setAttribute("aria-label", link.label);
    row.appendChild(a);
  }
  body.appendChild(row);
  return body;
}
