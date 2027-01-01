/**
 * Save route (v0.7.0 plan, "Discord sign-in on, with saved settings and routes", item 3): beside Share, signed
 * in only. It asks for a name (offered as "Start to End") and says what happened politely. In Plan it asks for tags
 * too, optional (the owner, 2026-11-07): the account's tags are offered as they are typed. One box, Fixed route
 * (the owner, 2026-11-10), keeps the line as it is, never planned again; unticked (our default), by its via points.
 * Plan's alone, with an (i) with both kinds: Go's Save is a name alone (the owner: "Go shouldn't include it").
 * Plan's map bar also saves and shares, or sends to Garmin or Wahoo, in one press (the owner, 2027-01-01: "Give the
 * options to share a route and send to garmin/wahoo when saving").
 */
import { useEffect, useId, useRef, useState, type MouseEvent } from "react";
import { DiscordLogo } from "./DiscordLogo.tsx";
import { signInHref, signInLabel } from "./lib/signIn.ts";
import { signInHasChoice } from "./lib/stressEditor.ts";
import { Icon } from "./Icon.tsx";
import { InfoButton } from "./SettingRow.tsx";
import { firstWordAndRest, t } from "./lib/i18n.ts";
import { KEEPING_SAID } from "./lib/offlineRoutes.ts";
import { FIXED_ABOUT, FIXED_HINT, FIXED_ROUTE, NAME_MAX, SAVE_ROUTE, TAGS_MAX, listRoutes, parseTags, tagHints, tagsInUse, takeHint } from "./lib/savedRoutes.ts";
import { planScoped, usePlanWords } from "./lib/planScope.ts";
import { LinkBox } from "./LinkBox.tsx";
import { canSendToGarmin } from "./lib/sendToGarmin.ts";
import { GARMIN_LABEL } from "./lib/garminLink.ts";
import { WAHOO_LABEL, readWahoo } from "./lib/wahooLink.ts";

/** How long the bar's "Saved" line stays on the map. */
export const SAID_ON_MAP_MS = 6000;
/** How long a keep's line (signed out, with Sign in to sync on it) stays on the map. */
export const KEPT_ON_MAP_MS = 20000;

/** Says what a share or send did; `box`, the link to copy by hand where it could be neither shared nor copied. */
export type SayAlso = (line: string, box?: string) => void;

/** What the form offers beside Save ("Save and"), each saving too. */
export interface SaveAnd {
  /** Run inside the press, beside the save: the share sheet opens only from a press. */
  share: (say: SayAlso) => void;
  /** The location line (OWNER-DECISIONS 395), describing Share; "" with none. */
  shareNote: string;
  /** Run once the route is saved, so it goes under its saved name and a later send updates it. */
  garmin: (say: SayAlso) => void;
  /** As garmin; shown only once Wahoo is connected, as in Save & load. */
  wahoo: (say: SayAlso) => void;
}

export interface SaveRouteProps {
  /** The button's name; Save route, worded where it renders (Plan's English, or the rider's language in Go). */
  label?: string;
  /** The name offered: "Start to End" from the plan's place names. */
  defaultName: () => string;
  /** Saves under the name (and the tags, where asked); resolves to the line to say. `onSaved` runs only once it is
   * saved, after a full account's question too. Null signed out (the map bar's form only). */
  onSave: ((name: string, tags?: string[], fixed?: boolean, onSaved?: () => void) => Promise<string>) | null;
  /** Plan's map bar: Share, Send to Garmin and Send to Wahoo in the form. */
  saveAnd?: SaveAnd;
  /** The Fixed route box, ticked as this says (the route's own, saved again); absent, no box and by its via points. */
  defaultFixed?: () => boolean;
  /** Plan's: asks for tags too, offering these first (the route's own, saved again). Absent (Go), no tags field. */
  defaultTags?: () => string[];
  /** Go's chip, or Plan's plain button in More. */
  chip?: boolean;
  /** Shorter words shown in place of the label, which stays the button's name. */
  shown?: string;
  /** Plan's big button at the top of the map, in Update route's place once a route is chosen. */
  bar?: boolean;
  /** Download GPX beside Save in the name form (the owner, 2026-10-21: "Save should save, but also allow a GPX
   * export too"); it is given the line to say once the file is saved. */
  onGpx?: (said: (line: string) => void) => void;
  /** Signed out, on the map bar: Discord sign-in in the name's place, where the server signs riders in
   * (the owner, 2026-10-21: "If someone isn't signed in allow them to sign in there via discord, or just export as
   * GPX"). The handler keeps the plan across the round trip. */
  signIn?: ((event: MouseEvent<HTMLAnchorElement>) => void) | null;
  /**
   * Signed out (onSave null), Plan's bar: a press keeps the route on this device (Keep for offline) and says so, with
   * Sign in to sync beside it, in place of a sign-in form (intuitiveness review, 2026-11-21: the biggest button after
   * planning was a sign-in wall). Resolves to the line to say ("" says nothing) and whether the route was kept.
   */
  keepHere?: (() => Promise<{ said: string; kept: boolean }>) | null;
}

