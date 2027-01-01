/**
 * The nearest stations to take a bike from or return one to (OWNER-DECISIONS 466, 466a).
 *
 * Under the points, once a start (and then an end) is placed: three stations, each a real button
 * named exactly as it is read, "Station name, 82% full: 7 classic, 2 e-bikes, 2 open docks, 0.2 mi (320 m)", with
 * aria-pressed for the one chosen. Once both ends are placed the stations on the rider's way come
 * first (the owner, 2026-10-11) and each label adds why in words: ", on your way" or ", adds 0.1 mi
 * (160 m) of riding". Choosing one makes the plan use it; pressing it again hands the choice back:
 * the rider decides. The list is read from the operator's live feed by the API when a point is
 * placed or moved, and kept nowhere.
 */
import { useEffect, useId, useState } from "react";
import { requestStations } from "./lib/api.ts";
import type { LonLat } from "./lib/geo.ts";
import {
  listPoint,
  listToward,
  stationFacts,
  stationLabel,
  stationsEmpty,
  stationsFreshness,
  stationsHeading,
  stationsLede,
  stationsListed,
  type NearbyStation,
  type NearbyStationsAnswer,
  type Pins,
  type StationAction,
} from "./lib/stations.ts";
import { t, tEs } from "./lib/i18n.ts";

type State =
  | { kind: "loading" }
  | { kind: "ready"; answer: NearbyStationsAnswer }
  | { kind: "error"; message: string };

function StationList({
  action,
  point,
  toward,
  chosenId,
  onChoose,
}: {
  action: StationAction;
  point: LonLat;
  /** The trip's other end: stations on the way to (or in from) it come first. */
  toward: LonLat | null;
  chosenId: string | null;
  onChoose: (action: StationAction, station: NearbyStation | null, point: LonLat) => void;
}) {
  const id = useId();
  const [state, setState] = useState<State>({ kind: "loading" });
  const [reload, setReload] = useState(0);
  const lon = point[0];
  const lat = point[1];
  const towardLon = toward ? toward[0] : null;
  const towardLat = toward ? toward[1] : null;
  const directed = towardLon !== null && towardLat !== null;
  useEffect(() => {
    const controller = new AbortController();
    setState({ kind: "loading" });
    const other: LonLat | null = towardLon !== null && towardLat !== null ? [towardLon, towardLat] : null;
    requestStations([lon, lat], action, { signal: controller.signal, toward: other }).then((result) => {
      if (controller.signal.aborted) return;
      setState(result.ok ? { kind: "ready", answer: result.answer } : { kind: "error", message: result.message });
    });
    return () => controller.abort();
  }, [lon, lat, towardLon, towardLat, action, reload]);

  // A system with no live counts never has a list: the plan's own note says so.
  if (state.kind === "ready" && state.answer.counts_published === false) return null;
  const stations = state.kind === "ready" ? state.answer.stations : [];
  const status =
    state.kind === "loading"
      ? tEs("Looking for nearby stations.")
      : state.kind === "error"
        ? state.message
        : stations.length === 0
          ? stationsEmpty(action, state.answer.availability)
          : stationsListed(stations.length, directed);
  return (
    <section className={`nearby-stations nearby-${action}`} aria-labelledby={`${id}-heading`}>
      <h3 id={`${id}-heading`}>{stationsHeading(action)}</h3>
      <p className="hint">{stationsLede(action)}</p>
      <p className="station-status" role="status">
        {status}
      </p>
      {stations.length > 0 && (
        <ul className="station-list" aria-labelledby={`${id}-heading`}>
          {stations.map((station) => {
            const chosen = station.station_id === chosenId;
            return (
              <li key={station.station_id}>
                <button
                  type="button"
                  className={`station-choice${chosen ? " chosen" : ""}`}
                  aria-label={stationLabel(station)}
                  aria-pressed={chosen}
                  onClick={() => onChoose(action, chosen ? null : station, point)}
                >
                  <span className="station-choice-name">{station.name}</span>
                  <span className="station-facts">
                    {stationFacts(station).map((fact) => (
                      <span key={fact}>{fact}</span>
                    ))}
                  </span>
                </button>
                {chosen && (
                  <span className="station-chosen" aria-hidden="true">
                    {t("Chosen")}
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {chosenId && stations.some((s) => s.station_id === chosenId) && (
        <p className="hint">{t("Press the chosen station again to let the plan choose.")}</p>
      )}
      {state.kind === "ready" && stations.length > 0 && (
        <p className="hint">{stationsFreshness(state.answer.availability)}</p>
      )}
      {state.kind !== "loading" && (
        <button type="button" className="secondary station-refresh" onClick={() => setReload((n) => n + 1)}>
          {state.kind === "error" ? tEs("Try again") : tEs("Refresh the list")}
        </button>
      )}
    </section>
  );
}

/** The lists for the start (pick-up) and, once there is one, the end (drop-off); a Rebalance Ride's pick-up alone. */
export function NearbyStations({
  points,
  pins,
  onChoose,
  startOnly = false,
}: {
  points: readonly LonLat[];
  pins: Pins;
  onChoose: (action: StationAction, station: NearbyStation | null, point: LonLat) => void;
  /** A Rebalance Ride, which has no end: its drop-off is chosen at the pick-up dock, from the counts then (lib/rebalanceDock.ts). */
  startOnly?: boolean;
}) {
  const pickup = listPoint("pickup", points);
  const dropoff = startOnly ? null : listPoint("dropoff", points);
  if (!pickup) return null;
  return (
    <div className="nearby-stations-group">
      <StationList
        key={`pickup-${pickup[0]},${pickup[1]}`}
        action="pickup"
        point={pickup}
        toward={listToward("pickup", points)}
        chosenId={pins.pickup?.id ?? null}
        onChoose={onChoose}
      />
      {dropoff && (
        <StationList
          key={`dropoff-${dropoff[0]},${dropoff[1]}`}
          action="dropoff"
          point={dropoff}
          toward={listToward("dropoff", points)}
          chosenId={pins.dropoff?.id ?? null}
          onChoose={onChoose}
        />
      )}
    </div>
  );
}
