// The panel's sheets that the first load keeps (app/Sheets.tsx has the rest): the popups App fills, each little more
// than its frame, and Go's ride type button. Layers, Settings and Suggest are loaded after it, with everything
// only they show (lib/sizeBudgetPlugin.mjs).
import { useEffect, useLayoutEffect, useRef, useState, type ComponentType, type ReactNode } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import type { RouteResponse } from "../lib/api.ts";
import type { LonLat } from "../lib/geo.ts";
import type { RideId } from "../lib/presets.ts";
import { PresetName } from "../lib/presetName.ts";
import type { RideTypePopupProps } from "../RideTypePopup.tsx";
import { GpxPanel, type FileFormat, type GpxPanelProps, type Said } from "../GpxPanel.tsx";
import type { DeviceProfileId } from "../lib/deviceProfiles.ts";
import { SheetFrame } from "../Sidebar.tsx";
import { SHEET_TITLES } from "../lib/sidebar.ts";
import type { ImportedPlan } from "../lib/gpxPlan.ts";
import type { IconName } from "../lib/iconPaths.ts";
import { Icon } from "../Icon.tsx";
import type { Status } from "./RoutePanel.tsx";
import { t } from "../lib/i18n.ts";
import { later } from "./later.tsx";
import type { SheetNav } from "./Sheets.tsx";

type LaterView = "layers" | "settings" | "suggest";

/**
 * A sheet of app/Sheets.tsx. App keeps it in the page, hidden, so its code is asked for as soon as the app shows, as the
 * road's panel is, not when idle; opened before the code is in, its frame, title and Close show meanwhile.
 */
function laterSheet<P extends { nav: SheetNav }>(view: LaterView, pick: (sheets: typeof import("./Sheets.tsx")) => ComponentType<P>) {
  return later<P>(
    () => import("./Sheets.tsx").then(pick),
    ({ nav }, failed, again) => <SheetComing view={view} nav={nav} failed={failed} again={again} />,
  );
}

function SheetComing({ view, nav, failed, again }: { view: LaterView; nav: SheetNav; failed: boolean; again: () => void }) {
  const open = nav.view === view;
  const openNow = useRef(open);
  openNow.current = open;
  // The sheet itself takes this one's place: the focus to its title, where opening it put it.
  useLayoutEffect(
    () => () => {
      if (openNow.current) requestAnimationFrame(() => document.getElementById(`sheet-${view}-title`)?.focus());
    },
    [view],
  );
  return (
    <SheetFrame id={`sheet-${view}`} title={SHEET_TITLES[view]} open={open} onBack={nav.back} backLabel={nav.backLabel(view)} popup>
      <p className="hint" role="status">
        {failed ? t("The request did not get through. Check your connection and try again.") : t("Opening {name}.", { name: SHEET_TITLES[view] })}
      </p>
      {failed && (
        <button
          type="button"
          className="secondary"
          onClick={() => {
            // The button goes as it tries: the focus to the title, not behind the popup.
            document.getElementById(`sheet-${view}-title`)?.focus();
            again();
          }}
        >
          {t("Try again")}
        </button>
      )}
    </SheetFrame>
  );
}

export const LayersSheet = laterSheet("layers", (m) => m.LayersSheet);
export const SettingsSheet = laterSheet("settings", (m) => m.SettingsSheet);
export const SuggestSheet = laterSheet("suggest", (m) => m.SuggestSheet);

export interface GpxSheetProps {
  nav: SheetNav;
  shown: RouteResponse | null;
  routedPoints: LonLat[];
  routedLoop: boolean;
  federalRoute: readonly string[];
  points: LonLat[];
  status: Status;
  imported: ImportedPlan | null;
  openImported: (plan: ImportedPlan) => void;
  /** What opens a file in the panel, for Load route's popup (GpxPanel); one it cannot open opens this sheet to say why. */
  fileOpener?: GpxPanelProps["fileOpener"];
  onOpenFailed?: () => void;
  onPick?: () => void;
  refineImported: (next: LonLat[]) => void;
  /** Whether the opened file is being fitted (GpxPanel onFitting): App holds the route's sentence back till it ends. */
  onFitting?: (fitting: boolean) => void;
  getMap: () => MapLibreMap | null;
  /** Download GPX: the page checks closures first, and an unedited opened file downloads as it came. */
  downloadRoute: (said?: (line: string) => void) => void;
  /** Plan only: download a FIT or TCX course or a PDF cue sheet (GpxPanel); absent in Go, which offers GPX alone. */
  downloadCourse?: (format: FileFormat, profile: DeviceProfileId, said: Said) => void;
  /** Send to Garmin: the route shown as a FIT course, handed to the phone for Garmin Connect (GpxPanel). */
  sendToGarmin?: (said: Said) => void;
  /** Send to Wahoo: the route shown as a FIT course, added to the rider's Wahoo app (GpxPanel; once connected). */
  sendToWahoo?: (said: Said) => void;
  /** Plan only: snap an opened track to the map's ways (GpxPanel, lib/gpxMatch.ts); absent in Go. */
  match?: GpxPanelProps["match"];
  /** Save route (signed in), for the route shown or the file opened; null otherwise. Share is the route's own (ShareMenu). */
  shareControls: ReactNode;
  /** Opens My routes (RoutesSheet), a step in: null where there are none to list (signed out, none kept). */
  onMyRoutes: ((opener: HTMLElement) => void) | null;
}

