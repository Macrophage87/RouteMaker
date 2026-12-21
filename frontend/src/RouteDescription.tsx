/**
 * The route summary's "Route description" (OWNER-DECISIONS 220): the route in
 * words, stretch by stretch, for riders who hear it rather than see the map -
 * many blind cyclists ride as tandem stokers. A component of its own so App.tsx
 * only places it.
 *
 * - A heading, so a screen reader can jump to it.
 * - A disclosure button (aria-expanded) over an ordered list: closed unless the
 *   rider has opened it before. Nothing is announced when the route changes;
 *   the list just updates.
 * - One sentence to an item, with the severity and the tier in words, never in
 *   colour alone.
 * - A "Full detail" checkbox (only where the overview is shorter): the overview
 *   merges short stretches, the full list shows every entry; remembered.
 * - "Copy description" and "Download as text" (a cue sheet, no network) take
 *   whichever view is shown.
 *
 * In the sidebar redesign (OWNER-DECISIONS 312) it is also "Directions (N steps)", one of the route
 * summary's folds: `fold` draws the same list, checkbox and buttons inside a native <details> with
 * that summary, in place of its own heading and toggle button. Without `fold` it is as it was.
 */
import { AVOID_SYMBOL } from "./lib/avoidJunctions.ts";
import { serverTextAttributes, t } from "./lib/i18n.ts";
import { useEffect, useId, useRef, useState } from "react";
import type { RouteResponse } from "./lib/api.ts";
import "./routeDescription.css";
import { FEDERAL_UNCHECKED } from "./lib/federalStops.ts";
import { hazardLines } from "./lib/massHazards.ts";
import { RouteHazardSwatch } from "./lib/routeHazards.ts";
import { useHighStressLanes } from "./useStressStyle.ts";
import { stepLine, tierKey } from "./lib/stepLine.ts";
import { withBlaze } from "./BlazeChip.tsx";
import { segmentClass, segmentStyle, stressSegments } from "./lib/stressBar.ts";
import { ROUTE_FOLDS, ROUTE_FOLD_GROUP, copyText, selectionCopy, stepsCount } from "./lib/sidebar.ts";
import { Fold } from "./lib/sidebarParts.ts";
import {
  DESCRIPTION_HEADING,
  chevron,
  crossingsOf,
  cueSheetFileName,
  descriptionEntries,
  type DescriptionView,
  descriptionText,
  capacityLead,
  hasOverview,
  lanesHiddenNote,
  readOpen,
  readView,
  toggleLabel,
  toggleName,
  viewFor,
  writeOpen,
  writeView,
  isRouteNotice,
  noticeParts,
  noticesLine,
} from "./lib/routeDescription.ts";

/** A level's chip, as the stress bar colours it ("2.5" is the half step after 2). */
function TierChip({ tier }: { tier: number }) {
  const key = tierKey(tier);
  const segment = stressSegments({ [key]: 1 }).find((s) => s.key === key);
  if (!segment) return null;
  return <span className={`swatch step-chip ${segmentClass(segment)}`} style={segmentStyle(segment)} aria-hidden="true" />;
}

/** How long the copy reply waits after clearing, so that it is a change a screen reader says. */
export const COPY_REPLY_DELAY_MS = 150;

function copy(text: string): Promise<boolean> {
  return copyText(text, navigator.clipboard, selectionCopy);
}

