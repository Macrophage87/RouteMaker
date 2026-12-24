/**
 * The saved routes under Go's open start row (the owner, 2026-12-24: "load a route from a click on the start"): the
 * first three rows of Load route's popup, one tap each. With none, while reading, or with no signal it shows nothing:
 * Load route opens the popup, which says why.
 */
import { useEffect, useRef, useState } from "react";
import { DRAFT_UNREACHABLE, listDrafts, type DraftSummary } from "../lib/drafts.ts";
import { t } from "../lib/i18n.ts";
import { SEARCH_FROM, foldTrips, loadRows, type LoadRow } from "../lib/loadRows.ts";
import { listKept } from "../lib/offlineRouteStore.ts";
import { sortKept, type KeptRoute } from "../lib/offlineRoutes.ts";
import { MY_ROUTES, listRoutes, readRoute, type SavedRoute, type SavedSummary } from "../lib/savedRoutes.ts";
import { readShared, type SharedRoute } from "../lib/sharedRoutes.ts";

/** Our default, unmeasured. */
const SHOWN = 3;

/** The popup's first rows: in a list long enough to fold, one trip's routes have one row, not all three. */
function firstRows(saved: SavedSummary[], kept: KeptRoute[], drafts: DraftSummary[]): LoadRow[] {
  const all = loadRows(saved, kept, false, drafts);
  return (all.length > SEARCH_FROM ? foldTrips(all).map((trip) => trip.top) : all).slice(0, SHOWN);
}

export interface StartRoutesProps {
  signedIn: boolean;
  /** How many are listed once read; null where the account did not answer. */
  onRead?: (rows: number | null) => void;
  /** Counts what the rider asks for elsewhere in Go: a route that answers after a later ask opens nothing. */
  asks?: { readonly current: number };
  onOpenSaved: (route: SavedRoute) => void;
  onOpenDraft: (route: SharedRoute) => void;
  onOpenKept: (route: KeptRoute) => void;
}

export function StartRoutes({ signedIn, onRead, asks, onOpenSaved, onOpenDraft, onOpenKept }: StartRoutesProps) {
  const [saved, setSaved] = useState<SavedSummary[]>([]);
  const [drafts, setDrafts] = useState<DraftSummary[]>([]);
  const [kept, setKept] = useState<KeptRoute[]>([]);
  const [ready, setReady] = useState(false);
  const [said, setSaid] = useState({ text: "", failed: false });
  // One that answers after another was pressed, or after the start row closed, opens nothing.
  const latest = useRef(0);
  useEffect(() => () => void (latest.current += 1), []);
  useEffect(() => {
    let live = true;
    const origin = window.location.origin;
    // Shown together, so no row moves under a finger as another list comes in.
    void Promise.all([signedIn ? listRoutes(origin) : null, signedIn ? listDrafts(origin) : null, listKept()]).then(([routes, found, all]) => {
      if (!live) return;
      onRead?.(!signedIn || (routes && found) ? firstRows(routes ?? [], all, found ?? []).length : null);
      setSaved(routes ?? []);
      setDrafts(found ?? []);
      setKept(sortKept(all));
      setReady(true);
    });
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- read once as it opens
  }, [signedIn]);

  const open = async (row: LoadRow) => {
    const mine = ++latest.current;
    const asked = asks?.current;
    const late = () => mine !== latest.current || asked !== asks?.current;
    if (row.kind === "kept") return onOpenKept(row.kept);
    setSaid({ text: t("Opening {name}.", { name: row.name }), failed: false });
    const origin = window.location.origin;
    if (row.kind === "saved") {
      const route = await readRoute(origin, row.id);
      if (late()) return;
      if (route) return onOpenSaved(route);
    } else {
      const route = await readShared(origin, row.id);
      if (late()) return;
      if (route === "gone" || route === "revoked") return setSaid({ text: t("That draft is gone."), failed: true });
      if (route) return onOpenDraft(route);
    }
    setSaid({ text: DRAFT_UNREACHABLE(), failed: true });
  };

  /** The length alone; a draft also says the days it has left. */
  const figures = (row: LoadRow): string => row.facts.slice(0, row.kind === "draft" ? 2 : 1).map((fact) => fact.shown).join(" · ");
  const rows = ready ? firstRows(saved, kept, drafts) : [];
  return (
    <>
      {rows.length > 0 && (
        <ul role="list" aria-label={MY_ROUTES()}>
          {rows.map((row) => (
            <li key={row.key}>
              <button type="button" className="go-start-route" onClick={() => void open(row)}>
                <bdi className="go-start-route-name">{row.name}</bdi> <bdi className="go-start-route-figures">{figures(row)}</bdi>
              </button>
            </li>
          ))}
        </ul>
      )}
      <p role="status" className={said.failed ? "hint" : "visually-hidden"}>
        {said.text}
      </p>
    </>
  );
}
