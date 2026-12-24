/**
 * Add GPX's one question screen in Load route's popup (the owner, 2026-10-22: "When opening gpx files, ask for ride type
 * as well and if it should be identical or snap to road"), asked once the files are picked and read, for all of them
 * together. Signed in it saves them to My routes, or opens one without saving; signed out it opens one.
 */
import { useEffect, useId, useRef } from "react";
import type { GpxChoice } from "./lib/loadRoute.ts";
import type { PresetId } from "./lib/presets.ts";
import {
  GPX_EXACT,
  GPX_EXACT_HINT,
  GPX_HOW,
  GPX_OPEN,
  GPX_OPEN_ONLY,
  GPX_RIDE,
  GPX_SAVE,
  GPX_SNAP,
  GPX_SNAP_HINT,
  LOAD_BACK,
  gpxRideTypes,
} from "./lib/loadRows.ts";

export interface LoadRouteGpxProps {
  headingId: string;
  /** The file's name, or "3 files". */
  title: string;
  choice: GpxChoice;
  onChoice: (choice: GpxChoice) => void;
  /** Whether to ask how the file is followed: not in Go, which keeps to the roads. */
  askHow: boolean;
  /** What could not be done with a file, one line each. */
  notes: readonly string[];
  /** What is being done now ("Saving Sunday loop…"). */
  said: string;
  /** Null signed out, and for a file that cannot be saved. */
  onSave: (() => void) | null;
  saving: boolean;
  /** Null for several files: only one can be on the map. */
  onOpen: (() => void) | null;
  onBack: () => void;
}

export function LoadRouteGpx({ headingId, title, choice, onChoice, askHow, notes, said, onSave, saving, onOpen, onBack }: LoadRouteGpxProps) {
  const first = useRef<HTMLSelectElement>(null);
  const radios = useId();
  useEffect(() => first.current?.focus(), []);
  return (
    <form
      className="load-route-gpx-ask"
      onSubmit={(event) => {
        event.preventDefault();
        if (!saving) (onSave ?? onOpen)?.();
      }}
      onKeyDown={(event) => {
        // Escape steps back to the list, not out of the popup.
        if (event.key === "Escape") {
          event.preventDefault();
          event.stopPropagation();
          onBack();
        }
      }}
    >
      <h2 id={headingId}>{title}</h2>
      <label className="load-route-field">
        {GPX_RIDE}
        <select ref={first} aria-describedby={notes.length > 0 ? `${radios}-notes` : undefined} value={choice.preset} onChange={(event) => onChoice({ ...choice, preset: event.target.value as PresetId })}>
          {gpxRideTypes().map((r) => (
            <option key={r.id} value={r.id}>
              {r.name}
            </option>
          ))}
        </select>
      </label>
      {askHow && (
        <fieldset className="load-route-field load-route-how">
          <legend>{GPX_HOW}</legend>
          {[
            { exact: false, label: GPX_SNAP, hint: GPX_SNAP_HINT },
            { exact: true, label: GPX_EXACT, hint: GPX_EXACT_HINT },
          ].map((o) => (
            <label key={o.label} className="load-route-radio">
              <input type="radio" name={radios} checked={choice.exact === o.exact} onChange={() => onChoice({ ...choice, exact: o.exact })} aria-describedby={`${radios}-${o.exact}`} />
              <span>
                <span className="load-route-name">{o.label}</span>
                <span className="load-route-detail" id={`${radios}-${o.exact}`}>
                  {o.hint}
                </span>
              </span>
            </label>
          ))}
        </fieldset>
      )}
      <div role="status" aria-live="polite" id={`${radios}-notes`}>
        {notes.map((note) => (
          <p key={note} className="notice">
            {note}
          </p>
        ))}
        {said && <p className="hint">{said}</p>}
      </div>
      <div className="load-route-asked">
        {onSave && (
          <button type="submit" aria-disabled={saving || undefined}>
            {GPX_SAVE}
          </button>
        )}
        {onOpen && (
          <button type={onSave ? "button" : "submit"} className={onSave ? "secondary" : undefined} aria-disabled={saving || undefined} onClick={onSave ? () => !saving && onOpen() : undefined}>
            {onSave ? GPX_OPEN_ONLY : GPX_OPEN}
          </button>
        )}
        <button type="button" className="secondary" onClick={onBack}>
          {LOAD_BACK}
        </button>
      </div>
    </form>
  );
}
