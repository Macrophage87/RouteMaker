/**
 * The sidebar's parts that a test renders (OWNER-DECISIONS 312): the Ride line, the route summary's
 * folds, the legend's junction markers, and the two parts built for open owner questions. Written
 * with createElement, as stressLegend.ts and federalLegend.ts are, because node's test runner reads
 * .ts and not .tsx (Sidebar.tsx re-exports them for App.tsx).
 *
 * Each is a real button or a real <details>, with its state in aria-expanded (or the element's own)
 * and its words in text; none depends on colour.
 */
import { Fragment, createContext, createElement as h, useEffect, useId, useRef, useState, type ReactElement, type ReactNode } from "react";
import { t } from "./i18n.ts";
import { UPDATE_ROUTE } from "./savedRoutes.ts";
import { RIDE_ACTION_SPOKEN, RIDE_SETTINGS_LABEL, foldTitle, rideActionLabel } from "./sidebar.ts";
import { SEVERITY_COLOURS, warningIconSvg, type Severity } from "./intersectionMarkers.ts";
import { stressZoomNotice } from "./stressLegend.ts";
import { ACCESSIBILITY_ADDRESS_NOTE, ACCESSIBILITY_HINT, ACCESSIBILITY_LABEL } from "./accessibilitySwitch.ts";
import { ICON_PATHS, type IconName } from "./iconPaths.ts";
import { planScoped } from "../lib/planScope.ts";

/** A line icon for createElement modules (Icon.tsx's twin), hidden from assistive technology. */
export function lineIcon(name: IconName, size = 18): ReactElement {
  return h("svg", {
    className: "icon",
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 2,
    strokeLinecap: "round",
    strokeLinejoin: "round",
    "aria-hidden": "true",
    focusable: "false",
    dangerouslySetInnerHTML: { __html: ICON_PATHS[name] },
  });
}

/**
 * The Ride section (edit-route redesign, Stephen 2026-10-18): the ride type's own button first (`typeCard`, Plan's
 * RideTypePicker; Go's Ride sheet lists the ride types itself and passes none), then the Ride settings line: its
 * label, the sliders' summary as chips, and Adjust, which opens the controls (`children`). A heading holds the
 * line's button, so a screen reader can jump to it. The controls stay in the page while closed (hidden), so nothing
 * they hold is lost. The region is named "Ride" alone: the button's name holds the summary, which changes with every
 * edit (the a11y review's N4). The action is shown as Adjust or Done but heard as Adjust, its state in
 * aria-expanded, so a screen reader does not say "Done, expanded" (N8).
 */
/**
 * Open Ride settings. On a phone it is the whole screen (the owner, 2026-11-21: "make it a full size new screen"), so
 * modal there: nothing behind it to tab into. On a computer a side panel, and the map bar's Route stays in reach.
 */
function openDialog(dialog: HTMLDialogElement): void {
  const phone = typeof window !== "undefined" && window.matchMedia?.("(max-width: 720px)").matches;
  if (phone && dialog.showModal) dialog.showModal();
  else dialog.show?.();
}

/** Closes Ride settings as Done does, and plans nothing: for a save from the name box in it (SaveOwnRideType.tsx). */
export const CloseRideSettings = createContext<() => void>(() => {});

