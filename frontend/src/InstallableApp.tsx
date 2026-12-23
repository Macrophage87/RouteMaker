/**
 * The installable app's parts of the page (WEB-NAV-plan.md section 8, phases P2-P4):
 *
 * - `useAppStatus`: the service worker's "new version ready" (lib/appWorker.ts) and the network's
 *   online and offline, with what each says. `AppStatusBar` shows them at the top of the panel;
 *   App's own live region (outside the panel, so it is heard with the sheet hidden) says them.
 * - `InstallOffer`: "Install RouteMaker" (Chrome, Edge, Android), the iOS line, or "installed"
 *   (lib/installOffer.ts), in Settings and in More tips. Never a pop-up.
 *
 * Accessibility: every control is a real button with its words in text, 44 px high (the panel's own
 * rule); nothing takes the focus on its own; after a press that removes the control pressed, the
 * focus goes to the next sensible place (the section's heading), never to the page's top. What changes is said once, politely, through `onSay` (App's live region with its count).
 */
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { AppWorker, OFFLINE_SAID, ONLINE_SAID, UPDATE_READY, UPDATE_RELOAD, UPDATE_RELOAD_NAME, browserWorkerEnv, updateOffered } from "./lib/appWorker.ts";
import {
  DISMISSED_SAID,
  INSTALLED_NOTE,
  INSTALLED_SAID,
  INSTALL_HEADING,
  INSTALL_LABEL,
  INSTALL_WHY,
  IOS_INSTALL,
  installOffer,
  installState,
  promptInstall,
  subscribeInstall,
} from "./lib/installOffer.ts";
import { t } from "./lib/i18n.ts";
import { RECHECK_MS, fetchServerStatus, serverStatusLine, type ServerStatus } from "./lib/serverStatus.ts";

// ---- The new version and the network --------------------------------------------------------------

let worker: AppWorker | null = null;
let workerReady = false;
const readyListeners = new Set<() => void>();

/** One worker client for the page (React's strict mode runs effects twice; the registration is once). */
function startWorker(): AppWorker {
  if (!worker) {
    worker = new AppWorker(browserWorkerEnv(), (ready) => {
      workerReady = ready;
      readyListeners.forEach((listener) => listener());
    });
    void worker.start();
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") worker?.check();
    });
  }
  return worker;
}

/** Run `start` once the page has loaded and the browser is idle (or at once, if it already is); returns a cancel. */
export function whenSettled(start: () => void, win: Window = window): () => void {
  let cancelled = false;
  let idle: number | null = null;
  const go = () => {
    if (cancelled) return;
    if (typeof win.requestIdleCallback === "function") idle = win.requestIdleCallback(() => !cancelled && start(), { timeout: 5000 });
    else idle = win.setTimeout(() => !cancelled && start(), 0);
  };
  if (win.document.readyState === "complete") go();
  else win.addEventListener("load", go, { once: true });
  return () => {
    cancelled = true;
    win.removeEventListener("load", go);
    if (idle !== null) {
      if (typeof win.cancelIdleCallback === "function") win.cancelIdleCallback(idle);
      win.clearTimeout(idle);
    }
  };
}

const subscribeReady = (listener: () => void) => {
  readyListeners.add(listener);
  return () => readyListeners.delete(listener);
};

function useOnline(): boolean {
  return useSyncExternalStore(
    (listener) => {
      window.addEventListener("online", listener);
      window.addEventListener("offline", listener);
      return () => {
        window.removeEventListener("online", listener);
        window.removeEventListener("offline", listener);
      };
    },
    () => navigator.onLine !== false,
  );
}

export interface AppStatus {
  updateShown: boolean;
  offline: boolean;
  reload: () => void;
}

/**
 * The page's status as an installable app. `onSay` is told, once each: a new version ready (held
 * during a ride, said when it ends), offline, and back online (both shown, not said, during a ride:
 * Ride mode says what a lost signal means for the ride itself).
 */
export function useAppStatus(riding: boolean, onSay: (text: string) => void, offlineSaid: () => string = () => OFFLINE_SAID): AppStatus {
  // After the page has loaded, when the browser is idle: the worker's install downloads the build, which
  // would otherwise compete with the map's style and first tiles (review fe-perf-6).
  useEffect(() => whenSettled(() => void startWorker()), []);
  const ready = useSyncExternalStore(subscribeReady, () => workerReady);
  const online = useOnline();
  const updateShown = updateOffered(ready, riding);
  const said = useRef({ update: false, offline: false });
  useEffect(() => {
    if (updateShown && !said.current.update) {
      said.current.update = true;
      onSay(`${UPDATE_READY} ${t("The {button} button is at the top of the planner.", { button: UPDATE_RELOAD })}`);
    }
  }, [updateShown, onSay]);
  useEffect(() => {
    if (!online && !said.current.offline) {
      said.current.offline = true;
      if (!riding) onSay(offlineSaid());
    } else if (online && said.current.offline) {
      said.current.offline = false;
      if (!riding) onSay(ONLINE_SAID);
    }
    // `riding` is read, not watched: a ride starting or ending says nothing about the network.
  }, [online, onSay]);
  const reload = useCallback(() => startWorker().apply(), []);
  return { updateShown, offline: !online, reload };
}

