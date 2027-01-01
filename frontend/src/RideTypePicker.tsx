/**
 * The current ride type, shown compactly, and the modal dialog that changes it.
 *
 * The owner, 2026-09-27: "Have the ability to change route modes in a modal
 * dialog instead of a radio button. Selecting a preset will change the
 * sliders." The dialog is the platform's own `<dialog>` opened with
 * `showModal()`, which makes the rest of the page inert and closes on Escape;
 * Tab is also held inside it here (rideTypeDialog.ts), and on close the focus
 * goes back to the Change button. On a phone it is a full-height sheet
 * (styles.css, `.ride-types`).
 *
 * The current ride type is one button with its name, gist and Change on it, which opens the dialog
 * (edit-route redesign, Stephen 2026-10-18).
 *
 * It holds Go's ride type tiles since 2026-12-24 (Stephen: "Why not just use the same ride types from Go. and then offer
 * an info option"), with What each does for the words.
 */
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { later } from "./app/later.tsx";
import { Icon } from "./Icon.tsx";
import { t } from "./lib/i18n.ts";
import { partsOf, presetDescription, presetSummary, rideIdOf, rideOption, type PresetId, type RideId } from "./lib/presets.ts";
import { PresetName } from "./lib/presetName.ts";
import { CARRYINGS, carries, type Carrying, type Dials } from "./lib/dials.ts";
import { choose, closesDialog, isCustom, nextFocus } from "./lib/rideTypeDialog.ts";
import { mtbChosen } from "./lib/mtbMode.ts";
import { matchingOwn, ownSetup, requestCreate, requestSettings, useOwnRideTypes, type OwnRideType } from "./lib/ownRideTypes.ts";
import { ownSummary, type GoDefault } from "./lib/rideTypeCards.ts";
import { lookAgain } from "./lib/ridePlaces.ts";
import type { Choice, Deeper } from "./RideTypePopup.tsx";
import { planScoped } from "./lib/planScope.ts";

interface Props {
  preset: PresetId;
  dials: Dials;
  onChoose: (preset: PresetId, dials: Dials) => void;
  /** With a route planned, after Use this changed the ride: plans it again (Stephen, 2027-01-01: "It should just reroute after choosing a different setting, after you save"). */
  onReroute?: ((preset: PresetId, dials: Dials) => void) | null;
  /** What Go starts on, one "Go starts on" select under More rides (lib/rideTypeCards.ts GoStartsOn). */
  go?: GoDefault;
  /** On Plan's ride card (app/RideCard.tsx): the button is the ride type's name alone. */
  card?: boolean;
}

/** Go's tiles (RideTypePopup.tsx), with their pictures, loaded on first use: the first screen's size. */
export const RideTypeTiles = later(() => import("./RideTypePopup.tsx").then((m) => m.RideTypePopup));

/** The ride type's picture on Plan's button (Stephen, 2026-12-31: "so it pops more"), its room kept while it loads. */
const RidePicture = later(
  () => import("./rideTypeArt.tsx").then((m) => m.RideArt),
  () => <span className="ride-type-art-room" />,
);

const FOCUSABLE = "button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), summary, [tabindex]:not([tabindex='-1'])";

