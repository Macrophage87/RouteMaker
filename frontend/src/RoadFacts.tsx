/**
 * The facts behind a road's level, in the road panel (RoadInfoDialog.tsx; the owner, 2026-11-13: "redesign the
 * panel of each road to adequately reflect the available raw data", and 2026-12-24: "Ordered lines over
 * paragraph"): one label and value a line, "estimated" beside an estimate, the source and the longer note behind
 * each line's (i). With a scored level, a filled mark for each record and a hollow one for each estimate, which
 * EvidenceLine keys; the marks are hidden from screen readers, which hear the words.
 */
import { useState } from "react";
import {
  evidenceMarks,
  FACT_KIND_WORDS,
  factInfoLabel,
  factNote,
  NO_RECORD_VALUES,
  type RoadEvidence,
  type RoadFact,
} from "./lib/roadInfo.ts";
import { t } from "./lib/i18n.ts";
import { spanClass } from "./lib/routeColours.ts";

/** The text colour that reads on a level's colour: near-black on the light ones, white on the dark. */
export function inkOn(hex: string): string {
  const m = /^#([0-9a-f]{6})$/i.exec(hex);
  if (!m) return "#16181d";
  const [r, g, b] = [0, 2, 4].map((i) => {
    const c = parseInt(m[1].slice(i, i + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  const lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  // The better of the two by contrast ratio: white (1.0) or the page's near-black (0.0093).
  return (1.05 / (lum + 0.05) >= (lum + 0.05) / 0.0593 ? "#ffffff" : "#16181d");
}

/**
 * The big level at the top of the road panel (the owner, 2026-11-13: "Add the big LTS with a color and narrative
 * justification of the rating"): the level in the map's own colour for it, its words beside it, and why under it, always
 * in the box over the facts (the owner, 2026-12-27: "the nice big color box that explains everything and why"). In the
 * raters' or the server's own words: English, but the server's in a Spanish card (`lang`; core/cards_es.py), marked so a voice reads it so. The colour is never the only cue: the level is written in it.
 */
export function LevelBox({ tier, half, badge, words, narrative, lang = "en" }: { tier: number; half: boolean; badge: string; words: string | null; narrative: string | null; lang?: string }) {
  const look = spanClass({ tier, facility: null, half });
  return (
    <div className="road-level">
      <p className="road-level-head">
        <span className="visually-hidden">{t("Traffic stress:")} </span>
        <span className="road-level-badge" style={{ background: look.color, borderColor: look.halo, color: inkOn(look.color) }}>
          {badge}
        </span>
        {words && (
          <>
            <span className="visually-hidden">, </span>
            <span className="road-level-words">{words}</span>
          </>
        )}
      </p>
      {narrative && (
        <p className="road-level-why" lang={lang}>
          {narrative}
        </p>
      )}
    </div>
  );
}

/** How much of the level rests on records: "Strong evidence: 4 of 5 from records". */
export function EvidenceLine({ evidence, lang = "en" }: { evidence: RoadEvidence; lang?: string }) {
  return (
    <p className={`road-facts-evidence road-facts-evidence-${evidence.strength}`}>
      <span className="road-facts-marks" aria-hidden="true">
        {evidenceMarks(evidence).map((on, n) => (
          <span key={n} className={on ? "road-facts-mark road-facts-mark-on" : "road-facts-mark"} />
        ))}
      </span>
      <span lang={lang}>{evidence.words}</span>
    </p>
  );
}

/** `lang`: the facts' own language, the answer's. */
export function RoadFacts({ facts, marks, label, uid, lang = "en" }: { facts: RoadFact[]; marks: boolean; label: string; uid: string; lang?: string }) {
  const [open, setOpen] = useState<string | null>(null);
  if (facts.length === 0) return null;
  return (
    <ul className={`road-facts road-facts-list road-facts-card${marks ? "" : " road-facts-unmarked"}`} aria-label={label}>
      {facts.map((fact) => {
        const noteId = `${uid}-fact-${fact.id}`;
        const shown = open === fact.id;
        const note = factNote(fact);
        return (
          <li key={fact.id} className={`road-facts-row road-facts-row-${fact.kind}`}>
            {marks && <span className={fact.kind === "record" ? "road-facts-mark road-facts-mark-on" : "road-facts-mark"} aria-hidden="true" />}
            <span className="road-info-label" lang={lang}>
              {fact.label}
              <span className="visually-hidden">: </span>
            </span>
            <span className="road-facts-text">
              <span className="road-facts-value" lang={fact.lang ?? lang}>
                {fact.value}
              </span>
              {fact.kind === "estimated" ? (
                !NO_RECORD_VALUES.includes(fact.value) && (
                  <>
                    {" "}
                    <span className="road-facts-estimated">{FACT_KIND_WORDS.estimated}</span>
                  </>
                )
              ) : (
                <span className="visually-hidden">, {FACT_KIND_WORDS.record}</span>
              )}
            </span>
            {note && (
              <button
                type="button"
                className="road-facts-info"
                aria-label={factInfoLabel(fact)}
                aria-expanded={shown}
                aria-controls={shown ? noteId : undefined}
                onClick={() => setOpen(shown ? null : fact.id)}
              >
                i
              </button>
            )}
            {shown && (
              <span className="road-facts-detail" id={noteId} lang={fact.detail_lang ?? lang}>
                {note}
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}