export const SaveRoute = planScoped(function SaveRoute({ label = SAVE_ROUTE(), defaultName, onSave, chip = false, shown, bar = false, onGpx, signIn, defaultTags, defaultFixed, keepHere = null, saveAnd }: SaveRouteProps) {
  const [asking, setAsking] = useState(false);
  const [name, setName] = useState("");
  const [fixed, setFixed] = useState(false);
  const [fixedInfo, setFixedInfo] = useState(false);
  const fixedId = useId();
  const [tagText, setTagText] = useState("");
  const [offered, setOffered] = useState<string[]>([]);
  const tagsId = useId();
  // The account's tags, read once as the form opens (Plan's alone; the props are made anew each render).
  const wantsTags = Boolean(defaultTags && onSave);
  useEffect(() => {
    if (!asking || !wantsTags) return;
    let live = true;
    void listRoutes(window.location.origin).then((all) => live && all && setOffered(tagsInUse(all)));
    return () => {
      live = false;
    };
  }, [asking, wantsTags]);
  const [wahooOn, setWahooOn] = useState(false);
  const wantsWahoo = Boolean(saveAnd && onSave);
  useEffect(() => {
    if (!asking || !wantsWahoo) return;
    let live = true;
    void readWahoo(window.location.origin).then((state) => live && setWahooOn(state?.connected === true));
    return () => {
      live = false;
    };
  }, [asking, wantsWahoo]);
  const [busy, setBusy] = useState(false);
  const [box, setBox] = useState("");
  // The last save: what an earlier one's send says late is not put over it.
  const saves = useRef(0);
  const [said, setSaid] = useState<{ text: string; count: number; long?: boolean }>({ text: "", count: 0 });
  const planWords = usePlanWords();
  // The said line is a keep's (signed out): Sign in to sync shows beside it.
  const [keptHere, setKeptHere] = useState(false);
  const keepsHere = !onSave && keepHere !== null;
  const openerRef = useRef<HTMLButtonElement>(null);
  // React's autoFocus skips a link: the sign-in link takes the focus as the form opens, as the name field does.
  const signInRef = useRef<HTMLAnchorElement>(null);
  useEffect(() => {
    if (asking) signInRef.current?.focus();
  }, [asking]);
  const formId = useId();
  const saidId = useId();
  // On the map, the line that says it saved goes after a while: it would cover the map chips under the bar.
  useEffect(() => {
    // Not while a keep is still under way: "Keeping…" stays until it ends (the PR review's 8).
    if (!bar || !said.text || busy || box) return;
    // A keep's line, with Sign in to sync on it, stays longer: there is a link on it to reach.
    const timer = setTimeout(() => setSaid((s) => ({ ...s, text: "" })), keptHere || said.long ? KEPT_ON_MAP_MS : SAID_ON_MAP_MS);
    return () => clearTimeout(timer);
  }, [bar, said, keptHere, busy, box]);
  const close = () => {
    setAsking(false);
    openerRef.current?.focus();
  };
  const save = (also?: "share" | "garmin" | "wahoo") => {
    if (busy || !onSave) return;
    const mine = ++saves.current;
    // The save's line, then what the share or send did, in that order whichever ends first.
    const lines = { save: "", also: "" };
    let ended = false;
    const say = () => {
      if (mine !== saves.current) return;
      setSaid((s) => ({ text: [lines.save, lines.also].filter(Boolean).join(" "), count: s.count + 1, long: lines.also !== "" }));
    };
    const sayAlso: SayAlso = (line, link = "") => {
      // A send still under way when the next save was pressed: what it did is added to what is said.
      if (mine !== saves.current) return setSaid((s) => ({ text: `${s.text} ${line}`.trim(), count: s.count + 1, long: true }));
      lines.also = line;
      setBox(link);
      // Before the save has ended, it waits for the save's own line.
      if (ended) say();
    };
    setBusy(true);
    setBox("");
    // Before a question opens (Same ride, a full account): its dialog gives the focus back here, the form being gone.
    openerRef.current?.focus();
    if (also === "share") saveAnd?.share(sayAlso);
    const onSaved = also && (() => {
      // Saved after a full account's question: the page has said so, and "Your account is full" no longer holds.
      if (ended) lines.save = "";
      if (also !== "share") saveAnd?.[also](sayAlso);
    });
    void onSave(name.trim() || defaultName(), defaultTags ? parseTags(tagText) : undefined, defaultFixed ? fixed : undefined, onSaved).then((text) => {
      setBusy(false);
      ended = true;
      lines.save = text;
      say();
      close();
    });
  };
  return (
    <div className={bar ? "save-route save-route-bar" : "save-route"}>
      <button
        type="button"
        ref={openerRef}
        className={bar ? "plan-bar-route save-route-open" : chip ? "chip save-route-chip" : "secondary save-route-open"}
        aria-expanded={keepsHere ? undefined : asking}
        aria-controls={keepsHere ? undefined : formId}
        aria-disabled={keepsHere && busy ? true : undefined}
        aria-label={shown || bar ? label : undefined}
        onClick={() => {
          if (keepsHere) {
            if (busy) return;
            setBusy(true);
            // Keeping the map along it takes a while: said at once (the Keep for offline button's words).
            setKeptHere(false);
            setSaid((s) => ({ text: planWords(KEEPING_SAID), count: s.count + 1 }));
            void keepHere().then(({ said: text, kept }) => {
              setBusy(false);
              setKeptHere(kept);
              setSaid((s) => ({ text, count: s.count + 1 }));
            });
            return;
          }
          if (!asking) {
            setName(defaultName());
            setFixed(defaultFixed?.() ?? false);
            setFixedInfo(false);
            const first = defaultTags?.() ?? [];
            setTagText(first.length ? `${first.join(", ")}, ` : "");
          }
          setAsking(!asking);
        }}
      >
        {(chip || bar) && <Icon name="save" size={20} />}
        {/* On the map bar, "Save" on a phone, where the bar holds Start ride beside it too; the name is the label. */}
        {bar ? (
          <>
            {firstWordAndRest(SAVE_ROUTE())[0]}
            <span className="plan-bar-wide">{firstWordAndRest(SAVE_ROUTE())[1]}</span>
          </>
        ) : (
          (shown ?? label)
        )}
      </button>
      {asking && (
        <form
          id={formId}
          className="save-route-form"
          onSubmit={(event) => {
            event.preventDefault();
            save();
          }}
          onKeyDown={(event) => {
            if (event.key === "Escape") {
              event.preventDefault();
              close();
            }
          }}
        >
          {onSave ? (
            <>
              <label>
                {t("Name")}
                <input type="text" value={name} maxLength={NAME_MAX} onChange={(e) => setName(e.target.value)} autoFocus />
              </label>
              {defaultTags && (
                <>
                  <label>
                    {t("Tags (optional)")}
                    <input type="text" value={tagText} onChange={(e) => setTagText(e.target.value)} aria-describedby={`${tagsId}-hint`} autoComplete="off" />
                  </label>
                  {tagHints(offered, tagText).length > 0 && parseTags(tagText).length < TAGS_MAX && (
                    <div className="load-route-tags save-route-tag-hints" role="group" aria-label={t("Your tags")}>
                      {tagHints(offered, tagText).map((x) => (
                        <button key={x} type="button" className="load-route-tag" onClick={() => setTagText(takeHint(tagText, x))}>
                          {x}
                        </button>
                      ))}
                    </div>
                  )}
                  <p className="hint" id={`${tagsId}-hint`}>
                    {t("Commas between tags. Change them later in Save & load.")}
                    {tagText.split(",").filter((x) => x.trim()).length > TAGS_MAX && ` ${t("A route keeps the first {n} tags.", { n: String(TAGS_MAX) })}`}
                  </p>
                </>
              )}
              {defaultFixed && (
                <>
                  <div className="setting-line save-route-fixed">
                    <label className="check-row">
                      <input type="checkbox" checked={fixed} onChange={(e) => setFixed(e.target.checked)} />
                      <span>
                        <strong>{FIXED_ROUTE()}</strong>
                        <span className="hint">
                          {FIXED_HINT()}
                        </span>
                      </span>
                    </label>
                    {/* Plan's alone (the owner, 2026-10-14: Plan holds the detail, in (i) popups). */}
                    {defaultTags && <InfoButton open={fixedInfo} onToggle={() => setFixedInfo((was) => !was)} controls={`${fixedId}-about`} about={FIXED_ROUTE()} />}
                  </div>
                  {defaultTags && (
                    <ul className="hint setting-info info-bullets" id={`${fixedId}-about`} hidden={!fixedInfo}>
                      {FIXED_ABOUT().map((line) => (
                        <li key={line}>{line}</li>
                      ))}
                    </ul>
                  )}
                </>
              )}
              <button type="submit" aria-disabled={busy}>
                {t("Save")}
              </button>
            </>
          ) : signIn ? (
            <a className="button save-route-sign-in" href={signInHref("/auth/login")} onClick={signIn} ref={signInRef}>
              {!signInHasChoice() && <DiscordLogo />}
              {signInLabel()}
            </a>
          ) : null}
          {onGpx && (
            <button
              type="button"
              className="secondary"
              autoFocus={!onSave && !signIn}
              onClick={() =>
                onGpx((text) => {
                  setSaid((s) => ({ text, count: s.count + 1 }));
                  close();
                })
              }
            >
              {t("Download GPX")}
            </button>
          )}
          <button type="button" className="secondary" onClick={close}>
            {t("Cancel")}
          </button>
          {onSave && saveAnd && (
            <div className="save-route-and" role="group" aria-labelledby={`${formId}-and`}>
              <span id={`${formId}-and`}>{t("Save and:")}</span>
              <button type="button" className="save-and-share" aria-disabled={busy} aria-describedby={saveAnd.shareNote ? `${formId}-note` : undefined} onClick={() => save("share")}>
                {t("Share")}
              </button>
              {canSendToGarmin() && (
                <button type="button" className="save-and-garmin" aria-disabled={busy} aria-label={t("Send to Garmin")} onClick={() => save("garmin")}>
                  {GARMIN_LABEL}
                </button>
              )}
              {wahooOn && (
                <button type="button" className="save-and-wahoo" aria-disabled={busy} aria-label={t("Send to Wahoo")} onClick={() => save("wahoo")}>
                  {WAHOO_LABEL}
                </button>
              )}
              {saveAnd.shareNote && (
                <p className="hint" id={`${formId}-note`}>
                  {saveAnd.shareNote}
                </p>
              )}
            </div>
          )}
        </form>
      )}
      <p id={saidId} className={box && !asking ? "visually-hidden" : "hint save-route-said"} role="status">
        {said.text}
        {said.count % 2 === 1 ? " " : ""}
        {keepsHere && keptHere && said.text && signIn && (
          <>
            {" "}
            <a className="button save-route-sign-in save-route-sync" href={signInHref("/auth/login")} onClick={signIn}>
              {!signInHasChoice() && <DiscordLogo />}
              {t("Sign in to sync")}
            </a>
          </>
        )}
      </p>
      {box && !asking && (
        <div className="save-route-box">
          <p className="hint" aria-hidden="true">
            {said.text}
          </p>
          <LinkBox link={box} describedBy={saidId} />
          <button
            type="button"
            className="secondary"
            onClick={() => {
              setBox("");
              openerRef.current?.focus();
            }}
          >
            {t("Close")}
          </button>
        </div>
      )}
    </div>
  );
});