export const RideTypePicker = planScoped(function RideTypePicker({ preset, dials, onChoose, onReroute, go, card }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const openerRef = useRef<HTMLButtonElement>(null);
  // Its tiles are in the page only while it is open, so each opening starts at the first of its views.
  const [shown, setShown] = useState(false);
  const [view, setView] = useState<"tiles" | "more" | "info">("tiles");
  const [searching, setSearching] = useState(false);
  // The tile whose (i) is open, over the view it was on.
  const [asked, setAsked] = useState<{ choice: Choice; title: string } | null>(null);
  // Its settings as moved over a graph, until Use this; gone with the card.
  const [moved, setMoved] = useState<Dials | null>(null);
  // What opened from there: a setting's graph, or Compare.
  const [deeper, setDeeper] = useState<{ at: Deeper; title: string } | null>(null);
  useEffect(() => {
    if (!asked) return; // The tiles give the focus back to the (i).
    titleRef.current?.focus();
    titleRef.current?.scrollIntoView?.({ block: "end" });
  }, [asked]);
  useEffect(() => {
    if (!deeper) return; // The card gives the focus back to the button pressed.
    titleRef.current?.focus();
    titleRef.current?.scrollIntoView?.({ block: "end" });
  }, [deeper]);
  const titleRef = useRef<HTMLHeadingElement>(null);
  // The focus goes elsewhere than back to the opener: to Ride settings, or where planning the route puts it.
  const focusMoves = useRef(false);
  const show = (next: typeof view) => {
    setView(next);
    setSearching(false);
    // The button pressed is gone: the focus to the popup's new title, at its top.
    titleRef.current?.focus();
    titleRef.current?.scrollIntoView?.({ block: "end" });
  };
  const ask = (choice: Choice | null, title = "") => {
    setAsked(choice && { choice, title });
    setMoved(null);
  };
  const ride = rideIdOf(preset, dials);
  const current = rideOption(ride);
  const carrying = CARRYINGS.find((c) => c.id === dials.carrying);
  // The rider's own ride types (lib/ownRideTypes.ts), first; the one in use names the button.
  const own = useOwnRideTypes();
  const mine = matchingOwn(own.list, preset, dials);
  const custom = !mine && isCustom(preset, dials);

  const open = () => {
    lookAgain();
    setView("tiles");
    ask(null);
    setDeeper(null);
    setSearching(false);
    setShown(true);
    dialogRef.current?.showModal();
  };
  const close = () => {
    dialogRef.current?.close();
  };
  // However it closes - a choice, Escape, the Close button - the focus goes
  // back to the button that opened it.
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    const onClose = () => {
      setShown(false);
      if (!focusMoves.current) openerRef.current?.focus();
      focusMoves.current = false;
    };
    dialog.addEventListener("close", onClose);
    return () => dialog.removeEventListener("close", onClose);
  }, []);

  /** What choosing a ride type makes of the dials: some of the rider's own stay (lib/rideTypeDialog.ts choose). */
  const chosen = (id: RideId, load: Carrying | null = carries(partsOf(id).preset) ? "cargo" : null) => {
    const to = partsOf(id).preset;
    // Mountain Bike starts as a loop from the start (slice 6; lib/mtbMode.ts mtbChosen).
    return { preset: to, dials: mtbChosen(preset, to, choose(id, load, dials, preset)) };
  };
  const pick = (id: RideId, load?: Carrying) => {
    const setup = chosen(id, load);
    onChoose(setup.preset, setup.dials);
    close();
  };

  const pickOwn = (choice: OwnRideType) => {
    const setup = ownSetup(choice, dials);
    onChoose(setup.preset, setup.dials);
    close();
  };

  const inUse = (choice: Choice) => (choice.own || mine ? choice.own?.id === mine?.id : choice.id === ride && !!choice.people === (dials.carrying === "people"));
  // The one in use as the rider has it set, sliders moved and all (Stephen, 2026-12-31: "If you use a custom setup, will those be shown too?").
  const asItComes = (choice: Choice) => (inUse(choice) ? { preset, dials } : choice.own ? ownSetup(choice.own, dials) : chosen(choice.id, choice.people ? "people" : undefined));
  const movedFor = (choice: Choice) => (choice.own?.id === asked?.choice.own?.id && choice.id === asked?.choice.id && !!choice.people === !!asked?.choice.people ? moved : null);
  const setupOf = (choice: Choice) => {
    const setup = asItComes(choice);
    return { ...setup, dials: movedFor(choice) ?? setup.dials };
  };
  const use = (choice: Choice) => {
    const setup = setupOf(choice);
    const changed = setup.preset !== preset || JSON.stringify(setup.dials) !== JSON.stringify(dials);
    if (changed) onChoose(setup.preset, setup.dials);
    focusMoves.current = changed && !!onReroute;
    close();
    if (changed && onReroute) {
      openerRef.current?.focus();
      onReroute(setup.preset, setup.dials);
    }
  };
  const adjust = (choice: Choice) => {
    // The one in use keeps the sliders the rider moved.
    if (!inUse(choice) || movedFor(choice)) {
      const setup = setupOf(choice);
      onChoose(setup.preset, setup.dials);
    }
    focusMoves.current = true;
    close();
    requestSettings();
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDialogElement>) => {
    if (closesDialog(event.key)) {
      event.preventDefault();
      close();
      return;
    }
    if (event.key !== "Tab" || !dialogRef.current) return;
    const items = Array.from(dialogRef.current.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((el) => el.getClientRects().length > 0);
    const index = items.indexOf(document.activeElement as HTMLElement);
    const next = nextFocus(index, items.length, event.shiftKey);
    if (next >= 0) {
      event.preventDefault();
      items[next].focus();
    }
  };

  return (
    <section key="presets" className="ride-type" aria-labelledby="ride-type-heading">
      {/* A label, not a heading: the Ride settings h2 follows it in the outline (the review of the redesign). */}
      <p id="ride-type-heading" className={card ? "visually-hidden" : "ride-type-label"}>
        {t("Ride type")}
      </p>
      {/* One button, the ride type and its gist on it, that opens the ride types (edit-route redesign, Stephen
          2026-10-18): it was a line of chips with Edit, then this line's Change, two presses to the list. */}
      <div className="ride-type-current">
        <button type="button" className={card ? "ride-card-part" : undefined} ref={openerRef} onClick={open} aria-haspopup="dialog" aria-describedby={current ? "ride-type-gist" : undefined}>
          {!card && <RidePicture id={ride} mine={!!mine} />}
          <span className="ride-type-text">
            {card && <span className="visually-hidden">{t("Ride type")}: </span>}
            <strong>
              {mine ? (
                mine.name
              ) : custom ? (
                <>
                  {t("Custom (based on")} <PresetName id={ride} />)
                </>
              ) : dials.carrying === "people" ? (
                carrying?.label
              ) : (
                <PresetName id={ride} />
              )}
              {carrying && (mine || custom || dials.carrying !== "people") ? `, ${carrying.label.toLowerCase()}` : ""}
              {dials.assist && ride === preset ? t(", electric assist") : ""}
            </strong>
            {!card && (
              <span className="hint" aria-hidden="true">
                {mine ? ownSummary(mine) : current && presetSummary(current)}
              </span>
            )}
          </span>
          {!card && <span className="ride-type-change">{t("Change")}</span>}
        </button>
        {current && (
          <span id="ride-type-gist" hidden>
            {presetDescription(current)}
          </span>
        )}
      </div>
      <dialog
        ref={dialogRef}
        className={deeper?.at === "compare" ? "ride-types compare" : "ride-types"}
        aria-labelledby="ride-types-title"
        onKeyDown={onKeyDown}
        onClick={(event) => {
          // A click on the backdrop (the dialog element itself) closes it.
          if (event.target === dialogRef.current) close();
        }}
      >
        <div className="ride-types-body">
          <header className="sheet-header">
            {(deeper || view === "info") && (
              <button type="button" className="ride-popup-search" aria-label={t("Back to {title}", { title: deeper ? asked!.title : t("Ride type") })} onClick={() => (deeper ? setDeeper(null) : show("tiles"))}>
                <span className="ride-popup-back">
                  <Icon name="chev" size={22} />
                </span>
              </button>
            )}
            <h2 id="ride-types-title" ref={titleRef} tabIndex={-1}>
              {deeper ? deeper.title : asked ? asked.title : view === "info" ? t("What each does") : view === "more" ? t("More rides") : t("Ride type")}
            </h2>
            {view === "more" && !asked && (
              <button type="button" className="ride-popup-search" aria-label={t("Search ride types")} aria-expanded={searching} onClick={() => setSearching(!searching)}>
                <Icon name="search" size={22} />
              </button>
            )}
            <button type="button" className="sheet-back popup-close" onClick={close}>
              <Icon name="x" size={22} />
              <span className="visually-hidden">{t("Close")}</span>
            </button>
          </header>
          {shown && (
            <RideTypeTiles
              preset={preset}
              dials={dials}
              onPick={(id) => pick(id)}
              onPickOwn={pickOwn}
              goStartsOn={go?.current ?? "default"}
              open
              more={view === "more"}
              onMore={(more) => show(more ? "more" : "tiles")}
              searching={searching}
              plan={{
                info: view === "info",
                onInfo: (info) => show(info ? "info" : "tiles"),
                asked: asked?.choice ?? null,
                onAsk: ask,
                deeper: deeper?.at ?? null,
                onDeeper: (at, title) => setDeeper({ at, title }),
                setupOf,
                onDials: setMoved,
                onUse: use,
                onAdjust: adjust,
                onPassengers: () => pick("cargo", "people"),
                // Create (the owner, 2026-11-21): Ride settings opens with its name box ready.
                onCreate: () => {
                  focusMoves.current = true;
                  close();
                  requestCreate();
                },
                go,
              }}
            />
          )}
        </div>
      </dialog>
    </section>
  );
});
