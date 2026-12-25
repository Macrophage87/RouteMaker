/**
 * The buttons at a share bike's dock (Stephen, 2026-12-25): "one that links to the bikeshare app, and another to be used
 * if that dock isn't working and to route to the closest next one", and "the third just when they have the bike, so
 * navigation starts, it's optional to press". At the drop-off, the first two.
 */
import { KNOWN_OPERATORS, type DockInfo } from "./lib/bikeshareDocks.ts";
import { appLinkFor } from "./lib/dockApp.ts";
import { t } from "./lib/i18n.ts";

export function RideDockActions({ dock, onNotWorking, onGotBike }: {
  /** The dock as its feed last had it: its app's link, where there is one. */
  dock?: DockInfo;
  onNotWorking?: () => void;
  onGotBike?: () => void;
}) {
  const href = appLinkFor(dock?.appLinks);
  const operator = KNOWN_OPERATORS.find((o) => o.id === dock?.operator);
  return (
    <div className="ride-dock-actions">
      {/* The service's name on its map color (Stephen, 2026-12-25), never its logo: its marks need its written permission (docs/SOURCES.md). */}
      {href && operator && (
        <a className="ride-dock-action" style={{ background: operator.colour }} href={href} target="_blank" rel="noopener noreferrer">
          {t("{service} App", { service: operator.name })}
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