export function RouteDescription({
  route,
  fold = false,
  federal = [],
}: {
  route: RouteResponse;
  fold?: boolean;
  /**
   * A Mass Ride's federal-land lines (lib/federalStops.ts federalLines, item 239): the heading
   * line, the stops on federal land and the parkway stretches; empty elsewhere.
   */
  federal?: readonly string[];
}) {
  // No Start ride here any more (Plan on a phone, P10: one of each control): the route row's Start and Plan's bar
  // hold it (it was offered with the directions too, WEB-NAV-plan.md Q1, OWNER-DECISIONS 465).
  const [open, setOpen] = useState<boolean>(() => readOpen());
  const [chosen, setChosen] = useState<DescriptionView>(() => readView());
  const choice = hasOverview(route);
  // In the fold, Full detail is always offered: the steps are one line each without it (intuitiveness review).
  const view = fold ? chosen : viewFor(route, chosen);
  const brief = fold && view !== "full";
  const showHighLanes = useHighStressLanes(); // the entries and the text follow the "Show bike lanes on high-stress roads" switch
  const entries = descriptionEntries(route, view, showHighLanes);
  const hiddenNote = lanesHiddenNote(route, view, showHighLanes);
  // A Mass Ride's riders per minute, said first (OWNER-DECISIONS 325); null on every other ride type.
  const lead = capacityLead(route);
  // Said only after the rider presses Copy: a reply to their action, not a
  // announcement about the route.
  const [copied, setCopied] = useState<"" | "done" | "failed">("");
  // Which press the status line answers: a reply to an earlier one is dropped.
  const presses = useRef(0);
  const listId = useId();
  // A confirmation of one press is not left standing over the next route.
  useEffect(() => setCopied(""), [route.description]);
  if (entries === null) return null;

  const toggle = () => {
    setOpen(!open);
    writeOpen(!open);
  };
  const onView = (full: boolean) => {
    const next: DescriptionView = full ? "full" : "overview";
    setChosen(next);
    writeView(next);
  };
  const onCopy = async () => {
    // Cleared first and set again a moment later, so a second press is said
    // again: the same words written over themselves change nothing a screen
    // reader hears (a11y re-check of 2b0cf00).
    const press = ++presses.current;
    setCopied("");
    const done = await copy(descriptionText(route, view, federal));
    window.setTimeout(() => {
      if (press === presses.current) setCopied(done ? "done" : "failed");
    }, COPY_REPLY_DELAY_MS);
  };
  const onDownload = () => {
    const blob = new Blob([descriptionText(route, view, federal)], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = cueSheetFileName(route);
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  };

  // In the fold, the notices (the feeds not read, the park alerts and advisories that could not be placed) are one
  // closed line, not the list's first lines: step 1 comes first (P10). The copy and the text file keep them in place.
  const notices = fold ? entries.filter(isRouteNotice) : [];
  const steps = fold ? entries.filter((entry) => !isRouteNotice(entry)) : entries;
  const noticeBlock =
    notices.length > 0 ? (
      <details className="route-notices">
        <summary>
          {noticesLine(notices.length)}
          <span aria-hidden="true"> ›</span>
        </summary>
        <ul>
          {notices.map((entry, i) => {
            const parts = noticeParts(entry.text);
            return (
              <li key={i}>
                {parts.words}
                {parts.url && (
                  <>
                    {" "}
                    <a href={parts.url} target="_blank" rel="noopener noreferrer">
                      {parts.site}
                    </a>
                  </>
                )}
                {entry.citation && <small className="description-citation">{entry.citation}</small>}
              </li>
            );
          })}
        </ul>
      </details>
    ) : null;

  const items = steps.map((entry, i) => {
    const crossings = crossingsOf(entry);
    const line = brief ? stepLine(entry) : null;
    if (line) {
      return (
        <li key={i} className="description-stretch description-brief" {...serverTextAttributes()}>
          {line.tier !== null && <TierChip tier={line.tier} />}
          {/* A blazed trail's painted blaze right after its name (BlazeChip.tsx), named for screen readers. */}
          <span className="step-words">{withBlaze(line.words, entry.turn?.onto ?? entry.street, entry.blaze)}</span>
          <span className="step-distance"> · {line.distance}</span>
          {line.warn && <span className="step-warn"> · {line.warn}</span>}
          {crossings.length > 0 && (
            <ol className="description-crossings" aria-label={t("Crossings in this group, in route order")}>
              {crossings.map((crossing, k) => (
                <li key={k}>{crossing.text}</li>
              ))}
            </ol>
          )}
        </li>
      );
    }
    return (
      <li key={i} className={`description-${entry.kind}`} {...serverTextAttributes()}>
        {/* An Avoid-rated junction (307, 310): the symbol is seen, not heard; the text names it (309). */}
        {entry.kind === "avoid" && (
          <span className="avoid-symbol" aria-hidden="true">
            {AVOID_SYMBOL}{" "}
          </span>
        )}
        {/* A known road hazard (v0.10.0): the map's dark circle, seen, not heard; the text names it. */}
        {entry.kind === "hazard" && (
          <span className="route-hazard-symbol" aria-hidden="true">
            <RouteHazardSwatch size={14} />
          </span>
        )}
        {/* Full detail too: a blazed trail's painted blaze right after its name in the sentence (BlazeChip.tsx). */}
        {entry.kind === "stretch" ? withBlaze(entry.text, entry.turn?.onto ?? entry.street, entry.blaze) : entry.text}
        {/* A closure's source and until when, in small print (v0.8.2: "Citations in small text, not read out"). */}
        {entry.citation && <small className="description-citation">{entry.citation}</small>}
        {crossings.length > 0 ? (
          // A group's crossings, each with its mile marker (OWNER-DECISIONS 248).
          <ol className="description-crossings" aria-label={t("Crossings in this group, in route order")}>
            {crossings.map((crossing, k) => (
              <li key={k}>{crossing.text}</li>
            ))}
          </ol>
        ) : null}
      </li>
    );
  });

  // Named in the list's own words, before the steps (item 239): a reader who cannot point at the map's
  // shading hears which stops are on federal land and which stretches are on a parkway.
  const federalBlock = (hidden: boolean) =>
    federal[0] === FEDERAL_UNCHECKED ? (
      // "Federal land could not be checked for this route.": one line, not a heading over a list.
      <p className="federal-route federal-unchecked" hidden={hidden}>
        {federal[0]}
      </p>
    ) : federal.length > 1 ? (
      <div className="federal-route" hidden={hidden}>
        <p className="federal-route-heading" id={`${listId}-federal`}>
          {federal[0]}
        </p>
        <ul aria-labelledby={`${listId}-federal`}>
          {federal.slice(1).map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ul>
      </div>
    ) : null;

  // A Mass Ride's rider-marked hazards in riding order (FOLLOWUP-MASSRIDE-MAP part 3, 325), before the steps,
  // as the federal-land lines are: a heading line and a list, each with its level and reason in words.
  const hazards = hazardLines(route);
  const hazardBlock = (hidden: boolean) =>
    hazards.length > 1 ? (
      <div className="hazard-route" hidden={hidden} {...serverTextAttributes()}>
        <p className="hazard-route-heading" id={`${listId}-hazards`}>
          {hazards[0]}
        </p>
        <ol aria-labelledby={`${listId}-hazards`}>
          {hazards.slice(1).map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ol>
      </div>
    ) : null;

  const actions = (
    <div className="actions description-actions">
      <button type="button" onClick={onCopy}>
        {t("Copy description")}
      </button>
      <button type="button" onClick={onDownload}>
        {t("Download as text")}
      </button>
      <span role="status" className="hint description-status">
        {copied === "done" ? t("Copied.") : copied === "failed" ? t("Could not copy. Use Download as text.") : ""}
      </span>
    </div>
  );

  if (fold) {
    // No fold for a route with no steps ("Directions (0 steps)": the correctness review's N9). Its h3
    // comes first, out of sight, so a screen reader still jumps to the directions by heading (the a11y
    // review's S5); the fold itself is lib/sidebarParts.ts Fold, which a test renders.
    if (entries.length === 0) return null;
    return (
      <Fold
        title={ROUTE_FOLDS.directions.title}
        count={stepsCount(steps.length)}
        icon="list"
        heading={ROUTE_FOLDS.directions.title}
        headingId="route-description-heading"
        open={open}
        className="route-description"
        name={ROUTE_FOLD_GROUP}
        onToggle={(now) => {
          if (now !== open) {
            setOpen(now);
            writeOpen(now);
          }
        }}
      >
        <label className="description-view">
          <input type="checkbox" checked={view === "full"} onChange={(e) => onView(e.target.checked)} />
          {t("Full detail")}
        </label>
        {lead && <p className="hint capacity-lead">{lead}</p>}
        {hazardBlock(false)}
        {federalBlock(false)}
        {hiddenNote && <p className="hint lanes-hidden">{hiddenNote}</p>}
        {noticeBlock}
        <ol className="description-list">{items}</ol>
        {actions}
      </Fold>
    );
  }

  return (
    <section className="route-description" aria-labelledby="route-description-heading">
      <h3 id="route-description-heading">{DESCRIPTION_HEADING}</h3>
      <button
        type="button"
        className="description-toggle"
        aria-label={toggleName(entries, view, choice)}
        aria-expanded={open}
        aria-controls={listId}
        onClick={toggle}
      >
        <span aria-hidden="true">{chevron(open)} </span>
        {toggleLabel(entries, view, choice)}
      </button>
      {choice ? (
        <label className="description-view">
          <input type="checkbox" checked={view === "full"} onChange={(e) => onView(e.target.checked)} />
          {t("Full detail")}
        </label>
      ) : null}
      {/* No scroll box of its own: the panel scrolls, so the list is read and
          scrolled like the rest of it by keyboard in every browser (a11y re-check
          of 2b0cf00, 2.1.1), with no extra Tab stop. */}
      {lead && (
        <p className="hint capacity-lead" hidden={!open}>
          {lead}
        </p>
      )}
      {hazardBlock(!open)}
      {federalBlock(!open)}
      {hiddenNote && (
        <p className="hint lanes-hidden" hidden={!open}>
          {hiddenNote}
        </p>
      )}
      <ol id={listId} className="description-list" hidden={!open}>
        {items}
      </ol>
      {actions}
    </section>
  );
}
