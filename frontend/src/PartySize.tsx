/**
 * Go's party size on the share-bike ride types (Stephen, 2026-12-12: "have a slot in go for the number of people in the
 * party, default 1, for bikeshares so you won't go to a dock with only 1 bike if you're in a party of 4"; his pick: Go,
 * Bikeshare ride types only). One small stepper under the ride type chips, "👥 1" with − and +: each tap plans again,
 * so the docks have a bike and a free slot for each (core/bikeshare.py `party`). 1 to PARTY_MAX.
 *
 * The buttons stay focusable at either end (aria-disabled, not disabled), so the focus is not lost under the finger;
 * the count is said as it changes ("4 people"), and is each button's description, so a rider tabbing in hears it too.
 */
import { useId } from "react";
import { PARTY_MAX } from "./lib/dials.ts";
import { t } from "./lib/i18n.ts";

/** "1 person", "4 people". */
export function partyWords(n: number): string {
  return n === 1 ? t("1 person") : t("{n} people", { n });
}

export function PartySize({ party, onChange }: { party: number; onChange: (next: number) => void }) {
  const fewer = party <= 1;
  const more = party >= PARTY_MAX;
  const count = useId();
  return (
    <div className="chip-row party-size" role="group" aria-label={t("People in your party")}>
      <button type="button" className="chip party-step" aria-label={t("One fewer person")} aria-disabled={fewer} aria-describedby={count} onClick={() => !fewer && onChange(party - 1)}>
        <span aria-hidden="true">−</span>
      </button>
      <span className="party-count" aria-live="polite">
        <span aria-hidden="true">👥 {party}</span>
        <span id={count} className="visually-hidden">
          {partyWords(party)}
        </span>
      </span>
      <button type="button" className="chip party-step" aria-label={t("One more person")} aria-disabled={more} aria-describedby={count} onClick={() => !more && onChange(party + 1)}>
        <span aria-hidden="true">+</span>
      </button>
    </div>
  );
}
