import { useState, type HTMLAttributes, type ReactNode } from "react";
import { Icon } from "./Icon.tsx";
import { t } from "./lib/i18n.ts";
import { planScoped } from "./lib/planScope.ts";

const isLines = (info: ReactNode | readonly string[]): info is readonly string[] => Array.isArray(info) && info.every((line) => typeof line === "string");

/**
 * One setting on one line (Settings tidy, Stephen 2026-10-17: "picker inputs and the like and put info
 * within a (i) icon"): the setting's name and its control, then an (i) button that shows or hides the
 * explanation under the line. The explanation stays in the page while hidden, so a control that points
 * `aria-describedby` at `infoId` still has it read as its description.
 */
export const SettingRow = planScoped(function SettingRow({ infoId, about, info, children, className }: { infoId: string; about: string; info?: ReactNode | readonly string[]; children: ReactNode; className?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className={className ? `setting-row ${className}` : "setting-row"}>
      <div className="setting-line">
        {children}
        {info ? <InfoButton open={open} onToggle={() => setOpen((was) => !was)} controls={infoId} about={about} /> : <span className="info-spacer" aria-hidden="true" />}
      </div>
      {info && (
        <div id={infoId} className="hint setting-info" hidden={!open}>
          {isLines(info) ? <InfoLines lines={info} /> : info}
        </div>
      )}
    </div>
  );
});

/** An explanation as short lines, one fact each. */
export function InfoLines({ lines, className = "hint info-bullets", ...rest }: { lines: readonly string[] } & HTMLAttributes<HTMLUListElement>) {
  return (
    <ul className={className} {...rest}>
      {lines.map((line) => (
        <li key={line}>{line}</li>
      ))}
    </ul>
  );
}

/** The (i) button on its own, where the explanation it opens is laid out by its caller. */
export const InfoButton = planScoped(function InfoButton({ open, onToggle, controls, about }: { open: boolean; onToggle: () => void; controls: string; about: string }) {
  return (
    <button type="button" className="info-tip" aria-expanded={open} aria-controls={controls} onClick={onToggle}>
      <Icon name="info" size={18} />
      <span className="visually-hidden">{t("About {about}", { about: t(about) })}</span>
    </button>
  );
});

/** A labelled picker: the name, then a native select of `options` (value, words). */
export function SettingSelect<T extends string>({
  label,
  value,
  options,
  onChange,
  describedBy,
  className,
  optionLang,
  groups,
}: {
  label: string;
  value: T;
  options: readonly (readonly [T, string])[];
  onChange: (next: T) => void;
  describedBy?: string;
  className?: string;
  /** An option's own language, where it is not the page's ("Español" on an English page), for a screen reader. */
  optionLang?: Partial<Record<T, string>>;
  /** The options under their group names (optgroups), in the groups' order; an option in no group is left out. */
  groups?: readonly { label: string; ids: readonly T[] }[];
}) {
  const option = ([id, words]: readonly [T, string]) => (
    <option key={id} value={id} lang={optionLang?.[id]}>
      {words}
    </option>
  );
  return (
    <label className={className ? `select-setting ${className}` : "select-setting"}>
      <span className="setting-name">{label}</span>
      <select value={value} aria-describedby={describedBy} onChange={(event) => onChange(event.target.value as T)}>
        {groups
          ? groups.map((group) => {
              const inGroup = options.filter(([id]) => group.ids.includes(id));
              return inGroup.length > 0 ? (
                <optgroup key={group.label} label={group.label}>
                  {inGroup.map(option)}
                </optgroup>
              ) : null;
            })
          : options.map(option)}
      </select>
    </label>
  );
}
