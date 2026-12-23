/**
 * My routes (v0.7.0 plan, item 3): a signed-in rider's saved routes, in Plan's Settings and Go's Menu. Each row
 * opens the route as it was saved, renames it, exports it as GPX, or deletes it (after a second press). The
 * list is read when the section is shown and again after each change. In Plan a row also lists the route's
 * versions (Versions, like Rename, opens under the row) and restores one as the latest, which opens it, and its tags
 * are changed under More > Tags (the owner, 2026-11-07). A row shows its tags, and Archived if it is.
 *
 * In Plan, the rider's shared links follow (lib/sharedRoutes.ts): each is its link, with New link (a new link for
 * the same route, the old one turned off, copied where the browser allows) and Turn off (after a second press, as
 * Delete is). Go's Menu shows the saved routes only.
 */
import { useEffect, useId, useRef, useState } from "react";
import { t } from "./lib/i18n.ts";
import { Icon } from "./Icon.tsx";
import {
  ACCOUNT_ROUTES,
  MAX_SAVED,
  NAME_MAX,
  NONE_SAVED,
  changeRoute,
  parseTags,
  RESTORED_SAID,
  RESTORE_FAILED,
  countLine,
  deleteRoute,
  listRoutes,
  listVersions,
  readRoute,
  renameRoute,
  restoreVersion,
  rowDetails,
  versionDetails,
  type SavedRoute,
  type SavedSummary,
  type SavedVersion,
} from "./lib/savedRoutes.ts";
import { copyText, selectionCopy } from "./lib/sidebar.ts";
import { NEW_LINK, SHARED_LINKS, TURN_OFF, keepSaid, listSharedLinks, regenerateSharedLink, revokeSharedLink, type SharedLink } from "./lib/sharedRoutes.ts";
import { formatDistance } from "./lib/format.ts";
import { alertLine } from "./lib/closureReview.ts";
import { RouteSketch } from "./RouteSketch.tsx";
import { matchSaid, matching } from "./lib/routeSearch.ts";
import { planScoped } from "./lib/planScope.ts";

export interface MyRoutesProps {
  /** Bumped by the page after a save, so the list is read again. */
  version: number;
  /** Opens a route; `said` is the line to announce in place of "Opened ...". */
  onOpen: (route: SavedRoute, said?: string) => void;
  onExport: (route: SavedRoute) => void;
  announce: (text: string) => void;
  /** Plan only: each row lists its versions and restores one. Go's Menu is unchanged. */
  versions?: boolean;
  /** Plan only: the rider's shared links, to turn off or replace. */
  sharedLinks?: boolean;
  /** A link turned off or replaced: the page's Share forgets the id it last gave. */
  onSharedChange?: () => void;
  /** A route renamed or deleted here: the page's Save follows it (its next save is a version of the renamed one, or new). */
  onRenamed?: (id: number, name: string) => void;
  onDeleted?: (id: number) => void;
  /** Words from the Save and load sheet's search: only the routes whose names hold them are listed. */
  filter?: string;
}

/** What the search matches a saved route by: its name and its tags. */
const routeWords = (r: SavedSummary) => [r.name, ...(r.tags ?? [])].join(" ");