export const RideSettings = planScoped(function RideSettings({
  summary,
  spoken,
  typeCard,
  popout,
  children,
}: {
  summary: string;
  spoken: string;
  typeCard?: ReactNode;
  /**
   * Plan (the owner, 2026-11-20: "Have it pop out to all ride parameters"): Adjust opens every control in a popup over
   * the map, titled `popout.title`, instead of under the line; Go too (2026-11-21). `shown` false (Go's Ride sheet
   * closed) closes the popup with it, so it is never left open behind a closed sheet.
   */
  popout?: {
    title: string;
    shown?: boolean;
    openSignal?: number;
    onDone?: () => void;
    /** Go: no line and no Adjust; the ride type popup's Settings opens it (the owner's pick, 2026-12-23). Each new `n`
     *  opens it, the focus on its title or on the slider named. */
    ask?: { n: number; dial?: string };
    /** After the settings, above Done (Go's Start ride). */
    end?: ReactNode;
    /**
     * Plan on a phone, where this screen covers the map bar's Update route: with a setting changed since the route was
     * drawn, Done reads Update route, and closes and routes. Null otherwise. Escape and Back close with the change not
     * routed, as ever.
     */
    onUpdate?: (() => void) | null;
  };
  children?: ReactNode;
}): ReactElement {
  const [open, setOpen] = useState(false);
  const bodyId = useId();
  const titleId = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const hidden = popout?.shown === false;
  useEffect(() => {
    if (!hidden) return;
    dialogRef.current?.close?.();
    setOpen(false);
  }, [hidden]);
  // Opened from elsewhere (the ride type list's Create custom): each new count opens it; the count at mount does not.
  const openSignal = popout?.openSignal ?? 0;
  const signalAtMount = useRef(openSignal);
  useEffect(() => {
    if (openSignal === signalAtMount.current || hidden) return;
    signalAtMount.current = openSignal;
    const dialog = dialogRef.current;
    setOpen(true);
    if (dialog && !dialog.open) openDialog(dialog);
  }, [openSignal, hidden]);
  const onUpdate = popout?.onUpdate ?? null;
  const ask = popout?.ask;
  const askAtMount = useRef(ask?.n);
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!ask || ask.n === askAtMount.current || hidden || !dialog) return;
    askAtMount.current = ask.n;
    setOpen(true);
    if (!dialog.open) openDialog(dialog);
    const dial = ask.dial ? dialog.querySelector<HTMLElement>(`[data-dial="${ask.dial}"]`) : null;
    dial?.scrollIntoView?.({ block: "center" });
    (dial?.querySelector<HTMLElement>("input:not([disabled])") ?? dialog.querySelector<HTMLElement>("h2"))?.focus({ preventScroll: true });
  }, [ask, hidden]);
  // UI-CLEANUP (the approved mockup's Plan): the summary's parts as a row of chips (traffic, hills, when, then
  // anything else set), all one button, so the row is one press and one name.
  const chips = summary === "" ? [] : summary.split(" · ");
  const lineText = h(
    "span",
    { className: "ride-line-text" },
    h("span", { className: "ride-line-label" }, RIDE_SETTINGS_LABEL()),
    h(
      "span",
      { className: "ride-line-summary", "aria-hidden": "true" },
      ...chips.map((chip, i) => h("span", { key: i, className: "ride-chip" }, chip)),
    ),
    h("span", { className: "visually-hidden" }, `: ${spoken}.`),
  );
  if (popout) {
    // Not modal: the route and the map bar stay in reach while it is open (a change plans nothing until Route or
    // Update route is pressed, as under the line). Escape and Done close it and give the focus back to Adjust.
    const show = (next: boolean) => {
      const dialog = dialogRef.current;
      setOpen(next);
      if (!dialog) return;
      if (next && !dialog.open) {
        openDialog(dialog);
        dialog.querySelector<HTMLElement>("h2")?.focus({ preventScroll: true });
      } else if (!next && dialog.open) {
        dialog.close();
        buttonRef.current?.focus({ preventScroll: true });
      }
    };
    const done = () => {
      show(false);
      popout.onDone?.();
    };
    return h(
      "section",
      ask ? { className: "ride-settings-away" } : { className: "ride-settings", "aria-label": "Ride" },
      typeCard ?? null,
      ask ? null : h(
        "h2",
        { id: "ride-settings-heading", className: "ride-line" },
        h(
          "button",
          {
            type: "button",
            ref: buttonRef,
            className: "ride-line-button",
            "aria-haspopup": "dialog",
            "aria-expanded": open,
            "aria-controls": bodyId,
            onClick: () => show(!open),
          },
          lineText,
          h("span", { className: "ride-line-action" }, ` ${RIDE_ACTION_SPOKEN()}`),
        ),
      ),
      // The controls stay in the page while it is closed, so nothing they hold is lost.
      h(
        "dialog",
        {
          id: bodyId,
          ref: dialogRef,
          className: "plan-ride-settings",
          "aria-labelledby": titleId,
          onKeyDown: (event: { key: string; preventDefault: () => void }) => {
            if (event.key !== "Escape" && event.key !== "Esc") return;
            event.preventDefault();
            show(false);
          },
          onClose: () => setOpen(false),
        },
        h(
          "div",
          { className: "plan-ride-settings-body" },
          h("h2", { id: titleId, tabIndex: -1 }, popout.title),
          h(CloseRideSettings.Provider, { value: done }, children),
          popout.end ?? null,
          // Done closes the screen, and in Go the Ride sheet behind it (the tap-count review: Done, then Close), so one
          // press is back on the route. A save from the name box closes it the same way (CloseRideSettings).
          h(
            "div",
            { className: "closure-choices ride-settings-finish" },
            h(
              "button",
              {
                type: "button",
                className: "primary ride-settings-done",
                onClick: () => {
                  done();
                  onUpdate?.();
                },
              },
              onUpdate ? UPDATE_ROUTE() : t("Done"),
            ),
          ),
        ),
      ),
    );
  }
  return h(
    "section",
    { className: "ride-settings", "aria-label": "Ride" },
    typeCard ?? null,
    h(
      "h2",
      { id: "ride-settings-heading", className: "ride-line" },
      h(
        "button",
        { type: "button", className: "ride-line-button", "aria-expanded": open, "aria-controls": bodyId, onClick: () => setOpen(!open) },
        h(
          "span",
          { className: "ride-line-text" },
          h("span", { className: "ride-line-label" }, RIDE_SETTINGS_LABEL()),
          h(
            "span",
            { className: "ride-line-summary", "aria-hidden": "true" },
            ...chips.map((chip, i) => h("span", { key: i, className: "ride-chip" }, chip)),
          ),
          h("span", { className: "visually-hidden" }, `: ${spoken}.`),
        ),
        // Heard "Adjust" whatever the state (aria-expanded says it). Closed, the shown word is that word, once (P10: the
        // heading read "Adjust Adjust" as text); open, "Done" is shown and "Adjust" still heard.
        open
          ? [
              h("span", { key: "shown", className: "ride-line-action", "aria-hidden": "true" }, rideActionLabel(open)),
              h("span", { key: "said", className: "visually-hidden" }, ` ${RIDE_ACTION_SPOKEN()}`),
            ]
          : h("span", { className: "ride-line-action" }, ` ${RIDE_ACTION_SPOKEN()}`),
      ),
    ),
    h("div", { id: bodyId, className: "ride-settings-body", hidden: !open }, children),
  );
});

