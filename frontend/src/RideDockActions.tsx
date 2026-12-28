/**
 * The buttons at a share bike's dock (Stephen, 2026-12-25): "one that links to the bikeshare app, and another to be used
 * if that dock isn't working and to route to the closest next one", and "the third just when they have the bike, so
 * navigation starts, it's optional to press". At the drop-off, the first two. Every system has its
 * app's button (Stephen, 2026-12-27; lib/bikeshareApps.ts), or its own live map's where we know no app.
 */
import { appLinkFor, BIKESHARE_APPS, openInstalled } from "./lib/bikeshareApps.ts";
import { KNOWN_OPERATORS, type DockInfo } from "./lib/bikeshareDocks.ts";
import { t } from "./lib/i18n.ts";

export function RideDockActions({ dock, system, onNotWorking, onGotBike }: {
  /** The dock as last looked at. */
  dock?: DockInfo;
  /** The dock's system by id, for a dock never looked at (no counts). */
  system?: string;
  onNotWorking?: () => void;
  onGotBike?: () => void;
}) {
  const operator = KNOWN_OPERATORS.find((o) => o.id === (dock?.operator ?? system));
  const app = operator && BIKESHARE_APPS[operator.id];
  const href = app ? appLinkFor(app) : operator?.live_map;
  return (
    <div className="ride-dock-actions">
      {/* The app's name on the service's map color (Stephen, 2026-12-25), never its logo: its marks need its written permission (docs/SOURCES.md). */}
      {operator && href && (
        <a
          className="ride-dock-action"
          style={{ background: operator.colour }}
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          onClick={(e) => app && openInstalled(app) && e.preventDefault()}
          aria-label={app ? undefined : t("{service} Live map", { service: operator.name })}
        >
          {app ? t("{service} App", { service: app.name }) : t("Live map")}
        </a>
      )}
      {onNotWorking && (
        <button type="button" className="secondary ride-dock-action" onClick={onNotWorking}>
          {t("Dock not working")}
        </button>
      )}
      {onGotBike && (
        <button type="button" className="primary ride-dock-action" onClick={onGotBike}>
          {t("Got the bike")}
        </button>
      )}
    </div>
  );
}