/** The GPX sheet. */
export function GpxSheet(props: GpxSheetProps) {
  const { nav, shown, routedPoints, routedLoop, federalRoute, points, status, imported, openImported, fileOpener, onOpenFailed, onPick, refineImported, onFitting, getMap, downloadRoute, downloadCourse, sendToGarmin, sendToWahoo, match, shareControls, onMyRoutes } = props;
  return (
    <SheetFrame id="sheet-gpx" title={SHEET_TITLES.gpx} open={nav.view === "gpx"} onBack={nav.back} backLabel={nav.backLabel("gpx")} popup>
      {/* Save and Share first, then the one button to My routes, its own popup (Stephen, 2026-11-12: "Put the load rides
          in a popout and have save load be mostly about saving and exporting"), then the files to export. The button is
          one row, above the export so a saved route is reached with no scroll (the v0.26.0 simplicity review). */}
      {shareControls}
      {onMyRoutes && (
        <div className="actions my-routes-open">
          <button type="button" className="secondary" aria-haspopup="dialog" onClick={(event) => onMyRoutes(event.currentTarget)}>
            <Icon name="routes" size={20} />
            {SHEET_TITLES.routes}
          </button>
        </div>
      )}
      <GpxPanel
        route={shown}
        routedPoints={routedPoints}
        loop={routedLoop}
        federal={federalRoute}
        points={points}
        planStatus={status.kind}
        imported={imported}
        onImport={openImported}
        fileOpener={fileOpener}
        onOpenFailed={onOpenFailed}
        onPick={onPick}
        onRefine={refineImported}
        onFitting={onFitting}
        getMap={getMap}
        onDownload={downloadRoute}
        onDownloadCourse={downloadCourse}
        onSendToGarmin={sendToGarmin}
        onSendToWahoo={sendToWahoo}
        match={match}
      />
    </SheetFrame>
  );
}

/** My routes (YourRoutes.tsx): the saved routes and those kept for offline, with a search, opened from Save & load. */
export function RoutesSheet({ nav, routes }: { nav: SheetNav; routes: ReactNode }) {
  return (
    <SheetFrame id="sheet-routes" title={SHEET_TITLES.routes} open={nav.view === "routes"} onBack={nav.back} backLabel={nav.backLabel("routes")} popup>
      {routes}
    </SheetFrame>
  );
}

/** The map's Water chip: the nearest water, restroom or Metro station (the finder that was a fold in Points). */
export function NearestSheet({ nav, children }: { nav: SheetNav; children: ReactNode }) {
  return (
    <SheetFrame id="sheet-nearest" title={SHEET_TITLES.nearest} open={nav.view === "nearest"} onBack={nav.back} backLabel={nav.backLabel("nearest")} popup>
      {children}
    </SheetFrame>
  );
}

/** The cuisine chips over Find food (the mockup's Food sheet): each one searches for it. */
// Farm stands (v0.7.0, the owner 2026-10-14: "Lots of places are selling apples in the fall"), with the apple.
// Grocery (the owner, 2026-10-28): grocery stores and supermarkets nearest the start, from the geocoder (lib/grocery.ts);
// first, so it shows without a swipe at 390 px (v0.14.0 end review: the owner's grocery-store example).
export const FOOD_CHIPS = ["Grocery", "Crab", "Coffee", "Pizza", "Tacos", "Ice cream", "Farm stands"] as const;
const FOOD_CHIP_ICON: Partial<Record<(typeof FOOD_CHIPS)[number], IconName>> = { "Farm stands": "apple", Grocery: "shop" };