/**
 * A collapsible section of the route summary: a native disclosure, closed unless `open`. With
 * `heading`, an h3 of that name comes first, out of sight, so a screen reader's heading list
 * reaches the fold (a summary's own content is not read as a heading; the a11y review's S5).
 * `onToggle` hears the rider open or close it (Directions remembers it).
 */
export function Fold({
  title,
  heading,
  headingId,
  open,
  className,
  onToggle,
  count,
  icon,
  said,
  name,
  children,
}: {
  title: string;
  /** The title in words, where it shows emoji (a transit ride type's name): read in its place. */
  said?: string;
  heading?: string;
  headingId?: string;
  open?: boolean;
  className?: string;
  onToggle?: (open: boolean) => void;
  /** UI-CLEANUP: the fold's count on the right of its line ("11 steps", "55% quiet"), read after the title in brackets. */
  count?: string | number | null;
  icon?: IconName;
  /** The folds that share a name open one at a time (a native exclusive accordion): the route summary's. */
  name?: string;
  children?: ReactNode;
}): ReactElement {
  const shown = count === undefined || count === null || count === "" ? null : String(count);
  const details = h(
    "details",
    {
      className: className ? `fold ${className}` : "fold",
      open,
      name,
      onToggle: onToggle ? (event: { currentTarget: { open: boolean } }) => onToggle(event.currentTarget.open) : undefined,
    },
    h(
      "summary",
      null,
      icon ? lineIcon(icon) : null,
      // With a count, the line shows the title and the count apart (the count on the right) and is read as
      // one phrase, "Directions (11 steps)" (foldTitle): flex items read apart would add spaces round it.
      h("span", { className: "fold-title", "aria-hidden": shown === null && !said ? undefined : "true" }, title),
      shown === null ? null : h("span", { className: "fold-count", "aria-hidden": "true" }, shown),
      shown === null && !said ? null : h("span", { className: "visually-hidden" }, shown === null ? said : foldTitle(said ?? title, shown)),
    ),
    h("div", { className: "fold-body" }, children),
  );
  if (!heading) return details;
  return h(Fragment, null, h("h3", { id: headingId, className: "visually-hidden" }, heading), details);
}

