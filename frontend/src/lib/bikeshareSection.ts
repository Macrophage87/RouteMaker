/**
 * The Layers sheet's bikeshare section (v0.7.0; lib/bikeshareDocks.ts), a LayerSection (lib/layerSection.ts).
 * Services with the same defaults share the section's one switch: Capital Bikeshare and (v0.45.0) Pittsburgh's
 * POGOH are both on by default in the bikeshare ride types, so the switch shows or hides both, with no list
 * inside and no "Some on" (a view meets one of them, core.micromobility). Should a service's defaults differ
 * (POGOH's on_by_default false, in core.micromobility and KNOWN_OPERATORS), each service gets a switch of its own
 * inside, with its colour and initial. Lime and Veo were left out (the owner 2026-10-15). Plain createElement, so
 * node --test renders it.
 */
import { createElement as h, type ReactElement } from "react";
import { DOCKS_HINT, DOCKS_SECTION_TITLE, type OperatorInfo } from "./bikeshareDocks.ts";
import { LayerSection } from "./layerSection.ts";

export interface BikeshareSectionProps {
  operators: readonly OperatorInfo[];
  choices: Record<string, boolean>;
  onChange: (next: Record<string, boolean>) => void;
  status: string;
}

/** Whether the licensed services go on and off together: one switch, theirs all. */
export function oneSwitch(licensed: readonly OperatorInfo[]): boolean {
  return licensed.every((o) => o.on_by_default === licensed[0].on_by_default);
}

export function BikeshareSection({ operators, choices, onChange, status }: BikeshareSectionProps): ReactElement {
  const licensed = operators.filter((o) => o.licensed);
  const together = oneSwitch(licensed);
  const all = (on: boolean) => Object.fromEntries(licensed.map((o) => [o.id, on]));
  return h(
    LayerSection,
    {
      id: "bikeshare",
      title: DOCKS_SECTION_TITLE,
      headingId: "bikeshare-heading",
      // Together: one layer, so the section's switch is its switch (on while any service is).
      layers: together
        ? [{ key: "bikeshare", label: DOCKS_SECTION_TITLE, on: licensed.some((o) => choices[o.id] === true) }]
        : licensed.map((o) => ({ key: o.id, label: o.name, on: choices[o.id] === true })),
      onLayers: (next: Record<string, boolean>) => onChange({ ...choices, ...(together ? all(next.bikeshare === true) : next) }),
      status,
    },
    ...(together
      ? []
      : licensed.map((o) =>
          h(
            "div",
            { key: o.id, className: "bikeshare-operator" },
            h(
              "label",
              { className: "toggle" },
              h("input", {
                type: "checkbox",
                checked: choices[o.id] === true,
                onChange: (event: { target: { checked: boolean } }) => onChange({ ...choices, [o.id]: event.target.checked }),
              }),
              h("span", { className: "operator-swatch", style: { background: o.colour }, "aria-hidden": "true" }, o.initial),
              o.name,
            ),
          ),
        )),
    h("p", { className: "hint" }, DOCKS_HINT),
  );
}