/** The cuisine chips, under Find food's search box: one row that scrolls sideways (the 2026-10-28 audit, P7: results first). */
export function FoodChips({ onChip }: { onChip: (food: string) => void }) {
  return (
    <div className="chip-row food-chips" role="group" aria-label={t("Quick searches")}>
      {FOOD_CHIPS.map((food) => (
        <button key={food} type="button" className="chip" onClick={() => onChip(food.toLowerCase())}>
          <Icon name={FOOD_CHIP_ICON[food] ?? "food"} size={16} />
          {t(food)}
        </button>
      ))}
    </div>
  );
}

/** The map's Eat chip: the food search (the panel that was a fold in Points), its cuisine chips (FoodChips) under its search box. */
export function FoodSheet({ nav, children }: { nav: SheetNav; children: ReactNode }) {
  return (
    <SheetFrame id="sheet-food" title={SHEET_TITLES.food} open={nav.view === "food"} onBack={nav.back} backLabel={nav.backLabel("food")} popup>
      {children}
    </SheetFrame>
  );
}

/** Go's Edit route sheet (edit-route redesign, Stephen 2026-10-18): Plan's points, opened from Go's route card. */
export function EditRouteSheet({ nav, children }: { nav: SheetNav; children: ReactNode }) {
  return (
    <SheetFrame id="sheet-points" title={SHEET_TITLES.points} open={nav.view === "points"} onBack={nav.back} backLabel={nav.backLabel("points")}>
      {children}
    </SheetFrame>
  );
}

/** The popup's ride types with their pictures, and the button's picture, loaded on first use: the first screen's size. */
const RideTypePopup = later(() => import("../RideTypePopup.tsx").then((m) => m.RideTypePopup));
const RideArt = later(() => import("../rideTypeArt.tsx").then((m) => m.RideArt));

/**
 * Go's ride types, a popup (the owner, 2026-12-23: "simple and intuitive that should allow you to select the most common
 * types for commuting all on one page"): the commute types first, then More rides with the rest, its search in the
 * header (RideTypePopup.tsx). Each opening starts at the first view. `children` is Ride settings, its own screen.
 */
export function RideSheet({ nav, children, ...rides }: { nav: SheetNav; children: ReactNode } & Omit<RideTypePopupProps, "open" | "more" | "onMore" | "searching">) {
  const open = nav.view === "ride";
  const [more, setMore] = useState(false);
  const [searching, setSearching] = useState(false);
  useEffect(() => {
    if (open) return;
    setMore(false);
    setSearching(false);
  }, [open]);
  const heading = useRef<HTMLHeadingElement>(null);
  const showMore = (next: boolean) => {
    setMore(next);
    setSearching(false);
    // The button pressed is gone: the focus to the popup's new title, at its top.
    heading.current?.focus();
    heading.current?.scrollIntoView?.({ block: "end" });
  };
  return (
    <SheetFrame
      id="sheet-ride"
      title={more ? t("More rides") : t("Ride type")}
      headingRef={heading}
      open={open}
      onBack={nav.back}
      backLabel={nav.backLabel("ride")}
      extra={
        more ? (
          <button type="button" className="ride-popup-search" aria-label={t("Search ride types")} aria-expanded={searching} onClick={() => setSearching(!searching)}>
            <Icon name="search" size={22} />
          </button>
        ) : undefined
      }
      popup
      closeIcon
    >
      <RideTypePopup {...rides} open={open} more={more} onMore={showMore} searching={searching} />
      {children}
    </SheetFrame>
  );
}

/**
 * Go's one ride type button (the owner's pick of 2026-12-23): the picture, "Ride type" and the one in use, or the rider's
 * own name for it. Where the sliders are not where the ride type starts them it says so: "(changed)" shown, the whole
 * of it heard. It opens the popup (RideSheet).
 */
export function RideTypeButton({ ride, mine, changed, onOpen }: { ride: RideId; mine: string | null; changed: boolean; onOpen: (opener: HTMLElement) => void }) {
  return (
    <button type="button" className="ride-type-way" aria-haspopup="dialog" onClick={(event) => onOpen(event.currentTarget)}>
      <span className="ride-type-way-art">
        <RideArt id={ride} mine={mine !== null} />
      </span>
      <span className="ride-type-way-text">
        <span className="ride-type-way-label">{t("Ride type")}</span>{" "}
        <strong>{mine ?? <PresetName id={ride} />}</strong>
        {changed && mine === null && (
          <>
            <span className="ride-changed" aria-hidden="true">
              {t("(changed)")}
            </span>
            <span className="visually-hidden">{t(", settings changed from this ride type's start")}</span>
          </>
        )}
      </span>
      <Icon name="down" size={22} />
    </button>
  );
}