const JUNCTION_SHAPES: ReadonlyArray<{ severity: Severity; shape: string }> = [
  { severity: "orange", shape: "triangle" },
  { severity: "red", shape: "diamond" },
];

/**
 * The legend's Junctions part (mockup v3, Layers; the spec review's SF1): the two markers the map
 * draws at stressful junctions, each with its shape and its words, so neither colour nor shape is
 * needed alone. The shapes and colours are the markers' own (intersectionMarkers.ts).
 */
export function JunctionLegend(): ReactElement {
  return h(
    "div",
    { className: "junction-legend" },
    h("h4", { id: "junction-legend-heading" }, t("Junctions")),
    h(
      "ul",
      { className: "junction-legend-list", "aria-labelledby": "junction-legend-heading" },
      ...JUNCTION_SHAPES.map(({ severity, shape }) =>
        h(
          "li",
          { key: severity },
          h("span", { className: "junction-icon", "aria-hidden": "true", dangerouslySetInnerHTML: { __html: warningIconSvg(severity, 20) } }),
          h("span", null, SEVERITY_COLOURS[severity].label, h("span", { className: "hint" }, ` (${shape})`)),
        ),
      ),
    ),
  );
}

/**
 * Ready to place, not placed (PLANNER_EXTRAS; the owner left it off, 384): the zoom notice in one line
 * over the planner, as well as in the Map layers sheet. A live region that stays in the page, so a
 * change of notice is said: the sheet's copy is hidden whenever the planner shows, and the planner is
 * hidden whenever the sheet shows, so only one of the two can ever speak.
 */
export function PlannerZoomNotice({ zoom, shown }: { zoom: number | null; shown: boolean }): ReactElement {
  const notice = stressZoomNotice(zoom, shown);
  return h("div", { className: "planner-zoom", role: "status" }, notice ? h("p", { className: "notice" }, notice) : null);
}

/**
 * Ready to place, not placed (PLANNER_EXTRAS; the owner left it off, 384): High contrast in
 * the planner, a toggle button doing what the Map layers and Settings sheets' switch does. No id of
 * its own, so it never shares one with the switch.
 */
export function HighContrastShortcut({
  on,
  paletteFromAddress = false,
  onChange,
}: {
  on: boolean;
  /** The palette came from the address (palette= in the link): said as the sheet's switch says it. */
  paletteFromAddress?: boolean;
  onChange: (on: boolean) => void;
}): ReactElement {
  const hintId = useId();
  const hint = [ACCESSIBILITY_HINT, paletteFromAddress ? ACCESSIBILITY_ADDRESS_NOTE : ""].filter(Boolean).join(" ");
  return h(
    Fragment,
    null,
    h(
      "button",
      { type: "button", className: "secondary high-contrast-shortcut", "aria-pressed": on, "aria-describedby": hintId, onClick: () => onChange(!on) },
      ACCESSIBILITY_LABEL,
      h("span", { "aria-hidden": "true" }, `: ${on ? t("On") : t("Off")}`),
    ),
    h("span", { id: hintId, className: "visually-hidden" }, hint),
  );
}