export const MyRoutes = planScoped(function MyRoutes({ version, onOpen, onExport, announce, versions = false, sharedLinks = false, onSharedChange = () => {}, onRenamed = () => {}, onDeleted = () => {}, filter = "" }: MyRoutesProps) {
  const headingId = useId();
  const [routes, setRoutes] = useState<SavedSummary[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [renaming, setRenaming] = useState<number | null>(null);
  // The row whose tags are being changed (Plan's More > Tags), and the field's words.
  const [tagging, setTagging] = useState<number | null>(null);
  const [tagText, setTagText] = useState("");
  const [name, setName] = useState("");
  const [deleting, setDeleting] = useState<number | null>(null);
  // The row whose GPX, Rename, Versions and Delete are shown: one More per row keeps the list to names (the owner,
  // 2026-10-22: "Saved routes need a less cluttered and more intuitive interface").
  const [more, setMore] = useState<number | null>(null);
  const [reload, setReload] = useState(0);
  // The row whose versions are shown, and them (null while read, or when they could not be).
  const [showing, setShowing] = useState<{ id: number; list: SavedVersion[] | null; failed: boolean } | null>(null);
  const showVersions = (id: number) => {
    if (showing?.id === id) {
      setShowing(null);
      return;
    }
    setShowing({ id, list: null, failed: false });
    void listVersions(window.location.origin, id).then((list) =>
      setShowing((now) => (now?.id === id ? { id, list, failed: list === null } : now)),
    );
  };
  // The latest route pressed: one that answers after another was pressed, or after the list has gone, does not open.
  const picked = useRef(0);
  useEffect(() => () => void (picked.current += 1), []);
  const restore = (r: SavedSummary, v: SavedVersion) => {
    if (v.id === null) return;
    const mine = ++picked.current;
    void restoreVersion(window.location.origin, r.id, v.id).then((route) => {
      if (!route) {
        announce(RESTORE_FAILED);
        return;
      }
      setShowing(null);
      setReload((n) => n + 1);
      if (mine === picked.current) onOpen(route, RESTORED_SAID(r.name, v));
    });
  };

  useEffect(() => {
    let live = true;
    void listRoutes(window.location.origin).then((found) => {
      if (!live) return;
      setFailed(found === null);
      setRoutes(found ?? []);
    });
    return () => {
      live = false;
    };
  }, [version, reload]);

  const full = async (id: number): Promise<SavedRoute | null> => {
    const route = await readRoute(window.location.origin, id);
    if (!route) announce(t("That route could not be read; try again shortly."));
    return route;
  };

  return (
    <section aria-labelledby={headingId} className="my-routes">
      <h3 id={headingId}>{ACCOUNT_ROUTES()}</h3>
      {failed && <p className="notice">{t("Your saved routes could not be read; try again shortly.")}</p>}
      {routes && routes.length === 0 && !failed && <p className="hint">{NONE_SAVED()}</p>}
      {routes && routes.length > 0 && (
        <>
          <p className="hint">{countLine(routes.length, MAX_SAVED)}</p>
          <p className="hint" role="status">
            {matchSaid(matching(routes, filter, routeWords).length, routes.length, filter)}
          </p>
          <ul role="list" className="my-routes-list">
            {matching(routes, filter, routeWords).map((r) => (
              <li key={r.id} className="my-route">
                {renaming === r.id ? (
                  <form
                    className="my-route-rename"
                    onSubmit={(event) => {
                      event.preventDefault();
                      const next = name.trim();
                      if (!next) return;
                      void renameRoute(window.location.origin, r.id, next).then((ok) => {
                        announce(ok ? t("Renamed to \"{next}\".", { next }) : t("The name was not changed; try again shortly."));
                        if (ok) onRenamed(r.id, next);
                        setRenaming(null);
                        setReload((n) => n + 1);
                      });
                    }}
                  >
                    <label>
                      {t("New name")}
                      <input type="text" value={name} maxLength={NAME_MAX} onChange={(e) => setName(e.target.value)} autoFocus />
                    </label>
                    <button type="submit">{t("Rename")}</button>
                    <button type="button" className="secondary" onClick={() => setRenaming(null)}>
                      {t("Cancel")}
                    </button>
                  </form>
                ) : tagging === r.id ? (
                  <form
                    className="my-route-rename"
                    onSubmit={(event) => {
                      event.preventDefault();
                      const tags = parseTags(tagText);
                      void changeRoute(window.location.origin, r.id, { tags }).then((now) => {
                        announce(now ? t("Tags saved for \"{name}\".", { name: r.name }) : t("The tags were not changed; try again shortly."));
                        setTagging(null);
                        setReload((n) => n + 1);
                      });
                    }}
                  >
                    <label>
                      {t("Tags")}
                      <input type="text" value={tagText} onChange={(e) => setTagText(e.target.value)} autoFocus autoComplete="off" />
                    </label>
                    <p className="hint">{t("Commas between tags.")}</p>
                    <button type="submit">{t("Save")}</button>
                    <button type="button" className="secondary" onClick={() => setTagging(null)}>
                      {t("Cancel")}
                    </button>
                  </form>
                ) : (
                  <>
                    <RouteSketch figures={r.figures} />
                    <button
                      type="button"
                      className="link my-route-open"
                      onClick={() => {
                        const mine = ++picked.current;
                        void full(r.id).then((route) => route && mine === picked.current && onOpen(route));
                      }}
                      aria-describedby={`my-route-${r.id}`}
                    >
                      {r.name}
                    </button>
                    <span id={`my-route-${r.id}`} className="hint my-route-details">
                      {rowDetails(r)}
                      {/* A closure in force on the saved line (v0.7.0 closures): one line, read with the route's name. */}
                      {alertLine(r.closure_alerts) && <span className="my-route-closure"> {alertLine(r.closure_alerts)}</span>}
                      {r.archived_at && <span> · {t("Archived")}</span>}
                      {(r.tags ?? []).map((x) => (
                        <span key={x} className="load-route-tag-mark">
                          {x}
                        </span>
                      ))}
                    </span>
                    <button
                      type="button"
                      className="secondary my-route-more"
                      aria-label={t("More for {name}", { name: r.name })}
                      aria-expanded={more === r.id}
                      aria-controls={`my-route-actions-${r.id}`}
                      onClick={() => {
                        setMore(more === r.id ? null : r.id);
                        setDeleting(null);
                        setShowing(null);
                      }}
                    >
                      {t("More")}
                    </button>
                    <span className="my-route-actions" id={`my-route-actions-${r.id}`} hidden={more !== r.id}>
                      <button type="button" className="secondary icon-button" aria-label={t("Export {name} as GPX", { name: r.name })} onClick={() => void full(r.id).then((route) => route && onExport(route))}>
                        <Icon name="download" />
                        <span aria-hidden="true">GPX</span>
                      </button>
                      <button
                        type="button"
                        className="secondary"
                        aria-label={t("Rename {name}", { name: r.name })}
                        onClick={() => {
                          setName(r.name);
                          setRenaming(r.id);
                        }}
                      >
                        {t("Rename")}
                      </button>
                      {versions && (
                        <button
                          type="button"
                          className="secondary"
                          aria-label={t("Tags for {name}", { name: r.name })}
                          onClick={() => {
                            setTagText((r.tags ?? []).length ? `${(r.tags ?? []).join(", ")}, ` : "");
                            setTagging(r.id);
                          }}
                        >
                          {t("Tags")}
                        </button>
                      )}
                      {versions && (
                        <button
                          type="button"
                          className="secondary"
                          aria-label={t("Versions of {name}", { name: r.name })}
                          aria-expanded={showing?.id === r.id}
                          aria-controls={`my-route-versions-${r.id}`}
                          onClick={() => showVersions(r.id)}
                        >
                          {t("Versions")}
                        </button>
                      )}
                      <button
                        type="button"
                        className="secondary"
                        aria-label={deleting === r.id ? t("Press again to delete {name}", { name: r.name }) : t("Delete {name}", { name: r.name })}
                        onClick={() => {
                          if (deleting !== r.id) {
                            setDeleting(r.id);
                            return;
                          }
                          void deleteRoute(window.location.origin, r.id).then((ok) => {
                            announce(ok ? t("Deleted \"{name}\".", { name: r.name }) : t("The route was not deleted; try again shortly."));
                            if (ok) onDeleted(r.id);
                            setDeleting(null);
                            setReload((n) => n + 1);
                          });
                        }}
                      >
                        {deleting === r.id ? t("Delete?") : t("Delete")}
                      </button>
                    </span>
                    {versions && showing?.id === r.id && (
                      <div id={`my-route-versions-${r.id}`} className="my-route-versions">
                        {/* Reading and a failure are said politely; the list itself is not read out. */}
                        <div role="status" aria-live="polite">
                          {showing.failed && <p className="notice">{t("The versions could not be read; try again shortly.")}</p>}
                          {!showing.failed && showing.list === null && <p className="loading">{t("Reading the versions…")}</p>}
                        </div>
                        {showing.list !== null && (
                          <ol className="my-route-version-list" aria-label={t("Versions of {name}, newest first", { name: r.name })}>
                            {showing.list.map((v, i) => (
                              <li key={v.id ?? "latest"}>
                                <span className="hint">
                                  {i === 0 ? `${t("Latest:")} ` : ""}
                                  {versionDetails(v)}
                                </span>
                                {v.id !== null && (
                                  <button type="button" className="secondary" aria-label={t("Restore the version from {when}", { when: versionDetails(v) })} onClick={() => restore(r, v)}>
                                    {t("Restore")}
                                  </button>
                                )}
                              </li>
                            ))}
                          </ol>
                        )}
                      </div>
                    )}
                  </>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
      {sharedLinks && <SharedLinks version={version} announce={announce} onChange={onSharedChange} />}
    </section>
  );
});

const SharedLinks = planScoped(function SharedLinks({ version, announce, onChange }: { version: number; announce: (text: string) => void; onChange: () => void }) {
  const headingId = useId();
  const [links, setLinks] = useState<SharedLink[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [turningOff, setTurningOff] = useState<string | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let live = true;
    void listSharedLinks(window.location.origin).then((found) => {
      if (!live) return;
      setFailed(found === null);
      setLinks(found ?? []);
    });
    return () => {
      live = false;
    };
  }, [version, reload]);

  // Nothing shared signed in yet: no heading, no list.
  if (!failed && (!links || links.length === 0)) return null;
  return (
    <section aria-labelledby={headingId} className="my-routes">
      <h3 id={headingId}>{SHARED_LINKS()}</h3>
      {failed && <p className="notice">{t("Your shared links could not be read; try again shortly.")}</p>}
      {links && links.length > 0 && (
        <ul role="list" className="my-routes-list">
          {links.map((l) => (
            <li key={l.id} className="my-route">
              <a className="my-route-open" href={l.link} aria-describedby={`shared-link-${l.id}`}>
                {l.name}
              </a>
              <span id={`shared-link-${l.id}`} className="hint my-route-details">
                {formatDistance(l.distance_m)}, {keepSaid(l)}
              </span>
              <span className="my-route-actions">
                <button
                  type="button"
                  className="secondary"
                  aria-label={t("New link for {name}", { name: l.name })}
                  onClick={() =>
                    void regenerateSharedLink(window.location.origin, l.id).then(async (fresh) => {
                      if (!fresh) {
                        announce(t("No new link was made; try again shortly."));
                        return;
                      }
                      onChange();
                      const copied = await copyText(fresh.link, navigator.clipboard, selectionCopy);
                      announce(copied ? t("New link for \"{name}\" copied; the old link is turned off.", { name: l.name }) : t("New link made for \"{name}\"; the old link is turned off.", { name: l.name }));
                      setReload((n) => n + 1);
                    })
                  }
                >
                  {NEW_LINK()}
                </button>
                <button
                  type="button"
                  className="secondary"
                  aria-label={turningOff === l.id ? t("Press again to turn off the link for {name}", { name: l.name }) : t("Turn off the link for {name}", { name: l.name })}
                  onClick={() => {
                    if (turningOff !== l.id) {
                      setTurningOff(l.id);
                      return;
                    }
                    void revokeSharedLink(window.location.origin, l.id).then((ok) => {
                      if (ok) onChange();
                      announce(ok ? t("The link for \"{name}\" is turned off.", { name: l.name }) : t("The link was not turned off; try again shortly."));
                      setTurningOff(null);
                      setReload((n) => n + 1);
                    });
                  }}
                >
                  {turningOff === l.id ? `${TURN_OFF()}?` : TURN_OFF()}
                </button>
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
});