/**
 * The riders' status line from the server (lib/serverStatus.ts): read at open, when the page comes back to the front,
 * when `failed` turns true (a plan that failed), and every minute while a line is shown. Null when all is well.
 */
export function useServerStatusLine(failed: boolean, onSay?: (text: string) => void, offline = false): string | null {
  const [status, setStatus] = useState<ServerStatus | null>(null);
  const asking = useRef(false);
  const ask = useCallback(() => {
    if (asking.current) return;
    asking.current = true;
    void fetchServerStatus(window.location.origin)
      .then(setStatus)
      .finally(() => (asking.current = false));
  }, []);
  useEffect(() => {
    ask();
    const back = () => document.visibilityState === "visible" && ask();
    document.addEventListener("visibilitychange", back);
    return () => document.removeEventListener("visibilitychange", back);
  }, [ask]);
  useEffect(() => {
    if (failed) ask();
  }, [failed, ask]);
  useEffect(() => {
    if (!status) return;
    const timer = window.setInterval(ask, RECHECK_MS);
    return () => window.clearInterval(timer);
  }, [status, ask]);
  // Offline, the bar hides the line (it cannot be current), so it is not said either; back online, it is said again.
  const line = offline ? null : serverStatusLine(status);
  // Said once each time it appears or changes, through the page's own live region (as the offline and update lines
  // are): a role="status" drawn already holding its text is often not spoken.
  const said = useRef<string | null>(null);
  useEffect(() => {
    if (line && line !== said.current) onSay?.(line);
    said.current = line;
  }, [line, onSay]);
  return line;
}

/**
 * At the top of the panel: offline, the server's own line while something is down (useServerStatusLine), and the new
 * version with its Reload. Empty, it is not drawn. `offline`: the offline line as the page has it (lib/appWorker.ts
 * offlineLine), null where something else says it. Offline, the server's line is not shown: it cannot be current.
 */
export function AppStatusBar({
  status,
  offline = status.offline ? OFFLINE_SAID : null,
  server = null,
}: {
  status: AppStatus;
  offline?: string | null;
  server?: string | null;
}) {
  const offlineShown = status.offline ? offline : null;
  const serverShown = status.offline ? null : server;
  if (!status.updateShown && !offlineShown && !serverShown) return null;
  return (
    <div className="app-status">
      {offlineShown && <p className="app-offline">{offlineShown}</p>}
      {serverShown && (
        <p className="app-offline app-server">
          {serverShown}
        </p>
      )}
      {status.updateShown && (
        <div className="app-update">
          <p id="app-update-text">{UPDATE_READY}</p>
          <button type="button" aria-label={UPDATE_RELOAD_NAME} onClick={status.reload}>
            {UPDATE_RELOAD}
          </button>
        </div>
      )}
    </div>
  );
}

// ---- The install offer -----------------------------------------------------------------------------

function useInstall() {
  const [, setVersion] = useState(0);
  useEffect(() => subscribeInstall(() => setVersion((v) => v + 1)), []);
  return installOffer(installState());
}

/**
 * The offer, under its own heading (Settings) or as a short block (More tips, `compact`). `onSay`
 * hears the outcome of the browser's dialog; the focus then goes to the heading (the button it was on
 * is gone) in Settings, or stays in the tips' block on its note.
 */
export function InstallOffer({ idBase, compact = false, onSay }: { idBase: string; compact?: boolean; onSay: (text: string) => void }) {
  const offer = useInstall();
  const headingRef = useRef<HTMLHeadingElement>(null);
  const noteRef = useRef<HTMLParagraphElement>(null);
  // What the browser's dialog ended with, kept on screen where the button was (it is gone after a press).
  const [said, setSaid] = useState("");
  if (offer === "none" && !said) return null;
  if (compact && offer === "installed" && !said) return null;
  const press = async () => {
    const outcome = await promptInstall();
    const text = outcome === "accepted" ? INSTALLED_SAID : outcome === "dismissed" ? DISMISSED_SAID : "";
    if (!text) return;
    setSaid(text);
    onSay(text);
    window.setTimeout(() => (compact ? noteRef : headingRef).current?.focus(), 0);
  };
  // Installed (here or by the browser's own menu), the press's outcome gives way to the plain note.
  const note = offer === "installed" ? (said === INSTALLED_SAID ? said : INSTALLED_NOTE) : offer === "none" ? said : "";
  const body = (
    <>
      {offer === "button" && (
        <>
          {!compact && <p className="hint">{INSTALL_WHY}</p>}
          <button type="button" className="install-app" onClick={() => void press()}>
            {INSTALL_LABEL}
          </button>
        </>
      )}
      {offer === "ios" && (
        <p className="hint install-ios">
          {compact ? t("To install RouteMaker: ") : `${INSTALL_WHY} `}
          {IOS_INSTALL}
        </p>
      )}
      {note && (
        <p className="hint install-note" ref={noteRef} tabIndex={-1}>
          {note}
        </p>
      )}
    </>
  );
  if (compact) return <div className="install-offer install-offer-tips">{body}</div>;
  return (
    <section aria-labelledby={`${idBase}-heading`} className="install-offer">
      <h3 id={`${idBase}-heading`} ref={headingRef} tabIndex={-1}>
        {INSTALL_HEADING}
      </h3>
      {body}
    </section>
  );
}
