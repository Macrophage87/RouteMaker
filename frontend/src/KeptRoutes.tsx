/**
 * The routes kept for offline, in My routes (YourRoutes.tsx), each with Open and Remove (lib/offlineRoutes.ts,
 * lib/offlineKeep.ts). After a Remove the focus goes to the next row's Remove, or the heading.
 */
import { createElement, useEffect, useId, useRef, useState, type RefObject } from "react";
import { InfoButton } from "./SettingRow.tsx";
import { Bullets } from "./lib/bullets.ts";
import { t } from "./lib/i18n.ts";
import { installedApp } from "./lib/installedApp.ts";
import { removeKept } from "./lib/offlineKeep.ts";
import { listKept, persisted } from "./lib/offlineRouteStore.ts";
import { KEPT_HEADING, KEPT_HOW, KEPT_NONE, KEPT_NONE_SHORT, KEPT_PRIVATE, focusAfterRemove, keptDetail, removeFailedSaid, removedSaid, sortKept, storageNote, type KeptRoute } from "./lib/offlineRoutes.ts";
import { matchSaid, matching } from "./lib/routeSearch.ts";
import { planScoped } from "./lib/planScope.ts";

/**
 * The list. `version` is bumped by App when a route is kept, so the list reads the store again;
 * `onOpen` opens a kept route's plan (with no signal, the planner shows the kept answer).
 */
export const KeptRoutes = planScoped(function KeptRoutes({
  version,
  onOpen,
  onSay,
  headingRef,
  compact = false,
  filter = "",
  level = 3,
}: {
  version: number;
  onOpen: (route: KeptRoute) => void;
  onSay: (text: string) => void;
  headingRef?: RefObject<HTMLHeadingElement | null>;
  /** The Save and load sheet: the how and the privacy note behind an (i) by the heading. */
  compact?: boolean;
  /** Words from the sheet's search: only the routes whose titles hold them are listed. */
  filter?: string;
  /** Its heading's level: 4 under Your routes' heading. */
  level?: 3 | 4;
}) {
  const [infoOpen, setInfoOpen] = useState(false);
  const [routes, setRoutes] = useState<KeptRoute[] | null>(null);
  const [kept, setKept] = useState<boolean | null>(null);
  const [removed, setRemoved] = useState(0);
  const ownHeading = useRef<HTMLHeadingElement>(null);
  const heading = headingRef ?? ownHeading;
  const removeRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const focusNext = useRef<ReturnType<typeof focusAfterRemove> | null>(null);
  const id = useId();
  useEffect(() => {
    let current = true;
    void listKept().then((all) => current && setRoutes(sortKept(all)));
    void persisted().then((p) => current && setKept(p));
    return () => {
      current = false;
    };
  }, [version, removed]);
  useEffect(() => {
    const target = focusNext.current;
    if (target === null || routes === null) return;
    focusNext.current = null;
    if (target === "heading") heading.current?.focus();
    else removeRefs.current[target.row]?.focus();
  }, [routes, heading]);
  const remove = async (route: KeptRoute, index: number) => {
    const removed = await removeKept(route.id).then(
      () => true,
      () => false,
    );
    if (!removed) {
      // Still in the list, and the focus stays on its Remove.
      onSay(removeFailedSaid(route.title));
      return;
    }
    // The focus goes by the rows shown (the search may hide some); the count said is of every kept route.
    focusNext.current = focusAfterRemove(index, matching(routes ?? [route], filter, (r) => r.title).length - 1);
    onSay(removedSaid(route.title, (routes?.length ?? 1) - 1));
    setRemoved((n) => n + 1);
  };
  return (
    <section aria-labelledby={`${id}-heading`} className="kept-routes">
      <div className="setting-line">
        {createElement(level === 4 ? "h4" : "h3", { id: `${id}-heading`, ref: heading, tabIndex: -1 }, KEPT_HEADING())}
        {compact && <InfoButton open={infoOpen} onToggle={() => setInfoOpen((was) => !was)} controls={`${id}-info`} about="routes kept for offline" />}
      </div>
      {compact && (
        <div className="hint setting-info" id={`${id}-info`} hidden={!infoOpen}>
          <Bullets text={`${KEPT_HOW()} ${KEPT_PRIVATE()} ${storageNote(kept, installedApp())}`} />
        </div>
      )}
      {routes !== null && routes.length > 0 && (
        <p className="hint" role="status">
          {matchSaid(matching(routes, filter, (r) => r.title).length, routes.length, filter)}
        </p>
      )}
      {routes === null ? (
        <p className="hint">{t("Reading the routes kept on this device…")}</p>
      ) : routes.length === 0 ? (
        <p className="hint">{compact ? KEPT_NONE_SHORT() : KEPT_NONE}</p>
      ) : matching(routes, filter, (r) => r.title).length === 0 ? null : (
        <ul className="kept-list">
          {matching(routes, filter, (r) => r.title).map((route, index) => (
            <li key={route.id} className="kept-route">
              <p className="kept-title" id={`${id}-title-${index}`}>
                {route.title}
              </p>
              <p className="hint kept-detail" id={`${id}-detail-${index}`}>
                {keptDetail(route)}
              </p>
              <div className="kept-actions">
                <button type="button" className="secondary" aria-describedby={`${id}-detail-${index}`} onClick={() => onOpen(route)}>
                  {t("Open")}
                  <span className="visually-hidden"> {route.title}</span>
                </button>
                <button
                  type="button"
                  className="secondary"
                  ref={(button) => {
                    removeRefs.current[index] = button;
                  }}
                  onClick={() => void remove(route, index)}
                >
                  {t("Remove")}
                  <span className="visually-hidden"> {route.title}</span>
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {!compact && (
        <Bullets className="hint" text={`${KEPT_PRIVATE()} ${storageNote(kept, installedApp())}`} />
      )}
    </section>
  );
});
