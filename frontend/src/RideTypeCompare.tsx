/**
 * Two ride types side by side, on a computer (Stephen, 2026-12-31: "on computers, have a button to compare 2 ride types",
 * "The comparison should show both selected graphs side by side as well"). The two graphs share their scales and the bar
 * chosen.
 */
import { useState } from "react";
import type { Dials } from "./lib/dials.ts";
import { t } from "./lib/i18n.ts";
import { planScoped } from "./lib/planScope.ts";
import type { PresetId } from "./lib/presets.ts";
import { FIRST_PICK, type GraphId } from "./lib/rideFigures.ts";
import { rideFactors, type Factor } from "./lib/ridePriorities.ts";
import { GraphKey, GraphWait, RideGraph, topsOf, useRideFigures } from "./RideTypeGraph.tsx";
import { RideArt } from "./rideTypeArt.tsx";
import type { Choice } from "./RideTypePopup.tsx";

export interface CompareOption {
  key: string;
  name: string;
  choice: Choice;
}

interface Props {
  options: readonly CompareOption[];
  start: readonly [string, string];
  setupOf: (choice: Choice) => { preset: PresetId; dials: Dials };
  onUse: (choice: Choice) => void;
}

export const RideTypeCompare = planScoped(function RideTypeCompare({ options, start, setupOf, onUse }: Props) {
  const [keys, setKeys] = useState(start);
  const [open, setOpen] = useState<GraphId | null>("traffic");
  const [picks, setPicks] = useState(FIRST_PICK);
  const [a, b] = keys.map((key) => {
    const option = options.find((one) => one.key === key) ?? options[0];
    return { ...option, ...setupOf(option.choice) };
  });
  const rides = [a, b];
  const first = useRideFigures(a.preset, a.dials);
  const second = useRideFigures(b.preset, b.dials);
  const factors = rides.map((ride) => rideFactors(ride.preset, ride.dials));
  const rows = [...new Set(factors.flat().map((factor) => factor.id))].map((id) => ({ id, sides: factors.map((list) => list.find((factor) => factor.id === id)) }));
  const both = first.figures && second.figures ? [first.figures, second.figures] : null;

  const side = (factor: Factor | undefined, i: number) => (
    <div key={i}>
      <span className="visually-hidden">{rides[i].name}: </span>
      <span className="ride-factor-value">{factor ? (factor.value ?? factor.name) : t("Not weighed")}</span>
      <span className="ride-factor-bar" aria-hidden="true">
        <i style={{ width: `${(factor?.share ?? 0) * 100}%` }} />
      </span>
    </div>
  );

  return (
    <div className="ride-compare">
      <div className="ride-compare-two">
        {rides.map((ride, i) => (
          <label key={i} className="ride-compare-pick">
            <RideArt id={ride.choice.id} mine={!!ride.choice.own} />
            <span className="visually-hidden">{i === 0 ? t("First ride type") : t("Second ride type")}</span>
            <select value={ride.key} onChange={(event) => setKeys(i === 0 ? [event.target.value, b.key] : [a.key, event.target.value])}>
              {options.map(({ key, name }) => (
                <option key={key} value={key}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        ))}
      </div>
      {rows.map(({ id, sides }) => {
        const [one, two] = sides;
        const graph = id as GraphId; // A run, the one ride type with another setting, is not offered.
        const graphed = sides.some((factor) => factor?.graph);
        const shown = open === graph;
        return (
          <section key={id} aria-labelledby={`ride-compare-${id}`}>
            <div className="ride-compare-head">
              <h3 id={`ride-compare-${id}`}>{(one?.graph ? one : (two ?? one))!.name}</h3>
              {one && two && one.name === two.name && one.value === two.value && <span className="hint">{t("Same setting")}</span>}
              {graphed && (
                <button type="button" aria-expanded={shown} aria-describedby={`ride-compare-${id}`} onClick={() => setOpen(shown ? null : graph)}>
                  {shown ? t("Hide graphs") : t("Show graphs")}
                </button>
              )}
            </div>
            <div className="ride-compare-two">{sides.map(side)}</div>
            {graphed && shown && !both && <GraphWait failed={first.failed || second.failed} onRetry={() => [first, second].forEach((side) => side.failed && side.retry())} />}
            {graphed && shown && both && (
              <>
                <GraphKey graph={graph} />
                <div className="ride-compare-two">
                  {rides.map((ride, i) =>
                    sides[i]?.graph ? (
                      <RideGraph key={i} graph={graph} ride={ride} figures={both[i]} tops={topsOf(graph, both.filter((_, n) => sides[n]?.graph))} at={picks[graph]} onPick={(at) => setPicks({ ...picks, [graph]: at })} folded />
                    ) : (
                      <p key={i}>{sides[i]?.line}</p>
                    ),
                  )}
                </div>
              </>
            )}
          </section>
        );
      })}
      <div className="ride-about-foot">
        {rides.map((ride, i) => (
          <button key={i} type="button" onClick={() => onUse(ride.choice)}>
            {t("Use {name}", { name: ride.name })}
          </button>
        ))}
      </div>
    </div>
  );
});
